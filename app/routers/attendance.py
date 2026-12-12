import base64
import io
import secrets
from datetime import date, datetime, timedelta, timezone
from typing import Optional

import qrcode
import qrcode.image.svg
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models.models import (
    Attendance,
    AuditLog,
    Parent,
    QRSession,
    SchoolClass,
    Section,
    Student,
    TeacherAssignment,
    User,
)
from app.schemas.schemas import (
    AttendanceRecordOut,
    AttendanceUpdateRequest,
    BulkAttendanceRequest,
    QRCheckInRequest,
    QRGenerateRequest,
    QRSessionOut,
    RosterResponse,
    RosterStudentOut,
    StudentAttendanceSummary,
)
from app.services.attendance_service import (
    compute_student_summary,
    ensure_teacher_assigned,
    format_attendance_record,
    query_attendance_records,
    trigger_absence_notifications,
)

router = APIRouter(prefix="/attendance", tags=["Attendance"])


@router.get("/assigned-classes")
def get_assigned_classes(
    current_user: User = Depends(require_roles("admin", "teacher")),
    db: Session = Depends(get_db),
):
    role_name = current_user.role.name if current_user.role else ""
    if role_name == "admin":
        sections = (
            db.query(Section)
            .options(joinedload(Section.school_class))
            .order_by(Section.class_id, Section.name)
            .all()
        )
        return [
            {
                "class_id": s.class_id,
                "class_name": s.school_class.name,
                "section_id": s.id,
                "section_name": s.name,
            }
            for s in sections
        ]

    assignments = (
        db.query(TeacherAssignment)
        .options(
            joinedload(TeacherAssignment.school_class),
            joinedload(TeacherAssignment.section),
        )
        .filter(TeacherAssignment.teacher_id == current_user.teacher_profile.id)
        .all()
    )
    seen = set()
    result = []
    for a in assignments:
        key = (a.class_id, a.section_id)
        if key not in seen:
            seen.add(key)
            result.append(
                {
                    "class_id": a.class_id,
                    "class_name": a.school_class.name,
                    "section_id": a.section_id,
                    "section_name": a.section.name,
                }
            )
    return result


@router.get("/roster", response_model=RosterResponse)
def get_class_roster(
    class_id: int,
    section_id: int,
    attendance_date: date = Query(default_factory=date.today),
    current_user: User = Depends(require_roles("admin", "teacher")),
    db: Session = Depends(get_db),
):
    ensure_teacher_assigned(db, current_user, class_id, section_id)

    cls = db.query(SchoolClass).filter(SchoolClass.id == class_id).first()
    sec = db.query(Section).filter(Section.id == section_id, Section.class_id == class_id).first()
    if not cls or not sec:
        raise HTTPException(status_code=404, detail="Class or section not found")

    students = (
        db.query(Student)
        .options(joinedload(Student.user))
        .filter(Student.class_id == class_id, Student.section_id == section_id)
        .order_by(Student.roll_no)
        .all()
    )
    existing = (
        db.query(Attendance)
        .filter(
            Attendance.class_id == class_id,
            Attendance.section_id == section_id,
            Attendance.date == attendance_date,
        )
        .all()
    )
    existing_map = {rec.student_id: rec for rec in existing}

    roster_items = []
    for s in students:
        rec = existing_map.get(s.id)
        roster_items.append(
            RosterStudentOut(
                student_id=s.id,
                roll_no=s.roll_no,
                full_name=s.user.full_name,
                admission_no=s.admission_no,
                attendance_id=rec.id if rec else None,
                status=rec.status if rec else None,
                remarks=rec.remarks if rec else None,
                source=rec.source if rec else None,
            )
        )

    return RosterResponse(
        class_id=cls.id,
        class_name=cls.name,
        section_id=sec.id,
        section_name=sec.name,
        date=attendance_date,
        already_submitted=len(existing) > 0,
        students=roster_items,
    )


@router.post("/mark", response_model=list[AttendanceRecordOut], status_code=status.HTTP_201_CREATED)
def submit_bulk_attendance(
    payload: BulkAttendanceRequest,
    current_user: User = Depends(require_roles("admin", "teacher")),
    db: Session = Depends(get_db),
):
    ensure_teacher_assigned(db, current_user, payload.class_id, payload.section_id)

    if not payload.records:
        raise HTTPException(status_code=400, detail="No attendance records provided")

    student_ids = [r.student_id for r in payload.records]
    if len(student_ids) != len(set(student_ids)):
        raise HTTPException(status_code=400, detail="Duplicate student entries in request")

    students = (
        db.query(Student)
        .options(joinedload(Student.user), joinedload(Student.parent).joinedload(Parent.user))
        .filter(
            Student.id.in_(student_ids),
            Student.class_id == payload.class_id,
            Student.section_id == payload.section_id,
        )
        .all()
    )
    student_map = {s.id: s for s in students}
    if len(student_map) != len(student_ids):
        raise HTTPException(
            status_code=400,
            detail="One or more students do not belong to the selected class and section",
        )

    # Enforce duplicate prevention rule: one attendance record per student per day
    existing_duplicates = (
        db.query(Attendance)
        .filter(
            Attendance.student_id.in_(student_ids),
            Attendance.date == payload.date,
        )
        .all()
    )
    if existing_duplicates:
        dup_rolls = [student_map[d.student_id].roll_no for d in existing_duplicates if d.student_id in student_map]
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Attendance already submitted for {payload.date.isoformat()} "
                f"(Roll No: {', '.join(dup_rolls)}). Use update endpoint with reason to edit."
            ),
        )

    created_records: list[Attendance] = []
    for entry in payload.records:
        rec = Attendance(
            student_id=entry.student_id,
            class_id=payload.class_id,
            section_id=payload.section_id,
            date=payload.date,
            status=entry.status,
            remarks=entry.remarks,
            marked_by=current_user.id,
            source="manual",
        )
        db.add(rec)
        db.flush()

        db.add(
            AuditLog(
                attendance_id=rec.id,
                student_id=entry.student_id,
                action="create",
                old_status=None,
                new_status=entry.status,
                changed_by=current_user.id,
                reason="Daily attendance submission",
            )
        )
        trigger_absence_notifications(
            db, student_map[entry.student_id], payload.date, entry.status
        )
        created_records.append(rec)

    db.commit()

    loaded = (
        db.query(Attendance)
        .options(
            joinedload(Attendance.student).joinedload(Student.user),
            joinedload(Attendance.school_class),
            joinedload(Attendance.section),
            joinedload(Attendance.marker),
            joinedload(Attendance.updater),
        )
        .filter(Attendance.id.in_([r.id for r in created_records]))
        .all()
    )
    return [format_attendance_record(r) for r in loaded]


@router.put("/{attendance_id}", response_model=AttendanceRecordOut)
def update_attendance_record(
    attendance_id: int,
    payload: AttendanceUpdateRequest,
    current_user: User = Depends(require_roles("admin", "teacher")),
    db: Session = Depends(get_db),
):
    rec = (
        db.query(Attendance)
        .options(
            joinedload(Attendance.student).joinedload(Student.user),
            joinedload(Attendance.student).joinedload(Student.parent).joinedload(Parent.user),
            joinedload(Attendance.school_class),
            joinedload(Attendance.section),
            joinedload(Attendance.marker),
            joinedload(Attendance.updater),
        )
        .filter(Attendance.id == attendance_id)
        .first()
    )
    if not rec:
        raise HTTPException(status_code=404, detail="Attendance record not found")

    ensure_teacher_assigned(db, current_user, rec.class_id, rec.section_id)

    old_status = rec.status
    rec.status = payload.status
    if payload.remarks is not None:
        rec.remarks = payload.remarks
    rec.updated_by = current_user.id

    db.add(
        AuditLog(
            attendance_id=rec.id,
            student_id=rec.student_id,
            action="update",
            old_status=old_status,
            new_status=payload.status,
            changed_by=current_user.id,
            reason=payload.reason,
        )
    )
    if old_status != payload.status and payload.status == "absent":
        trigger_absence_notifications(db, rec.student, rec.date, payload.status)

    db.commit()
    db.refresh(rec)
    return format_attendance_record(rec)


@router.get("/records", response_model=list[AttendanceRecordOut])
def list_attendance_records(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    class_id: Optional[int] = None,
    section_id: Optional[int] = None,
    student_id: Optional[int] = None,
    status_filter: Optional[str] = Query(default=None, alias="status"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    records = query_attendance_records(
        db=db,
        user=current_user,
        start_date=start_date,
        end_date=end_date,
        class_id=class_id,
        section_id=section_id,
        student_id=student_id,
        status_filter=status_filter,
    )
    return [format_attendance_record(r) for r in records]


@router.get("/student/{student_id}/summary", response_model=StudentAttendanceSummary)
def get_student_summary(
    student_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    student = (
        db.query(Student)
        .options(
            joinedload(Student.user),
            joinedload(Student.school_class),
            joinedload(Student.section),
        )
        .filter(Student.id == student_id)
        .first()
    )
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")

    role_name = current_user.role.name if current_user.role else ""
    if role_name == "student":
        if not current_user.student_profile or current_user.student_profile.id != student.id:
            raise HTTPException(status_code=403, detail="Access denied")
    elif role_name == "parent":
        if not current_user.parent_profile or student.parent_id != current_user.parent_profile.id:
            raise HTTPException(status_code=403, detail="Access denied")
    elif role_name == "teacher":
        ensure_teacher_assigned(db, current_user, student.class_id, student.section_id)

    return compute_student_summary(db, student)


def _generate_qr_svg_data_uri(token: str) -> str:
    img = qrcode.make(token, image_factory=qrcode.image.svg.SvgPathImage)
    buf = io.BytesIO()
    img.save(buf)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/svg+xml;base64,{b64}"


@router.post("/qr/generate", response_model=QRSessionOut, status_code=status.HTTP_201_CREATED)
def generate_qr_session(
    payload: QRGenerateRequest,
    current_user: User = Depends(require_roles("admin", "teacher")),
    db: Session = Depends(get_db),
):
    ensure_teacher_assigned(db, current_user, payload.class_id, payload.section_id)

    cls = db.query(SchoolClass).filter(SchoolClass.id == payload.class_id).first()
    sec = db.query(Section).filter(Section.id == payload.section_id, Section.class_id == payload.class_id).first()
    if not cls or not sec:
        raise HTTPException(status_code=404, detail="Class or section not found")

    teacher_id = current_user.teacher_profile.id if current_user.teacher_profile else None
    if not teacher_id:
        assignment = (
            db.query(TeacherAssignment)
            .filter(
                TeacherAssignment.class_id == payload.class_id,
                TeacherAssignment.section_id == payload.section_id,
            )
            .first()
        )
        if not assignment:
            raise HTTPException(status_code=400, detail="No teacher assigned to this section")
        teacher_id = assignment.teacher_id

    target_date = payload.date or date.today()
    # Deactivate older sessions for the same class/section/date
    db.query(QRSession).filter(
        QRSession.class_id == payload.class_id,
        QRSession.section_id == payload.section_id,
        QRSession.date == target_date,
        QRSession.is_active.is_(True),
    ).update({QRSession.is_active: False})

    token = f"EDUTRACK-{payload.class_id}-{payload.section_id}-{secrets.token_urlsafe(12)}"
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=payload.valid_minutes)
    qr_session = QRSession(
        class_id=payload.class_id,
        section_id=payload.section_id,
        teacher_id=teacher_id,
        date=target_date,
        token=token,
        expires_at=expires_at,
        is_active=True,
    )
    db.add(qr_session)
    db.commit()
    db.refresh(qr_session)

    return QRSessionOut(
        id=qr_session.id,
        class_id=qr_session.class_id,
        class_name=cls.name,
        section_id=qr_session.section_id,
        section_name=sec.name,
        date=qr_session.date,
        token=qr_session.token,
        expires_at=qr_session.expires_at,
        is_active=qr_session.is_active,
        qr_svg_data_uri=_generate_qr_svg_data_uri(qr_session.token),
    )


@router.post("/qr/checkin", response_model=AttendanceRecordOut, status_code=status.HTTP_201_CREATED)
def qr_student_checkin(
    payload: QRCheckInRequest,
    current_user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
):
    student = current_user.student_profile
    if not student:
        raise HTTPException(status_code=404, detail="Student profile not found")

    qr_session = (
        db.query(QRSession)
        .filter(QRSession.token == payload.token.strip(), QRSession.is_active.is_(True))
        .first()
    )
    if not qr_session:
        raise HTTPException(status_code=404, detail="Invalid or inactive QR code")

    expires_at = qr_session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) > expires_at:
        qr_session.is_active = False
        db.commit()
        raise HTTPException(status_code=400, detail="QR code has expired")

    if student.class_id != qr_session.class_id or student.section_id != qr_session.section_id:
        raise HTTPException(
            status_code=403,
            detail="This QR code is for a different class/section",
        )

    existing = (
        db.query(Attendance)
        .filter(Attendance.student_id == student.id, Attendance.date == qr_session.date)
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Attendance already recorded for {qr_session.date.isoformat()}",
        )

    rec = Attendance(
        student_id=student.id,
        class_id=student.class_id,
        section_id=student.section_id,
        date=qr_session.date,
        status="present",
        remarks="Checked in via classroom QR code",
        marked_by=current_user.id,
        source="qr",
    )
    db.add(rec)
    db.flush()

    db.add(
        AuditLog(
            attendance_id=rec.id,
            student_id=student.id,
            action="create",
            old_status=None,
            new_status="present",
            changed_by=current_user.id,
            reason="QR code self check-in",
        )
    )
    db.commit()

    loaded = (
        db.query(Attendance)
        .options(
            joinedload(Attendance.student).joinedload(Student.user),
            joinedload(Attendance.school_class),
            joinedload(Attendance.section),
            joinedload(Attendance.marker),
            joinedload(Attendance.updater),
        )
        .filter(Attendance.id == rec.id)
        .first()
    )
    return format_attendance_record(loaded)

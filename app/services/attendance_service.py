from collections import defaultdict
from datetime import date, timedelta
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session, joinedload

from app.core.config import settings
from app.models.models import (
    Attendance,
    Notification,
    SchoolClass,
    Section,
    Student,
    TeacherAssignment,
    User,
)
from app.schemas.schemas import (
    AttendanceRecordOut,
    ClassComparisonItem,
    LowAttendanceStudent,
    MonthlyStat,
    StudentAttendanceSummary,
    TrendPoint,
)


def is_present_equivalent(status_value: str) -> float:
    if status_value in ("present", "late"):
        return 1.0
    if status_value == "half_day":
        return 0.5
    return 0.0


def calculate_percentage(present: int, late: int, half_day: int, total: int) -> float:
    if total <= 0:
        return 0.0
    weighted = present + late + (0.5 * half_day)
    return round((weighted / total) * 100.0, 1)


def ensure_teacher_assigned(
    db: Session,
    user: User,
    class_id: int,
    section_id: int,
) -> None:
    role_name = user.role.name if user.role else ""
    if role_name == "admin":
        return
    if role_name != "teacher" or not user.teacher_profile:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only assigned teachers or administrators can perform this action",
        )
    assigned = (
        db.query(TeacherAssignment)
        .filter(
            TeacherAssignment.teacher_id == user.teacher_profile.id,
            TeacherAssignment.class_id == class_id,
            TeacherAssignment.section_id == section_id,
        )
        .first()
    )
    if not assigned:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not assigned to this class and section",
        )


def get_teacher_assigned_pairs(db: Session, user: User) -> list[tuple[int, int]]:
    if not user.teacher_profile:
        return []
    assignments = (
        db.query(TeacherAssignment)
        .filter(TeacherAssignment.teacher_id == user.teacher_profile.id)
        .all()
    )
    return list({(a.class_id, a.section_id) for a in assignments})


def format_attendance_record(record: Attendance) -> AttendanceRecordOut:
    return AttendanceRecordOut(
        id=record.id,
        student_id=record.student_id,
        student_name=record.student.user.full_name,
        roll_no=record.student.roll_no,
        class_id=record.class_id,
        class_name=record.school_class.name,
        section_id=record.section_id,
        section_name=record.section.name,
        date=record.date,
        status=record.status,
        remarks=record.remarks,
        source=record.source,
        marked_by_name=record.marker.full_name if record.marker else "System",
        updated_by_name=record.updater.full_name if record.updater else None,
        updated_at=record.updated_at,
    )


def compute_student_summary(db: Session, student: Student) -> StudentAttendanceSummary:
    records = (
        db.query(Attendance)
        .options(
            joinedload(Attendance.student).joinedload(Student.user),
            joinedload(Attendance.school_class),
            joinedload(Attendance.section),
            joinedload(Attendance.marker),
            joinedload(Attendance.updater),
        )
        .filter(Attendance.student_id == student.id)
        .order_by(Attendance.date.desc())
        .all()
    )

    present = sum(1 for r in records if r.status == "present")
    absent = sum(1 for r in records if r.status == "absent")
    late = sum(1 for r in records if r.status == "late")
    half_day = sum(1 for r in records if r.status == "half_day")
    total = len(records)
    pct = calculate_percentage(present, late, half_day, total)

    monthly_buckets: dict[str, dict[str, int]] = defaultdict(
        lambda: {"present": 0, "absent": 0, "late": 0, "half_day": 0, "total": 0}
    )
    for r in records:
        key = r.date.strftime("%Y-%m")
        monthly_buckets[key][r.status] += 1
        monthly_buckets[key]["total"] += 1

    monthly_stats = []
    for month in sorted(monthly_buckets.keys(), reverse=True):
        b = monthly_buckets[month]
        monthly_stats.append(
            MonthlyStat(
                month=month,
                present=b["present"],
                absent=b["absent"],
                late=b["late"],
                half_day=b["half_day"],
                total=b["total"],
                percentage=calculate_percentage(
                    b["present"], b["late"], b["half_day"], b["total"]
                ),
            )
        )

    return StudentAttendanceSummary(
        student_id=student.id,
        student_name=student.user.full_name,
        roll_no=student.roll_no,
        class_name=student.school_class.name,
        section_name=student.section.name,
        total_days=total,
        present_days=present,
        absent_days=absent,
        late_days=late,
        half_days=half_day,
        attendance_percentage=pct,
        monthly_breakdown=monthly_stats,
        recent_records=[format_attendance_record(r) for r in records[:30]],
    )


def trigger_absence_notifications(
    db: Session,
    student: Student,
    attendance_date: date,
    status_value: str,
) -> None:
    if not student.parent or not student.parent.user_id:
        return

    parent_user_id = student.parent.user_id
    student_name = student.user.full_name

    if status_value == "absent":
        db.add(
            Notification(
                user_id=parent_user_id,
                student_id=student.id,
                title=f"Absence Alert: {student_name}",
                message=(
                    f"{student_name} (Roll No. {student.roll_no}) was marked Absent on "
                    f"{attendance_date.isoformat()}."
                ),
                type="absence",
            )
        )

    records = db.query(Attendance).filter(Attendance.student_id == student.id).all()
    if len(records) >= 5:
        present = sum(1 for r in records if r.status == "present")
        late = sum(1 for r in records if r.status == "late")
        half_day = sum(1 for r in records if r.status == "half_day")
        pct = calculate_percentage(present, late, half_day, len(records))
        if pct < settings.LOW_ATTENDANCE_THRESHOLD:
            existing_recent = (
                db.query(Notification)
                .filter(
                    Notification.user_id == parent_user_id,
                    Notification.student_id == student.id,
                    Notification.type == "low_attendance",
                    Notification.is_read.is_(False),
                )
                .first()
            )
            if not existing_recent:
                db.add(
                    Notification(
                        user_id=parent_user_id,
                        student_id=student.id,
                        title=f"Low Attendance Warning: {student_name}",
                        message=(
                            f"{student_name}'s attendance has dropped to {pct}%, "
                            f"below the {settings.LOW_ATTENDANCE_THRESHOLD:.0f}% threshold."
                        ),
                        type="low_attendance",
                    )
                )


def query_attendance_records(
    db: Session,
    user: User,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    class_id: Optional[int] = None,
    section_id: Optional[int] = None,
    student_id: Optional[int] = None,
    status_filter: Optional[str] = None,
) -> list[Attendance]:
    query = db.query(Attendance).options(
        joinedload(Attendance.student).joinedload(Student.user),
        joinedload(Attendance.school_class),
        joinedload(Attendance.section),
        joinedload(Attendance.marker),
        joinedload(Attendance.updater),
    )

    role_name = user.role.name if user.role else ""
    if role_name == "student":
        if not user.student_profile:
            return []
        query = query.filter(Attendance.student_id == user.student_profile.id)
    elif role_name == "parent":
        if not user.parent_profile:
            return []
        child_ids = [c.id for c in user.parent_profile.children]
        if not child_ids:
            return []
        query = query.filter(Attendance.student_id.in_(child_ids))
    elif role_name == "teacher":
        pairs = get_teacher_assigned_pairs(db, user)
        if not pairs:
            return []
        from sqlalchemy import and_, or_

        query = query.filter(
            or_(*[and_(Attendance.class_id == c, Attendance.section_id == s) for c, s in pairs])
        )

    if start_date:
        query = query.filter(Attendance.date >= start_date)
    if end_date:
        query = query.filter(Attendance.date <= end_date)
    if class_id:
        query = query.filter(Attendance.class_id == class_id)
    if section_id:
        query = query.filter(Attendance.section_id == section_id)
    if student_id:
        query = query.filter(Attendance.student_id == student_id)
    if status_filter:
        query = query.filter(Attendance.status == status_filter)

    return query.order_by(Attendance.date.desc(), Attendance.id.desc()).all()


def build_analytics_data(db: Session, days: int = 14) -> tuple[list[TrendPoint], list[ClassComparisonItem], list[LowAttendanceStudent]]:
    today = date.today()
    start = today - timedelta(days=days - 1)

    recent_records = (
        db.query(Attendance)
        .filter(Attendance.date >= start, Attendance.date <= today)
        .all()
    )

    by_day: dict[date, dict[str, int]] = defaultdict(
        lambda: {"present": 0, "absent": 0, "late": 0, "half_day": 0}
    )
    for r in recent_records:
        by_day[r.date][r.status] += 1

    trends: list[TrendPoint] = []
    for i in range(days):
        d = start + timedelta(days=i)
        counts = by_day[d]
        total = sum(counts.values())
        if total > 0:
            trends.append(
                TrendPoint(
                    date=d.isoformat(),
                    present=counts["present"],
                    absent=counts["absent"],
                    late=counts["late"],
                    half_day=counts["half_day"],
                    percentage=calculate_percentage(
                        counts["present"], counts["late"], counts["half_day"], total
                    ),
                )
            )

    sections = (
        db.query(Section)
        .options(joinedload(Section.school_class), joinedload(Section.students))
        .all()
    )
    today_records = db.query(Attendance).filter(Attendance.date == today).all()
    today_by_section: dict[int, list[Attendance]] = defaultdict(list)
    for r in today_records:
        today_by_section[r.section_id].append(r)

    all_records = db.query(Attendance).all()
    all_by_section: dict[int, list[Attendance]] = defaultdict(list)
    by_student: dict[int, list[Attendance]] = defaultdict(list)
    for r in all_records:
        all_by_section[r.section_id].append(r)
        by_student[r.student_id].append(r)

    class_comparisons: list[ClassComparisonItem] = []
    for sec in sections:
        sec_today = today_by_section[sec.id]
        present_today = sum(1 for r in sec_today if r.status in ("present", "late"))
        absent_today = sum(1 for r in sec_today if r.status == "absent")
        sec_all = all_by_section[sec.id]
        p = sum(1 for r in sec_all if r.status == "present")
        l = sum(1 for r in sec_all if r.status == "late")
        h = sum(1 for r in sec_all if r.status == "half_day")
        class_comparisons.append(
            ClassComparisonItem(
                class_id=sec.class_id,
                class_name=sec.school_class.name,
                section_id=sec.id,
                section_name=sec.name,
                total_students=len(sec.students),
                present_today=present_today,
                absent_today=absent_today,
                attendance_percentage=calculate_percentage(p, l, h, len(sec_all)),
            )
        )

    students = (
        db.query(Student)
        .options(
            joinedload(Student.user),
            joinedload(Student.school_class),
            joinedload(Student.section),
        )
        .all()
    )
    low_attendance: list[LowAttendanceStudent] = []
    for s in students:
        recs = by_student[s.id]
        if not recs:
            continue
        p = sum(1 for r in recs if r.status == "present")
        a = sum(1 for r in recs if r.status == "absent")
        l = sum(1 for r in recs if r.status == "late")
        h = sum(1 for r in recs if r.status == "half_day")
        pct = calculate_percentage(p, l, h, len(recs))
        if pct < settings.LOW_ATTENDANCE_THRESHOLD:
            low_attendance.append(
                LowAttendanceStudent(
                    student_id=s.id,
                    student_name=s.user.full_name,
                    roll_no=s.roll_no,
                    class_name=s.school_class.name,
                    section_name=s.section.name,
                    attendance_percentage=pct,
                    absent_days=a,
                    total_days=len(recs),
                )
            )

    low_attendance.sort(key=lambda item: item.attendance_percentage)
    return trends, class_comparisons, low_attendance

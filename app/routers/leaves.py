from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models.models import LeaveRequest, Notification, Parent, Student, User
from app.schemas.schemas import LeaveCreateRequest, LeaveOut, LeaveReviewRequest
from app.services.attendance_service import (
    ensure_teacher_assigned,
    get_teacher_assigned_pairs,
)

router = APIRouter(prefix="/leaves", tags=["Leave Management"])


def _format_leave(lr: LeaveRequest) -> LeaveOut:
    return LeaveOut(
        id=lr.id,
        student_id=lr.student_id,
        student_name=lr.student.user.full_name,
        roll_no=lr.student.roll_no,
        class_name=lr.student.school_class.name,
        section_name=lr.student.section.name,
        start_date=lr.start_date,
        end_date=lr.end_date,
        reason=lr.reason,
        status=lr.status,
        review_note=lr.review_note,
        reviewed_by_name=lr.reviewer.full_name if lr.reviewer else None,
        created_at=lr.created_at,
    )


@router.post("", response_model=LeaveOut, status_code=status.HTTP_201_CREATED)
def apply_leave(
    payload: LeaveCreateRequest,
    current_user: User = Depends(require_roles("student", "parent")),
    db: Session = Depends(get_db),
):
    if payload.end_date < payload.start_date:
        raise HTTPException(status_code=400, detail="End date cannot precede start date")

    role_name = current_user.role.name if current_user.role else ""
    if role_name == "student":
        if not current_user.student_profile:
            raise HTTPException(status_code=404, detail="Student profile not found")
        student_id = current_user.student_profile.id
    else:
        if not current_user.parent_profile or not payload.student_id:
            raise HTTPException(status_code=400, detail="student_id is required for parents")
        child = (
            db.query(Student)
            .filter(
                Student.id == payload.student_id,
                Student.parent_id == current_user.parent_profile.id,
            )
            .first()
        )
        if not child:
            raise HTTPException(status_code=403, detail="Student is not linked to your account")
        student_id = child.id

    lr = LeaveRequest(
        student_id=student_id,
        start_date=payload.start_date,
        end_date=payload.end_date,
        reason=payload.reason,
        status="pending",
    )
    db.add(lr)
    db.commit()

    loaded = (
        db.query(LeaveRequest)
        .options(
            joinedload(LeaveRequest.student).joinedload(Student.user),
            joinedload(LeaveRequest.student).joinedload(Student.school_class),
            joinedload(LeaveRequest.student).joinedload(Student.section),
            joinedload(LeaveRequest.reviewer),
        )
        .filter(LeaveRequest.id == lr.id)
        .first()
    )
    return _format_leave(loaded)


@router.get("", response_model=list[LeaveOut])
def list_leaves(
    status_filter: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(LeaveRequest).options(
        joinedload(LeaveRequest.student).joinedload(Student.user),
        joinedload(LeaveRequest.student).joinedload(Student.school_class),
        joinedload(LeaveRequest.student).joinedload(Student.section),
        joinedload(LeaveRequest.reviewer),
    )

    role_name = current_user.role.name if current_user.role else ""
    if role_name == "student":
        if not current_user.student_profile:
            return []
        q = q.filter(LeaveRequest.student_id == current_user.student_profile.id)
    elif role_name == "parent":
        if not current_user.parent_profile:
            return []
        child_ids = [c.id for c in current_user.parent_profile.children]
        if not child_ids:
            return []
        q = q.filter(LeaveRequest.student_id.in_(child_ids))
    elif role_name == "teacher":
        pairs = get_teacher_assigned_pairs(db, current_user)
        if not pairs:
            return []
        q = q.join(Student).filter(
            or_(*[and_(Student.class_id == c, Student.section_id == s) for c, s in pairs])
        )

    if status_filter:
        q = q.filter(LeaveRequest.status == status_filter)

    leaves = q.order_by(LeaveRequest.created_at.desc()).all()
    return [_format_leave(lr) for lr in leaves]


@router.patch("/{leave_id}", response_model=LeaveOut)
def review_leave(
    leave_id: int,
    payload: LeaveReviewRequest,
    current_user: User = Depends(require_roles("admin", "teacher")),
    db: Session = Depends(get_db),
):
    lr = (
        db.query(LeaveRequest)
        .options(
            joinedload(LeaveRequest.student).joinedload(Student.user),
            joinedload(LeaveRequest.student).joinedload(Student.school_class),
            joinedload(LeaveRequest.student).joinedload(Student.section),
            joinedload(LeaveRequest.student).joinedload(Student.parent).joinedload(Parent.user),
            joinedload(LeaveRequest.reviewer),
        )
        .filter(LeaveRequest.id == leave_id)
        .first()
    )
    if not lr:
        raise HTTPException(status_code=404, detail="Leave request not found")

    ensure_teacher_assigned(
        db, current_user, lr.student.class_id, lr.student.section_id
    )

    lr.status = payload.status
    lr.review_note = payload.review_note
    lr.reviewed_by = current_user.id

    msg = (
        f"Leave request for {lr.student.user.full_name} "
        f"({lr.start_date.isoformat()} to {lr.end_date.isoformat()}) was {payload.status}."
    )
    if payload.review_note:
        msg += f" Note: {payload.review_note}"

    db.add(
        Notification(
            user_id=lr.student.user_id,
            student_id=lr.student_id,
            title=f"Leave Request {payload.status.capitalize()}",
            message=msg,
            type="leave",
        )
    )
    if lr.student.parent and lr.student.parent.user_id:
        db.add(
            Notification(
                user_id=lr.student.parent.user_id,
                student_id=lr.student_id,
                title=f"Leave Request {payload.status.capitalize()}",
                message=msg,
                type="leave",
            )
        )

    db.commit()
    db.refresh(lr)
    return _format_leave(lr)

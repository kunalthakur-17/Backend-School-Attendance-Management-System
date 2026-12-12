from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.security import get_current_user, hash_password, require_roles
from app.models.models import (
    AcademicSession,
    Attendance,
    AuditLog,
    LeaveRequest,
    Parent,
    Role,
    SchoolClass,
    Section,
    Student,
    Subject,
    Teacher,
    TeacherAssignment,
    User,
)
from app.schemas.schemas import (
    AdminDashboardOut,
    AssignmentCreate,
    AssignmentOut,
    AuditLogOut,
    ClassCreate,
    ClassOut,
    ParentOut,
    SectionCreate,
    SectionOut,
    SessionCreate,
    SessionOut,
    StudentCreate,
    StudentOut,
    StudentUpdate,
    SubjectCreate,
    SubjectOut,
    TeacherCreate,
    TeacherOut,
    TeacherUpdate,
)
from app.services.attendance_service import build_analytics_data, calculate_percentage

router = APIRouter(prefix="/admin", tags=["Admin Management"])


@router.get("/dashboard", response_model=AdminDashboardOut)
def get_admin_dashboard(
    _: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    today = date.today()
    total_students = db.query(Student).count()
    total_teachers = db.query(Teacher).count()
    pending_leaves = db.query(LeaveRequest).filter(LeaveRequest.status == "pending").count()

    today_records = db.query(Attendance).filter(Attendance.date == today).all()
    present_today = sum(1 for r in today_records if r.status == "present")
    absent_today = sum(1 for r in today_records if r.status == "absent")
    late_today = sum(1 for r in today_records if r.status == "late")
    half_day_today = sum(1 for r in today_records if r.status == "half_day")

    rate_today = calculate_percentage(
        present_today, late_today, half_day_today, len(today_records)
    )
    trends, class_comparisons, low_attendance = build_analytics_data(db, days=14)

    return AdminDashboardOut(
        total_students=total_students,
        present_today=present_today,
        absent_today=absent_today,
        late_today=late_today,
        half_day_today=half_day_today,
        attendance_rate_today=rate_today,
        total_teachers=total_teachers,
        pending_leaves=pending_leaves,
        trends=trends,
        class_comparisons=class_comparisons,
        low_attendance_students=low_attendance,
    )


# ---- Academic Sessions ----
@router.get("/sessions", response_model=list[SessionOut])
def list_sessions(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return db.query(AcademicSession).order_by(AcademicSession.start_date.desc()).all()


@router.post("/sessions", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
def create_session(
    payload: SessionCreate,
    _: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    if db.query(AcademicSession).filter(AcademicSession.name == payload.name).first():
        raise HTTPException(status_code=400, detail="Academic session already exists")
    if payload.is_active:
        db.query(AcademicSession).update({AcademicSession.is_active: False})
    session_obj = AcademicSession(**payload.model_dump())
    db.add(session_obj)
    db.commit()
    db.refresh(session_obj)
    return session_obj


@router.patch("/sessions/{session_id}/activate", response_model=SessionOut)
def activate_session(
    session_id: int,
    _: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    session_obj = db.query(AcademicSession).filter(AcademicSession.id == session_id).first()
    if not session_obj:
        raise HTTPException(status_code=404, detail="Session not found")
    db.query(AcademicSession).update({AcademicSession.is_active: False})
    session_obj.is_active = True
    db.commit()
    db.refresh(session_obj)
    return session_obj


# ---- Classes, Sections & Subjects ----
@router.get("/classes", response_model=list[ClassOut])
def list_classes(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return db.query(SchoolClass).order_by(SchoolClass.grade_level, SchoolClass.name).all()


@router.post("/classes", response_model=ClassOut, status_code=status.HTTP_201_CREATED)
def create_class(
    payload: ClassCreate,
    _: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    if not db.query(AcademicSession).filter(AcademicSession.id == payload.session_id).first():
        raise HTTPException(status_code=404, detail="Academic session not found")
    cls = SchoolClass(**payload.model_dump())
    db.add(cls)
    db.commit()
    db.refresh(cls)
    return cls


@router.get("/sections", response_model=list[SectionOut])
def list_sections(
    class_id: Optional[int] = None,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Section).options(joinedload(Section.school_class))
    if class_id:
        q = q.filter(Section.class_id == class_id)
    sections = q.order_by(Section.class_id, Section.name).all()
    return [
        SectionOut(
            id=s.id,
            name=s.name,
            class_id=s.class_id,
            capacity=s.capacity,
            class_name=s.school_class.name if s.school_class else None,
        )
        for s in sections
    ]


@router.post("/sections", response_model=SectionOut, status_code=status.HTTP_201_CREATED)
def create_section(
    payload: SectionCreate,
    _: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    cls = db.query(SchoolClass).filter(SchoolClass.id == payload.class_id).first()
    if not cls:
        raise HTTPException(status_code=404, detail="Class not found")
    sec = Section(**payload.model_dump())
    db.add(sec)
    db.commit()
    db.refresh(sec)
    return SectionOut(
        id=sec.id,
        name=sec.name,
        class_id=sec.class_id,
        capacity=sec.capacity,
        class_name=cls.name,
    )


@router.get("/subjects", response_model=list[SubjectOut])
def list_subjects(
    class_id: Optional[int] = None,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Subject)
    if class_id:
        q = q.filter(Subject.class_id == class_id)
    return q.order_by(Subject.name).all()


@router.post("/subjects", response_model=SubjectOut, status_code=status.HTTP_201_CREATED)
def create_subject(
    payload: SubjectCreate,
    _: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    if not db.query(SchoolClass).filter(SchoolClass.id == payload.class_id).first():
        raise HTTPException(status_code=404, detail="Class not found")
    subj = Subject(**payload.model_dump())
    db.add(subj)
    db.commit()
    db.refresh(subj)
    return subj


# ---- Teachers & Assignments ----
def _format_assignment(a: TeacherAssignment) -> AssignmentOut:
    return AssignmentOut(
        id=a.id,
        teacher_id=a.teacher_id,
        teacher_name=a.teacher.user.full_name,
        class_id=a.class_id,
        class_name=a.school_class.name,
        section_id=a.section_id,
        section_name=a.section.name,
        subject_id=a.subject_id,
        subject_name=a.subject.name if a.subject else None,
        is_class_teacher=a.is_class_teacher,
    )


def _format_teacher(t: Teacher) -> TeacherOut:
    return TeacherOut(
        id=t.id,
        user_id=t.user_id,
        full_name=t.user.full_name,
        email=t.user.email,
        employee_id=t.employee_id,
        department=t.department,
        phone=t.phone,
        is_active=t.user.is_active,
        assignments=[_format_assignment(a) for a in t.assignments],
    )


@router.get("/teachers", response_model=list[TeacherOut])
def list_teachers(
    _: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    teachers = (
        db.query(Teacher)
        .options(
            joinedload(Teacher.user),
            joinedload(Teacher.assignments).joinedload(TeacherAssignment.school_class),
            joinedload(Teacher.assignments).joinedload(TeacherAssignment.section),
            joinedload(Teacher.assignments).joinedload(TeacherAssignment.subject),
            joinedload(Teacher.assignments).joinedload(TeacherAssignment.teacher).joinedload(Teacher.user),
        )
        .all()
    )
    return [_format_teacher(t) for t in teachers]


@router.post("/teachers", response_model=TeacherOut, status_code=status.HTTP_201_CREATED)
def create_teacher(
    payload: TeacherCreate,
    _: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    email = payload.email.lower().strip()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=400, detail="Email already registered")
    if db.query(Teacher).filter(Teacher.employee_id == payload.employee_id).first():
        raise HTTPException(status_code=400, detail="Employee ID already exists")
    role = db.query(Role).filter(Role.name == "teacher").first()
    if not role:
        raise HTTPException(status_code=500, detail="Teacher role missing")

    user = User(
        email=email,
        hashed_password=hash_password(payload.password),
        full_name=payload.full_name,
        role_id=role.id,
    )
    db.add(user)
    db.flush()

    teacher = Teacher(
        user_id=user.id,
        employee_id=payload.employee_id,
        department=payload.department,
        phone=payload.phone,
    )
    db.add(teacher)
    db.commit()
    db.refresh(teacher)
    return _format_teacher(teacher)


@router.put("/teachers/{teacher_id}", response_model=TeacherOut)
def update_teacher(
    teacher_id: int,
    payload: TeacherUpdate,
    _: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    teacher = (
        db.query(Teacher)
        .options(joinedload(Teacher.user))
        .filter(Teacher.id == teacher_id)
        .first()
    )
    if not teacher:
        raise HTTPException(status_code=404, detail="Teacher not found")

    if payload.full_name is not None:
        teacher.user.full_name = payload.full_name
    if payload.is_active is not None:
        teacher.user.is_active = payload.is_active
    if payload.department is not None:
        teacher.department = payload.department
    if payload.phone is not None:
        teacher.phone = payload.phone
    db.commit()
    db.refresh(teacher)
    return _format_teacher(teacher)


@router.delete("/teachers/{teacher_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_teacher(
    teacher_id: int,
    _: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    teacher = db.query(Teacher).filter(Teacher.id == teacher_id).first()
    if not teacher:
        raise HTTPException(status_code=404, detail="Teacher not found")
    user = db.query(User).filter(User.id == teacher.user_id).first()
    db.delete(teacher)
    if user:
        db.delete(user)
    db.commit()


@router.post("/teacher-assignments", response_model=AssignmentOut, status_code=status.HTTP_201_CREATED)
def assign_teacher(
    payload: AssignmentCreate,
    _: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    if not db.query(Teacher).filter(Teacher.id == payload.teacher_id).first():
        raise HTTPException(status_code=404, detail="Teacher not found")
    if not db.query(Section).filter(Section.id == payload.section_id, Section.class_id == payload.class_id).first():
        raise HTTPException(status_code=404, detail="Section does not belong to class")

    existing = (
        db.query(TeacherAssignment)
        .filter(
            TeacherAssignment.teacher_id == payload.teacher_id,
            TeacherAssignment.class_id == payload.class_id,
            TeacherAssignment.section_id == payload.section_id,
            TeacherAssignment.subject_id == payload.subject_id,
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=400, detail="Teacher already assigned to this class/section")

    assignment = TeacherAssignment(**payload.model_dump())
    db.add(assignment)
    db.commit()
    db.refresh(assignment)
    loaded = (
        db.query(TeacherAssignment)
        .options(
            joinedload(TeacherAssignment.teacher).joinedload(Teacher.user),
            joinedload(TeacherAssignment.school_class),
            joinedload(TeacherAssignment.section),
            joinedload(TeacherAssignment.subject),
        )
        .filter(TeacherAssignment.id == assignment.id)
        .first()
    )
    return _format_assignment(loaded)


@router.delete("/teacher-assignments/{assignment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_assignment(
    assignment_id: int,
    _: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    assignment = db.query(TeacherAssignment).filter(TeacherAssignment.id == assignment_id).first()
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")
    db.delete(assignment)
    db.commit()


# ---- Students & Parents ----
def _format_student(s: Student) -> StudentOut:
    return StudentOut(
        id=s.id,
        user_id=s.user_id,
        full_name=s.user.full_name,
        email=s.user.email,
        roll_no=s.roll_no,
        admission_no=s.admission_no,
        class_id=s.class_id,
        class_name=s.school_class.name,
        section_id=s.section_id,
        section_name=s.section.name,
        parent_id=s.parent_id,
        parent_name=s.parent.user.full_name if s.parent and s.parent.user else None,
        parent_email=s.parent.user.email if s.parent and s.parent.user else None,
        date_of_birth=s.date_of_birth,
        is_active=s.user.is_active,
    )


@router.get("/parents", response_model=list[ParentOut])
def list_parents(
    _: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    parents = db.query(Parent).options(joinedload(Parent.user)).all()
    return [
        ParentOut(
            id=p.id,
            user_id=p.user_id,
            full_name=p.user.full_name,
            email=p.user.email,
            phone=p.phone,
            address=p.address,
        )
        for p in parents
    ]


@router.get("/students", response_model=list[StudentOut])
def list_students(
    class_id: Optional[int] = None,
    section_id: Optional[int] = None,
    search: Optional[str] = Query(default=None),
    current_user: User = Depends(require_roles("admin", "teacher", "parent")),
    db: Session = Depends(get_db),
):
    q = db.query(Student).options(
        joinedload(Student.user),
        joinedload(Student.school_class),
        joinedload(Student.section),
        joinedload(Student.parent).joinedload(Parent.user),
    )
    role_name = current_user.role.name if current_user.role else ""
    if role_name == "parent":
        if not current_user.parent_profile:
            return []
        q = q.filter(Student.parent_id == current_user.parent_profile.id)
    elif role_name == "teacher":
        if not current_user.teacher_profile:
            return []
        pairs = {
            (a.class_id, a.section_id)
            for a in current_user.teacher_profile.assignments
        }
        if not pairs:
            return []
        from sqlalchemy import and_, or_

        q = q.filter(
            or_(*[and_(Student.class_id == c, Student.section_id == s) for c, s in pairs])
        )

    if class_id:
        q = q.filter(Student.class_id == class_id)
    if section_id:
        q = q.filter(Student.section_id == section_id)

    students = q.order_by(Student.class_id, Student.section_id, Student.roll_no).all()
    if search:
        term = search.strip().lower()
        students = [
            s
            for s in students
            if term in s.user.full_name.lower()
            or term in s.roll_no.lower()
            or term in s.admission_no.lower()
            or term in s.user.email.lower()
        ]
    return [_format_student(s) for s in students]


@router.post("/students", response_model=StudentOut, status_code=status.HTTP_201_CREATED)
def create_student(
    payload: StudentCreate,
    _: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    email = payload.email.lower().strip()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=400, detail="Student email already registered")
    if db.query(Student).filter(Student.admission_no == payload.admission_no).first():
        raise HTTPException(status_code=400, detail="Admission number already exists")
    if not db.query(Section).filter(Section.id == payload.section_id, Section.class_id == payload.class_id).first():
        raise HTTPException(status_code=404, detail="Section does not belong to class")

    student_role = db.query(Role).filter(Role.name == "student").first()
    parent_role = db.query(Role).filter(Role.name == "parent").first()
    if not student_role or not parent_role:
        raise HTTPException(status_code=500, detail="Roles missing")

    parent_id = payload.parent_id
    if not parent_id and payload.parent_email:
        p_email = payload.parent_email.lower().strip()
        existing_p_user = db.query(User).filter(User.email == p_email).first()
        if existing_p_user and existing_p_user.parent_profile:
            parent_id = existing_p_user.parent_profile.id
        elif existing_p_user:
            raise HTTPException(status_code=400, detail="Parent email belongs to non-parent user")
        else:
            p_user = User(
                email=p_email,
                hashed_password=hash_password("Password123!"),
                full_name=payload.parent_name or "Parent",
                role_id=parent_role.id,
            )
            db.add(p_user)
            db.flush()
            p_obj = Parent(user_id=p_user.id, phone=payload.parent_phone)
            db.add(p_obj)
            db.flush()
            parent_id = p_obj.id

    user = User(
        email=email,
        hashed_password=hash_password(payload.password),
        full_name=payload.full_name,
        role_id=student_role.id,
    )
    db.add(user)
    db.flush()

    student = Student(
        user_id=user.id,
        roll_no=payload.roll_no,
        admission_no=payload.admission_no,
        class_id=payload.class_id,
        section_id=payload.section_id,
        parent_id=parent_id,
        date_of_birth=payload.date_of_birth,
    )
    db.add(student)
    db.commit()

    loaded = (
        db.query(Student)
        .options(
            joinedload(Student.user),
            joinedload(Student.school_class),
            joinedload(Student.section),
            joinedload(Student.parent).joinedload(Parent.user),
        )
        .filter(Student.id == student.id)
        .first()
    )
    return _format_student(loaded)


@router.put("/students/{student_id}", response_model=StudentOut)
def update_student(
    student_id: int,
    payload: StudentUpdate,
    _: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    student = (
        db.query(Student)
        .options(
            joinedload(Student.user),
            joinedload(Student.school_class),
            joinedload(Student.section),
            joinedload(Student.parent).joinedload(Parent.user),
        )
        .filter(Student.id == student_id)
        .first()
    )
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")

    if payload.full_name is not None:
        student.user.full_name = payload.full_name
    if payload.is_active is not None:
        student.user.is_active = payload.is_active
    if payload.roll_no is not None:
        student.roll_no = payload.roll_no
    if payload.class_id is not None:
        student.class_id = payload.class_id
    if payload.section_id is not None:
        student.section_id = payload.section_id
    if payload.parent_id is not None:
        student.parent_id = payload.parent_id
    if payload.date_of_birth is not None:
        student.date_of_birth = payload.date_of_birth

    db.commit()
    db.refresh(student)
    return _format_student(student)


@router.delete("/students/{student_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_student(
    student_id: int,
    _: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    student = db.query(Student).filter(Student.id == student_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")
    user = db.query(User).filter(User.id == student.user_id).first()
    db.delete(student)
    if user:
        db.delete(user)
    db.commit()


# ---- Audit Logs ----
@router.get("/audit-logs", response_model=list[AuditLogOut])
def list_audit_logs(
    student_id: Optional[int] = None,
    limit: int = Query(default=100, ge=1, le=500),
    _: User = Depends(require_roles("admin", "teacher")),
    db: Session = Depends(get_db),
):
    q = db.query(AuditLog).options(
        joinedload(AuditLog.student).joinedload(Student.user),
        joinedload(AuditLog.actor),
    )
    if student_id:
        q = q.filter(AuditLog.student_id == student_id)
    logs = q.order_by(AuditLog.timestamp.desc()).limit(limit).all()
    return [
        AuditLogOut(
            id=log.id,
            attendance_id=log.attendance_id,
            student_id=log.student_id,
            student_name=log.student.user.full_name,
            roll_no=log.student.roll_no,
            action=log.action,
            old_status=log.old_status,
            new_status=log.new_status,
            changed_by_name=log.actor.full_name if log.actor else "System",
            reason=log.reason,
            timestamp=log.timestamp,
        )
        for log in logs
    ]

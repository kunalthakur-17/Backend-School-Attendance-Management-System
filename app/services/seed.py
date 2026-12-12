from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.models import (
    AcademicSession,
    Attendance,
    AuditLog,
    LeaveRequest,
    Notification,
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


def seed_database(db: Session) -> None:
    if db.query(Role).first():
        return

    roles = {
        "admin": Role(name="admin", description="System administrator"),
        "teacher": Role(name="teacher", description="Class & subject teacher"),
        "student": Role(name="student", description="Enrolled student"),
        "parent": Role(name="parent", description="Parent or guardian"),
    }
    db.add_all(roles.values())
    db.flush()

    default_pw = hash_password("Password123!")

    # Admin user
    admin_user = User(
        email="admin@school.edu",
        hashed_password=default_pw,
        full_name="Dr. Ananya Sharma",
        role_id=roles["admin"].id,
    )
    db.add(admin_user)
    db.flush()

    # Academic Session
    session_26 = AcademicSession(
        name="2026-2027",
        start_date=date(2026, 4, 1),
        end_date=date(2027, 3, 31),
        is_active=True,
    )
    db.add(session_26)
    db.flush()

    # Classes & Sections
    grade_9 = SchoolClass(name="Grade 9", grade_level=9, session_id=session_26.id)
    grade_10 = SchoolClass(name="Grade 10", grade_level=10, session_id=session_26.id)
    db.add_all([grade_9, grade_10])
    db.flush()

    sec_9a = Section(name="A", class_id=grade_9.id, capacity=35)
    sec_9b = Section(name="B", class_id=grade_9.id, capacity=35)
    sec_10a = Section(name="A", class_id=grade_10.id, capacity=35)
    db.add_all([sec_9a, sec_9b, sec_10a])
    db.flush()

    # Subjects
    subj_math_9 = Subject(name="Mathematics", code="MATH-09", class_id=grade_9.id)
    subj_sci_9 = Subject(name="Science", code="SCI-09", class_id=grade_9.id)
    subj_eng_10 = Subject(name="English", code="ENG-10", class_id=grade_10.id)
    db.add_all([subj_math_9, subj_sci_9, subj_eng_10])
    db.flush()

    # Teachers
    teacher_specs = [
        ("teacher@school.edu", "Prof. Rajesh Verma", "EMP-101", "Mathematics", "+1-555-0101"),
        ("meera.iyer@school.edu", "Ms. Meera Iyer", "EMP-102", "Science", "+1-555-0102"),
        ("arjun.nair@school.edu", "Mr. Arjun Nair", "EMP-103", "English", "+1-555-0103"),
    ]
    teachers: list[Teacher] = []
    for email, name, emp_id, dept, phone in teacher_specs:
        u = User(
            email=email,
            hashed_password=default_pw,
            full_name=name,
            role_id=roles["teacher"].id,
        )
        db.add(u)
        db.flush()
        t = Teacher(user_id=u.id, employee_id=emp_id, department=dept, phone=phone)
        db.add(t)
        db.flush()
        teachers.append(t)

    db.add_all(
        [
            TeacherAssignment(
                teacher_id=teachers[0].id,
                class_id=grade_9.id,
                section_id=sec_9a.id,
                subject_id=subj_math_9.id,
                is_class_teacher=True,
            ),
            TeacherAssignment(
                teacher_id=teachers[0].id,
                class_id=grade_9.id,
                section_id=sec_9b.id,
                subject_id=subj_math_9.id,
                is_class_teacher=False,
            ),
            TeacherAssignment(
                teacher_id=teachers[1].id,
                class_id=grade_9.id,
                section_id=sec_9b.id,
                subject_id=subj_sci_9.id,
                is_class_teacher=True,
            ),
            TeacherAssignment(
                teacher_id=teachers[2].id,
                class_id=grade_10.id,
                section_id=sec_10a.id,
                subject_id=subj_eng_10.id,
                is_class_teacher=True,
            ),
        ]
    )
    db.flush()

    # Parents
    parent_1_user = User(
        email="parent@school.edu",
        hashed_password=default_pw,
        full_name="Mr. Vikram Malhotra",
        role_id=roles["parent"].id,
    )
    parent_2_user = User(
        email="sunita.kapoor@school.edu",
        hashed_password=default_pw,
        full_name="Mrs. Sunita Kapoor",
        role_id=roles["parent"].id,
    )
    db.add_all([parent_1_user, parent_2_user])
    db.flush()

    parent_1 = Parent(
        user_id=parent_1_user.id,
        phone="+1-555-0201",
        address="42 Oakwood Avenue",
    )
    parent_2 = Parent(
        user_id=parent_2_user.id,
        phone="+1-555-0202",
        address="18 Maple Street",
    )
    db.add_all([parent_1, parent_2])
    db.flush()

    # Students
    student_specs = [
        ("student@school.edu", "Rahul Malhotra", "101", "ADM-2026-001", grade_9.id, sec_9a.id, parent_1.id),
        ("amit.kapoor@school.edu", "Amit Kapoor", "102", "ADM-2026-002", grade_9.id, sec_9a.id, parent_2.id),
        ("priya.singh@school.edu", "Priya Singh", "103", "ADM-2026-003", grade_9.id, sec_9a.id, parent_1.id),
        ("neha.gupta@school.edu", "Neha Gupta", "104", "ADM-2026-004", grade_9.id, sec_9a.id, parent_2.id),
        ("rohan.das@school.edu", "Rohan Das", "105", "ADM-2026-005", grade_9.id, sec_9a.id, parent_1.id),
        ("kavya.menon@school.edu", "Kavya Menon", "201", "ADM-2026-006", grade_9.id, sec_9b.id, parent_2.id),
        ("kabir.joshi@school.edu", "Kabir Joshi", "202", "ADM-2026-007", grade_9.id, sec_9b.id, parent_1.id),
        ("anika.rao@school.edu", "Anika Rao", "301", "ADM-2026-008", grade_10.id, sec_10a.id, parent_2.id),
        ("dev.patel@school.edu", "Dev Patel", "302", "ADM-2026-009", grade_10.id, sec_10a.id, parent_1.id),
        ("zoya.khan@school.edu", "Zoya Khan", "303", "ADM-2026-010", grade_10.id, sec_10a.id, parent_2.id),
    ]
    students: list[Student] = []
    for email, name, roll_no, adm_no, cid, sid, pid in student_specs:
        u = User(
            email=email,
            hashed_password=default_pw,
            full_name=name,
            role_id=roles["student"].id,
        )
        db.add(u)
        db.flush()
        st = Student(
            user_id=u.id,
            roll_no=roll_no,
            admission_no=adm_no,
            class_id=cid,
            section_id=sid,
            parent_id=pid,
            date_of_birth=date(2011, 5, 14),
        )
        db.add(st)
        db.flush()
        students.append(st)

    # Historical attendance for past 10 school days (excluding today so teacher can mark today's attendance,
    # while seeding Grade 10 for today so dashboard shows live today stats!)
    today = date.today()
    teacher_0_user_id = teachers[0].user_id
    teacher_2_user_id = teachers[2].user_id

    for day_offset in range(1, 11):
        d = today - timedelta(days=day_offset)
        if d.weekday() >= 5:
            continue
        for idx, st in enumerate(students):
            # Make Amit Kapoor (idx 1) and Kabir Joshi (idx 6) have low attendance for analytics showcase
            if idx == 1 and day_offset % 2 == 0:
                status_val = "absent"
            elif idx == 6 and day_offset % 3 != 0:
                status_val = "absent"
            elif (idx + day_offset) % 9 == 0:
                status_val = "late"
            elif (idx + day_offset) % 13 == 0:
                status_val = "half_day"
            elif (idx + day_offset) % 11 == 0:
                status_val = "absent"
            else:
                status_val = "present"

            rec = Attendance(
                student_id=st.id,
                class_id=st.class_id,
                section_id=st.section_id,
                date=d,
                status=status_val,
                marked_by=teacher_0_user_id if st.class_id == grade_9.id else teacher_2_user_id,
                source="manual",
            )
            db.add(rec)

    # Mark Grade 10 A for today so admin dashboard shows live today stats, leaving Grade 9 A open for teacher demo!
    for idx, st in enumerate(students):
        if st.class_id == grade_10.id:
            status_val = "absent" if idx == 8 else "present"
            rec = Attendance(
                student_id=st.id,
                class_id=st.class_id,
                section_id=st.section_id,
                date=today,
                status=status_val,
                marked_by=teacher_2_user_id,
                source="manual",
            )
            db.add(rec)
            db.flush()
            db.add(
                AuditLog(
                    attendance_id=rec.id,
                    student_id=st.id,
                    action="create",
                    old_status=None,
                    new_status=status_val,
                    changed_by=teacher_2_user_id,
                    reason="Daily class attendance submission",
                )
            )

    # Sample leave request
    db.add(
        LeaveRequest(
            student_id=students[0].id,
            start_date=today + timedelta(days=2),
            end_date=today + timedelta(days=3),
            reason="Attending family wedding out of town.",
            status="pending",
        )
    )

    # Sample parent notification
    db.add(
        Notification(
            user_id=parent_1_user.id,
            student_id=students[8].id,
            title="Absence Alert: Dev Patel",
            message=f"Dev Patel (Roll No. 302) was marked Absent on {today.isoformat()}.",
            type="absence",
        )
    )
    db.add(
        Notification(
            user_id=parent_2_user.id,
            student_id=students[1].id,
            title="Low Attendance Warning: Amit Kapoor",
            message="Amit Kapoor's attendance has fallen below 75%. Please review monthly records.",
            type="low_attendance",
        )
    )

    db.commit()

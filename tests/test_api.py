from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base, get_db
from app.main import app
from app.services.seed import seed_database


@pytest.fixture()
def client(tmp_path):
    db_file = tmp_path / "test_attendance.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()
    seed_database(db)
    db.close()

    def override_get_db():
        db_session = TestingSessionLocal()
        try:
            yield db_session
        finally:
            db_session.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def login_as(client: TestClient, email: str, password: str = "Password123!") -> dict:
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_health_and_rbac(client: TestClient):
    assert client.get("/api/health").status_code == 200

    # Verify cross-origin preflight and response headers do not fail CORS
    preflight = client.options(
        "/api/auth/login",
        headers={
            "Origin": "https://school-attendance.vercel.app",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == "*"

    admin_headers = login_as(client, "admin@school.edu")
    teacher_headers = login_as(client, "teacher@school.edu")
    student_headers = login_as(client, "student@school.edu")
    parent_headers = login_as(client, "parent@school.edu")

    assert client.get("/api/admin/dashboard", headers=admin_headers).status_code == 200
    assert client.get("/api/admin/dashboard", headers=teacher_headers).status_code == 403
    assert client.get("/api/admin/dashboard", headers=student_headers).status_code == 403
    assert client.get("/api/admin/dashboard", headers=parent_headers).status_code == 403


def test_teacher_attendance_workflow_duplicate_prevention_and_audit(client: TestClient):
    teacher_headers = login_as(client, "teacher@school.edu")
    admin_headers = login_as(client, "admin@school.edu")
    parent_headers = login_as(client, "parent@school.edu")

    # Assigned classes for Prof. Rajesh Verma -> Grade 9 A and Grade 9 B
    assigned = client.get("/api/attendance/assigned-classes", headers=teacher_headers)
    assert assigned.status_code == 200
    pairs = {(item["class_id"], item["section_id"]) for item in assigned.json()}
    assert (1, 1) in pairs
    assert (2, 3) not in pairs

    # Attempting to access unassigned Grade 10 A (class_id=2, section_id=3) must fail 403
    today_str = date.today().isoformat()
    unassigned_roster = client.get(
        f"/api/attendance/roster?class_id=2&section_id=3&attendance_date={today_str}",
        headers=teacher_headers,
    )
    assert unassigned_roster.status_code == 403

    # Load assigned Grade 9 A roster
    roster_resp = client.get(
        f"/api/attendance/roster?class_id=1&section_id=1&attendance_date={today_str}",
        headers=teacher_headers,
    )
    assert roster_resp.status_code == 200
    roster = roster_resp.json()
    assert roster["already_submitted"] is False
    students = roster["students"]
    assert len(students) == 5

    # Mark Rahul Present, Amit Absent, Priya Late, rest Present
    entries = []
    for idx, s in enumerate(students):
        st_val = "present"
        if idx == 1:
            st_val = "absent"
        elif idx == 2:
            st_val = "late"
        entries.append({"student_id": s["student_id"], "status": st_val})

    mark_resp = client.post(
        "/api/attendance/mark",
        headers=teacher_headers,
        json={"class_id": 1, "section_id": 1, "date": today_str, "records": entries},
    )
    assert mark_resp.status_code == 201, mark_resp.text
    created = mark_resp.json()
    assert len(created) == 5

    # Duplicate submission on same day must return 409 Conflict
    dup_resp = client.post(
        "/api/attendance/mark",
        headers=teacher_headers,
        json={"class_id": 1, "section_id": 1, "date": today_str, "records": entries},
    )
    assert dup_resp.status_code == 409

    # Update Rahul's attendance from present -> absent with reason -> creates audit log + parent notification
    rahul_rec = next(r for r in created if r["roll_no"] == "101")
    upd_resp = client.put(
        f"/api/attendance/{rahul_rec['id']}",
        headers=teacher_headers,
        json={"status": "absent", "remarks": "Left early unwell", "reason": "Medical departure"},
    )
    assert upd_resp.status_code == 200
    assert upd_resp.json()["status"] == "absent"

    logs_resp = client.get(
        f"/api/admin/audit-logs?student_id={rahul_rec['student_id']}",
        headers=admin_headers,
    )
    assert logs_resp.status_code == 200
    logs = logs_resp.json()
    assert any(
        l["action"] == "update"
        and l["old_status"] == "present"
        and l["new_status"] == "absent"
        and l["reason"] == "Medical departure"
        for l in logs
    )

    # Parent of Rahul (parent@school.edu) should receive absence notification
    notif_resp = client.get("/api/notifications", headers=parent_headers)
    assert notif_resp.status_code == 200
    assert any("Rahul Malhotra" in n["message"] and n["type"] == "absence" for n in notif_resp.json())


def test_qr_checkin_and_leave_and_reports(client: TestClient):
    teacher_headers = login_as(client, "teacher@school.edu")
    student_headers = login_as(client, "student@school.edu")
    other_student_headers = login_as(client, "anika.rao@school.edu")
    admin_headers = login_as(client, "admin@school.edu")

    # Generate QR code for Grade 9 A
    qr_resp = client.post(
        "/api/attendance/qr/generate",
        headers=teacher_headers,
        json={"class_id": 1, "section_id": 1, "valid_minutes": 15},
    )
    assert qr_resp.status_code == 201, qr_resp.text
    qr_data = qr_resp.json()
    assert qr_data["qr_svg_data_uri"].startswith("data:image/svg+xml;base64,")

    # Wrong-class student (Grade 10 A) cannot use Grade 9 A QR
    wrong_resp = client.post(
        "/api/attendance/qr/checkin",
        headers=other_student_headers,
        json={"token": qr_data["token"]},
    )
    assert wrong_resp.status_code == 403

    # Grade 9 A student (Rahul) checks in via QR
    checkin_resp = client.post(
        "/api/attendance/qr/checkin",
        headers=student_headers,
        json={"token": qr_data["token"]},
    )
    assert checkin_resp.status_code == 201, checkin_resp.text
    assert checkin_resp.json()["source"] == "qr"
    assert checkin_resp.json()["status"] == "present"

    # Duplicate QR check-in blocked
    dup_checkin = client.post(
        "/api/attendance/qr/checkin",
        headers=student_headers,
        json={"token": qr_data["token"]},
    )
    assert dup_checkin.status_code == 409

    # Leave workflow: student applies -> teacher approves
    start = (date.today() + timedelta(days=5)).isoformat()
    end = (date.today() + timedelta(days=6)).isoformat()
    leave_resp = client.post(
        "/api/leaves",
        headers=student_headers,
        json={"start_date": start, "end_date": end, "reason": "Science Olympiad travel"},
    )
    assert leave_resp.status_code == 201
    leave_id = leave_resp.json()["id"]

    approve_resp = client.patch(
        f"/api/leaves/{leave_id}",
        headers=teacher_headers,
        json={"status": "approved", "review_note": "Approved for Olympiad"},
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json()["status"] == "approved"

    # Excel and PDF exports
    xlsx_resp = client.get("/api/reports/export/excel", headers=admin_headers)
    assert xlsx_resp.status_code == 200
    assert xlsx_resp.content[:2] == b"PK"

    pdf_resp = client.get("/api/reports/export/pdf", headers=admin_headers)
    assert pdf_resp.status_code == 200
    assert pdf_resp.content[:4] == b"%PDF"

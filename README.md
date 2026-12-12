# EduTrack — School Attendance Management System (Backend)

FastAPI + SQLAlchemy + JWT + OpenPyXL + ReportLab backend for the School Attendance Management System.

## Features
- **JWT Authentication & RBAC**: `admin`, `teacher`, `student`, and `parent` roles.
- **Database Schema**: `roles`, `users`, `academic_sessions`, `classes`, `sections`, `subjects`, `teachers`, `teacher_assignments`, `parents`, `students`, `attendance`, `leave_requests`, `notifications`, `audit_logs`, and `qr_sessions`.
- **Business Rules**:
  - One attendance record per student per day (`uq_attendance_student_date`).
  - Teachers can only access and mark attendance for their assigned classes/sections.
  - All attendance creations and updates (requiring a reason) are recorded in `audit_logs`.
  - Automatic parent notifications for absences and `<75%` attendance warnings.
- **QR Code Attendance**: Server-validated, time-limited classroom QR sessions (`POST /api/attendance/qr/generate`, `POST /api/attendance/qr/checkin`).
- **Reports**: Excel (`.xlsx`) and PDF (`.pdf`) exports via `/api/reports/export/excel` and `/api/reports/export/pdf`.

## Local Setup

```bash
python -m venv .venv
# Windows:
.\.venv\Scripts\activate
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
python -m uvicorn app.main:app --reload --reload-dir app --port 8000
```

Interactive API docs: `http://localhost:8000/docs`

## Run Tests

```bash
python -m pytest -v
```

## Run with Docker

```bash
docker compose up --build
```

## Demo Credentials
All seeded demo accounts use password `Password123!`:
- **Admin**: `admin@school.edu`
- **Teacher**: `teacher@school.edu`
- **Student**: `student@school.edu`
- **Parent**: `parent@school.edu`

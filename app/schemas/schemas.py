from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field

AttendanceStatus = Literal["present", "absent", "late", "half_day"]
LeaveStatus = Literal["pending", "approved", "rejected"]


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: "UserOut"


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    full_name: str
    role: str
    is_active: bool
    teacher_id: Optional[int] = None
    student_id: Optional[int] = None
    parent_id: Optional[int] = None


class SessionCreate(BaseModel):
    name: str = Field(..., min_length=3, max_length=64)
    start_date: date
    end_date: date
    is_active: bool = False


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    start_date: date
    end_date: date
    is_active: bool


class ClassCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    grade_level: int = Field(default=1, ge=1, le=12)
    session_id: int


class ClassOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    grade_level: int
    session_id: int


class SectionCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=50)
    class_id: int
    capacity: int = Field(default=40, ge=1, le=200)


class SectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    class_id: int
    capacity: int
    class_name: Optional[str] = None


class SubjectCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    code: str = Field(..., min_length=1, max_length=32)
    class_id: int


class SubjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    code: str
    class_id: int


class TeacherCreate(BaseModel):
    email: EmailStr
    full_name: str
    password: str = Field(default="Password123!", min_length=6)
    employee_id: str
    department: Optional[str] = None
    phone: Optional[str] = None


class TeacherUpdate(BaseModel):
    full_name: Optional[str] = None
    department: Optional[str] = None
    phone: Optional[str] = None
    is_active: Optional[bool] = None


class AssignmentCreate(BaseModel):
    teacher_id: int
    class_id: int
    section_id: int
    subject_id: Optional[int] = None
    is_class_teacher: bool = True


class AssignmentOut(BaseModel):
    id: int
    teacher_id: int
    teacher_name: str
    class_id: int
    class_name: str
    section_id: int
    section_name: str
    subject_id: Optional[int] = None
    subject_name: Optional[str] = None
    is_class_teacher: bool


class TeacherOut(BaseModel):
    id: int
    user_id: int
    full_name: str
    email: EmailStr
    employee_id: str
    department: Optional[str] = None
    phone: Optional[str] = None
    is_active: bool
    assignments: list[AssignmentOut] = []


class ParentOut(BaseModel):
    id: int
    user_id: int
    full_name: str
    email: EmailStr
    phone: Optional[str] = None
    address: Optional[str] = None


class StudentCreate(BaseModel):
    email: EmailStr
    full_name: str
    password: str = Field(default="Password123!", min_length=6)
    roll_no: str
    admission_no: str
    class_id: int
    section_id: int
    parent_id: Optional[int] = None
    parent_email: Optional[EmailStr] = None
    parent_name: Optional[str] = None
    parent_phone: Optional[str] = None
    date_of_birth: Optional[date] = None


class StudentUpdate(BaseModel):
    full_name: Optional[str] = None
    roll_no: Optional[str] = None
    class_id: Optional[int] = None
    section_id: Optional[int] = None
    parent_id: Optional[int] = None
    date_of_birth: Optional[date] = None
    is_active: Optional[bool] = None


class StudentOut(BaseModel):
    id: int
    user_id: int
    full_name: str
    email: EmailStr
    roll_no: str
    admission_no: str
    class_id: int
    class_name: str
    section_id: int
    section_name: str
    parent_id: Optional[int] = None
    parent_name: Optional[str] = None
    parent_email: Optional[str] = None
    date_of_birth: Optional[date] = None
    is_active: bool


class AttendanceEntry(BaseModel):
    student_id: int
    status: AttendanceStatus
    remarks: Optional[str] = None


class BulkAttendanceRequest(BaseModel):
    class_id: int
    section_id: int
    date: date
    records: list[AttendanceEntry]


class AttendanceUpdateRequest(BaseModel):
    status: AttendanceStatus
    remarks: Optional[str] = None
    reason: str = Field(..., min_length=3, max_length=255)


class AttendanceRecordOut(BaseModel):
    id: int
    student_id: int
    student_name: str
    roll_no: str
    class_id: int
    class_name: str
    section_id: int
    section_name: str
    date: date
    status: AttendanceStatus
    remarks: Optional[str] = None
    source: str
    marked_by_name: str
    updated_by_name: Optional[str] = None
    updated_at: datetime


class RosterStudentOut(BaseModel):
    student_id: int
    roll_no: str
    full_name: str
    admission_no: str
    attendance_id: Optional[int] = None
    status: Optional[AttendanceStatus] = None
    remarks: Optional[str] = None
    source: Optional[str] = None


class RosterResponse(BaseModel):
    class_id: int
    class_name: str
    section_id: int
    section_name: str
    date: date
    already_submitted: bool
    students: list[RosterStudentOut]


class MonthlyStat(BaseModel):
    month: str
    present: int
    absent: int
    late: int
    half_day: int
    total: int
    percentage: float


class StudentAttendanceSummary(BaseModel):
    student_id: int
    student_name: str
    roll_no: str
    class_name: str
    section_name: str
    total_days: int
    present_days: int
    absent_days: int
    late_days: int
    half_days: int
    attendance_percentage: float
    monthly_breakdown: list[MonthlyStat]
    recent_records: list[AttendanceRecordOut]


class QRGenerateRequest(BaseModel):
    class_id: int
    section_id: int
    date: Optional[date] = None
    valid_minutes: int = Field(default=15, ge=1, le=120)


class QRSessionOut(BaseModel):
    id: int
    class_id: int
    class_name: str
    section_id: int
    section_name: str
    date: date
    token: str
    expires_at: datetime
    is_active: bool
    qr_svg_data_uri: str


class QRCheckInRequest(BaseModel):
    token: str


class LeaveCreateRequest(BaseModel):
    student_id: Optional[int] = None
    start_date: date
    end_date: date
    reason: str = Field(..., min_length=5, max_length=1000)


class LeaveReviewRequest(BaseModel):
    status: Literal["approved", "rejected"]
    review_note: Optional[str] = None


class LeaveOut(BaseModel):
    id: int
    student_id: int
    student_name: str
    roll_no: str
    class_name: str
    section_name: str
    start_date: date
    end_date: date
    reason: str
    status: LeaveStatus
    review_note: Optional[str] = None
    reviewed_by_name: Optional[str] = None
    created_at: datetime


class NotificationOut(BaseModel):
    id: int
    title: str
    message: str
    type: str
    is_read: bool
    student_id: Optional[int] = None
    created_at: datetime


class AuditLogOut(BaseModel):
    id: int
    attendance_id: Optional[int] = None
    student_id: int
    student_name: str
    roll_no: str
    action: str
    old_status: Optional[str] = None
    new_status: str
    changed_by_name: str
    reason: Optional[str] = None
    timestamp: datetime


class TrendPoint(BaseModel):
    date: str
    present: int
    absent: int
    late: int
    half_day: int
    percentage: float


class ClassComparisonItem(BaseModel):
    class_id: int
    class_name: str
    section_id: int
    section_name: str
    total_students: int
    present_today: int
    absent_today: int
    attendance_percentage: float


class LowAttendanceStudent(BaseModel):
    student_id: int
    student_name: str
    roll_no: str
    class_name: str
    section_name: str
    attendance_percentage: float
    absent_days: int
    total_days: int


class AdminDashboardOut(BaseModel):
    total_students: int
    present_today: int
    absent_today: int
    late_today: int
    half_day_today: int
    attendance_rate_today: float
    total_teachers: int
    pending_leaves: int
    trends: list[TrendPoint]
    class_comparisons: list[ClassComparisonItem]
    low_attendance_students: list[LowAttendanceStudent]

import io
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models.models import User
from app.services.attendance_service import (
    build_analytics_data,
    calculate_percentage,
    query_attendance_records,
)

router = APIRouter(prefix="/reports", tags=["Reports & Analytics"])


@router.get("/analytics")
def get_analytics(
    days: int = 14,
    _: User = Depends(require_roles("admin", "teacher")),
    db: Session = Depends(get_db),
):
    trends, class_comparisons, low_attendance = build_analytics_data(db, days=days)
    return {
        "trends": trends,
        "class_comparisons": class_comparisons,
        "low_attendance_students": low_attendance,
    }


@router.get("/export/excel")
def export_attendance_excel(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    class_id: Optional[int] = None,
    section_id: Optional[int] = None,
    student_id: Optional[int] = None,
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
    )

    present = sum(1 for r in records if r.status == "present")
    absent = sum(1 for r in records if r.status == "absent")
    late = sum(1 for r in records if r.status == "late")
    half_day = sum(1 for r in records if r.status == "half_day")
    pct = calculate_percentage(present, late, half_day, len(records))

    wb = Workbook()
    header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)

    ws_summary = wb.active
    ws_summary.title = "Summary"
    ws_summary.append(["Metric", "Value"])
    for cell in ws_summary[1]:
        cell.fill = header_fill
        cell.font = header_font

    for metric, val in [
        ("Total Records", len(records)),
        ("Present", present),
        ("Absent", absent),
        ("Late", late),
        ("Half Day", half_day),
        ("Attendance Percentage", f"{pct}%"),
    ]:
        ws_summary.append([metric, val])
    ws_summary.column_dimensions["A"].width = 24
    ws_summary.column_dimensions["B"].width = 16

    ws_records = wb.create_sheet("Attendance Records")
    headers = [
        "Date",
        "Roll No",
        "Student Name",
        "Class",
        "Section",
        "Status",
        "Source",
        "Remarks",
        "Marked By",
    ]
    ws_records.append(headers)
    for cell in ws_records[1]:
        cell.fill = header_fill
        cell.font = header_font

    if records:
        for r in records:
            ws_records.append(
                [
                    r.date.isoformat(),
                    r.student.roll_no,
                    r.student.user.full_name,
                    r.school_class.name,
                    r.section.name,
                    r.status.replace("_", " ").title(),
                    r.source.upper(),
                    r.remarks or "",
                    r.marker.full_name if r.marker else "System",
                ]
            )
    else:
        ws_records.append(["-", "-", "No records found", "-", "-", "-", "-", "", "-"])

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    filename = f"attendance_report_{date.today().isoformat()}.xlsx"
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/export/pdf")
def export_attendance_pdf(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    class_id: Optional[int] = None,
    section_id: Optional[int] = None,
    student_id: Optional[int] = None,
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
    )

    present = sum(1 for r in records if r.status == "present")
    absent = sum(1 for r in records if r.status == "absent")
    late = sum(1 for r in records if r.status == "late")
    half_day = sum(1 for r in records if r.status == "half_day")
    pct = calculate_percentage(present, late, half_day, len(records))

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()
    elements = [
        Paragraph("School Attendance Management Report", styles["Title"]),
        Paragraph(
            f"Generated on {date.today().isoformat()} by {current_user.full_name} "
            f"| Total: {len(records)} | Present: {present} | Absent: {absent} "
            f"| Late: {late} | Half-Day: {half_day} | Rate: {pct}%",
            styles["Normal"],
        ),
        Spacer(1, 14),
    ]

    table_data = [["Date", "Roll No", "Student", "Class", "Status", "Source"]]
    for r in records[:200]:
        table_data.append(
            [
                r.date.isoformat(),
                r.student.roll_no,
                r.student.user.full_name,
                f"{r.school_class.name}-{r.section.name}",
                r.status.replace("_", " ").title(),
                r.source.upper(),
            ]
        )
    if len(table_data) == 1:
        table_data.append(["-", "-", "No attendance records matched filters", "-", "-", "-"])

    table = Table(table_data, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A8A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(table)
    doc.build(elements)
    buffer.seek(0)

    filename = f"attendance_report_{date.today().isoformat()}.pdf"
    return StreamingResponse(
        buffer,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )

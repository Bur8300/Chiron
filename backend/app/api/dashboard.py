"""Teacher and administrator dashboard endpoints (WBS-7.2, FR-07, FR-32 to FR-34)."""

import csv
import io
import re
import uuid
from datetime import UTC, date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.ai.gateway import load_settings
from app.ai.gateway.usage import month_window
from app.api.deps import Session, require_role
from app.api.me import SubjectOut
from app.api.problems import ProblemError
from app.db.models import Course, User
from app.services import dashboard as dashboard_service

router = APIRouter(prefix="/api/v1/dashboard", tags=["dashboard"])

Staff = Annotated[User, Depends(require_role("teacher", "administrator"))]

_ISO_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _parse_iso_date(raw: str, field_name: str) -> date:
    """Require strict YYYY-MM-DD syntax so ints or datetimes are rejected with 422."""
    if not _ISO_DATE_RE.fullmatch(raw):
        raise ProblemError(
            422, "validation_error", f"'{field_name}' alanı YYYY-AA-GG biçiminde olmalıdır."
        )
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise ProblemError(
            422, "validation_error", f"'{field_name}' geçerli bir tarih olmalıdır."
        ) from exc


class StudentRef(BaseModel):
    id: uuid.UUID
    full_name: str
    class_name: str


class TopicOut(BaseModel):
    id: uuid.UUID
    name: str


class TopicPerformanceOut(BaseModel):
    topic: TopicOut
    subject: SubjectOut
    success_rate: float = Field(ge=0, le=100)
    # Left out when the topic has only one assessment (the contract has no null trend).
    trend: Literal["up", "down", "flat"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )


class StudentPerformanceOut(BaseModel):
    student: StudentRef
    assigned_quiz_average: float | None = Field(default=None, ge=0, le=100)
    topics: list[TopicPerformanceOut]


class StudentTokenUsageOut(BaseModel):
    student: StudentRef
    total_tokens: int
    request_count: int


@router.get("/students", response_model=list[StudentPerformanceOut])
async def list_dashboard_students(
    staff: Staff,
    session: Session,
    subject_id: uuid.UUID | None = None,
    class_id: uuid.UUID | None = None,
) -> list[dict]:
    if staff.role == "teacher" and subject_id is not None and subject_id != staff.subject_id:
        raise ProblemError(403, "forbidden", "Yalnızca kendi branşının verilerini görebilirsin.")
    return await dashboard_service.list_student_performances(
        session, staff, subject_id=subject_id, class_id=class_id
    )


@router.get("/students/{student_id}", response_model=StudentPerformanceOut)
async def get_dashboard_student(
    student_id: uuid.UUID,
    staff: Staff,
    session: Session,
) -> dict:
    row = await dashboard_service.get_student_performance(session, staff, student_id)
    if row is None:
        # Same response for an unassigned student and an unknown ID (access-privacy.md §6.1).
        raise ProblemError(404, "not_found", "Öğrenci bulunamadı.")
    return row


@router.get("/token-usage", response_model=list[StudentTokenUsageOut])
async def get_dashboard_token_usage(
    staff: Staff,
    session: Session,
    from_raw: Annotated[str, Query(alias="from")],
    to_raw: Annotated[str, Query(alias="to")],
    class_id: uuid.UUID | None = None,
) -> list[dict]:
    from_date = _parse_iso_date(from_raw, "from")
    to_date = _parse_iso_date(to_raw, "to")
    if from_date > to_date:
        raise ProblemError(
            422, "validation_error", "Başlangıç tarihi bitiş tarihinden sonra olamaz."
        )
    return await dashboard_service.list_token_usage(
        session, staff, from_date=from_date, to_date=to_date, class_id=class_id
    )


# ---------------------------------------------------------------- token analytics (#189)


class CourseUsageOut(BaseModel):
    course_id: uuid.UUID | None
    course_name: str
    total_tokens: int
    average_tokens: float
    request_count: int


class ClassUsageOut(BaseModel):
    class_id: uuid.UUID
    class_name: str
    total_tokens: int
    average_tokens: float
    student_count: int


class StudentUsageOut(BaseModel):
    student: StudentRef
    total_tokens: int
    request_count: int
    monthly_quota_percent: float = Field(ge=0)
    top_course_name: str | None


class PurposeUsageOut(BaseModel):
    purpose: str
    total_tokens: int
    request_count: int


class DayCourseUsageOut(BaseModel):
    course_id: uuid.UUID | None
    total_tokens: int


class DayUsageOut(BaseModel):
    date: date
    total_tokens: int
    request_count: int
    by_course: list[DayCourseUsageOut]


class TokenAnalyticsReportOut(BaseModel):
    model_config = {"populate_by_name": True}

    from_: date = Field(alias="from")
    to: date
    total_tokens: int
    request_count: int
    global_average_tokens: float | None
    by_course: list[CourseUsageOut]
    by_class: list[ClassUsageOut]
    by_student: list[StudentUsageOut]
    by_purpose: list[PurposeUsageOut]
    daily_series: list[DayUsageOut]


CSV_HEADER = ["Öğrenci", "Sınıf", "Toplam token", "İstek sayısı", "Aylık kota yüzdesi"]


def _csv(report: dict) -> Response:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(CSV_HEADER)
    for row in report["by_student"]:
        student = row["student"]
        writer.writerow(
            [
                student["full_name"],
                student["class_name"],
                row["total_tokens"],
                row["request_count"],
                row["monthly_quota_percent"],
            ]
        )
    name = f"token-analitigi-{report['from']}-{report['to']}.csv"
    # The byte order mark lets spreadsheet programs read the Turkish letters as UTF-8.
    return Response(
        content="\ufeff" + out.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get(
    "/token-analytics",
    response_model=TokenAnalyticsReportOut,
    response_model_by_alias=True,
    responses={200: {"content": {"text/csv": {}}}},
)
async def get_dashboard_token_analytics(
    staff: Staff,
    session: Session,
    request: Request,
    from_raw: Annotated[str, Query(alias="from")],
    to_raw: Annotated[str, Query(alias="to")],
    class_id: uuid.UUID | None = None,
    course_id: uuid.UUID | None = None,
    student_id: uuid.UUID | None = None,
    purpose: Literal["question", "summary", "quiz", "study_plan", "teacher_quiz", "teacher_summary"]
    | None = None,
    role: Literal["student", "teacher"] | None = None,
    format: Literal["json", "csv"] = "json",
):
    from_date = _parse_iso_date(from_raw, "from")
    to_date = _parse_iso_date(to_raw, "to")
    if from_date > to_date:
        raise ProblemError(
            422, "validation_error", "Başlangıç tarihi bitiş tarihinden sonra olamaz."
        )
    if staff.role == "teacher":
        if role is not None:
            raise ProblemError(403, "forbidden", "Rol filtresi yalnızca yöneticiler içindir.")
        if course_id is not None:
            subject = await session.scalar(select(Course.subject_id).where(Course.id == course_id))
            if subject != staff.subject_id:
                raise ProblemError(
                    403, "forbidden", "Yalnızca kendi branşının verilerini görebilirsin."
                )
    settings = load_settings()
    report = await dashboard_service.token_analytics(
        session,
        staff,
        from_date=from_date,
        to_date=to_date,
        month=month_window(datetime.now(UTC), settings.timezone),
        monthly_limit=settings.monthly_token_limit,
        class_id=class_id,
        course_id=course_id,
        student_id=student_id,
        purpose=purpose,
        role=role or "student",
    )
    if format == "csv" or "text/csv" in request.headers.get("accept", ""):
        return _csv(report)
    return report

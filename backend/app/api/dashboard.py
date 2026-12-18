"""Teacher and administrator dashboard endpoints (WBS-7.2, FR-07, FR-32 to FR-34)."""

import re
import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.api.deps import Session, require_role
from app.api.me import SubjectOut
from app.api.problems import ProblemError
from app.db.models import User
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


class StudentPerformanceOut(BaseModel):
    student: StudentRef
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

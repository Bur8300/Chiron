"""Teacher and administrator dashboard queries (WBS-7.2, FR-07, FR-27, FR-32 to FR-34).

See docs/design/dashboard.md. All operations are read-only.
"""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    AssessmentTopic,
    Course,
    Grade,
    SchoolClass,
    StudentAdministrator,
    StudentTeacher,
    Subject,
    TokenUsage,
    Topic,
    Unit,
    User,
)

ISTANBUL = ZoneInfo("Europe/Istanbul")


def date_range_window(from_date: date, to_date: date) -> tuple[datetime, datetime]:
    """Inclusive [from_date, to_date] window in Europe/Istanbul (FR-34)."""
    if from_date > to_date:
        raise ValueError("from_date must not be after to_date")
    start = datetime.combine(from_date, time(0), tzinfo=ISTANBUL)
    if to_date == date.max:
        # 9999-12-31 23:59:59.999999+03:00 is 9999-12-31 20:59:59.999999Z; adding 1 us in UTC
        # yields the exact exclusive upper bound (10000-01-01 00:00:00+03:00) without overflow.
        end = datetime.combine(date.max, time.max, tzinfo=ISTANBUL).astimezone(UTC) + timedelta(
            microseconds=1
        )
    else:
        end = datetime.combine(to_date + timedelta(days=1), time(0), tzinfo=ISTANBUL)
    return start, end


def compute_success_rate(earned: int | Decimal, maximum: int | Decimal) -> float:
    """Weighted per-topic percentage rounded to 2 decimal places (FR-27)."""
    return float(round((Decimal(earned) * Decimal(100)) / Decimal(maximum), 2))


def _student_ref(student: User, class_name: str | None) -> dict[str, Any]:
    return {
        "id": student.id,
        "full_name": f"{student.first_name} {student.last_name}",
        "class_name": class_name or "",
    }


def _assigned_students_query(
    staff: User,
    *,
    class_id: uuid.UUID | None = None,
    student_id: uuid.UUID | None = None,
) -> Select[tuple[User, str | None]]:
    query = (
        select(User, SchoolClass.name)
        .outerjoin(SchoolClass, SchoolClass.id == User.class_id)
        .where(User.role == "student")
    )
    if staff.role == "teacher":
        assigned_ids = (
            select(StudentTeacher.student_id)
            .join(Course, Course.id == StudentTeacher.course_id)
            .where(
                StudentTeacher.teacher_id == staff.id,
                Course.subject_id == staff.subject_id,
            )
        )
        query = query.where(User.id.in_(assigned_ids))
    else:
        query = query.join(StudentAdministrator, StudentAdministrator.student_id == User.id).where(
            StudentAdministrator.administrator_id == staff.id
        )

    if class_id is not None:
        query = query.where(User.class_id == class_id)
    if student_id is not None:
        query = query.where(User.id == student_id)

    return query.order_by(User.first_name, User.last_name, User.id)


async def _fetch_performances(
    session: AsyncSession,
    staff: User,
    *,
    subject_id: uuid.UUID | None = None,
    class_id: uuid.UUID | None = None,
    student_id: uuid.UUID | None = None,
) -> list[dict[str, Any]]:
    students = list(
        await session.execute(
            _assigned_students_query(staff, class_id=class_id, student_id=student_id)
        )
    )
    if not students:
        return []

    by_student: dict[uuid.UUID, dict[str, Any]] = {
        student.id: {"student": _student_ref(student, class_name), "topics": []}
        for student, class_name in students
    }
    effective_subject = staff.subject_id if staff.role == "teacher" else subject_id

    rates_query = (
        select(
            Grade.student_id,
            Topic.id.label("topic_id"),
            Topic.name.label("topic_name"),
            Subject.id.label("subject_id"),
            Subject.name.label("subject_name"),
            func.sum(Grade.points).label("earned"),
            func.sum(AssessmentTopic.max_points).label("maximum"),
        )
        .join(
            AssessmentTopic,
            (AssessmentTopic.assessment_id == Grade.assessment_id)
            & (AssessmentTopic.topic_id == Grade.topic_id),
        )
        .join(Topic, Topic.id == Grade.topic_id)
        .join(Unit, Unit.id == Topic.unit_id)
        .join(Course, Course.id == Unit.course_id)
        .join(Subject, Subject.id == Course.subject_id)
        .where(Grade.student_id.in_(by_student.keys()))
        .group_by(
            Grade.student_id,
            Topic.id,
            Topic.name,
            Subject.id,
            Subject.name,
            Course.portal_course_id,
            Unit.position,
            Topic.position,
        )
        .order_by(
            Subject.name,
            Course.portal_course_id,
            Unit.position,
            Topic.position,
            Topic.id,
        )
    )
    if effective_subject is not None:
        rates_query = rates_query.where(Course.subject_id == effective_subject)

    for row in await session.execute(rates_query):
        by_student[row.student_id]["topics"].append(
            {
                "topic": {"id": row.topic_id, "name": row.topic_name},
                "subject": {"id": row.subject_id, "name": row.subject_name},
                "success_rate": compute_success_rate(row.earned, row.maximum),
            }
        )

    return list(by_student.values())


async def list_student_performances(
    session: AsyncSession,
    staff: User,
    *,
    subject_id: uuid.UUID | None = None,
    class_id: uuid.UUID | None = None,
) -> list[dict[str, Any]]:
    """Assigned students with per-topic success rates (FR-32, FR-33)."""
    return await _fetch_performances(session, staff, subject_id=subject_id, class_id=class_id)


async def get_student_performance(
    session: AsyncSession,
    staff: User,
    student_id: uuid.UUID,
) -> dict[str, Any] | None:
    """Single assigned student with per-topic success rates, or None if unassigned."""
    rows = await _fetch_performances(session, staff, student_id=student_id)
    return rows[0] if rows else None


async def list_token_usage(
    session: AsyncSession,
    staff: User,
    *,
    from_date: date,
    to_date: date,
    class_id: uuid.UUID | None = None,
) -> list[dict[str, Any]]:
    """AI token totals for each assigned student over an inclusive date period (FR-34)."""
    start, end = date_range_window(from_date, to_date)
    students = list(await session.execute(_assigned_students_query(staff, class_id=class_id)))
    if not students:
        return []

    by_student: dict[uuid.UUID, dict[str, Any]] = {
        student.id: {
            "student": _student_ref(student, class_name),
            "total_tokens": 0,
            "request_count": 0,
        }
        for student, class_name in students
    }

    start_bound = (
        func.timezone("Europe/Istanbul", datetime.combine(from_date, time(0)))
        if from_date == date.min
        else start
    )
    usage_rows = await session.execute(
        select(
            TokenUsage.student_id,
            func.coalesce(
                func.sum(TokenUsage.prompt_tokens + TokenUsage.completion_tokens), 0
            ).label("total_tokens"),
            func.count(TokenUsage.id).label("request_count"),
        )
        .where(
            TokenUsage.student_id.in_(by_student.keys()),
            TokenUsage.created_at >= start_bound,
            TokenUsage.created_at < end,
        )
        .group_by(TokenUsage.student_id)
    )
    for row in usage_rows:
        entry = by_student[row.student_id]
        entry["total_tokens"] = int(row.total_tokens)
        entry["request_count"] = int(row.request_count)

    return list(by_student.values())

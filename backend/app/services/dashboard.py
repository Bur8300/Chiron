"""Teacher and administrator dashboard queries (WBS-7.2, FR-07, FR-27, FR-32 to FR-34).

See docs/design/dashboard.md. All operations are read-only.
"""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Select, String, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.gateway.core import PURPOSES
from app.db.models import (
    Assessment,
    AssessmentTopic,
    Course,
    Grade,
    Quiz,
    QuizAssignment,
    QuizAttempt,
    SchoolClass,
    StudentAdministrator,
    StudentTeacher,
    Subject,
    TokenUsage,
    Topic,
    Unit,
    User,
)
from app.services.planner.rules import round_rate

ISTANBUL = ZoneInfo("Europe/Istanbul")
# A change of less than this many points between the last two assessments is "flat" (decision
# of Berkay, 21.12.2026; #189).
TREND_FLAT_POINTS = 5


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
    """Weighted per-topic percentage rounded to 2 decimal places (FR-27, ROUND_HALF_UP)."""
    return float(round_rate((Decimal(earned) * Decimal(100)) / Decimal(maximum)))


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
        student.id: {
            "student": _student_ref(student, class_name),
            "assigned_quiz_average": None,
            "topics": [],
        }
        for student, class_name in students
    }
    effective_subject = staff.subject_id if staff.role == "teacher" else subject_id
    trends = await _trends(session, list(by_student), effective_subject)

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
                "trend": trends.get((row.student_id, row.topic_id)),
            }
        )

    quiz_scores = (
        select(QuizAttempt.student_id, func.avg(Quiz.score))
        .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
        .join(QuizAssignment, QuizAssignment.id == QuizAttempt.assignment_id)
        .join(Course, Course.id == QuizAssignment.course_id)
        .where(QuizAttempt.student_id.in_(by_student.keys()), Quiz.score.is_not(None))
        .group_by(QuizAttempt.student_id)
    )
    if effective_subject is not None:
        quiz_scores = quiz_scores.where(Course.subject_id == effective_subject)
    for student, average in await session.execute(quiz_scores):
        by_student[student]["assigned_quiz_average"] = float(round(average, 2))

    return list(by_student.values())


async def _trends(
    session: AsyncSession, student_ids: list[uuid.UUID], subject_id: uuid.UUID | None
) -> dict[tuple[uuid.UUID, uuid.UUID], str]:
    """The rate of the last assessment of a topic compared with the one before it."""
    query = (
        select(
            Grade.student_id,
            Grade.topic_id,
            Grade.points,
            AssessmentTopic.max_points,
        )
        .join(
            AssessmentTopic,
            (AssessmentTopic.assessment_id == Grade.assessment_id)
            & (AssessmentTopic.topic_id == Grade.topic_id),
        )
        .join(Assessment, Assessment.id == Grade.assessment_id)
        .where(Grade.student_id.in_(student_ids))
        .order_by(Assessment.date, Assessment.id)
    )
    if subject_id is not None:
        query = query.join(Course, Course.id == Assessment.course_id).where(
            Course.subject_id == subject_id
        )
    rates: dict[tuple[uuid.UUID, uuid.UUID], list[float]] = {}
    for row in await session.execute(query):
        rates.setdefault((row.student_id, row.topic_id), []).append(
            compute_success_rate(row.points, row.max_points)
        )
    trends = {}
    for key, values in rates.items():
        if len(values) < 2:
            continue  # Nothing to compare: no trend.
        change = values[-1] - values[-2]
        if change >= TREND_FLAT_POINTS:
            trends[key] = "up"
        elif change <= -TREND_FLAT_POINTS:
            trends[key] = "down"
        else:
            trends[key] = "flat"
    return trends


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


# ---------------------------------------------------------------- token analytics (#189)

# An anonymous average needs at least this many students with usage (team decision, 20.12.2026).
GLOBAL_AVERAGE_MIN_STUDENTS = 15
# The name of the usage without a course, for example the study plans (by_course, CSV).
NO_COURSE_NAME = "Derse bağlı değil"

_ROW_TOKENS = TokenUsage.prompt_tokens + TokenUsage.completion_tokens


def _usage_conditions(
    staff: User,
    from_date: date,
    to_date: date,
    course_id: uuid.UUID | None,
    purpose: str | None,
) -> list[Any]:
    """The rows of the period and the filters. A teacher sees only the own subject (FR-07)."""
    start, end = date_range_window(from_date, to_date)
    start_bound = (
        func.timezone("Europe/Istanbul", datetime.combine(from_date, time(0)))
        if from_date == date.min
        else start
    )
    conditions: list[Any] = [TokenUsage.created_at >= start_bound, TokenUsage.created_at < end]
    if course_id is not None:
        conditions.append(TokenUsage.course_id == course_id)
    if purpose is not None:
        conditions.append(TokenUsage.purpose == purpose)
    if staff.role == "teacher":
        subject_courses = select(Course.id).where(Course.subject_id == staff.subject_id)
        conditions.append(TokenUsage.course_id.in_(subject_courses))
    return conditions


def _teachers_of_assigned_students_query(
    staff: User, *, student_id: uuid.UUID | None = None
) -> Select[tuple[User, str | None]]:
    """The teachers who teach a student of the administrator (decision of Berkay, 21.12.2026)."""
    teacher_ids = (
        select(StudentTeacher.teacher_id)
        .join(StudentAdministrator, StudentAdministrator.student_id == StudentTeacher.student_id)
        .where(StudentAdministrator.administrator_id == staff.id)
    )
    query = select(User, literal(None, String)).where(
        User.role == "teacher", User.id.in_(teacher_ids)
    )
    if student_id is not None:
        query = query.where(User.id == student_id)
    return query.order_by(User.first_name, User.last_name, User.id)


def _average(total: int, students: int) -> float:
    return float(round(Decimal(total) / Decimal(students), 2)) if students else 0.0


async def token_analytics(
    session: AsyncSession,
    staff: User,
    *,
    from_date: date,
    to_date: date,
    month: tuple[datetime, datetime],
    monthly_limit: int,
    class_id: uuid.UUID | None = None,
    course_id: uuid.UUID | None = None,
    student_id: uuid.UUID | None = None,
    purpose: str | None = None,
    role: str = "student",
) -> dict[str, Any]:
    """The token analytics report of the assigned students (FR-34, dashboard.md 3.1).

    Every average is the total divided by the students with usage. `month` is the current
    calendar month of the gateway limits, for `monthly_quota_percent`. With `role="teacher"`
    (administrators only) the report has the teachers of the assigned students instead.
    """
    conditions = _usage_conditions(staff, from_date, to_date, course_id, purpose)
    people = (
        _teachers_of_assigned_students_query(staff, student_id=student_id)
        if role == "teacher"
        else _assigned_students_query(staff, class_id=class_id, student_id=student_id)
    )
    students = list(await session.execute(people))
    ids = [student.id for student, _ in students]
    day = func.date(func.timezone("Europe/Istanbul", TokenUsage.created_at))
    rows = (
        list(
            await session.execute(
                select(
                    TokenUsage.student_id,
                    TokenUsage.course_id,
                    TokenUsage.purpose,
                    day.label("day"),
                    func.sum(_ROW_TOKENS).label("tokens"),
                    func.count(TokenUsage.id).label("requests"),
                )
                .where(TokenUsage.student_id.in_(ids), *conditions)
                .group_by(TokenUsage.student_id, TokenUsage.course_id, TokenUsage.purpose, day)
            )
        )
        if ids
        else []
    )

    by_student = {
        student.id: {
            "student": _student_ref(student, class_name),
            "total_tokens": 0,
            "request_count": 0,
            "monthly_quota_percent": 0.0,
            "top_course_name": None,
        }
        for student, class_name in students
    }
    class_of = {student.id: (student.class_id, class_name) for student, class_name in students}
    courses: dict[uuid.UUID | None, dict[str, Any]] = {}
    classes: dict[uuid.UUID, dict[str, Any]] = {}
    days: dict[date, dict[str, Any]] = {}
    purposes: dict[str, dict[str, int]] = {}
    student_courses: dict[uuid.UUID, dict[uuid.UUID, int]] = {}
    for row in rows:
        tokens, requests = int(row.tokens), int(row.requests)
        entry = by_student[row.student_id]
        entry["total_tokens"] += tokens
        entry["request_count"] += requests
        course = courses.setdefault(row.course_id, {"tokens": 0, "requests": 0, "students": set()})
        course["tokens"] += tokens
        course["requests"] += requests
        course["students"].add(row.student_id)
        class_id_of, class_name = class_of[row.student_id]
        if class_id_of is not None:
            group = classes.setdefault(
                class_id_of, {"name": class_name, "tokens": 0, "students": set()}
            )
            group["tokens"] += tokens
            group["students"].add(row.student_id)
        totals = days.setdefault(row.day, {"tokens": 0, "requests": 0, "courses": {}})
        totals["tokens"] += tokens
        totals["requests"] += requests
        totals["courses"][row.course_id] = totals["courses"].get(row.course_id, 0) + tokens
        used = purposes.setdefault(row.purpose, {"tokens": 0, "requests": 0})
        used["tokens"] += tokens
        used["requests"] += requests
        if row.course_id is not None:
            mine = student_courses.setdefault(row.student_id, {})
            mine[row.course_id] = mine.get(row.course_id, 0) + tokens

    if ids:  # Teachers have the same monthly limit as students (#215, decision 3).
        month_rows = await session.execute(
            select(TokenUsage.student_id, func.sum(_ROW_TOKENS))
            .where(
                TokenUsage.student_id.in_(ids),
                TokenUsage.created_at >= month[0],
                TokenUsage.created_at < month[1],
            )
            .group_by(TokenUsage.student_id)
        )
        for student, tokens in month_rows:
            by_student[student]["monthly_quota_percent"] = round(
                int(tokens) * 100 / monthly_limit, 2
            )

    names = dict(
        (
            await session.execute(
                select(Course.id, Course.name).where(Course.id.in_([c for c in courses if c]))
            )
        )
        .tuples()
        .all()
    )
    by_course = [
        {
            "course_id": key,
            "course_name": names.get(key, NO_COURSE_NAME),
            "total_tokens": value["tokens"],
            "average_tokens": _average(value["tokens"], len(value["students"])),
            "request_count": value["requests"],
        }
        for key, value in courses.items()
    ]
    by_course.sort(key=lambda c: (c["course_id"] is None, c["course_name"]))
    course_order = {c["course_id"]: n for n, c in enumerate(by_course)}
    # The course with the most tokens; with equal tokens the first in by_course.
    for student, used_courses in student_courses.items():
        top = min(used_courses, key=lambda c: (-used_courses[c], course_order[c]))
        by_student[student]["top_course_name"] = names[top]

    # The anonymous average: all students of the school, the same period and filters.
    school = list(
        await session.execute(
            select(func.sum(_ROW_TOKENS))
            .join(User, User.id == TokenUsage.student_id)
            .where(User.role == "student", *conditions)
            .group_by(TokenUsage.student_id)
        )
    )
    global_average = (
        _average(sum(int(tokens) for (tokens,) in school), len(school))
        if len(school) >= GLOBAL_AVERAGE_MIN_STUDENTS and role == "student"
        else None
    )

    return {
        "from": from_date,
        "to": to_date,
        "total_tokens": sum(entry["total_tokens"] for entry in by_student.values()),
        "request_count": sum(entry["request_count"] for entry in by_student.values()),
        "global_average_tokens": global_average,
        "by_course": by_course,
        "by_class": sorted(
            (
                {
                    "class_id": key,
                    "class_name": value["name"],
                    "total_tokens": value["tokens"],
                    "average_tokens": _average(value["tokens"], len(value["students"])),
                    "student_count": len(value["students"]),
                }
                for key, value in classes.items()
            ),
            key=lambda c: c["class_name"],
        ),
        "by_student": list(by_student.values()),
        "by_purpose": [
            {
                "purpose": key,
                "total_tokens": purposes[key]["tokens"],
                "request_count": purposes[key]["requests"],
            }
            for key in PURPOSES
            if key in purposes
        ],
        "daily_series": [
            {
                "date": key,
                "total_tokens": value["tokens"],
                "request_count": value["requests"],
                "by_course": [
                    {"course_id": course, "total_tokens": value["courses"][course]}
                    for course in sorted(value["courses"], key=course_order.__getitem__)
                ],
            }
            for key, value in sorted(days.items())
        ],
    }

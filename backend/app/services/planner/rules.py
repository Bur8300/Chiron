"""Pure weekly study planner rules: dates, weak-topic classification, sorting and defaults.

See docs/design/study-planner.md (WBS-6.1, FR-27 to FR-31, UC-08, UC-12).
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal
from zoneinfo import ZoneInfo

ISTANBUL = ZoneInfo("Europe/Istanbul")

THRESHOLD = Decimal("60")
CLASS_GAP = Decimal("15")
MIN_GRADED_STUDENTS = 5
TWO_PLACES = Decimal("0.01")

Reason = Literal["below_threshold", "below_class_average"]
StepKind = Literal["review_topic", "practice_questions"]


@dataclass(frozen=True)
class TopicStat:
    """One student's aggregated success rate and class stats for a topic."""

    student_id: uuid.UUID
    course_id: uuid.UUID
    course_name: str
    topic_id: uuid.UUID
    portal_topic_id: str
    topic_name: str
    success_rate: Decimal
    graded_students: int
    class_average: Decimal | None


@dataclass(frozen=True)
class PlannedStep:
    """One actionable Turkish study step for a weak topic."""

    position: int
    kind: StepKind
    text: str


@dataclass(frozen=True)
class PlannedItem:
    """One weak topic in a student's weekly study plan."""

    position: int
    topic_id: uuid.UUID
    course_id: uuid.UUID
    course_name: str
    portal_topic_id: str
    topic_name: str
    reason: Reason
    success_rate: Decimal
    class_average: Decimal | None
    hours: int
    steps: list[PlannedStep]


def round_rate(value: Decimal) -> Decimal:
    """Round a percentage to 2 decimal places (PostgreSQL NUMERIC(5, 2) / ROUND_HALF_UP)."""
    return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def current_week_start(now: datetime | None = None) -> date:
    """Monday date of the current week in Europe/Istanbul (FR-30)."""
    current = (now or datetime.now(UTC)).astimezone(ISTANBUL)
    return current.date() - timedelta(days=current.weekday())


def week_bounds_istanbul(week_start: date) -> tuple[datetime, datetime]:
    """Half-open [Monday 00:00 TR, next Monday 00:00 TR) window for a planning week."""
    start = datetime.combine(week_start, time(0), tzinfo=ISTANBUL)
    end = datetime.combine(week_start + timedelta(days=7), time(0), tzinfo=ISTANBUL)
    return start, end


def is_weekly_run_due(now: datetime | None = None) -> bool:
    """True at or after Monday 06:00 Europe/Istanbul for the current week (deployment.md §8)."""
    current = (now or datetime.now(UTC)).astimezone(ISTANBUL)
    return current.weekday() > 0 or current.hour >= 6


def classify_weak_topic(stat: TopicStat) -> tuple[Reason, int, Decimal | None] | None:
    """Classify one student-topic pair under FR-28, FR-29, and FR-31.

    Uses full-precision Decimals so threshold and gap checks never round early.
    `below_threshold` takes precedence over `below_class_average` and keeps `class_average=None`.
    """
    if stat.success_rate < THRESHOLD:
        if stat.success_rate < Decimal("30"):
            hours = 4
        elif stat.success_rate < Decimal("40"):
            hours = 3
        elif stat.success_rate < Decimal("50"):
            hours = 2
        else:
            hours = 1
        return ("below_threshold", hours, None)

    if (
        stat.graded_students >= MIN_GRADED_STUDENTS
        and stat.class_average is not None
        and (stat.class_average - stat.success_rate) >= CLASS_GAP
    ):
        return ("below_class_average", 1, round_rate(stat.class_average))

    return None


def default_steps(topic_name: str, hours: int) -> list[PlannedStep]:
    """Deterministic Turkish fallback steps used in Phase 1 and on AI fallback (UC-12 E1)."""
    return [
        PlannedStep(
            position=1,
            kind="review_topic",
            text=(
                f"{topic_name} konusunun ders notlarını ve özetini tekrar et "
                f"({hours} saatlik planın ilk bölümü)."
            ),
        ),
        PlannedStep(
            position=2,
            kind="practice_questions",
            text=(
                f"{topic_name} konusu için kaynaklarından kısa sınav oluşturup "
                "alıştırma sorularını çöz."
            ),
        ),
    ]


def build_planned_items(stats: Sequence[TopicStat]) -> list[PlannedItem]:
    """Select weak topics, sort deterministically by urgency, and attach default steps."""
    candidates: list[
        tuple[tuple[int, int, Decimal, str], TopicStat, Reason, int, Decimal | None]
    ] = []
    for stat in stats:
        verdict = classify_weak_topic(stat)
        if verdict is None:
            continue
        reason, hours, class_avg = verdict
        sort_key = (
            -hours,
            0 if reason == "below_threshold" else 1,
            stat.success_rate,
            stat.portal_topic_id,
        )
        candidates.append((sort_key, stat, reason, hours, class_avg))

    candidates.sort(key=lambda entry: entry[0])
    return [
        PlannedItem(
            position=position,
            topic_id=stat.topic_id,
            course_id=stat.course_id,
            course_name=stat.course_name,
            portal_topic_id=stat.portal_topic_id,
            topic_name=stat.topic_name,
            reason=reason,
            success_rate=round_rate(stat.success_rate),
            class_average=class_avg,
            hours=hours,
            steps=default_steps(stat.topic_name, hours),
        )
        for position, (_, stat, reason, hours, class_avg) in enumerate(candidates, start=1)
    ]

"""Pure weekly study planner rules: dates, weak topics, capping, maintenance & defaults.

See docs/design/study-planner.md (WBS-6.1, WBS-6.3, FR-27 to FR-31, UC-08, UC-12).
"""

import uuid
from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal
from zoneinfo import ZoneInfo

ISTANBUL = ZoneInfo("Europe/Istanbul")

THRESHOLD = Decimal("60")
CLASS_GAP = Decimal("15")
MIN_GRADED_STUDENTS = 5
TWO_PLACES = Decimal("0.01")

DEFAULT_WEEKLY_HOUR_CAP = 10
MIN_WEEKLY_HOUR_CAP = 2
MAX_WEEKLY_HOUR_CAP = 25
MAINTENANCE_LOWEST_COUNT = 2
MAINTENANCE_MAX_HOURS = 3
LOW_ADHERENCE_THRESHOLD = Decimal("50")
LOW_ADHERENCE_WEEKS = 2
LIGHTER_CAP_STEP = 2
LIGHTER_CAP_FLOOR = 4

Reason = Literal["below_threshold", "below_class_average", "maintenance"]
StepKind = Literal["review_topic", "practice_questions"]
PlanMode = Literal["remediation", "maintenance"]
MaintenanceKind = Literal["reinforcement", "spaced_repetition"]


@dataclass(frozen=True)
class TopicStat:
    """One student's aggregated success rate, class stats, and latest assessment date."""

    student_id: uuid.UUID
    course_id: uuid.UUID
    course_name: str
    topic_id: uuid.UUID
    portal_topic_id: str
    topic_name: str
    success_rate: Decimal
    graded_students: int
    class_average: Decimal | None
    last_assessed_at: date | None = None


@dataclass(frozen=True)
class PlannedStep:
    """One actionable Turkish study step for a topic."""

    position: int
    kind: StepKind
    text: str


@dataclass(frozen=True)
class PlannedItem:
    """One topic in a student's weekly study plan."""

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
    priority_rank: int | None = None
    is_deferred: bool = False
    maintenance_kind: MaintenanceKind | None = None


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


def default_steps(
    topic_name: str,
    hours: int,
    *,
    plan_mode: PlanMode = "remediation",
    maintenance_kind: MaintenanceKind | None = None,
    compact: bool = False,
) -> list[PlannedStep]:
    """Deterministic Turkish fallback steps used in Phase 1 and on AI fallback (UC-12 E1)."""
    if plan_mode == "maintenance":
        if maintenance_kind == "spaced_repetition":
            return [
                PlannedStep(
                    position=1,
                    kind="review_topic",
                    text=(
                        f"{topic_name} konusunu aralıklı tekrar için kısa özetiyle gözden geçir "
                        f"({hours} saatlik pekiştirme)."
                    ),
                ),
                PlannedStep(
                    position=2,
                    kind="practice_questions",
                    text=(f"{topic_name} konusundan hatırlama amaçlı kısa bir tekrar testi çöz."),
                ),
            ]
        return [
            PlannedStep(
                position=1,
                kind="review_topic",
                text=(
                    f"{topic_name} konusundaki kritik kavramları ve ileri örnekleri gözden geçir "
                    f"({hours} saatlik pekiştirme)."
                ),
            ),
            PlannedStep(
                position=2,
                kind="practice_questions",
                text=(
                    f"{topic_name} konusu için kaynaklarından zor seviye alıştırma soruları çöz."
                ),
            ),
        ]

    if compact:
        return [
            PlannedStep(
                position=1,
                kind="review_topic",
                text=(
                    f"{topic_name} konusunun özetini 15 dakikalık kısa bir tekrarla gözden geçir."
                ),
            ),
            PlannedStep(
                position=2,
                kind="practice_questions",
                text=(f"{topic_name} konusu için kaynaklarından 5 soruluk kısa bir alıştırma çöz."),
            ),
        ]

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
            priority_rank=position,
            is_deferred=False,
        )
        for position, (_, stat, reason, hours, class_avg) in enumerate(candidates, start=1)
    ]


def compute_adherence_rate(completed_steps: int, total_steps: int) -> float | None:
    """Return completion percentage (0..100) rounded to 2 decimals, or None if 0 steps."""
    if total_steps <= 0:
        return None
    clamped = max(0, min(completed_steps, total_steps))
    return float(round_rate((Decimal(clamped) * Decimal(100)) / Decimal(total_steps)))


def effective_weekly_cap(
    configured_cap: int,
    recent_adherence_rates: Sequence[float | None],
) -> tuple[int, bool]:
    """Suggest a lighter cap and compact steps after consecutive low-adherence weeks (UC-12).

    `recent_adherence_rates` is ordered newest-first from previous weeks.
    """
    cap = max(MIN_WEEKLY_HOUR_CAP, min(MAX_WEEKLY_HOUR_CAP, configured_cap))
    recent = list(recent_adherence_rates[:LOW_ADHERENCE_WEEKS])
    if len(recent) == LOW_ADHERENCE_WEEKS and all(
        rate is not None and Decimal(str(rate)) < LOW_ADHERENCE_THRESHOLD for rate in recent
    ):
        floor = min(cap, LIGHTER_CAP_FLOOR)
        lighter = max(floor, cap - LIGHTER_CAP_STEP)
        return lighter, True
    return cap, False


def _urgency_key(
    item: PlannedItem, unfinished_topic_ids: Collection[uuid.UUID]
) -> tuple[int, int, int, Decimal, str]:
    return (
        0 if item.topic_id in unfinished_topic_ids else 1,
        -item.hours,
        0 if item.reason == "below_threshold" else 1,
        item.success_rate,
        item.portal_topic_id,
    )


def prioritize_and_cap_items(
    items: Sequence[PlannedItem],
    *,
    weekly_hour_cap: int = DEFAULT_WEEKLY_HOUR_CAP,
    unfinished_topic_ids: Collection[uuid.UUID] = frozenset(),
    compact: bool = False,
) -> list[PlannedItem]:
    """Balance weak topics across subjects, rank priorities, and defer overflow past the cap.

    Round-robins across weak courses (ordered by each course's most urgent topic) so one course
    cannot monopolize the weekly cap while preserving exact urgency order within a single course.
    Always keeps at least the #1 priority item active even if its hours exceed a tiny cap.
    """
    if not items:
        return []

    cap = max(MIN_WEEKLY_HOUR_CAP, min(MAX_WEEKLY_HOUR_CAP, weekly_hour_cap))
    by_course: dict[uuid.UUID, list[PlannedItem]] = defaultdict(list)
    for item in items:
        by_course[item.course_id].append(item)

    for course_items in by_course.values():
        course_items.sort(key=lambda it: _urgency_key(it, unfinished_topic_ids))

    # Order courses by their highest-priority remaining item, then round-robin one per course.
    ranked: list[PlannedItem] = []
    remaining = {cid: list(citems) for cid, citems in by_course.items()}
    while remaining:
        round_courses = sorted(
            remaining.keys(),
            key=lambda cid: _urgency_key(remaining[cid][0], unfinished_topic_ids),
        )
        for cid in round_courses:
            ranked.append(remaining[cid].pop(0))
            if not remaining[cid]:
                del remaining[cid]

    active: list[PlannedItem] = []
    deferred: list[PlannedItem] = []
    used_hours = 0
    for rank, item in enumerate(ranked, start=1):
        remaining_hours = cap - used_hours
        if item.hours <= remaining_hours:
            active_hours = item.hours
            fits = True
        elif not active and remaining_hours >= 1:
            # Never exceed the configured weekly cap (e.g. cap=2 with a 4h topic):
            # cap the #1 topic's weekly allocation to the remaining budget.
            active_hours = remaining_hours
            fits = True
        else:
            active_hours = item.hours
            fits = False

        steps = (
            default_steps(item.topic_name, active_hours, compact=compact)
            if (fits and (compact or active_hours != item.hours))
            else item.steps
        )
        updated = replace(
            item,
            hours=active_hours,
            priority_rank=rank,
            is_deferred=not fits,
            steps=steps,
        )
        if fits:
            active.append(updated)
            used_hours += active_hours
        else:
            deferred.append(updated)

    ordered = [*active, *deferred]
    return [replace(item, position=pos) for pos, item in enumerate(ordered, start=1)]


def build_maintenance_items(
    stats: Sequence[TopicStat],
    *,
    weekly_hour_cap: int = DEFAULT_WEEKLY_HOUR_CAP,
) -> list[PlannedItem]:
    """Build a 2-3 hour reinforcement + spaced-repetition plan when no weak topics exist.

    Selects up to 2 relatively lowest-scoring topics (1h hard practice each) plus the oldest
    assessed distinct topic (1h spaced repetition), capped at min(3, weekly_hour_cap) hours.
    """
    if not stats:
        return []

    cap = max(MIN_WEEKLY_HOUR_CAP, min(MAX_WEEKLY_HOUR_CAP, weekly_hour_cap))
    target_hours = min(MAINTENANCE_MAX_HOURS, cap)

    by_lowest = sorted(stats, key=lambda s: (s.success_rate, s.portal_topic_id))
    selected: list[tuple[TopicStat, MaintenanceKind]] = []
    chosen_ids: set[uuid.UUID] = set()

    for stat in by_lowest[: min(MAINTENANCE_LOWEST_COUNT, target_hours)]:
        selected.append((stat, "reinforcement"))
        chosen_ids.add(stat.topic_id)

    if len(selected) < target_hours:
        remaining = [s for s in stats if s.topic_id not in chosen_ids]
        if remaining:
            remaining.sort(
                key=lambda s: (
                    0 if s.last_assessed_at is not None else 1,
                    s.last_assessed_at or date.max,
                    s.success_rate,
                    s.portal_topic_id,
                )
            )
            selected.append((remaining[0], "spaced_repetition"))

    item_hours = min(2, target_hours) if len(selected) == 1 else 1
    return [
        PlannedItem(
            position=position,
            topic_id=stat.topic_id,
            course_id=stat.course_id,
            course_name=stat.course_name,
            portal_topic_id=stat.portal_topic_id,
            topic_name=stat.topic_name,
            reason="maintenance",
            success_rate=round_rate(stat.success_rate),
            class_average=None,
            hours=item_hours,
            steps=default_steps(
                stat.topic_name,
                item_hours,
                plan_mode="maintenance",
                maintenance_kind=kind,
            ),
            priority_rank=position,
            is_deferred=False,
            maintenance_kind=kind,
        )
        for position, (stat, kind) in enumerate(selected, start=1)
    ]

"""Weekly study planner orchestration, PostgreSQL queries and API read helper (WBS-6.3).

See docs/design/study-planner.md (FR-11, FR-27 to FR-31, UC-08, UC-12).
"""

import asyncio
import logging
import re
import uuid
from collections import defaultdict
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from redis.asyncio import Redis
from sqlalchemy import delete, or_, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.gateway.core import JOB_MIN_LEFT
from app.api.problems import ProblemError
from app.db.models import (
    Assessment,
    AssessmentTopic,
    Course,
    Grade,
    Job,
    SchoolClass,
    StudentTeacher,
    StudyPlan,
    StudyPlanItem,
    StudyPlanNote,
    StudyPlanStep,
    Topic,
    Unit,
    User,
)
from app.db.session import session_factory
from app.services.planner.rules import (
    DEFAULT_WEEKLY_HOUR_CAP,
    LOW_ADHERENCE_WEEKS,
    PlanMode,
    PlannedItem,
    PlannedStep,
    TopicStat,
    build_maintenance_items,
    build_planned_items,
    compute_adherence_rate,
    current_week_start,
    effective_weekly_cap,
    is_weekly_run_due,
    prioritize_and_cap_items,
    week_bounds_istanbul,
)
from app.services.planner.steps_ai import (
    AI_STEP_DEADLINE_SECONDS,
    CompleteGateway,
    generate_ai_steps,
)
from app.services.portal.adapter import Grades, PortalAdapter, PortalUnavailableError
from app.worker import queue, runner

log = logging.getLogger(__name__)

# Bounded Phase 2 concurrency (study-planner.md §4.1 & deployment.md §4).
AI_CONCURRENCY = 5

# Exact PostgreSQL CTE from docs/design/study-planner.md §2.2 (with course_name & last_assessed_at).
_TOPIC_RATES_SQL = text("""
WITH student_topic_rates AS (
    SELECT
        u.id AS student_id,
        u.class_id,
        g.topic_id,
        c.id AS course_id,
        c.name AS course_name,
        t.portal_topic_id,
        t.name AS topic_name,
        (100.0 * SUM(g.points)::numeric / SUM(atp.max_points)::numeric) AS success_rate,
        MAX(a.date) AS last_assessed_at
    FROM grades g
    JOIN users u
      ON u.id = g.student_id
    JOIN assessments a
      ON a.id = g.assessment_id
    JOIN assessment_topics atp
      ON atp.assessment_id = g.assessment_id
     AND atp.topic_id = g.topic_id
    JOIN topics t
      ON t.id = g.topic_id
    JOIN units un
      ON un.id = t.unit_id
    JOIN courses c
      ON c.id = un.course_id
    WHERE u.role = 'student'
    GROUP BY u.id, u.class_id, g.topic_id, c.id, c.name, t.portal_topic_id, t.name
),
class_topic_stats AS (
    SELECT
        class_id,
        topic_id,
        COUNT(*) AS graded_students,
        AVG(success_rate) AS class_average
    FROM student_topic_rates
    WHERE class_id IS NOT NULL
    GROUP BY class_id, topic_id
)
SELECT
    str.student_id,
    str.course_id,
    str.course_name,
    str.topic_id,
    str.portal_topic_id,
    str.topic_name,
    str.success_rate AS success_rate,
    COALESCE(cts.graded_students, 0) AS graded_students,
    cts.class_average AS class_average,
    str.last_assessed_at AS last_assessed_at
FROM student_topic_rates str
LEFT JOIN class_topic_stats cts
  ON cts.class_id = str.class_id
 AND cts.topic_id = str.topic_id
ORDER BY str.student_id, str.portal_topic_id
""")

_ISO_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _utcnow() -> datetime:
    return datetime.now(UTC)


async def _owns_job(session: AsyncSession, job_id: uuid.UUID | None, attempt: int | None) -> bool:
    """Lock the job and check that this attempt still runs it, like `_save` in app/ai/quiz.py.

    A worker that was stuck can continue after the sweeper failed its job and a new attempt
    started. Its old grades and plans must not replace the new ones. A run without a job (portal
    import) has nothing to check.
    """
    if job_id is None or attempt is None:
        return True
    owner = await session.scalar(
        select(Job.id)
        .where(Job.id == job_id, Job.status == "running", Job.attempts == attempt)
        .with_for_update()
    )
    return owner is not None


async def refresh_grades_from_portal(
    portal: PortalAdapter,
    *,
    now: datetime,
    job_id: uuid.UUID | None = None,
    attempt: int | None = None,
) -> bool:
    """Refresh stored class grades from the portal (FR-11).

    Return False, and keep the stored grades, if the portal is down or if this attempt does not
    own the job anymore.
    """
    async with session_factory()() as session:
        classes = list(await session.scalars(select(SchoolClass).order_by(SchoolClass.id)))
        if not classes:
            return True

        fetched: list[tuple[SchoolClass, Grades]] = []
        try:
            for school_class in classes:
                fetched.append(
                    (school_class, await portal.get_class_grades(school_class.portal_class_id))
                )
        except PortalUnavailableError:
            log.warning("Portal unavailable during weekly grade refresh; keeping stored grades.")
            return False

        # After the portal calls, because the worker can be stuck there.
        if not await _owns_job(session, job_id, attempt):
            return False

        courses_by_portal = {
            c.portal_course_id: c.id for c in await session.scalars(select(Course))
        }
        topics_by_portal = {t.portal_topic_id: t.id for t in await session.scalars(select(Topic))}
        users_by_portal = {u.portal_id: u.id for u in await session.scalars(select(User))}
        existing_assessments = {
            a.portal_assessment_id: a for a in await session.scalars(select(Assessment))
        }

        refreshed_class_ids: list[uuid.UUID] = []
        for school_class, cls_grades in fetched:
            refreshed_class_ids.append(school_class.id)
            class_assessment_ids = select(Assessment.id).where(
                Assessment.class_id == school_class.id
            )
            # Replace stored grades for the entire refreshed class scope (including removed exams).
            await session.execute(
                delete(Grade).where(Grade.assessment_id.in_(class_assessment_ids))
            )

            returned_portal_ids = {a_rec["assessment_id"] for a_rec in cls_grades["assessments"]}
            removed_query = delete(Assessment).where(Assessment.class_id == school_class.id)
            if returned_portal_ids:
                removed_query = removed_query.where(
                    Assessment.portal_assessment_id.not_in(returned_portal_ids)
                )
            await session.execute(removed_query)
            for pid in list(existing_assessments):
                if (
                    existing_assessments[pid].class_id == school_class.id
                    and pid not in returned_portal_ids
                ):
                    del existing_assessments[pid]

            assessment_ids_by_portal: dict[str, uuid.UUID] = {}
            for a_rec in cls_grades["assessments"]:
                course_id = courses_by_portal.get(a_rec["course_id"])
                if course_id is None:
                    continue
                existing = existing_assessments.get(a_rec["assessment_id"])
                if existing is None:
                    existing = Assessment(
                        id=uuid.uuid4(),
                        portal_assessment_id=a_rec["assessment_id"],
                        course_id=course_id,
                        class_id=school_class.id,
                        teacher_id=users_by_portal.get(a_rec["teacher_id"]),
                        title=a_rec["title"],
                        type=a_rec["type"],
                        date=date.fromisoformat(a_rec["date"]),
                    )
                    session.add(existing)
                    existing_assessments[a_rec["assessment_id"]] = existing
                else:
                    existing.title = a_rec["title"]
                    existing.type = a_rec["type"]
                    existing.date = date.fromisoformat(a_rec["date"])
                    existing.teacher_id = users_by_portal.get(a_rec["teacher_id"])
                assessment_ids_by_portal[a_rec["assessment_id"]] = existing.id

            await session.flush()

            for a_rec in cls_grades["assessments"]:
                aid = assessment_ids_by_portal.get(a_rec["assessment_id"])
                if aid is None:
                    continue
                returned_topic_ids = {
                    topics_by_portal[atp_rec["topic_id"]]
                    for atp_rec in a_rec["topics"]
                    if atp_rec["topic_id"] in topics_by_portal
                }
                existing_atps = {
                    atp.topic_id: atp
                    for atp in await session.scalars(
                        select(AssessmentTopic).where(AssessmentTopic.assessment_id == aid)
                    )
                }
                removed_tids = [tid for tid in existing_atps if tid not in returned_topic_ids]
                if removed_tids:
                    await session.execute(
                        delete(AssessmentTopic).where(
                            AssessmentTopic.assessment_id == aid,
                            AssessmentTopic.topic_id.in_(removed_tids),
                        )
                    )
                for atp_rec in a_rec["topics"]:
                    tid = topics_by_portal.get(atp_rec["topic_id"])
                    if tid is None:
                        continue
                    atp = existing_atps.get(tid)
                    if atp is None:
                        session.add(
                            AssessmentTopic(
                                assessment_id=aid, topic_id=tid, max_points=atp_rec["max_points"]
                            )
                        )
                    else:
                        atp.max_points = atp_rec["max_points"]

            await session.flush()

            for g_rec in cls_grades["grades"]:
                aid = assessment_ids_by_portal.get(g_rec["assessment_id"])
                tid = topics_by_portal.get(g_rec["topic_id"])
                sid = users_by_portal.get(g_rec["student_id"])
                if aid is None or tid is None or sid is None:
                    continue
                session.add(
                    Grade(
                        assessment_id=aid,
                        topic_id=tid,
                        student_id=sid,
                        points=g_rec["points"],
                    )
                )

        if refreshed_class_ids:
            await session.execute(
                update(User)
                .where(User.role == "student", User.class_id.in_(refreshed_class_ids))
                .values(grades_read_at=now)
            )
        await session.commit()
    return True


async def _load_topic_stats(session: AsyncSession) -> dict[uuid.UUID, list[TopicStat]]:
    by_student: dict[uuid.UUID, list[TopicStat]] = defaultdict(list)
    for row in await session.execute(_TOPIC_RATES_SQL):
        by_student[row.student_id].append(
            TopicStat(
                student_id=row.student_id,
                course_id=row.course_id,
                course_name=row.course_name,
                topic_id=row.topic_id,
                portal_topic_id=row.portal_topic_id,
                topic_name=row.topic_name,
                success_rate=Decimal(row.success_rate),
                graded_students=int(row.graded_students),
                class_average=(
                    Decimal(row.class_average) if row.class_average is not None else None
                ),
                last_assessed_at=row.last_assessed_at,
            )
        )
    return by_student


async def _load_prior_feedback(
    session: AsyncSession,
    student_ids: Sequence[uuid.UUID],
    week_start: date,
) -> dict[uuid.UUID, tuple[set[uuid.UUID], list[float | None]]]:
    """Load immediate prior-week unfinished topics and strictly consecutive adherence rates."""
    if not student_ids:
        return {}

    consecutive_weeks = [
        week_start - timedelta(days=7 * offset) for offset in range(1, LOW_ADHERENCE_WEEKS + 1)
    ]
    prior_plans = list(
        await session.scalars(
            select(StudyPlan).where(
                StudyPlan.student_id.in_(student_ids),
                StudyPlan.week_start.in_(consecutive_weeks),
            )
        )
    )
    if not prior_plans:
        return {}

    plans_by_student_week: dict[uuid.UUID, dict[date, StudyPlan]] = defaultdict(dict)
    selected_plan_ids: list[uuid.UUID] = []
    for plan in prior_plans:
        plans_by_student_week[plan.student_id][plan.week_start] = plan
        selected_plan_ids.append(plan.id)

    active_items = list(
        await session.scalars(
            select(StudyPlanItem).where(
                StudyPlanItem.plan_id.in_(selected_plan_ids),
                StudyPlanItem.is_deferred.is_(False),
            )
        )
    )
    items_by_plan: dict[uuid.UUID, list[StudyPlanItem]] = defaultdict(list)
    item_ids: list[uuid.UUID] = []
    for item in active_items:
        items_by_plan[item.plan_id].append(item)
        item_ids.append(item.id)

    steps_by_item: dict[uuid.UUID, list[StudyPlanStep]] = defaultdict(list)
    if item_ids:
        for step in await session.scalars(
            select(StudyPlanStep).where(StudyPlanStep.item_id.in_(item_ids))
        ):
            steps_by_item[step.item_id].append(step)

    prev_week = consecutive_weeks[0]
    feedback: dict[uuid.UUID, tuple[set[uuid.UUID], list[float | None]]] = {}
    for sid, week_map in plans_by_student_week.items():
        unfinished: set[uuid.UUID] = set()
        prev_plan = week_map.get(prev_week)
        if prev_plan is not None:
            for item in items_by_plan.get(prev_plan.id, []):
                isteps = steps_by_item.get(item.id, [])
                if not isteps or any(step.completed_at is None for step in isteps):
                    unfinished.add(item.topic_id)

        recent_rates: list[float | None] = []
        for expected_week in consecutive_weeks:
            plan = week_map.get(expected_week)
            if plan is None:
                recent_rates.append(None)
                continue
            total = 0
            completed = 0
            for item in items_by_plan.get(plan.id, []):
                for step in steps_by_item.get(item.id, []):
                    total += 1
                    if step.completed_at is not None:
                        completed += 1
            recent_rates.append(compute_adherence_rate(completed, total) if total > 0 else None)
        feedback[sid] = (unfinished, recent_rates)
    return feedback


async def _save_phase1_plan(
    student_id: uuid.UUID,
    week_start: date,
    grades_read_at: datetime | None,
    has_grades: bool,
    items: Sequence[PlannedItem],
    *,
    plan_mode: PlanMode = "remediation",
    weekly_hour_cap: int = DEFAULT_WEEKLY_HOUR_CAP,
    job_id: uuid.UUID | None = None,
    attempt: int | None = None,
) -> tuple[uuid.UUID, dict[uuid.UUID, uuid.UUID]] | None:
    """Save or update one student's plan in place, preserving teacher notes and completed steps.

    Return None, and save nothing, if this attempt does not own the job anymore.
    """
    if not has_grades:
        status = "no_grades"
    elif plan_mode == "maintenance" or not items:
        status = "no_weak_topics"
    else:
        status = "ready"
    async with session_factory()() as session:
        if not await _owns_job(session, job_id, attempt):
            return None
        plan = await session.scalar(
            select(StudyPlan)
            .where(
                StudyPlan.student_id == student_id,
                StudyPlan.week_start == week_start,
            )
            .with_for_update()
        )
        preserved_steps: dict[tuple[uuid.UUID, str], tuple[uuid.UUID, datetime | None]] = {}
        if plan is None:
            plan = StudyPlan(
                id=uuid.uuid4(),
                student_id=student_id,
                week_start=week_start,
                status=status,
                plan_mode=plan_mode,
                weekly_hour_cap=weekly_hour_cap,
                grades_read_at=grades_read_at,
            )
            session.add(plan)
            await session.flush()
        else:
            existing_rows = await session.execute(
                select(
                    StudyPlanItem.topic_id,
                    StudyPlanStep.kind,
                    StudyPlanStep.id,
                    StudyPlanStep.completed_at,
                )
                .join(StudyPlanStep, StudyPlanStep.item_id == StudyPlanItem.id)
                .where(StudyPlanItem.plan_id == plan.id)
            )
            for topic_id, kind, step_id, completed_at in existing_rows:
                preserved_steps[(topic_id, kind)] = (step_id, completed_at)

            plan.status = status
            plan.plan_mode = plan_mode
            plan.weekly_hour_cap = weekly_hour_cap
            plan.grades_read_at = grades_read_at
            await session.execute(delete(StudyPlanItem).where(StudyPlanItem.plan_id == plan.id))
            await session.flush()

        topic_to_item_id: dict[uuid.UUID, uuid.UUID] = {}
        for item in items:
            db_item = StudyPlanItem(
                id=uuid.uuid4(),
                plan_id=plan.id,
                position=item.position,
                topic_id=item.topic_id,
                course_id=item.course_id,
                reason=item.reason,
                success_rate=item.success_rate,
                class_average=item.class_average,
                hours=item.hours,
                priority_rank=item.priority_rank or item.position,
                is_deferred=item.is_deferred,
            )
            session.add(db_item)
            await session.flush()
            topic_to_item_id[item.topic_id] = db_item.id
            for step in item.steps:
                prev_step = preserved_steps.get((item.topic_id, step.kind))
                step_id = prev_step[0] if prev_step is not None else uuid.uuid4()
                completed_at = prev_step[1] if prev_step is not None else None
                session.add(
                    StudyPlanStep(
                        id=step_id,
                        item_id=db_item.id,
                        position=step.position,
                        kind=step.kind,
                        text=step.text,
                        completed_at=completed_at,
                    )
                )
        await session.commit()
    return plan.id, topic_to_item_id


async def _replace_plan_steps(
    plan_id: uuid.UUID,
    topic_to_item_id: dict[uuid.UUID, uuid.UUID],
    ai_steps: dict[uuid.UUID, list[PlannedStep]],
    *,
    job_id: uuid.UUID | None = None,
    attempt: int | None = None,
) -> None:
    """Update Phase 1 step text in place so student `completed_at` progress and IDs stay intact."""
    async with session_factory()() as session:
        if not await _owns_job(session, job_id, attempt):
            return
        locked_plan = await session.scalar(
            select(StudyPlan.id).where(StudyPlan.id == plan_id).with_for_update()
        )
        if locked_plan is None:
            return
        item_ids = list(topic_to_item_id.values())
        if not item_ids:
            return
        existing_steps = list(
            await session.scalars(
                select(StudyPlanStep)
                .join(StudyPlanItem, StudyPlanItem.id == StudyPlanStep.item_id)
                .where(
                    StudyPlanItem.plan_id == plan_id,
                    StudyPlanStep.item_id.in_(item_ids),
                )
            )
        )
        by_item_kind = {(step.item_id, step.kind): step for step in existing_steps}
        for topic_id, item_id in topic_to_item_id.items():
            for ai_step in ai_steps.get(topic_id, []):
                existing = by_item_kind.get((item_id, ai_step.kind))
                if existing is not None:
                    existing.text = ai_step.text
        await session.commit()


async def run_weekly_planning(
    *,
    job_id: uuid.UUID | None = None,
    attempt: int | None = None,
    portal: PortalAdapter | None = None,
    gateway: CompleteGateway | None = None,
    now: datetime | None = None,
    deadline: datetime | None = None,
    clock: Callable[[], datetime] | None = None,
    student_ids: Sequence[uuid.UUID] | None = None,
) -> list[uuid.UUID]:
    """Run the two-phase study planner for all students (or a target subset)."""
    now_fn = clock or _utcnow
    current = now or now_fn()
    week_start = current_week_start(current)
    overall_deadline = deadline or (current + runner.LOST_WORKER_LIMIT)

    if portal is not None:
        await refresh_grades_from_portal(portal, now=current, job_id=job_id, attempt=attempt)

    async with session_factory()() as session:
        student_query = select(User.id, User.grades_read_at, User.weekly_hour_cap).where(
            User.role == "student"
        )
        if student_ids is not None:
            if not student_ids:
                return []
            student_query = student_query.where(User.id.in_(student_ids))
        students = list(await session.execute(student_query.order_by(User.id)))
        target_ids = [sid for sid, _, _ in students]
        stats_by_student = await _load_topic_stats(session)
        prior_feedback = await _load_prior_feedback(session, target_ids, week_start)

    # Phase 1: commit every student's plan + default Turkish steps independently.
    phase2_targets: list[
        tuple[uuid.UUID, uuid.UUID, dict[uuid.UUID, uuid.UUID], list[PlannedItem], PlanMode, bool]
    ] = []
    processed: list[uuid.UUID] = []
    for student_id, grades_read_at, configured_cap in students:
        student_stats = stats_by_student.get(student_id, [])
        unfinished_ids, recent_rates = prior_feedback.get(student_id, (set(), []))
        effective_cap, compact = effective_weekly_cap(configured_cap, recent_rates)

        weak_items = build_planned_items(student_stats)
        if weak_items:
            plan_mode: PlanMode = "remediation"
            items = prioritize_and_cap_items(
                weak_items,
                weekly_hour_cap=effective_cap,
                unfinished_topic_ids=unfinished_ids,
                compact=compact,
            )
        elif student_stats:
            plan_mode = "maintenance"
            items = build_maintenance_items(student_stats, weekly_hour_cap=effective_cap)
        else:
            plan_mode = "remediation"
            items = []

        saved = await _save_phase1_plan(
            student_id,
            week_start,
            grades_read_at,
            has_grades=bool(student_stats),
            items=items,
            plan_mode=plan_mode,
            weekly_hour_cap=effective_cap,
            job_id=job_id,
            attempt=attempt,
        )
        if saved is None:
            log.warning("Attempt %s of job %s is old. The run stops.", attempt, job_id)
            return processed
        plan_id, topic_to_item_id = saved
        processed.append(student_id)
        active_items = [item for item in items if not item.is_deferred]
        if active_items:
            active_map = {item.topic_id: topic_to_item_id[item.topic_id] for item in active_items}
            phase2_targets.append(
                (student_id, plan_id, active_map, active_items, plan_mode, compact)
            )

    # Phase 2: upgrade default steps with AI in parallel (no DB connection held during LLM call).
    if gateway is not None and phase2_targets:
        semaphore = asyncio.Semaphore(AI_CONCURRENCY)

        async def upgrade_one(
            sid: uuid.UUID,
            pid: uuid.UUID,
            item_map: dict[uuid.UUID, uuid.UUID],
            items: list[PlannedItem],
            mode: PlanMode,
            use_compact: bool,
        ) -> None:
            async with semaphore:
                call_now = now_fn()
                call_deadline = min(
                    call_now + timedelta(seconds=AI_STEP_DEADLINE_SECONDS),
                    overall_deadline,
                )
                if (call_deadline - call_now).total_seconds() < JOB_MIN_LEFT:
                    return
                ai_steps = await generate_ai_steps(
                    gateway,
                    sid,
                    items,
                    job_id=job_id,
                    deadline=call_deadline,
                    plan_mode=mode,
                    compact=use_compact,
                )
                if ai_steps is not None:
                    await _replace_plan_steps(
                        pid, item_map, ai_steps, job_id=job_id, attempt=attempt
                    )

        await asyncio.gather(*(upgrade_one(*target) for target in phase2_targets))

    return processed


async def generate_plans_for_missing_students(
    *,
    gateway: CompleteGateway | None = None,
    now: datetime | None = None,
) -> list[uuid.UUID]:
    """Post-import helper: create current-week plans for students who do not have one yet."""
    current = now or _utcnow()
    week_start = current_week_start(current)
    async with session_factory()() as session:
        existing = select(StudyPlan.student_id).where(StudyPlan.week_start == week_start)
        missing = list(
            await session.scalars(
                select(User.id)
                .where(User.role == "student", User.id.not_in(existing))
                .order_by(User.id)
            )
        )
    if not missing:
        return []
    return await run_weekly_planning(portal=None, gateway=gateway, now=current, student_ids=missing)


MAX_WEEKLY_ATTEMPTS = 3


async def ensure_weekly_job(redis: Redis, *, now: datetime | None = None) -> uuid.UUID | None:
    """Create and enqueue at most one `weekly_planning` job per Istanbul week (deployment.md §8)."""
    current = now or _utcnow()
    if not is_weekly_run_due(current):
        return None
    week_start = current_week_start(current)
    start, end = week_bounds_istanbul(week_start)

    async with session_factory()() as session:
        existing = await session.scalar(
            select(Job)
            .where(
                Job.type == "weekly_planning",
                or_(
                    Job.week_start == week_start,
                    (Job.created_at >= start) & (Job.created_at < end),
                ),
            )
            .order_by(Job.created_at.desc())
            .limit(1)
            .with_for_update()
        )
        if existing is not None:
            if existing.status != "failed" or existing.attempts >= MAX_WEEKLY_ATTEMPTS:
                return None
            existing.status = "waiting"
            existing.error_code = existing.error_message = None
            existing.started_at = existing.finished_at = None
            retry_id = existing.id
            await session.commit()
            await queue.enqueue(redis, retry_id)
            return retry_id
        job = Job(
            id=uuid.uuid4(),
            user_id=None,
            type="weekly_planning",
            status="waiting",
            week_start=week_start,
            created_at=current,
            updated_at=current,
        )
        session.add(job)
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            return None
        job_id = job.id

    await queue.enqueue(redis, job_id)
    return job_id


async def _serialize_plans(
    session: AsyncSession, plans: Sequence[StudyPlan]
) -> list[dict[str, Any]]:
    """Serialize one or more StudyPlan rows with items, steps, adherence_rate and notes."""
    if not plans:
        return []

    plan_ids = [plan.id for plan in plans]
    plan_by_id = {plan.id: plan for plan in plans}

    item_rows = list(
        await session.execute(
            select(StudyPlanItem, Topic.name)
            .join(Topic, Topic.id == StudyPlanItem.topic_id)
            .where(StudyPlanItem.plan_id.in_(plan_ids))
            .order_by(StudyPlanItem.plan_id, StudyPlanItem.position, StudyPlanItem.id)
        )
    )
    items_by_plan: dict[uuid.UUID, list[tuple[StudyPlanItem, str]]] = defaultdict(list)
    item_ids: list[uuid.UUID] = []
    for item, topic_name in item_rows:
        items_by_plan[item.plan_id].append((item, topic_name))
        item_ids.append(item.id)

    steps_by_item: dict[uuid.UUID, list[StudyPlanStep]] = defaultdict(list)
    if item_ids:
        for step in await session.scalars(
            select(StudyPlanStep)
            .where(StudyPlanStep.item_id.in_(item_ids))
            .order_by(StudyPlanStep.item_id, StudyPlanStep.position, StudyPlanStep.id)
        ):
            steps_by_item[step.item_id].append(step)

    note_rows = list(
        await session.execute(
            select(StudyPlanNote, User)
            .join(User, User.id == StudyPlanNote.teacher_id)
            .where(StudyPlanNote.plan_id.in_(plan_ids))
            .order_by(StudyPlanNote.plan_id, StudyPlanNote.created_at, StudyPlanNote.id)
        )
    )
    notes_by_plan: dict[uuid.UUID, list[dict[str, Any]]] = defaultdict(list)
    for note, teacher in note_rows:
        notes_by_plan[note.plan_id].append(
            {
                "id": note.id,
                "teacher_id": teacher.id,
                "teacher_name": f"{teacher.first_name} {teacher.last_name}",
                "course_id": note.course_id,
                "topic_id": note.topic_id,
                "week_start": plan_by_id[note.plan_id].week_start,
                "note_text": note.note_text,
                "created_at": note.created_at,
            }
        )

    serialized: list[dict[str, Any]] = []
    for plan in plans:
        total_active_steps = 0
        completed_active_steps = 0
        plan_items: list[dict[str, Any]] = []
        for item, topic_name in items_by_plan[plan.id]:
            item_steps = steps_by_item[item.id]
            if not item.is_deferred:
                total_active_steps += len(item_steps)
                completed_active_steps += sum(1 for s in item_steps if s.completed_at is not None)
            plan_items.append(
                {
                    "topic": {"id": item.topic_id, "name": topic_name},
                    "course_id": item.course_id,
                    "reason": item.reason,
                    "success_rate": float(item.success_rate),
                    "class_average": (
                        float(item.class_average) if item.class_average is not None else None
                    ),
                    "hours": item.hours,
                    "priority_rank": item.priority_rank or item.position,
                    "is_deferred": item.is_deferred,
                    "steps": [
                        {
                            "id": step.id,
                            "kind": step.kind,
                            "text": step.text,
                            "completed_at": step.completed_at,
                        }
                        for step in item_steps
                    ],
                }
            )

        serialized.append(
            {
                "week_start": plan.week_start,
                "status": plan.status,
                "plan_mode": plan.plan_mode,
                "weekly_hour_cap": plan.weekly_hour_cap,
                "adherence_rate": compute_adherence_rate(
                    completed_active_steps, total_active_steps
                ),
                "items": plan_items,
                "notes": notes_by_plan[plan.id],
                "grades_read_at": plan.grades_read_at,
                "created_at": plan.created_at,
            }
        )
    return serialized


async def get_current_study_plan(
    session: AsyncSession,
    student_id: uuid.UUID,
    *,
    week_start: date | None = None,
) -> dict[str, Any] | None:
    """Read the logged-in student's saved study plan for the current week (UC-08)."""
    target_week = week_start or current_week_start(_utcnow())
    plan = await session.scalar(
        select(StudyPlan).where(
            StudyPlan.student_id == student_id,
            StudyPlan.week_start == target_week,
        )
    )
    if plan is None:
        return None
    return (await _serialize_plans(session, [plan]))[0]


def _parse_week_cursor(cursor: str) -> date:
    if not _ISO_DATE_RE.fullmatch(cursor):
        raise ProblemError(
            422,
            "validation_error",
            "İstek geçerli değil.",
            errors=[{"field": "cursor", "message": "The cursor must be a YYYY-MM-DD week date."}],
        )
    try:
        return date.fromisoformat(cursor)
    except ValueError as exc:
        raise ProblemError(
            422,
            "validation_error",
            "İstek geçerli değil.",
            errors=[{"field": "cursor", "message": "The cursor is not a valid date."}],
        ) from exc


async def list_study_plans(
    session: AsyncSession,
    student_id: uuid.UUID,
    *,
    limit: int = 20,
    cursor: str | None = None,
) -> dict[str, Any]:
    """List past and current weekly plans newest-first with cursor pagination (WBS-6.3)."""
    query = (
        select(StudyPlan)
        .where(StudyPlan.student_id == student_id)
        .order_by(StudyPlan.week_start.desc())
        .limit(limit + 1)
    )
    if cursor is not None:
        query = query.where(StudyPlan.week_start < _parse_week_cursor(cursor))
    plans = list(await session.scalars(query))
    page, has_more = plans[:limit], len(plans) > limit
    return {
        "items": await _serialize_plans(session, page),
        "next_cursor": page[-1].week_start.isoformat() if has_more else None,
    }


async def update_study_plan_step(
    session: AsyncSession,
    student_id: uuid.UUID,
    step_id: uuid.UUID,
    *,
    completed: bool,
) -> dict[str, Any] | None:
    """Toggle a study step's completion timestamp if it belongs to the student.

    Locks the owning `StudyPlan` row before re-reading the step so concurrent weekly plan
    regeneration or Phase 2 AI upgrades cannot overwrite or race past student progress.
    """
    plan_id = await session.scalar(
        select(StudyPlan.id)
        .join(StudyPlanItem, StudyPlanItem.plan_id == StudyPlan.id)
        .join(StudyPlanStep, StudyPlanStep.item_id == StudyPlanItem.id)
        .where(StudyPlanStep.id == step_id, StudyPlan.student_id == student_id)
    )
    if plan_id is None:
        return None

    await session.scalar(select(StudyPlan.id).where(StudyPlan.id == plan_id).with_for_update())

    step = await session.scalar(
        select(StudyPlanStep)
        .join(StudyPlanItem, StudyPlanItem.id == StudyPlanStep.item_id)
        .join(StudyPlan, StudyPlan.id == StudyPlanItem.plan_id)
        .where(StudyPlanStep.id == step_id, StudyPlan.student_id == student_id)
    )
    if step is None:
        return None
    step.completed_at = _utcnow() if completed else None
    await session.commit()
    return {
        "id": step.id,
        "kind": step.kind,
        "text": step.text,
        "completed_at": step.completed_at,
    }


async def update_study_preferences(
    session: AsyncSession,
    student_id: uuid.UUID,
    *,
    weekly_hour_cap: int,
) -> dict[str, int]:
    """Persist the student's configured weekly hour cap (2..25 hours)."""
    user = await session.get(User, student_id)
    if user is None:
        raise ProblemError(404, "not_found", "Kullanıcı bulunamadı.")
    user.weekly_hour_cap = weekly_hour_cap
    await session.commit()
    return {"weekly_hour_cap": user.weekly_hour_cap}


async def create_study_plan_note(
    session: AsyncSession,
    teacher: User,
    student_id: uuid.UUID,
    *,
    course_id: uuid.UUID,
    topic_id: uuid.UUID | None = None,
    week_start: date,
    note_text: str,
) -> dict[str, Any]:
    """Save a subject-scoped teacher guidance note on an assigned student's weekly plan (FR-07)."""
    course = await session.get(Course, course_id)
    if course is None:
        raise ProblemError(404, "not_found", "Ders bulunamadı.")
    if teacher.subject_id is None or course.subject_id != teacher.subject_id:
        raise ProblemError(
            403,
            "forbidden",
            "Yalnızca kendi branşındaki dersler için çalışma planı notu ekleyebilirsin.",
        )

    assigned = await session.scalar(
        select(StudentTeacher.student_id).where(
            StudentTeacher.student_id == student_id,
            StudentTeacher.course_id == course_id,
            StudentTeacher.teacher_id == teacher.id,
        )
    )
    if assigned is None:
        raise ProblemError(404, "not_found", "Öğrenci bulunamadı.")

    if topic_id is not None:
        valid_topic = await session.scalar(
            select(Topic.id)
            .join(Unit, Unit.id == Topic.unit_id)
            .where(Topic.id == topic_id, Unit.course_id == course_id)
        )
        if valid_topic is None:
            raise ProblemError(404, "not_found", "Konu bulunamadı.")

    plan = await session.scalar(
        select(StudyPlan).where(
            StudyPlan.student_id == student_id,
            StudyPlan.week_start == week_start,
        )
    )
    if plan is None:
        raise ProblemError(404, "not_found", "Bu hafta için çalışma planı bulunamadı.")

    note = StudyPlanNote(
        id=uuid.uuid4(),
        plan_id=plan.id,
        teacher_id=teacher.id,
        course_id=course_id,
        topic_id=topic_id,
        note_text=note_text.strip(),
    )
    session.add(note)
    await session.commit()
    await session.refresh(note)
    return {
        "id": note.id,
        "teacher_id": teacher.id,
        "teacher_name": f"{teacher.first_name} {teacher.last_name}",
        "course_id": note.course_id,
        "topic_id": note.topic_id,
        "week_start": plan.week_start,
        "note_text": note.note_text,
        "created_at": note.created_at,
    }

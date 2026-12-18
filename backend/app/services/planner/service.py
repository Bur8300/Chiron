"""Weekly study planner orchestration, PostgreSQL queries and API read helper (WBS-6.3).

See docs/design/study-planner.md (FR-11, FR-27 to FR-31, UC-08, UC-12).
"""

import asyncio
import logging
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
from app.db.models import (
    Assessment,
    AssessmentTopic,
    Course,
    Grade,
    Job,
    SchoolClass,
    StudyPlan,
    StudyPlanItem,
    StudyPlanStep,
    Topic,
    User,
)
from app.db.session import session_factory
from app.services.planner.rules import (
    PlannedItem,
    PlannedStep,
    TopicStat,
    build_planned_items,
    current_week_start,
    is_weekly_run_due,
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

# Exact PostgreSQL CTE from docs/design/study-planner.md §2.2 (with course_name for Phase 2).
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
        (100.0 * SUM(g.points)::numeric / SUM(atp.max_points)::numeric) AS success_rate
    FROM grades g
    JOIN users u
      ON u.id = g.student_id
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
    cts.class_average AS class_average
FROM student_topic_rates str
LEFT JOIN class_topic_stats cts
  ON cts.class_id = str.class_id
 AND cts.topic_id = str.topic_id
ORDER BY str.student_id, str.portal_topic_id
""")


def _utcnow() -> datetime:
    return datetime.now(UTC)


async def refresh_grades_from_portal(portal: PortalAdapter, *, now: datetime) -> bool:
    """Refresh stored class grades from the portal (FR-11). Returns False if portal is down."""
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
            )
        )
    return by_student


async def _save_phase1_plan(
    student_id: uuid.UUID,
    week_start: date,
    grades_read_at: datetime | None,
    has_grades: bool,
    items: Sequence[PlannedItem],
) -> tuple[uuid.UUID, dict[uuid.UUID, uuid.UUID]]:
    """Save one student's plan with default steps in its own transaction (idempotent)."""
    status = "no_grades" if not has_grades else ("ready" if items else "no_weak_topics")
    async with session_factory()() as session:
        await session.execute(
            delete(StudyPlan).where(
                StudyPlan.student_id == student_id,
                StudyPlan.week_start == week_start,
            )
        )
        await session.flush()

        plan = StudyPlan(
            id=uuid.uuid4(),
            student_id=student_id,
            week_start=week_start,
            status=status,
            grades_read_at=grades_read_at,
        )
        session.add(plan)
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
            )
            session.add(db_item)
            await session.flush()
            topic_to_item_id[item.topic_id] = db_item.id
            for step in item.steps:
                session.add(
                    StudyPlanStep(
                        id=uuid.uuid4(),
                        item_id=db_item.id,
                        position=step.position,
                        kind=step.kind,
                        text=step.text,
                    )
                )
        await session.commit()
    return plan.id, topic_to_item_id


async def _replace_plan_steps(
    plan_id: uuid.UUID,
    topic_to_item_id: dict[uuid.UUID, uuid.UUID],
    ai_steps: dict[uuid.UUID, list[PlannedStep]],
) -> None:
    """Open a short transaction to upgrade Phase 1 default steps with validated AI steps."""
    async with session_factory()() as session:
        if await session.get(StudyPlan, plan_id) is None:
            return
        item_ids = list(topic_to_item_id.values())
        await session.execute(delete(StudyPlanStep).where(StudyPlanStep.item_id.in_(item_ids)))
        for topic_id, item_id in topic_to_item_id.items():
            for step in ai_steps[topic_id]:
                session.add(
                    StudyPlanStep(
                        id=uuid.uuid4(),
                        item_id=item_id,
                        position=step.position,
                        kind=step.kind,
                        text=step.text,
                    )
                )
        await session.commit()


async def run_weekly_planning(
    *,
    job_id: uuid.UUID | None = None,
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
        await refresh_grades_from_portal(portal, now=current)

    async with session_factory()() as session:
        student_query = select(User.id, User.grades_read_at).where(User.role == "student")
        if student_ids is not None:
            if not student_ids:
                return []
            student_query = student_query.where(User.id.in_(student_ids))
        students = list(await session.execute(student_query.order_by(User.id)))
        stats_by_student = await _load_topic_stats(session)

    # Phase 1: commit every student's plan + default Turkish steps independently.
    phase2_targets: list[
        tuple[uuid.UUID, uuid.UUID, dict[uuid.UUID, uuid.UUID], list[PlannedItem]]
    ] = []
    processed: list[uuid.UUID] = []
    for student_id, grades_read_at in students:
        student_stats = stats_by_student.get(student_id, [])
        items = build_planned_items(student_stats)
        plan_id, topic_to_item_id = await _save_phase1_plan(
            student_id,
            week_start,
            grades_read_at,
            has_grades=bool(student_stats),
            items=items,
        )
        processed.append(student_id)
        if items:
            phase2_targets.append((student_id, plan_id, topic_to_item_id, items))

    # Phase 2: upgrade default steps with AI in parallel (no DB connection held during LLM call).
    if gateway is not None and phase2_targets:
        semaphore = asyncio.Semaphore(AI_CONCURRENCY)

        async def upgrade_one(
            sid: uuid.UUID,
            pid: uuid.UUID,
            item_map: dict[uuid.UUID, uuid.UUID],
            items: list[PlannedItem],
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
                )
                if ai_steps is not None:
                    await _replace_plan_steps(pid, item_map, ai_steps)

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


async def ensure_weekly_job(redis: Redis, *, now: datetime | None = None) -> uuid.UUID | None:
    """Create and enqueue at most one `weekly_planning` job per Istanbul week (deployment.md §8)."""
    current = now or _utcnow()
    if not is_weekly_run_due(current):
        return None
    week_start = current_week_start(current)
    start, end = week_bounds_istanbul(week_start)

    async with session_factory()() as session:
        existing = await session.scalar(
            select(Job.id).where(
                Job.type == "weekly_planning",
                or_(
                    Job.week_start == week_start,
                    (Job.created_at >= start) & (Job.created_at < end),
                ),
            )
        )
        if existing is not None:
            return None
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

    item_rows = list(
        await session.execute(
            select(StudyPlanItem, Topic.name)
            .join(Topic, Topic.id == StudyPlanItem.topic_id)
            .where(StudyPlanItem.plan_id == plan.id)
            .order_by(StudyPlanItem.position, StudyPlanItem.id)
        )
    )
    item_ids = [item.id for item, _ in item_rows]
    steps_by_item: dict[uuid.UUID, list[dict[str, str]]] = defaultdict(list)
    if item_ids:
        steps = await session.scalars(
            select(StudyPlanStep)
            .where(StudyPlanStep.item_id.in_(item_ids))
            .order_by(StudyPlanStep.item_id, StudyPlanStep.position, StudyPlanStep.id)
        )
        for step in steps:
            steps_by_item[step.item_id].append({"kind": step.kind, "text": step.text})

    return {
        "week_start": plan.week_start,
        "status": plan.status,
        "items": [
            {
                "topic": {"id": item.topic_id, "name": topic_name},
                "course_id": item.course_id,
                "reason": item.reason,
                "success_rate": float(item.success_rate),
                "class_average": (
                    float(item.class_average) if item.class_average is not None else None
                ),
                "hours": item.hours,
                "steps": steps_by_item[item.id],
            }
            for item, topic_name in item_rows
        ],
        "grades_read_at": plan.grades_read_at,
        "created_at": plan.created_at,
    }

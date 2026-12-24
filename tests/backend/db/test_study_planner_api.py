"""PostgreSQL & worker integration tests for the weekly study planner (WBS-6.3, PLN-01..PLN-14)."""

import asyncio
import json
import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from redis.asyncio import Redis
from sqlalchemy import func, select

from app.ai.gateway.core import Answer
from app.ai.gateway.errors import AiUnavailable, TokenLimitReached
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
    Subject,
    Topic,
    Unit,
    User,
)
from app.db.session import session_factory
from app.main import app
from app.services.auth.sessions import create_access_token
from app.services.planner import service as planner_service
from app.services.planner.rules import PlannedStep, current_week_start
from app.services.portal.adapter import MockPortal
from app.worker import queue, runner

ISTANBUL = ZoneInfo("Europe/Istanbul")
MONDAY = datetime(2026, 11, 16, 6, 5, tzinfo=ISTANBUL)
MONDAY_DATE = date(2026, 11, 16)


def _uid(n: int) -> uuid.UUID:
    return uuid.UUID(int=n)


def _run(coro):
    """Run an async coroutine with a fresh SQLAlchemy engine bound to its own event loop."""

    async def _wrapped():
        session_factory.cache_clear()
        try:
            return await coro
        finally:
            if session_factory.cache_info().currsize:
                await session_factory().kw["bind"].dispose()
                session_factory.cache_clear()

    return asyncio.run(_wrapped())


def bearer(user_id: uuid.UUID, role: str) -> dict[str, str]:
    token = create_access_token(User(id=user_id, role=role))
    return {"Authorization": f"Bearer {token}"}


async def _seed_mock_portal_data(
    portal: MockPortal, *, grades_read_at: datetime | None = None
) -> dict[str, uuid.UUID]:
    """Load MockPortal school, curriculum, users, and grades into the test PostgreSQL DB."""
    school_info = await portal.get_school()
    curriculum = await portal.get_curriculum()
    users = await portal.list_users()

    portal_to_uuid: dict[str, uuid.UUID] = {}
    async with session_factory()() as session:
        subjects_by_name: dict[str, uuid.UUID] = {}
        for c in curriculum["courses"]:
            if c["subject"] not in subjects_by_name:
                sid = uuid.uuid4()
                subjects_by_name[c["subject"]] = sid
                session.add(Subject(id=sid, name=c["subject"]))
        await session.flush()

        for cls in school_info["classes"]:
            cid = uuid.uuid4()
            portal_to_uuid[cls["class_id"]] = cid
            session.add(
                SchoolClass(
                    id=cid,
                    portal_class_id=cls["class_id"],
                    name=cls["name"],
                    grade_level=cls["grade_level"],
                    section=cls["section"],
                )
            )
        await session.flush()

        for c in curriculum["courses"]:
            cid = uuid.uuid4()
            portal_to_uuid[c["course_id"]] = cid
            session.add(
                Course(
                    id=cid,
                    portal_course_id=c["course_id"],
                    name=c["name"],
                    subject_id=subjects_by_name[c["subject"]],
                    grade_level=c["grade_level"],
                )
            )
        await session.flush()

        for u in curriculum["units"]:
            uid = uuid.uuid4()
            portal_to_uuid[u["unit_id"]] = uid
            session.add(
                Unit(
                    id=uid,
                    portal_unit_id=u["unit_id"],
                    course_id=portal_to_uuid[u["course_id"]],
                    position=u["position"],
                    name=u["name"],
                )
            )
        await session.flush()

        for t in curriculum["topics"]:
            tid = uuid.uuid4()
            portal_to_uuid[t["topic_id"]] = tid
            session.add(
                Topic(
                    id=tid,
                    portal_topic_id=t["topic_id"],
                    unit_id=portal_to_uuid[t["unit_id"]],
                    position=t["position"],
                    name=t["name"],
                )
            )
        await session.flush()

        assignments = await portal.list_assignments()
        teacher_subject: dict[str, uuid.UUID] = {}
        course_subject = {
            c["course_id"]: subjects_by_name[c["subject"]] for c in curriculum["courses"]
        }
        for ta in assignments["teaching"]:
            teacher_subject[ta["teacher_id"]] = course_subject[ta["course_id"]]

        for usr in users:
            uid = uuid.uuid4()
            portal_to_uuid[usr["portal_id"]] = uid
            session.add(
                User(
                    id=uid,
                    portal_id=usr["portal_id"],
                    role=usr["role"],
                    first_name=usr["first_name"],
                    last_name=usr["last_name"],
                    class_id=portal_to_uuid[usr["class_id"]] if usr["class_id"] else None,
                    subject_id=teacher_subject.get(usr["portal_id"]),
                    grades_read_at=grades_read_at if usr["role"] == "student" else None,
                )
            )
        await session.flush()

        for cls in school_info["classes"]:
            cls_grades = await portal.get_class_grades(cls["class_id"])
            for a in cls_grades["assessments"]:
                aid = uuid.uuid4()
                portal_to_uuid[a["assessment_id"]] = aid
                session.add(
                    Assessment(
                        id=aid,
                        portal_assessment_id=a["assessment_id"],
                        course_id=portal_to_uuid[a["course_id"]],
                        class_id=portal_to_uuid[a["class_id"]],
                        teacher_id=portal_to_uuid.get(a["teacher_id"]),
                        title=a["title"],
                        type=a["type"],
                        date=date.fromisoformat(a["date"]),
                    )
                )
            await session.flush()
            for a in cls_grades["assessments"]:
                aid = portal_to_uuid[a["assessment_id"]]
                for atp in a["topics"]:
                    session.add(
                        AssessmentTopic(
                            assessment_id=aid,
                            topic_id=portal_to_uuid[atp["topic_id"]],
                            max_points=atp["max_points"],
                        )
                    )
            await session.flush()
            for g in cls_grades["grades"]:
                session.add(
                    Grade(
                        assessment_id=portal_to_uuid[g["assessment_id"]],
                        topic_id=portal_to_uuid[g["topic_id"]],
                        student_id=portal_to_uuid[g["student_id"]],
                        points=g["points"],
                    )
                )
        await session.commit()
    return portal_to_uuid


class FakeGateway:
    """Deterministic fake LLM gateway for Phase 2 step upgrade tests."""

    def __init__(
        self,
        *,
        fail_for: set[uuid.UUID] | None = None,
        limit_for: set[uuid.UUID] | None = None,
    ) -> None:
        self.fail_for = fail_for or set()
        self.limit_for = limit_for or set()
        self.called_students: list[uuid.UUID] = []

    async def complete(
        self,
        student_id: uuid.UUID,
        purpose: str,
        messages: list[dict],
        deadline: datetime,
        job_id: uuid.UUID | None,
    ) -> Answer:
        assert purpose == "study_plan"
        self.called_students.append(student_id)
        if student_id in self.limit_for:
            raise TokenLimitReached(datetime(2026, 12, 1, 0, 0, tzinfo=UTC))
        if student_id in self.fail_for:
            raise AiUnavailable("Servis yanıt vermiyor.")
        # Extract every topic_id from the user JSON payload and return custom AI Turkish steps.
        user_payload = json.loads(messages[1]["content"])
        reply = {
            item["topic_id"]: [
                {
                    "kind": "review_topic",
                    "text": f"AI tekrar: {item['topic_name']} konusunu özetle.",
                },
                {
                    "kind": "practice_questions",
                    "text": f"AI alıştırma: {item['topic_name']} için test çöz.",
                },
            ]
            for item in user_payload["weak_topics"]
        }
        return Answer(
            text=json.dumps(reply, ensure_ascii=False),
            provider="evren",
            model="deepseek",
            prompt_tokens=150,
            completion_tokens=60,
        )


def test_mock_portal_setup_matches_pln01_through_pln06_and_pln10_pln11(
    app_database, monkeypatch: pytest.MonkeyPatch
) -> None:
    """PLN-01..06, PLN-10, PLN-11, PLN-12, PLN-13 against the full MockPortal setup snapshot."""
    portal = MockPortal("setup")
    ids = _run(
        _seed_mock_portal_data(portal, grades_read_at=datetime(2026, 11, 15, 10, 0, tzinfo=UTC))
    )

    # Fix API "today" to MONDAY_DATE so GET /api/v1/study-plans/current reads MONDAY_DATE.
    monkeypatch.setattr(planner_service, "_utcnow", lambda: MONDAY)

    # PLN-13: before the weekly run, student gets 404 plan_not_created.
    with TestClient(app) as client:
        r404 = client.get("/api/v1/study-plans/current", headers=bearer(ids["OGR-1001"], "student"))
        assert r404.status_code == 404
        assert r404.json()["code"] == "plan_not_created"

        # PLN-12: teacher and admin get 403.
        assert (
            client.get(
                "/api/v1/study-plans/current", headers=bearer(ids["OGT-2001"], "teacher")
            ).status_code
            == 403
        )
        assert (
            client.get(
                "/api/v1/study-plans/current", headers=bearer(ids["YON-3001"], "administrator")
            ).status_code
            == 403
        )

    # PLN-10: Yusuf fails AI, Kerem hits token limit, everyone else gets AI steps.
    gateway = FakeGateway(fail_for={ids["OGR-1004"]}, limit_for={ids["OGR-1009"]})
    _run(
        planner_service.run_weekly_planning(job_id=None, portal=portal, gateway=gateway, now=MONDAY)
    )

    # Verify global counts match portal-data.md §7.2 (21 remediation, 9 maintenance plans).
    async def check_counts():
        async with session_factory()() as session:
            plans = list(
                await session.scalars(select(StudyPlan).where(StudyPlan.week_start == MONDAY_DATE))
            )
            return plans

    plans = _run(check_counts())
    assert len(plans) == 30
    assert sum(1 for p in plans if p.plan_mode == "remediation" and p.status == "ready") == 21
    assert (
        sum(1 for p in plans if p.plan_mode == "maintenance" and p.status == "no_weak_topics") == 9
    )

    with TestClient(app) as client:
        # PLN-01: Elif (OGR-1001) has exact 3 items in urgency order + AI steps.
        elif_plan = client.get(
            "/api/v1/study-plans/current", headers=bearer(ids["OGR-1001"], "student")
        )
        assert elif_plan.status_code == 200
        eb = elif_plan.json()
        assert eb["week_start"] == "2026-11-16"
        assert eb["status"] == "ready"
        assert eb["grades_read_at"] is not None
        assert [
            (i["topic"]["name"], i["reason"], i["hours"], i["success_rate"], i["class_average"])
            for i in eb["items"]
        ] == [
            ("Mol Kavramı", "below_threshold", 2, 45.0, None),
            ("Kimyasal Tepkimelerde Hesaplamalar", "below_threshold", 1, 56.0, None),
            ("Kimyanın Temel Kanunları", "below_class_average", 1, 70.0, 88.5),
        ]
        assert eb["items"][0]["steps"][0]["text"].startswith("AI tekrar:")

        # PLN-02 & PLN-10: Yusuf (OGR-1004) has 4h before 3h before 1h, and kept default steps.
        yusuf = client.get(
            "/api/v1/study-plans/current", headers=bearer(ids["OGR-1004"], "student")
        ).json()
        assert [(i["topic"]["name"], i["hours"]) for i in yusuf["items"]] == [
            ("Basit Olayların Olasılıkları", 4),
            ("Elektrik Devreleri", 3),
            ("Kimyasal Tepkimelerde Hesaplamalar", 1),
        ]
        assert "4 saatlik planın ilk bölümü" in yusuf["items"][0]["steps"][0]["text"]

        # PLN-10: Kerem (OGR-1009) hit TokenLimitReached -> still ready with default steps.
        kerem = client.get(
            "/api/v1/study-plans/current", headers=bearer(ids["OGR-1009"], "student")
        ).json()
        assert kerem["status"] == "ready"
        assert "saatlik planın ilk bölümü" in kerem["items"][0]["steps"][0]["text"]

        # PLN-03: Nisa (OGR-1007) has 60.0% in KIM10-U1-T4 -> NOT weak (enters maintenance mode).
        nisa = client.get(
            "/api/v1/study-plans/current", headers=bearer(ids["OGR-1007"], "student")
        ).json()
        assert nisa["plan_mode"] == "maintenance"
        assert sum(i["hours"] for i in nisa["items"]) == 3

        # PLN-04: Arda (OGR-1027) has 70.0% vs 87.5% with only 4 graded -> NOT weak (maintenance).
        arda = client.get(
            "/api/v1/study-plans/current", headers=bearer(ids["OGR-1027"], "student")
        ).json()
        assert arda["plan_mode"] == "maintenance"
        assert all(i["class_average"] is None for i in arda["items"])

        # PLN-05: OGR-1012 (absent from FIZ10-10A-KS1) & OGR-1013 (no grade in KIM10-U2-T1).
        s1013 = client.get(
            "/api/v1/study-plans/current", headers=bearer(ids["OGR-1013"], "student")
        ).json()
        assert "Homojen ve Heterojen Karışımlar" not in {i["topic"]["name"] for i in s1013["items"]}

        # PLN-06 (v1.1): Alp (OGR-1011) has no weak topics -> 3h maintenance reinforcement plan.
        alp = client.get(
            "/api/v1/study-plans/current", headers=bearer(ids["OGR-1011"], "student")
        ).json()
        assert alp["status"] == "no_weak_topics"
        assert alp["plan_mode"] == "maintenance"
        assert len(alp["items"]) == 3
        assert sum(i["hours"] for i in alp["items"]) == 3
        assert all(i["reason"] == "maintenance" and not i["is_deferred"] for i in alp["items"])

    # PLN-11: Running weekly planning a second time for the same week is idempotent (still 30 rows).
    _run(
        planner_service.run_weekly_planning(
            job_id=None, portal=portal, gateway=FakeGateway(), now=MONDAY
        )
    )
    assert len(_run(check_counts())) == 30


def test_pln07_pln08_pln09_outage_snapshot_term_update_and_new_students(
    app_database, monkeypatch: pytest.MonkeyPatch
) -> None:
    """PLN-07 (no_grades), PLN-08 (term_update grade fix), PLN-09 (outage + Tuesday login)."""
    setup_portal = MockPortal("setup")
    old_read_at = datetime(2026, 11, 10, 9, 0, tzinfo=UTC)
    ids = _run(_seed_mock_portal_data(setup_portal, grades_read_at=old_read_at))

    # Add the two new students from term_update.json (OGR-1031 in 10-A, OGR-1032 with no class).
    async def add_new_students():
        async with session_factory()() as session:
            s31 = User(
                id=_uid(1031),
                portal_id="OGR-1031",
                role="student",
                first_name="Ömer",
                last_name="Yıldız",
                class_id=ids["10-A"],
                grades_read_at=None,
            )
            s32 = User(
                id=_uid(1032),
                portal_id="OGR-1032",
                role="student",
                first_name="Duru",
                last_name="Sarı",
                class_id=None,
                grades_read_at=None,
            )
            session.add_all([s31, s32])
            await session.commit()

    _run(add_new_students())
    monkeypatch.setattr(planner_service, "_utcnow", lambda: MONDAY)

    # PLN-09: Monday run while portal is unreachable keeps stored grades and old grades_read_at.
    down_portal = MockPortal("setup", unavailable=True)
    _run(
        planner_service.run_weekly_planning(
            job_id=None, portal=down_portal, gateway=FakeGateway(), now=MONDAY
        )
    )

    # Simulate Tuesday login updating users.grades_read_at for Deniz (OGR-1016).
    tuesday_read = datetime(2026, 11, 17, 8, 30, tzinfo=UTC)

    async def tuesday_login_refresh():
        async with session_factory()() as session:
            deniz = await session.get(User, ids["OGR-1016"])
            assert deniz is not None
            deniz.grades_read_at = tuesday_read
            await session.commit()

    _run(tuesday_login_refresh())

    with TestClient(app) as client:
        # PLN-09: Monday's saved plan STILL returns old_read_at, NOT tuesday_read!
        deniz_before = client.get(
            "/api/v1/study-plans/current", headers=bearer(ids["OGR-1016"], "student")
        ).json()
        assert deniz_before["grades_read_at"] == "2026-11-10T09:00:00Z"
        assert "Kimyanın Temel Kanunları" in {i["topic"]["name"] for i in deniz_before["items"]}

        # PLN-07: OGR-1031 and OGR-1032 (no class) get status='no_grades' and grades_read_at=None.
        for sid in (_uid(1031), _uid(1032)):
            p = client.get("/api/v1/study-plans/current", headers=bearer(sid, "student")).json()
            assert p["status"] == "no_grades"
            assert p["items"] == []
            assert p["grades_read_at"] is None

    # PLN-08: Next week run with MockPortal("updated") applies term_update.json (Deniz 67.5%).
    next_monday = datetime(2026, 11, 23, 6, 5, tzinfo=ISTANBUL)
    monkeypatch.setattr(planner_service, "_utcnow", lambda: next_monday)
    _run(
        planner_service.run_weekly_planning(
            job_id=None, portal=MockPortal("updated"), gateway=FakeGateway(), now=next_monday
        )
    )

    with TestClient(app) as client:
        deniz_after = client.get(
            "/api/v1/study-plans/current", headers=bearer(ids["OGR-1016"], "student")
        ).json()
        assert deniz_after["week_start"] == "2026-11-23"
        assert "Kimyanın Temel Kanunları" not in {i["topic"]["name"] for i in deniz_after["items"]}


def test_pln04_and_pln14_synthetic_sql_boundaries(
    app_database, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exact 5-student class average boundary (15.0 vs 14.99) and PLN-14 precedence in Postgres."""
    sub_id, cls_id, crs_id, unit_id = _uid(1), _uid(2), _uid(3), _uid(4)
    t_gap15, t_gap1499, t_both = _uid(11), _uid(12), _uid(13)
    a_id = _uid(20)
    students = [_uid(100 + i) for i in range(5)]

    async def seed():
        async with session_factory()() as session:
            session.add(Subject(id=sub_id, name="Kimya"))
            session.add(
                SchoolClass(
                    id=cls_id, portal_class_id="10-A", name="10-A", grade_level=10, section="A"
                )
            )
            await session.flush()
            session.add(
                Course(
                    id=crs_id,
                    portal_course_id="KIM10",
                    name="Kimya 10",
                    subject_id=sub_id,
                    grade_level=10,
                )
            )
            await session.flush()
            session.add(
                Unit(id=unit_id, portal_unit_id="KIM10-U1", course_id=crs_id, position=1, name="U1")
            )
            await session.flush()
            session.add_all(
                [
                    Topic(
                        id=t_gap15, portal_topic_id="T1", unit_id=unit_id, position=1, name="Tam15"
                    ),
                    Topic(
                        id=t_gap1499,
                        portal_topic_id="T2",
                        unit_id=unit_id,
                        position=2,
                        name="Az15",
                    ),
                    Topic(
                        id=t_both, portal_topic_id="T3", unit_id=unit_id, position=3, name="Ikisi"
                    ),
                ]
            )
            for idx, sid in enumerate(students):
                session.add(
                    User(
                        id=sid,
                        portal_id=f"OGR-{idx}",
                        role="student",
                        first_name=f"S{idx}",
                        last_name="Test",
                        class_id=cls_id,
                    )
                )
            await session.flush()
            session.add(
                Assessment(
                    id=a_id,
                    portal_assessment_id="A1",
                    course_id=crs_id,
                    class_id=cls_id,
                    teacher_id=None,
                    title="Sınav",
                    type="exam",
                    date=date(2026, 11, 1),
                )
            )
            await session.flush()
            # Max points 10000 lets us construct exact hundredths of a percent.
            session.add_all(
                [
                    AssessmentTopic(assessment_id=a_id, topic_id=t_gap15, max_points=10000),
                    AssessmentTopic(assessment_id=a_id, topic_id=t_gap1499, max_points=10000),
                    AssessmentTopic(assessment_id=a_id, topic_id=t_both, max_points=10000),
                ]
            )
            await session.flush()
            # Student 0:
            # - t_gap15: 70.00%, others 88.75% -> avg 85.00% -> gap 15.00 (weak)
            # - t_gap1499: 70.01%, others 88.75% -> avg 85.002% -> gap 14.992 (not weak)
            # - t_both: 35.00%, others 95.00% -> avg 83.00% -> below_threshold 3h, avg None
            for idx, sid in enumerate(students):
                session.add_all(
                    [
                        Grade(
                            assessment_id=a_id,
                            topic_id=t_gap15,
                            student_id=sid,
                            points=7000 if idx == 0 else 8875,
                        ),
                        Grade(
                            assessment_id=a_id,
                            topic_id=t_gap1499,
                            student_id=sid,
                            points=7001 if idx == 0 else 8875,
                        ),
                        Grade(
                            assessment_id=a_id,
                            topic_id=t_both,
                            student_id=sid,
                            points=3500 if idx == 0 else 9500,
                        ),
                    ]
                )
            await session.commit()

    _run(seed())
    monkeypatch.setattr(planner_service, "_utcnow", lambda: MONDAY)
    _run(
        planner_service.run_weekly_planning(
            job_id=None, portal=None, gateway=FakeGateway(), now=MONDAY
        )
    )

    with TestClient(app) as client:
        plan = client.get(
            "/api/v1/study-plans/current", headers=bearer(students[0], "student")
        ).json()
        assert [
            (i["topic"]["name"], i["reason"], i["hours"], i["success_rate"], i["class_average"])
            for i in plan["items"]
        ] == [
            ("Ikisi", "below_threshold", 3, 35.0, None),
            ("Tam15", "below_class_average", 1, 70.0, 85.0),
        ]


def test_worker_weekly_planning_job_schedule_and_post_import_missing_students(
    app_database, redis_url, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Worker triggers Monday 06:00 TR job once per week, runs it, and fills missing students."""
    s1, s2 = _uid(201), _uid(202)

    async def seed_one_student():
        async with session_factory()() as session:
            session.add(
                User(
                    id=s1,
                    portal_id="OGR-201",
                    role="student",
                    first_name="Ali",
                    last_name="Veli",
                )
            )
            await session.commit()

    _run(seed_one_student())

    async def check_schedule():
        redis = Redis.from_url(redis_url, decode_responses=True)
        try:
            # Before Monday 06:00 TR -> no job created.
            early = datetime(2026, 11, 16, 5, 30, tzinfo=ISTANBUL)
            assert await planner_service.ensure_weekly_job(redis, now=early) is None

            # At Monday 06:05 TR -> creates and enqueues exactly one job.
            job_id = await planner_service.ensure_weekly_job(redis, now=MONDAY)
            assert job_id is not None
            assert await redis.llen(queue.QUEUE_KEY) == 1

            # Calling again later the same week -> does NOT duplicate.
            assert await planner_service.ensure_weekly_job(redis, now=MONDAY) is None
            return job_id
        finally:
            await redis.aclose()

    job_id = _run(check_schedule())

    # Register worker handler with a fake gateway and run the queued job via runner.run_job.
    import app.services.planner.worker as planner_worker

    monkeypatch.setattr(planner_worker, "_default_portal", lambda: None)
    monkeypatch.setattr(planner_worker, "_default_gateway", lambda: FakeGateway())
    monkeypatch.setattr(planner_service, "_utcnow", lambda: MONDAY)
    _run(runner.run_job(job_id))

    async def verify_job_and_post_import():
        async with session_factory()() as session:
            job = await session.get(Job, job_id)
            assert job is not None and job.status == "done"
            # Add newly imported student s2 after Monday run.
            session.add(
                User(
                    id=s2,
                    portal_id="OGR-202",
                    role="student",
                    first_name="Zeynep",
                    last_name="Can",
                )
            )
            await session.commit()

        created = await planner_service.generate_plans_for_missing_students(
            gateway=FakeGateway(), now=MONDAY
        )
        assert created == [s2]
        # Second call creates nothing.
        assert (
            await planner_service.generate_plans_for_missing_students(
                gateway=FakeGateway(), now=MONDAY
            )
            == []
        )

        async with session_factory()() as session:
            p2 = await planner_service.get_current_study_plan(
                session, s2, week_start=current_week_start(MONDAY)
            )
            assert p2 is not None and p2["status"] == "no_grades"

    _run(verify_job_and_post_import())


def test_concurrent_ensure_weekly_job_creates_and_enqueues_only_one_job(
    app_database, redis_url, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two workers racing on an empty schedule create only one DB job and one Redis entry."""

    async def run_race():
        redis = Redis.from_url(redis_url, decode_responses=True)
        barrier = asyncio.Barrier(2)
        orig_factory = planner_service.session_factory()

        class SyncSession:
            def __init__(self, inner):
                self._inner = inner

            async def __aenter__(self):
                self._s = await self._inner.__aenter__()
                return self

            async def __aexit__(self, *exc):
                return await self._inner.__aexit__(*exc)

            async def scalar(self, *args, **kwargs):
                res = await self._s.scalar(*args, **kwargs)
                # Hold both workers after reading empty schedule so both race on INSERT.
                await barrier.wait()
                return res

            def add(self, obj):
                return self._s.add(obj)

            async def commit(self):
                return await self._s.commit()

            async def rollback(self):
                return await self._s.rollback()

        monkeypatch.setattr(
            planner_service,
            "session_factory",
            lambda: lambda: SyncSession(orig_factory()),
        )
        try:
            r1, r2 = await asyncio.gather(
                planner_service.ensure_weekly_job(redis, now=MONDAY),
                planner_service.ensure_weekly_job(redis, now=MONDAY),
            )
            winners = [r for r in (r1, r2) if r is not None]
            assert len(winners) == 1
            assert await redis.llen(queue.QUEUE_KEY) == 1
        finally:
            await redis.aclose()

        async with orig_factory() as session:
            count = await session.scalar(
                select(func.count(Job.id)).where(Job.type == "weekly_planning")
            )
            assert count == 1

    _run(run_race())


def test_a_failed_weekly_job_is_retried_up_to_three_attempts(app_database, redis_url) -> None:
    """A failed run must not leave the students without a plan until the next Monday."""

    async def set_job(job_id: uuid.UUID, status: str, attempts: int) -> None:
        async with session_factory()() as session:
            job = await session.get(Job, job_id)
            job.status, job.attempts = status, attempts
            job.error_code, job.error_message = "worker_lost", "Durdu."
            await session.commit()

    async def scenario() -> None:
        redis = Redis.from_url(redis_url, decode_responses=True)
        try:
            job_id = await planner_service.ensure_weekly_job(redis, now=MONDAY)
            await redis.delete(queue.QUEUE_KEY)

            # The failed job goes back to the queue. No second job is made for the week.
            await set_job(job_id, "failed", 1)
            assert await planner_service.ensure_weekly_job(redis, now=MONDAY) == job_id
            assert await redis.llen(queue.QUEUE_KEY) == 1
            async with session_factory()() as session:
                jobs = list(await session.scalars(select(Job)))
            assert [(j.id, j.status, j.error_code) for j in jobs] == [(job_id, "waiting", None)]

            # A waiting, running or done job is not queued again.
            for status in ("waiting", "running", "done"):
                await set_job(job_id, status, 2)
                assert await planner_service.ensure_weekly_job(redis, now=MONDAY) is None

            # After three attempts the job stays failed.
            await set_job(job_id, "failed", 3)
            assert await planner_service.ensure_weekly_job(redis, now=MONDAY) is None
            assert await redis.llen(queue.QUEUE_KEY) == 1
        finally:
            await redis.aclose()

    _run(scenario())


def test_an_old_attempt_of_the_weekly_job_does_not_change_the_new_plan(
    app_database, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Attempt 1 was stuck and continues after attempt 2 saved the plans."""
    portal = MockPortal("setup")
    ids = _run(_seed_mock_portal_data(portal))
    monkeypatch.setattr(planner_service, "_utcnow", lambda: MONDAY)
    student = ids["OGR-1001"]
    job_id = _uid(990)

    async def set_job(status: str) -> None:
        async with session_factory()() as session:
            job = await session.get(Job, job_id)
            if job is None:
                job = Job(id=job_id, type="weekly_planning", week_start=MONDAY_DATE, attempts=2)
                session.add(job)
            job.status = status
            await session.commit()

    def run_attempt(
        attempt: int, portal: MockPortal, gateway: FakeGateway | None
    ) -> list[uuid.UUID]:
        return _run(
            planner_service.run_weekly_planning(
                job_id=job_id, attempt=attempt, portal=portal, gateway=gateway, now=MONDAY
            )
        )

    async def stored_grades() -> tuple[list, list, list]:
        async with session_factory()() as session:
            grades = await session.execute(
                select(Grade.assessment_id, Grade.topic_id, Grade.student_id, Grade.points)
            )
            assessments = await session.scalars(select(Assessment.portal_assessment_id))
            reads = await session.execute(select(User.id, User.grades_read_at))
            return (
                sorted(tuple(row) for row in grades),
                sorted(assessments),
                sorted((user_id, str(read_at)) for user_id, read_at in reads),
            )

    def current_plan() -> dict:
        with TestClient(app) as client:
            response = client.get("/api/v1/study-plans/current", headers=bearer(student, "student"))
        assert response.status_code == 200
        return response.json()

    # The attempt that owns the job saves the plans, with the AI steps.
    _run(set_job("running"))
    grades_at_setup = _run(stored_grades())
    assert student in run_attempt(2, MockPortal("updated"), FakeGateway())
    new_grades = _run(stored_grades())
    assert new_grades[0] != grades_at_setup[0]
    step = current_plan()["items"][0]["steps"][0]
    assert step["text"].startswith("AI tekrar:")
    with TestClient(app) as client:
        ticked = client.patch(
            f"/api/v1/study-plans/steps/{step['id']}",
            headers=bearer(student, "student"),
            json={"completed": True},
        )
    assert ticked.status_code == 200
    before = current_plan()
    assert before["items"][0]["steps"][0]["completed_at"] is not None

    # The old attempt saves nothing while the new attempt runs, and also after it is done.
    for status in ("running", "done"):
        _run(set_job(status))
        # Its grades are also older ("setup").
        assert run_attempt(1, portal, None) == []
        assert current_plan() == before
        assert _run(stored_grades()) == new_grades

    # Phase 2 of the old attempt does not replace a step either.
    async def old_phase_2() -> None:
        async with session_factory()() as session:
            plan = await session.scalar(select(StudyPlan).where(StudyPlan.student_id == student))
            item = await session.scalar(
                select(StudyPlanItem)
                .where(StudyPlanItem.plan_id == plan.id)
                .order_by(StudyPlanItem.position)
            )
        old = [PlannedStep(position=1, kind="review_topic", text="Eski adım.")]
        await planner_service._replace_plan_steps(
            plan.id,
            {item.topic_id: item.id},
            {item.topic_id: old},
            job_id=job_id,
            attempt=1,
        )

    _run(old_phase_2())
    assert current_plan() == before


def test_one_bad_ai_topic_keeps_its_default_steps_only(
    app_database, monkeypatch: pytest.MonkeyPatch
) -> None:
    """LaTeX in the steps of one topic does not remove the AI steps of the other topics."""
    portal = MockPortal("setup")
    ids = _run(_seed_mock_portal_data(portal))
    monkeypatch.setattr(planner_service, "_utcnow", lambda: MONDAY)

    class LatexInFirstTopic(FakeGateway):
        async def complete(self, student_id, purpose, messages, deadline, job_id):
            answer = await super().complete(student_id, purpose, messages, deadline, job_id)
            reply = json.loads(answer.text)
            next(iter(reply.values()))[0]["text"] = r"Mol ($\Delta$) konusunu tekrar et."
            return Answer(
                text=json.dumps(reply, ensure_ascii=False),
                provider=answer.provider,
                model=answer.model,
                prompt_tokens=answer.prompt_tokens,
                completion_tokens=answer.completion_tokens,
            )

    _run(
        planner_service.run_weekly_planning(portal=portal, gateway=LatexInFirstTopic(), now=MONDAY)
    )
    with TestClient(app) as client:
        plan = client.get(
            "/api/v1/study-plans/current", headers=bearer(ids["OGR-1001"], "student")
        ).json()
    first_steps = [item["steps"][0]["text"] for item in plan["items"]]
    assert len(first_steps) == 3
    assert not first_steps[0].startswith("AI tekrar:")
    assert "Delta" not in first_steps[0]
    assert all(text.startswith("AI tekrar:") for text in first_steps[1:])


def test_portal_refresh_replaces_removed_assessments_and_empty_snapshot(app_database) -> None:
    """Refresh deletes removed assessments and empty snapshots while outages keep prior grades."""
    setup_portal = MockPortal("setup")
    _run(_seed_mock_portal_data(setup_portal))

    async def grade_count() -> int:
        async with session_factory()() as session:
            return int(await session.scalar(select(func.count()).select_from(Grade)))

    initial_grades = _run(grade_count())
    assert initial_grades > 0

    # 1. Outage preserves all stored grades.
    assert (
        _run(
            planner_service.refresh_grades_from_portal(
                MockPortal("setup", unavailable=True), now=MONDAY
            )
        )
        is False
    )
    assert _run(grade_count()) == initial_grades

    # 2. Removing one assessment from portal response deletes its assessment & grades.
    class DroppedAssessmentPortal(MockPortal):
        async def get_class_grades(self, class_id: str):
            data = await super().get_class_grades(class_id)
            if class_id == "10-A":
                dropped = data["assessments"][0]["assessment_id"]
                data["assessments"] = [
                    a for a in data["assessments"] if a["assessment_id"] != dropped
                ]
                data["grades"] = [g for g in data["grades"] if g["assessment_id"] != dropped]
            return data

    assert _run(planner_service.refresh_grades_from_portal(DroppedAssessmentPortal(), now=MONDAY))
    after_drop = _run(grade_count())
    assert 0 < after_drop < initial_grades

    # 3. Successful empty snapshot clears all grades for refreshed classes -> no_grades plans.
    class EmptyPortal(MockPortal):
        async def get_class_grades(self, class_id: str):
            del class_id
            return {"assessments": [], "grades": []}

    _run(
        planner_service.run_weekly_planning(
            job_id=None, portal=EmptyPortal(), gateway=FakeGateway(), now=MONDAY
        )
    )
    assert _run(grade_count()) == 0

    async def all_no_grades() -> bool:
        async with session_factory()() as session:
            statuses = list(
                await session.scalars(
                    select(StudyPlan.status).where(StudyPlan.week_start == MONDAY_DATE)
                )
            )
            return bool(statuses) and all(st == "no_grades" for st in statuses)

    assert _run(all_no_grades())


def test_phase2_deadline_uses_post_semaphore_clock_and_rejects_english_steps(
    app_database, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Delayed batch gets a fresh 90s deadline capped by worker limit; English falls back."""
    sub_id, cls_id, crs_id, unit_id, topic_id, assess_id = (
        _uid(301),
        _uid(302),
        _uid(303),
        _uid(304),
        _uid(305),
        _uid(306),
    )
    s1, s2, s3 = _uid(311), _uid(312), _uid(313)

    async def seed_three():
        async with session_factory()() as session:
            session.add(Subject(id=sub_id, name="Kimya"))
            session.add(
                SchoolClass(
                    id=cls_id, portal_class_id="10-A", name="10-A", grade_level=10, section="A"
                )
            )
            await session.flush()
            session.add(
                Course(
                    id=crs_id,
                    portal_course_id="KIM10",
                    name="Kimya 10",
                    subject_id=sub_id,
                    grade_level=10,
                )
            )
            await session.flush()
            session.add(
                Unit(id=unit_id, portal_unit_id="KIM10-U1", course_id=crs_id, position=1, name="U1")
            )
            await session.flush()
            session.add(
                Topic(id=topic_id, portal_topic_id="T1", unit_id=unit_id, position=1, name="Mol")
            )
            for idx, sid in enumerate((s1, s2, s3), start=1):
                session.add(
                    User(
                        id=sid,
                        portal_id=f"OGR-D{idx}",
                        role="student",
                        first_name=f"S{idx}",
                        last_name="Test",
                        class_id=cls_id,
                    )
                )
            await session.flush()
            session.add(
                Assessment(
                    id=assess_id,
                    portal_assessment_id="AD1",
                    course_id=crs_id,
                    class_id=cls_id,
                    teacher_id=None,
                    title="Sınav",
                    type="exam",
                    date=date(2026, 11, 1),
                )
            )
            await session.flush()
            session.add(AssessmentTopic(assessment_id=assess_id, topic_id=topic_id, max_points=100))
            await session.flush()
            for sid in (s1, s2, s3):
                session.add(
                    Grade(assessment_id=assess_id, topic_id=topic_id, student_id=sid, points=40)
                )
            await session.commit()

    _run(seed_three())

    # Controlled clock: student 1 takes 85s; student 2 takes until 5s before overall deadline
    # so student 3 skips the gateway (< 10s left) and keeps default Turkish steps.
    clock_state = {"now": MONDAY}
    overall_deadline = MONDAY + timedelta(seconds=200)
    recorded_deadlines: list[tuple[uuid.UUID, datetime, datetime]] = []

    class DelayedEnglishAndTurkishGateway:
        async def complete(self, student_id, purpose, messages, deadline, job_id):
            del purpose, messages, job_id
            recorded_deadlines.append((student_id, clock_state["now"], deadline))
            if student_id == s1:
                clock_state["now"] += timedelta(seconds=85)
                # Return English steps -> must be rejected and keep Turkish defaults.
                return Answer(
                    text=json.dumps(
                        {
                            str(topic_id): [
                                {"kind": "review_topic", "text": "Read the textbook."},
                                {
                                    "kind": "practice_questions",
                                    "text": "Solve ten practice questions.",
                                },
                            ]
                        }
                    ),
                    provider="evren",
                    model="deepseek",
                    prompt_tokens=10,
                    completion_tokens=10,
                )
            # Student 2: advance clock so only 5s remain before overall_deadline.
            clock_state["now"] = overall_deadline - timedelta(seconds=5)
            return Answer(
                text=json.dumps(
                    {
                        str(topic_id): [
                            {"kind": "review_topic", "text": "Mol konusunu tekrar et."},
                            {"kind": "practice_questions", "text": "Mol testi çöz."},
                        ]
                    }
                ),
                provider="evren",
                model="deepseek",
                prompt_tokens=10,
                completion_tokens=10,
            )

    monkeypatch.setattr(planner_service, "AI_CONCURRENCY", 1)
    monkeypatch.setattr(planner_service, "_utcnow", lambda: MONDAY)
    _run(
        planner_service.run_weekly_planning(
            job_id=None,
            portal=None,
            gateway=DelayedEnglishAndTurkishGateway(),
            now=MONDAY,
            deadline=overall_deadline,
            clock=lambda: clock_state["now"],
        )
    )

    # Student 1 called at T+0 with deadline T+90s; student 2 called at T+85s with deadline T+175s;
    # student 3 skipped because only 5s (< JOB_MIN_LEFT) remained before overall_deadline.
    assert len(recorded_deadlines) == 2
    assert recorded_deadlines[0] == (s1, MONDAY, MONDAY + timedelta(seconds=90))
    assert recorded_deadlines[1] == (
        s2,
        MONDAY + timedelta(seconds=85),
        MONDAY + timedelta(seconds=175),
    )

    with TestClient(app) as client:
        # s1 rejected English steps -> kept Turkish defaults.
        p1 = client.get("/api/v1/study-plans/current", headers=bearer(s1, "student")).json()
        assert "2 saatlik planın ilk bölümü" in p1["items"][0]["steps"][0]["text"]
        # s2 upgraded to valid Turkish AI steps.
        p2 = client.get("/api/v1/study-plans/current", headers=bearer(s2, "student")).json()
        assert p2["items"][0]["steps"][0]["text"] == "Mol konusunu tekrar et."
        # s3 skipped gateway due to overall deadline -> kept Turkish defaults.
        p3 = client.get("/api/v1/study-plans/current", headers=bearer(s3, "student")).json()
        assert "2 saatlik planın ilk bölümü" in p3["items"][0]["steps"][0]["text"]


def test_v2_hour_cap_maintenance_adherence_feedback_and_teacher_notes(
    app_database, monkeypatch: pytest.MonkeyPatch
) -> None:
    """End-to-end PostgreSQL tests for #186: hour cap, deferred backlog, maintenance, adherence
    history, prior-week feedback, and FR-07 teacher guidance notes."""
    sub_kim, sub_fiz, sub_mat = _uid(401), _uid(402), _uid(403)
    cls_id = _uid(410)
    crs_kim, crs_fiz, crs_mat = _uid(421), _uid(422), _uid(423)
    u_kim, u_fiz, u_mat = _uid(431), _uid(432), _uid(433)
    t_k1, t_k2, t_f1, t_m1 = _uid(441), _uid(442), _uid(443), _uid(444)
    a_old, a_new = _uid(451), _uid(452)
    s_weak, s_strong, s_other = _uid(461), _uid(462), _uid(463)
    teacher_kim, teacher_other = _uid(471), _uid(472)

    async def seed():
        async with session_factory()() as session:
            session.add_all(
                [
                    Subject(id=sub_kim, name="Kimya"),
                    Subject(id=sub_fiz, name="Fizik"),
                    Subject(id=sub_mat, name="Matematik"),
                    SchoolClass(
                        id=cls_id,
                        portal_class_id="10-A",
                        name="10-A",
                        grade_level=10,
                        section="A",
                    ),
                ]
            )
            await session.flush()
            session.add_all(
                [
                    Course(
                        id=crs_kim,
                        portal_course_id="KIM10",
                        name="Kimya 10",
                        subject_id=sub_kim,
                        grade_level=10,
                    ),
                    Course(
                        id=crs_fiz,
                        portal_course_id="FIZ10",
                        name="Fizik 10",
                        subject_id=sub_fiz,
                        grade_level=10,
                    ),
                    Course(
                        id=crs_mat,
                        portal_course_id="MAT10",
                        name="Matematik 10",
                        subject_id=sub_mat,
                        grade_level=10,
                    ),
                ]
            )
            await session.flush()
            session.add_all(
                [
                    Unit(id=u_kim, portal_unit_id="KU1", course_id=crs_kim, position=1, name="KU"),
                    Unit(id=u_fiz, portal_unit_id="FU1", course_id=crs_fiz, position=1, name="FU"),
                    Unit(id=u_mat, portal_unit_id="MU1", course_id=crs_mat, position=1, name="MU"),
                ]
            )
            await session.flush()
            session.add_all(
                [
                    Topic(id=t_k1, portal_topic_id="K1", unit_id=u_kim, position=1, name="Kimya 1"),
                    Topic(id=t_k2, portal_topic_id="K2", unit_id=u_kim, position=2, name="Kimya 2"),
                    Topic(id=t_f1, portal_topic_id="F1", unit_id=u_fiz, position=1, name="Fizik 1"),
                    Topic(id=t_m1, portal_topic_id="M1", unit_id=u_mat, position=1, name="Mat 1"),
                ]
            )
            session.add_all(
                [
                    User(
                        id=s_weak,
                        portal_id="OGR-V2-1",
                        role="student",
                        first_name="Deniz",
                        last_name="Kaya",
                        class_id=cls_id,
                    ),
                    User(
                        id=s_strong,
                        portal_id="OGR-V2-2",
                        role="student",
                        first_name="Alp",
                        last_name="Avcı",
                        class_id=cls_id,
                    ),
                    User(
                        id=s_other,
                        portal_id="OGR-V2-3",
                        role="student",
                        first_name="Ece",
                        last_name="Demir",
                        class_id=cls_id,
                    ),
                    User(
                        id=teacher_kim,
                        portal_id="OGT-V2-1",
                        role="teacher",
                        first_name="Ayşe",
                        last_name="Yılmaz",
                        subject_id=sub_kim,
                    ),
                    User(
                        id=teacher_other,
                        portal_id="OGT-V2-2",
                        role="teacher",
                        first_name="Mehmet",
                        last_name="Can",
                        subject_id=sub_fiz,
                    ),
                ]
            )
            await session.flush()
            # teacher_kim teaches Kimya ONLY to s_weak (NOT s_other).
            session.add(
                StudentTeacher(student_id=s_weak, course_id=crs_kim, teacher_id=teacher_kim)
            )
            session.add_all(
                [
                    Assessment(
                        id=a_old,
                        portal_assessment_id="A-OLD",
                        course_id=crs_kim,
                        class_id=cls_id,
                        teacher_id=teacher_kim,
                        title="Eski Sınav",
                        type="exam",
                        date=date(2026, 10, 1),
                    ),
                    Assessment(
                        id=a_new,
                        portal_assessment_id="A-NEW",
                        course_id=crs_kim,
                        class_id=cls_id,
                        teacher_id=teacher_kim,
                        title="Yeni Sınav",
                        type="exam",
                        date=date(2026, 11, 10),
                    ),
                ]
            )
            await session.flush()
            session.add_all(
                [
                    AssessmentTopic(assessment_id=a_old, topic_id=t_k1, max_points=100),
                    AssessmentTopic(assessment_id=a_new, topic_id=t_k2, max_points=100),
                    AssessmentTopic(assessment_id=a_new, topic_id=t_f1, max_points=100),
                    AssessmentTopic(assessment_id=a_new, topic_id=t_m1, max_points=100),
                ]
            )
            await session.flush()
            # s_weak: 4 weak topics totaling 11h (K1:4h, K2:3h, F1:2h, M1:2h).
            # s_strong: all strong (K1:95% oldest, K2:75%, F1:80%, M1:90%) -> maintenance K2, F1, K1
            session.add_all(
                [
                    Grade(assessment_id=a_old, topic_id=t_k1, student_id=s_weak, points=20),
                    Grade(assessment_id=a_new, topic_id=t_k2, student_id=s_weak, points=35),
                    Grade(assessment_id=a_new, topic_id=t_f1, student_id=s_weak, points=42),
                    Grade(assessment_id=a_new, topic_id=t_m1, student_id=s_weak, points=45),
                    Grade(assessment_id=a_old, topic_id=t_k1, student_id=s_strong, points=95),
                    Grade(assessment_id=a_new, topic_id=t_k2, student_id=s_strong, points=75),
                    Grade(assessment_id=a_new, topic_id=t_f1, student_id=s_strong, points=80),
                    Grade(assessment_id=a_new, topic_id=t_m1, student_id=s_strong, points=90),
                ]
            )
            await session.commit()

    _run(seed())

    w1 = datetime(2026, 11, 16, 6, 5, tzinfo=ISTANBUL)
    w2 = datetime(2026, 11, 23, 6, 5, tzinfo=ISTANBUL)
    w3 = datetime(2026, 11, 30, 6, 5, tzinfo=ISTANBUL)

    with TestClient(app) as client:
        # 1. Student configures weekly cap to 8h (leaving 3h deferred out of 11h).
        r_pref = client.put(
            "/api/v1/me/study-preferences",
            headers=bearer(s_weak, "student"),
            json={"weekly_hour_cap": 8},
        )
        assert r_pref.status_code == 200
        assert r_pref.json() == {"weekly_hour_cap": 8}
        # The saved choice can be read back before the next plan uses it.
        r_saved = client.get("/api/v1/me/study-preferences", headers=bearer(s_weak, "student"))
        assert (r_saved.status_code, r_saved.json()) == (200, {"weekly_hour_cap": 8})

        # Run Week 1.
        monkeypatch.setattr(planner_service, "_utcnow", lambda: w1)
        _run(planner_service.run_weekly_planning(gateway=FakeGateway(), now=w1))

        # Week 1 weak student: balanced (K1 4h + F1 2h + M1 2h = 8h active; K2 3h deferred).
        p1 = client.get("/api/v1/study-plans/current", headers=bearer(s_weak, "student")).json()
        assert p1["plan_mode"] == "remediation"
        assert p1["weekly_hour_cap"] == 8
        assert p1["adherence_rate"] == 0.0
        active_w1 = [i for i in p1["items"] if not i["is_deferred"]]
        deferred_w1 = [i for i in p1["items"] if i["is_deferred"]]
        assert [i["topic"]["name"] for i in active_w1] == ["Kimya 1", "Fizik 1", "Mat 1"]
        assert [i["topic"]["name"] for i in deferred_w1] == ["Kimya 2"]
        # Deferred item keeps default steps while active items got AI steps.
        assert active_w1[0]["steps"][0]["text"].startswith("AI tekrar:")
        assert "3 saatlik planın ilk bölümü" in deferred_w1[0]["steps"][0]["text"]

        # Verify strong student's maintenance plan: lowest 2 (Kimya 2, Fizik 1) + oldest (Kimya 1).
        ps = client.get("/api/v1/study-plans/current", headers=bearer(s_strong, "student")).json()
        assert ps["status"] == "no_weak_topics"
        assert ps["plan_mode"] == "maintenance"
        assert all(i["reason"] == "maintenance" for i in ps["items"])
        assert [i["topic"]["name"] for i in ps["items"]] == ["Kimya 2", "Fizik 1", "Kimya 1"]
        assert sum(i["hours"] for i in ps["items"]) == 3

        # 2. Student marks 1 of 6 active steps done (16.67% adherence); another student gets 404.
        first_step_id = active_w1[0]["steps"][0]["id"]
        assert (
            client.patch(
                f"/api/v1/study-plans/steps/{first_step_id}",
                headers=bearer(s_strong, "student"),
                json={"completed": True},
            ).status_code
            == 404
        )
        r_done = client.patch(
            f"/api/v1/study-plans/steps/{first_step_id}",
            headers=bearer(s_weak, "student"),
            json={"completed": True},
        )
        assert r_done.status_code == 200
        assert r_done.json()["completed_at"] is not None

        # Mark all steps of K1 and F1 done? No — keep M1 unfinished and K1 partially done
        # so adherence stays < 50% (2/6 = 33.33%) AND K1+F1+M1 stay unfinished.
        second_step_id = active_w1[0]["steps"][1]["id"]
        assert (
            client.patch(
                f"/api/v1/study-plans/steps/{second_step_id}",
                headers=bearer(s_weak, "student"),
                json={"completed": True},
            ).status_code
            == 200
        )
        # Now K1 is finished (2/2), F1 & M1 unfinished (0/2 each) -> 2/6 = 33.33% adherence.
        p1_after = client.get(
            "/api/v1/study-plans/current", headers=bearer(s_weak, "student")
        ).json()
        assert p1_after["adherence_rate"] == 33.33

        # 3. Teacher guidance notes (FR-07 isolation).
        # Wrong subject -> 403.
        assert (
            client.post(
                f"/api/v1/teacher/students/{s_weak}/study-plan-notes",
                headers=bearer(teacher_kim, "teacher"),
                json={
                    "course_id": str(crs_fiz),
                    "week_start": "2026-11-16",
                    "note_text": "Fizik notu",
                },
            ).status_code
            == 403
        )
        # Unassigned student -> 404 (avoid leaking student existence per access-privacy.md).
        assert (
            client.post(
                f"/api/v1/teacher/students/{s_other}/study-plan-notes",
                headers=bearer(teacher_kim, "teacher"),
                json={
                    "course_id": str(crs_kim),
                    "week_start": "2026-11-16",
                    "note_text": "Atanmamış öğrenci",
                },
            ).status_code
            == 404
        )
        # Missing week plan -> 404.
        assert (
            client.post(
                f"/api/v1/teacher/students/{s_weak}/study-plan-notes",
                headers=bearer(teacher_kim, "teacher"),
                json={
                    "course_id": str(crs_kim),
                    "week_start": "2026-10-05",
                    "note_text": "Eski hafta",
                },
            ).status_code
            == 404
        )
        # Topic from another course -> 404.
        assert (
            client.post(
                f"/api/v1/teacher/students/{s_weak}/study-plan-notes",
                headers=bearer(teacher_kim, "teacher"),
                json={
                    "course_id": str(crs_kim),
                    "topic_id": str(t_f1),
                    "week_start": "2026-11-16",
                    "note_text": "Yanlış dersin konusu",
                },
            ).status_code
            == 404
        )
        # Assigned teacher & own subject (+ valid optional topic_id) -> 201 and visible on plan.
        r_note = client.post(
            f"/api/v1/teacher/students/{s_weak}/study-plan-notes",
            headers=bearer(teacher_kim, "teacher"),
            json={
                "course_id": str(crs_kim),
                "topic_id": str(t_k1),
                "week_start": "2026-11-16",
                "note_text": "Kimya 1 sorularına öncelik verelim.",
            },
        )
        assert r_note.status_code == 201
        note_body = r_note.json()
        assert note_body["teacher_name"] == "Ayşe Yılmaz"
        assert note_body["course_id"] == str(crs_kim)
        assert note_body["topic_id"] == str(t_k1)
        p1_with_note = client.get(
            "/api/v1/study-plans/current", headers=bearer(s_weak, "student")
        ).json()
        assert len(p1_with_note["notes"]) == 1
        assert p1_with_note["notes"][0]["note_text"] == "Kimya 1 sorularına öncelik verelim."
        assert p1_with_note["notes"][0]["topic_id"] == str(t_k1)

        # 4. Run Week 2: unfinished topics from Week 1 (Fizik 1, Mat 1) jump ahead of Kimya 1.
        monkeypatch.setattr(planner_service, "_utcnow", lambda: w2)
        _run(planner_service.run_weekly_planning(gateway=None, now=w2))
        p2 = client.get("/api/v1/study-plans/current", headers=bearer(s_weak, "student")).json()
        assert p2["weekly_hour_cap"] == 8  # only 1 low week so far
        assert p2["items"][0]["topic"]["name"] == "Fizik 1"
        assert p2["items"][1]["topic"]["name"] == "Mat 1"

        # Leave Week 2 at 0% adherence (<50% for 2 consecutive weeks) -> Week 3 adapts!
        monkeypatch.setattr(planner_service, "_utcnow", lambda: w3)
        _run(planner_service.run_weekly_planning(gateway=None, now=w3))
        p3 = client.get("/api/v1/study-plans/current", headers=bearer(s_weak, "student")).json()
        assert p3["weekly_hour_cap"] == 6  # reduced by 2h after 2 consecutive <50% weeks!
        assert "15 dakikalık" in p3["items"][0]["steps"][0]["text"]

        # 5. History endpoint (GET /api/v1/study-plans) newest-first + cursor pagination.
        hist_page1 = client.get("/api/v1/study-plans?limit=2", headers=bearer(s_weak, "student"))
        assert hist_page1.status_code == 200
        h1 = hist_page1.json()
        assert [p["week_start"] for p in h1["items"]] == ["2026-11-30", "2026-11-23"]
        assert h1["next_cursor"] == "2026-11-23"

        hist_page2 = client.get(
            f"/api/v1/study-plans?limit=2&cursor={h1['next_cursor']}",
            headers=bearer(s_weak, "student"),
        )
        assert hist_page2.status_code == 200
        h2 = hist_page2.json()
        assert [p["week_start"] for p in h2["items"]] == ["2026-11-16"]
        assert h2["next_cursor"] is None
        assert h2["items"][0]["adherence_rate"] == 33.33
        assert len(h2["items"][0]["notes"]) == 1

        # Invalid cursor -> 422.
        assert (
            client.get(
                "/api/v1/study-plans?cursor=not-a-date", headers=bearer(s_weak, "student")
            ).status_code
            == 422
        )


def test_v2_regressions_rerun_delayed_ai_two_hour_cap_and_nonconsecutive_weeks(
    app_database, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression coverage for:
    1. Same-week plan regeneration preserves teacher notes and completed steps.
    2. Delayed Phase 2 AI step upgrade preserves student progress made after Phase 1.
    3. A 2-hour weekly cap never produces more than 2 active hours even with a 4h topic.
    4. Nonconsecutive low-adherence weeks (with a missing week in between) do not reduce cap.
    """
    sub_id, cls_id, crs_id, unit_id = _uid(501), _uid(502), _uid(503), _uid(504)
    t1, t2, assess_id = _uid(511), _uid(512), _uid(521)
    student_id, teacher_id = _uid(531), _uid(532)

    async def seed():
        async with session_factory()() as session:
            session.add_all(
                [
                    Subject(id=sub_id, name="Kimya"),
                    SchoolClass(
                        id=cls_id,
                        portal_class_id="10-A",
                        name="10-A",
                        grade_level=10,
                        section="A",
                    ),
                ]
            )
            await session.flush()
            session.add(
                Course(
                    id=crs_id,
                    portal_course_id="KIM10",
                    name="Kimya 10",
                    subject_id=sub_id,
                    grade_level=10,
                )
            )
            await session.flush()
            session.add(
                Unit(id=unit_id, portal_unit_id="KU1", course_id=crs_id, position=1, name="KU")
            )
            await session.flush()
            session.add_all(
                [
                    Topic(id=t1, portal_topic_id="K1", unit_id=unit_id, position=1, name="Mol"),
                    Topic(id=t2, portal_topic_id="K2", unit_id=unit_id, position=2, name="Gazlar"),
                ]
            )
            session.add_all(
                [
                    User(
                        id=student_id,
                        portal_id="OGR-REG-1",
                        role="student",
                        first_name="Deniz",
                        last_name="Kaya",
                        class_id=cls_id,
                        weekly_hour_cap=10,
                    ),
                    User(
                        id=teacher_id,
                        portal_id="OGT-REG-1",
                        role="teacher",
                        first_name="Ayşe",
                        last_name="Yılmaz",
                        subject_id=sub_id,
                    ),
                ]
            )
            await session.flush()
            session.add(
                StudentTeacher(student_id=student_id, course_id=crs_id, teacher_id=teacher_id)
            )
            session.add(
                Assessment(
                    id=assess_id,
                    portal_assessment_id="AREG",
                    course_id=crs_id,
                    class_id=cls_id,
                    teacher_id=teacher_id,
                    title="Sınav",
                    type="exam",
                    date=date(2026, 10, 15),
                )
            )
            await session.flush()
            session.add_all(
                [
                    AssessmentTopic(assessment_id=assess_id, topic_id=t1, max_points=100),
                    AssessmentTopic(assessment_id=assess_id, topic_id=t2, max_points=100),
                ]
            )
            await session.flush()
            # K1 = 20% (4h weak), K2 = 45% (2h weak).
            session.add_all(
                [
                    Grade(assessment_id=assess_id, topic_id=t1, student_id=student_id, points=20),
                    Grade(assessment_id=assess_id, topic_id=t2, student_id=student_id, points=45),
                ]
            )
            await session.commit()

    _run(seed())

    w1 = datetime(2026, 11, 2, 6, 5, tzinfo=ISTANBUL)
    w3 = datetime(2026, 11, 16, 6, 5, tzinfo=ISTANBUL)
    w4 = datetime(2026, 11, 23, 6, 5, tzinfo=ISTANBUL)

    # 1 & 2. Delayed Phase 2 AI upgrades step text WITHOUT erasing progress completed mid-flight.
    class ProgressMidFlightGateway:
        async def complete(self, sid, purpose, messages, deadline, job_id):
            del purpose, deadline, job_id
            # Simulate the student checking off the first Phase 1 step while AI is still running.
            async with session_factory()() as session:
                plan = await planner_service.get_current_study_plan(
                    session, sid, week_start=date(2026, 11, 2)
                )
                assert plan is not None
                first_step_id = plan["items"][0]["steps"][0]["id"]
                await planner_service.update_study_plan_step(
                    session, sid, first_step_id, completed=True
                )
            user_payload = json.loads(messages[1]["content"])
            reply = {
                item["topic_id"]: [
                    {
                        "kind": "review_topic",
                        "text": f"AI tekrar: {item['topic_name']} konusunu özetle.",
                    },
                    {
                        "kind": "practice_questions",
                        "text": f"AI alıştırma: {item['topic_name']} için test çöz.",
                    },
                ]
                for item in user_payload["weak_topics"]
            }
            return Answer(
                text=json.dumps(reply, ensure_ascii=False),
                provider="evren",
                model="deepseek",
                prompt_tokens=100,
                completion_tokens=40,
            )

    monkeypatch.setattr(planner_service, "_utcnow", lambda: w1)
    _run(planner_service.run_weekly_planning(gateway=ProgressMidFlightGateway(), now=w1))

    with TestClient(app) as client:
        p1 = client.get("/api/v1/study-plans/current", headers=bearer(student_id, "student")).json()
        step0 = p1["items"][0]["steps"][0]
        assert step0["text"].startswith("AI tekrar:")
        assert step0["completed_at"] is not None
        saved_step_id = step0["id"]
        saved_completed_at = step0["completed_at"]

        # Add a teacher note on Week 1, then regenerate Week 1 -> both note & progress survive!
        r_note = client.post(
            f"/api/v1/teacher/students/{student_id}/study-plan-notes",
            headers=bearer(teacher_id, "teacher"),
            json={
                "course_id": str(crs_id),
                "week_start": "2026-11-02",
                "note_text": "Mol konusundaki soruları tekrar edelim.",
            },
        )
        assert r_note.status_code == 201

        _run(planner_service.run_weekly_planning(gateway=None, now=w1))
        p1_rerun = client.get(
            "/api/v1/study-plans/current", headers=bearer(student_id, "student")
        ).json()
        assert p1_rerun["items"][0]["steps"][0]["id"] == saved_step_id
        assert p1_rerun["items"][0]["steps"][0]["completed_at"] == saved_completed_at
        assert len(p1_rerun["notes"]) == 1
        assert p1_rerun["notes"][0]["note_text"] == "Mol konusundaki soruları tekrar edelim."

        # 4. Nonconsecutive low-adherence weeks (Week 1 = 25%, Week 2 skipped, Week 3 = 0%)
        # must NOT reduce Week 4's cap or switch to compact steps.
        monkeypatch.setattr(planner_service, "_utcnow", lambda: w3)
        _run(planner_service.run_weekly_planning(gateway=None, now=w3))
        monkeypatch.setattr(planner_service, "_utcnow", lambda: w4)
        _run(planner_service.run_weekly_planning(gateway=None, now=w4))
        p4 = client.get("/api/v1/study-plans/current", headers=bearer(student_id, "student")).json()
        assert p4["weekly_hour_cap"] == 10
        assert "15 dakikalık" not in p4["items"][0]["steps"][0]["text"]

        # 3. A 2-hour weekly cap never produces more than 2 active hours even for a 4h topic.
        assert (
            client.put(
                "/api/v1/me/study-preferences",
                headers=bearer(student_id, "student"),
                json={"weekly_hour_cap": 2},
            ).status_code
            == 200
        )
        _run(planner_service.run_weekly_planning(gateway=None, now=w4))
        p4_cap2 = client.get(
            "/api/v1/study-plans/current", headers=bearer(student_id, "student")
        ).json()
        active_cap2 = [i for i in p4_cap2["items"] if not i["is_deferred"]]
        assert sum(i["hours"] for i in active_cap2) == 2
        assert len(active_cap2) == 1
        assert active_cap2[0]["hours"] == 2
        assert all(i["is_deferred"] for i in p4_cap2["items"][1:])

        # 5. Concurrent step completion during same-week regeneration never loses progress.
        monkeypatch.setattr(planner_service, "_utcnow", lambda: w1)
        p1_before = client.get(
            "/api/v1/study-plans/current", headers=bearer(student_id, "student")
        ).json()
        # Step 0 is already completed (1/4 = 25%). Mark step 1 concurrently while regenerating w1.
        second_step_id = uuid.UUID(p1_before["items"][0]["steps"][1]["id"])

        async def run_concurrent_regen_and_patch():
            orig_factory = planner_service.session_factory()
            entered_regen_read = asyncio.Event()
            release_regen = asyncio.Event()
            first_session = {"used": False}

            class PausingSession:
                def __init__(self, inner):
                    self._inner = inner

                async def __aenter__(self):
                    self._s = await self._inner.__aenter__()
                    return self

                async def __aexit__(self, *exc):
                    return await self._inner.__aexit__(*exc)

                async def execute(self, *args, **kwargs):
                    res = await self._s.execute(*args, **kwargs)
                    if not first_session["used"]:
                        first_session["used"] = True
                        entered_regen_read.set()
                        await release_regen.wait()
                    return res

                def __getattr__(self, name):
                    return getattr(self._s, name)

            async def student_patch():
                await entered_regen_read.wait()
                # Start PATCH while regeneration holds the StudyPlan row lock.
                async with orig_factory() as patch_session:
                    patch_task = asyncio.create_task(
                        planner_service.update_study_plan_step(
                            patch_session, student_id, second_step_id, completed=True
                        )
                    )
                    # Yield so patch_task reaches the FOR UPDATE wait before releasing regen.
                    await asyncio.sleep(0.15)
                    release_regen.set()
                    return await patch_task

            async def regen():
                monkeypatch.setattr(
                    planner_service,
                    "session_factory",
                    lambda: lambda: PausingSession(orig_factory()),
                )
                try:
                    return await planner_service._save_phase1_plan(
                        student_id,
                        date(2026, 11, 2),
                        None,
                        has_grades=True,
                        items=planner_service.build_planned_items(
                            await _load_student_stats(orig_factory, student_id)
                        ),
                    )
                finally:
                    monkeypatch.setattr(planner_service, "session_factory", session_factory)

            _, patched = await asyncio.gather(regen(), student_patch())
            return patched

        async def _load_student_stats(factory, sid):
            async with factory() as s:
                return (await planner_service._load_topic_stats(s))[sid]

        patched_step = _run(run_concurrent_regen_and_patch())
        assert patched_step is not None
        assert patched_step["completed_at"] is not None

        p1_after_race = client.get(
            "/api/v1/study-plans/current", headers=bearer(student_id, "student")
        ).json()
        assert p1_after_race["adherence_rate"] == 50.0
        assert p1_after_race["items"][0]["steps"][0]["completed_at"] is not None
        assert p1_after_race["items"][0]["steps"][1]["completed_at"] is not None

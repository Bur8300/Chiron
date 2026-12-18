"""PostgreSQL & worker integration tests for the weekly study planner (WBS-6.3, PLN-01..PLN-14)."""

import asyncio
import json
import uuid
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from redis.asyncio import Redis
from sqlalchemy import select

from app.ai.gateway.core import Answer
from app.ai.gateway.errors import AiUnavailable, TokenLimitReached
from app.db.models import (
    Assessment,
    AssessmentTopic,
    Course,
    Grade,
    Job,
    SchoolClass,
    StudyPlan,
    Subject,
    Topic,
    Unit,
    User,
)
from app.db.session import session_factory
from app.main import app
from app.services.auth.sessions import create_access_token
from app.services.planner import service as planner_service
from app.services.planner.rules import current_week_start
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

    # Verify global counts match portal-data.md §7.2 (21 ready, 9 no_weak_topics, 36 + 6 items).
    async def check_counts():
        async with session_factory()() as session:
            plans = list(
                await session.scalars(select(StudyPlan).where(StudyPlan.week_start == MONDAY_DATE))
            )
            return plans

    plans = _run(check_counts())
    assert len(plans) == 30
    assert sum(1 for p in plans if p.status == "ready") == 21
    assert sum(1 for p in plans if p.status == "no_weak_topics") == 9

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

        # PLN-03: Nisa (OGR-1007) has 60.0% in KIM10-U1-T4 -> NOT weak.
        nisa = client.get(
            "/api/v1/study-plans/current", headers=bearer(ids["OGR-1007"], "student")
        ).json()
        assert "Kimyasal Tepkimelerde Hesaplamalar" not in {
            i["topic"]["name"] for i in nisa["items"]
        }

        # PLN-04: Arda (OGR-1027) has 70.0% vs 87.5% with only 4 graded students -> NOT weak.
        arda = client.get(
            "/api/v1/study-plans/current", headers=bearer(ids["OGR-1027"], "student")
        ).json()
        assert "Homojen ve Heterojen Karışımlar" not in {i["topic"]["name"] for i in arda["items"]}

        # PLN-05: OGR-1012 (absent from FIZ10-10A-KS1) & OGR-1013 (no grade in KIM10-U2-T1).
        s1013 = client.get(
            "/api/v1/study-plans/current", headers=bearer(ids["OGR-1013"], "student")
        ).json()
        assert "Homojen ve Heterojen Karışımlar" not in {i["topic"]["name"] for i in s1013["items"]}

        # PLN-06: Alp (OGR-1011) -> no_weak_topics, items=[].
        alp = client.get(
            "/api/v1/study-plans/current", headers=bearer(ids["OGR-1011"], "student")
        ).json()
        assert alp["status"] == "no_weak_topics"
        assert alp["items"] == []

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

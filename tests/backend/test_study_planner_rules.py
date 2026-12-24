"""Unit and router tests for the weekly study planner (WBS-6.3, FR-27 to FR-31, UC-08, UC-12)."""

import json
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.ai.gateway.core import Answer
from app.ai.gateway.errors import AiUnavailable, TokenLimitReached
from app.api import deps
from app.db.models import User
from app.main import app
from app.services.planner import rules, service, steps_ai

ISTANBUL = ZoneInfo("Europe/Istanbul")


def _uid(n: int) -> uuid.UUID:
    return uuid.UUID(int=n)


def _user(role: str, user_id: int = 1) -> User:
    return User(
        id=_uid(user_id),
        portal_id=f"USR-{user_id}",
        role=role,
        first_name="Elif",
        last_name="Aksoy",
    )


def _stat(
    *,
    student_id: int = 1,
    course_id: int = 10,
    course_name: str = "Kimya 10",
    topic_id: int = 100,
    portal_topic_id: str = "KIM10-U1-T1",
    topic_name: str = "Mol Kavramı",
    success_rate: str = "45.00",
    graded_students: int = 15,
    class_average: str | None = "75.00",
) -> rules.TopicStat:
    return rules.TopicStat(
        student_id=_uid(student_id),
        course_id=_uid(course_id),
        course_name=course_name,
        topic_id=_uid(topic_id),
        portal_topic_id=portal_topic_id,
        topic_name=topic_name,
        success_rate=Decimal(success_rate),
        graded_students=graded_students,
        class_average=Decimal(class_average) if class_average is not None else None,
    )


def test_current_week_start_and_monday_0600_istanbul() -> None:
    # 2026-11-15 20:59:59Z is Sunday 23:59:59+03:00 -> still week of Monday 2026-11-09.
    sunday_late = datetime(2026, 11, 15, 20, 59, 59, tzinfo=UTC)
    assert rules.current_week_start(sunday_late) == date(2026, 11, 9)
    assert rules.is_weekly_run_due(sunday_late) is True

    # 2026-11-15 21:00:00Z is Monday 2026-11-16 00:00:00+03:00 -> before 06:00 TR, not due yet.
    monday_midnight = datetime(2026, 11, 15, 21, 0, 0, tzinfo=UTC)
    assert rules.current_week_start(monday_midnight) == date(2026, 11, 16)
    assert rules.is_weekly_run_due(monday_midnight) is False

    # 2026-11-16 05:59:59+03:00 -> still not due; 06:00:00+03:00 -> due.
    assert rules.is_weekly_run_due(datetime(2026, 11, 16, 5, 59, 59, tzinfo=ISTANBUL)) is False
    assert rules.is_weekly_run_due(datetime(2026, 11, 16, 6, 0, 0, tzinfo=ISTANBUL)) is True


def test_classify_weak_topic_hour_bands_and_boundaries() -> None:
    # Four continuous half-open below_threshold bands (study-planner.md §3.2).
    assert rules.classify_weak_topic(_stat(success_rate="0")) == ("below_threshold", 4, None)
    assert rules.classify_weak_topic(_stat(success_rate="29.999")) == ("below_threshold", 4, None)
    assert rules.classify_weak_topic(_stat(success_rate="30.00")) == ("below_threshold", 3, None)
    assert rules.classify_weak_topic(_stat(success_rate="39.999")) == ("below_threshold", 3, None)
    assert rules.classify_weak_topic(_stat(success_rate="40.00")) == ("below_threshold", 2, None)
    assert rules.classify_weak_topic(_stat(success_rate="49.999")) == ("below_threshold", 2, None)
    assert rules.classify_weak_topic(_stat(success_rate="50.00")) == ("below_threshold", 1, None)
    # PLN-03 boundary: 59.99% is weak (1h), 60.00% is not weak.
    assert rules.classify_weak_topic(_stat(success_rate="59.99")) == ("below_threshold", 1, None)
    assert rules.classify_weak_topic(_stat(success_rate="60.00", class_average="70.00")) is None


def test_classify_weak_topic_class_rule_and_precedence() -> None:
    # PLN-04: fewer than 5 graded students -> class rule cannot apply.
    assert (
        rules.classify_weak_topic(
            _stat(success_rate="70.00", graded_students=4, class_average="87.50")
        )
        is None
    )
    # Exact 15.00 gap with 5 graded students -> weak (1h, stores rounded class_average).
    assert rules.classify_weak_topic(
        _stat(success_rate="70.00", graded_students=5, class_average="85.00")
    ) == ("below_class_average", 1, Decimal("85.00"))
    # 14.99 gap -> not weak.
    assert (
        rules.classify_weak_topic(
            _stat(success_rate="70.01", graded_students=5, class_average="85.00")
        )
        is None
    )
    # No class_average (class_id IS NULL) -> class rule cannot apply.
    assert (
        rules.classify_weak_topic(
            _stat(success_rate="70.00", graded_students=0, class_average=None)
        )
        is None
    )
    # PLN-14 precedence: satisfies BOTH < 60% and >= 15 below class avg -> below_threshold,
    # full severity hours (3h), and class_average MUST be None.
    assert rules.classify_weak_topic(
        _stat(success_rate="35.00", graded_students=15, class_average="88.50")
    ) == ("below_threshold", 3, None)


def test_build_planned_items_sorts_deterministically_and_attaches_default_steps() -> None:
    stats = [
        _stat(
            topic_id=1,
            portal_topic_id="KIM10-U1-T1",
            topic_name="Kanunlar",
            success_rate="70.00",
            class_average="88.50",
        ),
        _stat(
            topic_id=2,
            portal_topic_id="KIM10-U1-T4",
            topic_name="Hesaplamalar",
            success_rate="56.00",
            class_average="75.00",
        ),
        _stat(
            topic_id=3,
            portal_topic_id="KIM10-U1-T2",
            topic_name="Mol Kavramı",
            success_rate="45.00",
            class_average="75.00",
        ),
        _stat(
            topic_id=4,
            portal_topic_id="MAT10-U1-T2",
            topic_name="Olasılık",
            success_rate="26.6666",
            class_average="69.60",
        ),
        _stat(
            topic_id=5,
            portal_topic_id="KIM10-U1-T3",
            topic_name="Bağlar",
            success_rate="56.00",
            class_average="75.00",
        ),
        _stat(
            topic_id=6,
            portal_topic_id="FIZ10-U1-T1",
            topic_name="Güçlü Konu",
            success_rate="92.00",
            class_average="80.00",
        ),
    ]
    items = rules.build_planned_items(stats)
    assert [(i.position, i.portal_topic_id, i.reason, i.hours, i.success_rate) for i in items] == [
        (1, "MAT10-U1-T2", "below_threshold", 4, Decimal("26.67")),
        (2, "KIM10-U1-T2", "below_threshold", 2, Decimal("45.00")),
        (3, "KIM10-U1-T3", "below_threshold", 1, Decimal("56.00")),
        (4, "KIM10-U1-T4", "below_threshold", 1, Decimal("56.00")),
        (5, "KIM10-U1-T1", "below_class_average", 1, Decimal("70.00")),
    ]
    assert items[4].class_average == Decimal("88.50")
    assert items[0].class_average is None
    assert [s.kind for s in items[0].steps] == ["review_topic", "practice_questions"]
    assert "Olasılık" in items[0].steps[0].text
    assert "4 saatlik" in items[0].steps[0].text


def test_ai_prompt_omits_personal_data_and_validates_output() -> None:
    items = rules.build_planned_items(
        [
            _stat(
                topic_id=101,
                portal_topic_id="KIM10-U1-T2",
                topic_name="Mol Kavramı",
                success_rate="45.00",
                class_average="75.00",
            ),
            _stat(
                topic_id=102,
                portal_topic_id="KIM10-U1-T1",
                topic_name="Kimyanın Temel Kanunları",
                success_rate="70.00",
                class_average="88.50",
            ),
        ]
    )
    messages = steps_ai.build_steps_messages(items)
    joined = "\n".join(m["content"] for m in messages)
    assert "Elif" not in joined
    assert "OGR-" not in joined
    assert str(_uid(101)) in joined
    assert "88.5" in joined  # below_class_average includes class_average
    assert "75.0" not in joined  # below_threshold omits class_average

    # Valid JSON wrapped in markdown fences parses cleanly.
    valid_payload = json.dumps(
        {
            str(_uid(101)): [
                {"kind": "review_topic", "text": "Mol Kavramı özetini ve örneklerini tekrar et."},
                {"kind": "practice_questions", "text": "Mol hesaplamalarından 10 soru çöz."},
            ],
            str(_uid(102)): [
                {"kind": "review_topic", "text": "Temel kanunların tanımlarını gözden geçir."},
                {"kind": "practice_questions", "text": "Sabit oranlar kanunu için kısa sınav çöz."},
            ],
        }
    )
    parsed = steps_ai.parse_ai_steps(f"```json\n{valid_payload}\n```", items)
    assert parsed is not None
    assert parsed[_uid(101)][0].kind == "review_topic"
    assert parsed[_uid(101)][1].position == 2

    # Invalid outputs return None so Phase 1 default steps are kept.
    assert steps_ai.parse_ai_steps("not json", items) is None
    assert steps_ai.parse_ai_steps("[]", items) is None
    # Missing topic_id
    assert steps_ai.parse_ai_steps(json.dumps({str(_uid(101)): []}), items) is None
    # Wrong step kind / empty / too long / control character
    for bad_steps in (
        [{"kind": "review_topic", "text": "Tek adım."}],
        [
            {"kind": "unknown", "text": "A"},
            {"kind": "practice_questions", "text": "B"},
        ],
        [
            {"kind": "review_topic", "text": "   "},
            {"kind": "practice_questions", "text": "B"},
        ],
        [
            {"kind": "review_topic", "text": "x" * 241},
            {"kind": "practice_questions", "text": "B"},
        ],
        [
            {"kind": "review_topic", "text": "satır\x00bozuk"},
            {"kind": "practice_questions", "text": "B"},
        ],
        # Non-Turkish (English or non-Latin) steps must be rejected (study-planner.md §4.1).
        [
            {"kind": "review_topic", "text": "Read the textbook."},
            {"kind": "practice_questions", "text": "Solve ten practice questions."},
        ],
        [
            {"kind": "review_topic", "text": "Книга по химии"},
            {"kind": "practice_questions", "text": "Решите десять задач"},
        ],
    ):
        payload = json.dumps({str(_uid(101)): bad_steps, str(_uid(102)): bad_steps})
        assert steps_ai.parse_ai_steps(payload, items) is None

    # Valid Turkish without diacritics still passes.
    ascii_tr = json.dumps(
        {
            str(_uid(101)): [
                {"kind": "review_topic", "text": "Mol kavramini tekrar et."},
                {"kind": "practice_questions", "text": "Ornek soru ve test coz."},
            ],
            str(_uid(102)): [
                {"kind": "review_topic", "text": "Temel kanunlari notlardan oku."},
                {"kind": "practice_questions", "text": "Kisa sinav icin pratik yap."},
            ],
        }
    )
    assert steps_ai.parse_ai_steps(ascii_tr, items) is not None

    # Valid Turkish STEM steps using math/Greek symbols and circumflex vowels pass.
    stem_tr = json.dumps(
        {
            str(_uid(101)): [
                {
                    "kind": "review_topic",
                    "text": "Diskriminant (Δ = b² - 4ac) ve köklerin doğasını tekrar et.",
                },
                {
                    "kind": "practice_questions",
                    "text": "Δ ≥ 0 durumları için 10 soru çöz ve hâl değişimi grafiğine bak.",
                },
            ],
            str(_uid(102)): [
                {
                    "kind": "review_topic",
                    "text": "Kayıp güç P = I²·R ve direnç (Ω) ilişkilerini özetle.",
                },
                {
                    "kind": "practice_questions",
                    "text": "Seri-paralel devrelerde π ve √2 içeren örnek soruları çöz.",
                },
            ],
        },
        ensure_ascii=False,
    )
    assert steps_ai.parse_ai_steps(stem_tr, items) is not None


@pytest.mark.anyio
async def test_generate_ai_steps_falls_back_on_gateway_errors() -> None:
    items = rules.build_planned_items([_stat(topic_id=101, success_rate="45.00")])

    class FailingGateway:
        def __init__(self, exc: Exception) -> None:
            self._exc = exc

        async def complete(self, *args, **kwargs):
            raise self._exc

    class GoodGateway:
        async def complete(self, *args, **kwargs):
            return Answer(
                text=json.dumps(
                    {
                        str(_uid(101)): [
                            {"kind": "review_topic", "text": "Mol Kavramı notlarını oku."},
                            {"kind": "practice_questions", "text": "Mol sorularını çöz."},
                        ]
                    }
                ),
                provider="evren",
                model="deepseek",
                prompt_tokens=100,
                completion_tokens=40,
            )

    assert (
        await steps_ai.generate_ai_steps(
            FailingGateway(TokenLimitReached(datetime(2026, 12, 1, 0, 0, tzinfo=UTC))),
            _uid(1),
            items,
            job_id=_uid(9),
        )
        is None
    )
    assert (
        await steps_ai.generate_ai_steps(
            FailingGateway(AiUnavailable("down")), _uid(1), items, job_id=_uid(9)
        )
        is None
    )
    res = await steps_ai.generate_ai_steps(GoodGateway(), _uid(1), items, job_id=_uid(9))
    assert res is not None
    assert res[_uid(101)][0].text == "Mol Kavramı notlarını oku."


def test_study_plan_route_auth_roles_404_and_200(monkeypatch: pytest.MonkeyPatch) -> None:
    async def dummy_session():
        yield None

    # 401 when unauthenticated.
    app.dependency_overrides[deps.get_session] = dummy_session
    try:
        with TestClient(app) as client:
            r401 = client.get("/api/v1/study-plans/current")
            assert r401.status_code == 401
            assert r401.json()["code"] == "unauthorized"
    finally:
        app.dependency_overrides.clear()

    # PLN-12: 403 for teacher and administrator.
    for role in ("teacher", "administrator"):

        async def staff_user(r: str = role) -> User:
            return _user(r, 2)

        app.dependency_overrides[deps.get_current_user] = staff_user
        app.dependency_overrides[deps.get_session] = dummy_session
        try:
            with TestClient(app) as client:
                r403 = client.get("/api/v1/study-plans/current")
                assert r403.status_code == 403
                assert r403.json()["code"] == "forbidden"
        finally:
            app.dependency_overrides.clear()

    # PLN-13: 404 plan_not_created, then 200 serialized plan.
    sample_plan = {
        "week_start": date(2026, 11, 16),
        "status": "ready",
        "items": [
            {
                "topic": {"id": _uid(101), "name": "Mol Kavramı"},
                "course_id": _uid(10),
                "reason": "below_threshold",
                "success_rate": 45.0,
                "class_average": None,
                "hours": 2,
                "steps": [
                    {"kind": "review_topic", "text": "Mol Kavramı tekrar et."},
                    {"kind": "practice_questions", "text": "Kısa sınav çöz."},
                ],
            }
        ],
        "grades_read_at": datetime(2026, 11, 16, 3, 0, tzinfo=UTC),
        "created_at": datetime(2026, 11, 16, 3, 1, tzinfo=UTC),
    }
    state = {"plan": None}

    async def fake_get_current(session, student_id, *, week_start=None):
        return state["plan"]

    monkeypatch.setattr(service, "get_current_study_plan", fake_get_current)

    async def student_user() -> User:
        return _user("student", 1)

    app.dependency_overrides[deps.get_current_user] = student_user
    app.dependency_overrides[deps.get_session] = dummy_session
    try:
        with TestClient(app) as client:
            r404 = client.get("/api/v1/study-plans/current")
            assert r404.status_code == 404
            assert r404.json()["code"] == "plan_not_created"

            state["plan"] = sample_plan
            r200 = client.get("/api/v1/study-plans/current")
            assert r200.status_code == 200
            body = r200.json()
            assert body["week_start"] == "2026-11-16"
            assert body["status"] == "ready"
            assert body["plan_mode"] == "remediation"
            assert body["weekly_hour_cap"] == 10
            assert body["grades_read_at"] == "2026-11-16T03:00:00Z"
            assert body["items"][0]["class_average"] is None
            assert body["items"][0]["hours"] == 2
    finally:
        app.dependency_overrides.clear()


def test_prioritize_and_cap_items_balances_subjects_and_defers_overflow() -> None:
    """Subject balance prevents one course from taking the entire weekly hour cap."""
    stats = [
        # Kimya: 3 weak topics (4h, 3h, 2h)
        _stat(
            course_id=10,
            course_name="Kimya 10",
            topic_id=101,
            portal_topic_id="KIM-1",
            topic_name="Kimya 1",
            success_rate="20.00",
        ),
        _stat(
            course_id=10,
            course_name="Kimya 10",
            topic_id=102,
            portal_topic_id="KIM-2",
            topic_name="Kimya 2",
            success_rate="35.00",
        ),
        _stat(
            course_id=10,
            course_name="Kimya 10",
            topic_id=103,
            portal_topic_id="KIM-3",
            topic_name="Kimya 3",
            success_rate="45.00",
        ),
        # Fizik: 2 weak topics (3h, 1h)
        _stat(
            course_id=20,
            course_name="Fizik 10",
            topic_id=201,
            portal_topic_id="FIZ-1",
            topic_name="Fizik 1",
            success_rate="32.00",
        ),
        _stat(
            course_id=20,
            course_name="Fizik 10",
            topic_id=202,
            portal_topic_id="FIZ-2",
            topic_name="Fizik 2",
            success_rate="55.00",
        ),
        # Matematik: 1 weak topic (2h)
        _stat(
            course_id=30,
            course_name="Matematik 10",
            topic_id=301,
            portal_topic_id="MAT-1",
            topic_name="Mat 1",
            success_rate="42.00",
        ),
    ]
    weak = rules.build_planned_items(stats)
    capped = rules.prioritize_and_cap_items(weak, weekly_hour_cap=10)

    active = [i for i in capped if not i.is_deferred]
    deferred = [i for i in capped if i.is_deferred]
    assert sum(i.hours for i in active) <= 10
    # Round 1 picks one topic from each of the 3 weak courses (4+3+2=9h), then Fizik 1h fits (10h).
    assert [i.portal_topic_id for i in active] == ["KIM-1", "FIZ-1", "MAT-1", "FIZ-2"]
    assert [i.portal_topic_id for i in deferred] == ["KIM-2", "KIM-3"]
    assert [i.position for i in capped] == [1, 2, 3, 4, 5, 6]
    # Priority ranks reflect pure round-robin priority (KIM-2 was rank 4 before deferring for size).
    assert {i.portal_topic_id: i.priority_rank for i in capped} == {
        "KIM-1": 1,
        "FIZ-1": 2,
        "MAT-1": 3,
        "KIM-2": 4,
        "FIZ-2": 5,
        "KIM-3": 6,
    }

    # Tiny cap (2h) keeps #1 most urgent topic active capped at 2h (never exceeding the 2h cap).
    tiny = rules.prioritize_and_cap_items(weak, weekly_hour_cap=2)
    tiny_active = [i for i in tiny if not i.is_deferred]
    assert [i.portal_topic_id for i in tiny_active] == ["KIM-1"]
    assert tiny_active[0].hours == 2
    assert sum(i.hours for i in tiny_active) <= 2
    assert "2 saatlik" in tiny_active[0].steps[0].text
    assert all(i.is_deferred for i in tiny[1:])

    # Unfinished prior-week weak topic is boosted to #1 priority.
    boosted = rules.prioritize_and_cap_items(
        weak, weekly_hour_cap=10, unfinished_topic_ids={_uid(301)}, compact=True
    )
    assert boosted[0].portal_topic_id == "MAT-1"
    assert boosted[0].priority_rank == 1
    assert "15 dakikalık" in boosted[0].steps[0].text


def test_build_maintenance_items_picks_two_lowest_and_oldest_assessed() -> None:
    stats = [
        rules.TopicStat(
            student_id=_uid(1),
            course_id=_uid(10),
            course_name="Kimya 10",
            topic_id=_uid(101),
            portal_topic_id="KIM-1",
            topic_name="Kanunlar",
            success_rate=Decimal("95.00"),
            graded_students=10,
            class_average=Decimal("85.00"),
            last_assessed_at=date(2026, 10, 1),  # oldest!
        ),
        rules.TopicStat(
            student_id=_uid(1),
            course_id=_uid(10),
            course_name="Kimya 10",
            topic_id=_uid(102),
            portal_topic_id="KIM-2",
            topic_name="Mol",
            success_rate=Decimal("78.00"),  # lowest #1
            graded_students=10,
            class_average=Decimal("80.00"),
            last_assessed_at=date(2026, 11, 10),
        ),
        rules.TopicStat(
            student_id=_uid(1),
            course_id=_uid(20),
            course_name="Fizik 10",
            topic_id=_uid(201),
            portal_topic_id="FIZ-1",
            topic_name="Elektrik",
            success_rate=Decimal("82.00"),  # lowest #2
            graded_students=10,
            class_average=Decimal("80.00"),
            last_assessed_at=date(2026, 11, 12),
        ),
        rules.TopicStat(
            student_id=_uid(1),
            course_id=_uid(30),
            course_name="Matematik 10",
            topic_id=_uid(301),
            portal_topic_id="MAT-1",
            topic_name="Olasılık",
            success_rate=Decimal("90.00"),
            graded_students=10,
            class_average=Decimal("82.00"),
            last_assessed_at=date(2026, 11, 5),
        ),
    ]
    items = rules.build_maintenance_items(stats, weekly_hour_cap=10)
    assert [(i.portal_topic_id, i.hours, i.maintenance_kind) for i in items] == [
        ("KIM-2", 1, "reinforcement"),
        ("FIZ-1", 1, "reinforcement"),
        ("KIM-1", 1, "spaced_repetition"),
    ]
    assert all(
        i.reason == "maintenance" and i.class_average is None and not i.is_deferred for i in items
    )
    assert "zor seviye" in items[0].steps[1].text
    assert "aralıklı tekrar" in items[2].steps[0].text

    # Cap = 2 limits maintenance plan to 2 hours (the 2 lowest topics).
    cap2 = rules.build_maintenance_items(stats, weekly_hour_cap=2)
    assert [i.portal_topic_id for i in cap2] == ["KIM-2", "FIZ-1"]

    # Single graded topic still meets the 2-3 hour maintenance plan requirement (2h).
    single = rules.build_maintenance_items([stats[0]], weekly_hour_cap=10)
    assert len(single) == 1
    assert single[0].hours == 2
    assert "2 saatlik pekiştirme" in single[0].steps[0].text


def test_adherence_rate_and_consecutive_low_adherence_cap() -> None:
    assert rules.compute_adherence_rate(0, 0) is None
    assert rules.compute_adherence_rate(1, 3) == 33.33
    assert rules.compute_adherence_rate(4, 4) == 100.0

    # Two consecutive weeks below 50% -> lighter cap (-2h) and compact steps.
    assert rules.effective_weekly_cap(10, [40.0, 25.0]) == (8, True)
    # Floor at 4h when configured cap >= 4.
    assert rules.effective_weekly_cap(5, [0.0, 10.0]) == (4, True)
    # Respects configured cap when student already chose < 4h.
    assert rules.effective_weekly_cap(3, [0.0, 20.0]) == (3, True)
    # Only one low week -> no reduction.
    assert rules.effective_weekly_cap(10, [40.0, 75.0]) == (10, False)
    assert rules.effective_weekly_cap(10, [30.0]) == (10, False)


def test_ai_messages_for_maintenance_and_compact_modes() -> None:
    maint = rules.build_maintenance_items(
        [
            _stat(topic_id=1, portal_topic_id="T1", topic_name="Mol", success_rate="85.00"),
            _stat(topic_id=2, portal_topic_id="T2", topic_name="Gazlar", success_rate="90.00"),
        ]
    )
    maint_msgs = steps_ai.build_steps_messages(maint, plan_mode="maintenance")
    assert "pekiştirme modu" in maint_msgs[0]["content"]
    maint_body = json.loads(maint_msgs[1]["content"])
    assert maint_body["plan_mode"] == "maintenance"
    assert maint_body["weak_topics"][0]["maintenance_kind"] == "reinforcement"

    weak = rules.build_planned_items([_stat(topic_id=1, success_rate="45.00")])
    compact_msgs = steps_ai.build_steps_messages(weak, compact=True)
    assert "15-20 dakikalık" in compact_msgs[0]["content"]
    assert json.loads(compact_msgs[1]["content"])["compact"] is True


def test_v2_study_plan_routes_auth_validation_and_responses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Router tests for listStudyPlans, updateStudyPlanStep, study-preferences & teacher notes."""
    from pathlib import Path

    import jsonschema
    import yaml

    contract = yaml.safe_load(
        (Path(__file__).resolve().parents[2] / "contracts" / "openapi.yaml").read_text("utf-8")
    )

    def assert_matches_schema(payload: object, schema_name: str) -> None:
        schema = {
            "$ref": f"#/components/schemas/{schema_name}",
            "components": contract["components"],
        }
        jsonschema.validate(instance=payload, schema=schema)

    async def dummy_session():
        yield None

    step_id = _uid(501)
    student_id = _uid(1)
    teacher_id = _uid(7)
    course_id = _uid(10)
    note_id = _uid(901)
    now = datetime(2026, 11, 16, 8, 0, tzinfo=UTC)

    async def fake_list(session, sid, *, limit=20, cursor=None):
        del session, sid, limit, cursor
        return {
            "items": [
                {
                    "week_start": date(2026, 11, 16),
                    "status": "ready",
                    "plan_mode": "remediation",
                    "weekly_hour_cap": 8,
                    "adherence_rate": 50.0,
                    "items": [
                        {
                            "topic": {"id": _uid(101), "name": "Mol Kavramı"},
                            "course_id": course_id,
                            "reason": "below_threshold",
                            "success_rate": 45.0,
                            "class_average": None,
                            "hours": 2,
                            "priority_rank": 1,
                            "is_deferred": False,
                            "steps": [
                                {
                                    "id": step_id,
                                    "kind": "review_topic",
                                    "text": "Mol Kavramı tekrar et.",
                                    "completed_at": now,
                                },
                                {
                                    "id": _uid(502),
                                    "kind": "practice_questions",
                                    "text": "Kısa sınav çöz.",
                                    "completed_at": None,
                                },
                            ],
                        }
                    ],
                    "notes": [
                        {
                            "id": note_id,
                            "teacher_id": teacher_id,
                            "teacher_name": "Ayşe Yılmaz",
                            "course_id": course_id,
                            "week_start": date(2026, 11, 16),
                            "note_text": "Mol konusuna odaklan.",
                            "created_at": now,
                        }
                    ],
                    "grades_read_at": now,
                    "created_at": now,
                }
            ],
            "next_cursor": None,
        }

    async def fake_step(session, sid, st_id, *, completed):
        del session, sid
        if st_id != step_id:
            return None
        return {
            "id": st_id,
            "kind": "review_topic",
            "text": "Mol tekrar et.",
            "completed_at": now if completed else None,
        }

    async def fake_prefs(session, sid, *, weekly_hour_cap):
        del session, sid
        return {"weekly_hour_cap": weekly_hour_cap}

    async def fake_note(session, teacher, sid, *, course_id, topic_id=None, week_start, note_text):
        del session, sid
        return {
            "id": note_id,
            "teacher_id": teacher.id,
            "teacher_name": f"{teacher.first_name} {teacher.last_name}",
            "course_id": course_id,
            "topic_id": topic_id,
            "week_start": week_start,
            "note_text": note_text,
            "created_at": now,
        }

    monkeypatch.setattr(service, "list_study_plans", fake_list)
    monkeypatch.setattr(service, "update_study_plan_step", fake_step)
    monkeypatch.setattr(service, "update_study_preferences", fake_prefs)
    monkeypatch.setattr(service, "create_study_plan_note", fake_note)

    async def student_user() -> User:
        return _user("student", 1)

    async def teacher_user() -> User:
        return _user("teacher", 7)

    # Student endpoints
    app.dependency_overrides[deps.get_current_user] = student_user
    app.dependency_overrides[deps.get_session] = dummy_session
    try:
        with TestClient(app) as client:
            r_list = client.get("/api/v1/study-plans?limit=5")
            assert r_list.status_code == 200
            assert r_list.json()["items"][0]["adherence_rate"] == 50.0
            assert r_list.json()["next_cursor"] is None
            assert_matches_schema(r_list.json(), "StudyPlanPage")

            r_step = client.patch(f"/api/v1/study-plans/steps/{step_id}", json={"completed": True})
            assert r_step.status_code == 200
            assert r_step.json()["completed_at"] is not None
            assert_matches_schema(r_step.json(), "StudyStep")

            r_step_404 = client.patch(
                f"/api/v1/study-plans/steps/{_uid(999)}", json={"completed": True}
            )
            assert r_step_404.status_code == 404

            r_pref = client.put("/api/v1/me/study-preferences", json={"weekly_hour_cap": 14})
            assert r_pref.status_code == 200
            assert r_pref.json() == {"weekly_hour_cap": 14}
            assert_matches_schema(r_pref.json(), "StudyPreferences")

            # Validation bounds: <2 or >25 -> 422.
            assert (
                client.put("/api/v1/me/study-preferences", json={"weekly_hour_cap": 1}).status_code
                == 422
            )
            assert (
                client.put("/api/v1/me/study-preferences", json={"weekly_hour_cap": 26}).status_code
                == 422
            )

            # Student cannot post teacher mentor notes -> 403.
            r_forb = client.post(
                f"/api/v1/teacher/students/{student_id}/study-plan-notes",
                json={
                    "course_id": str(course_id),
                    "week_start": "2026-11-16",
                    "note_text": "Çalışmaya devam.",
                },
            )
            assert r_forb.status_code == 403
    finally:
        app.dependency_overrides.clear()

    # Teacher endpoint
    app.dependency_overrides[deps.get_current_user] = teacher_user
    app.dependency_overrides[deps.get_session] = dummy_session
    try:
        with TestClient(app) as client:
            assert client.get("/api/v1/me/study-preferences").status_code == 403
            assert (
                client.put("/api/v1/me/study-preferences", json={"weekly_hour_cap": 10}).status_code
                == 403
            )
            assert client.get("/api/v1/study-plans").status_code == 403
            assert (
                client.post(
                    f"/api/v1/teacher/students/{student_id}/study-plan-notes",
                    json={
                        "course_id": str(course_id),
                        "week_start": "2026-11-16",
                        "note_text": "   ",
                    },
                ).status_code
                == 422
            )
            r_note = client.post(
                f"/api/v1/teacher/students/{student_id}/study-plan-notes",
                json={
                    "course_id": str(course_id),
                    "topic_id": str(_uid(101)),
                    "week_start": "2026-11-16",
                    "note_text": "Mol konusundaki örnek soruları birlikte inceleyelim.",
                },
            )
            assert r_note.status_code == 201
            body = r_note.json()
            assert body["teacher_id"] == str(teacher_id)
            assert body["course_id"] == str(course_id)
            assert body["topic_id"] == str(_uid(101))
            assert body["week_start"] == "2026-11-16"
            assert_matches_schema(body, "StudyPlanNote")
    finally:
        app.dependency_overrides.clear()


def _steps_json(review_text: str, *, escape: bool = True) -> str:
    """The AI answer for two topics. Only the first topic has `review_text`."""
    text = json.dumps(review_text, ensure_ascii=False) if escape else f'"{review_text}"'
    practice = '{"kind": "practice_questions", "text": "Konu ile ilgili 10 soru çöz."}'
    return (
        f'{{"{_uid(101)}": [{{"kind": "review_topic", "text": {text}}}, {practice}], '
        f'"{_uid(102)}": [{{"kind": "review_topic", "text": "Konuyu tekrar et."}}, {practice}]}}'
    )


def _two_items() -> list[rules.PlannedItem]:
    return rules.build_planned_items(
        [
            _stat(topic_id=101, portal_topic_id="KIM10-U1-T2", success_rate="45.00"),
            _stat(topic_id=102, portal_topic_id="KIM10-U1-T3", success_rate="50.00"),
        ]
    )


@pytest.mark.parametrize(
    "text",
    [
        "1s² 2s² 2p⁶ dizilimini tekrar et.",
        "x⁴ ve x⁵ içeren örnekleri incele.",
        "φ ve ε kavramlarını tekrar et.",
        "Diskriminant (Δ) konusunu tekrar et.",
    ],
)
def test_ai_steps_accept_exponents_and_greek_letters(text: str) -> None:
    parsed = steps_ai.parse_ai_steps(_steps_json(text), _two_items())
    assert parsed is not None
    assert parsed[_uid(101)][0].text == text


@pytest.mark.parametrize(
    "text", [r"Diskriminant ($\Delta$) konusunu tekrar et.", "Привет konusunu çalış."]
)
def test_one_bad_topic_keeps_the_ai_steps_of_the_other_topics(text: str) -> None:
    parsed = steps_ai.parse_ai_steps(_steps_json(text), _two_items())
    assert parsed is not None
    assert set(parsed) == {_uid(102)}


def test_an_unescaped_latex_backslash_is_not_valid_json() -> None:
    raw = _steps_json(r"Diskriminant ($\Delta$) konusunu tekrar et.", escape=False)
    assert steps_ai.parse_ai_steps(raw, _two_items()) is None


def test_the_steps_prompt_forbids_latex() -> None:
    assert "LaTeX" in steps_ai.build_steps_messages(_two_items())[0]["content"]


def test_the_weekly_job_uses_the_shared_portal(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.planner import worker
    from app.services.portal import setup

    portal = object()
    monkeypatch.setattr(setup, "get_portal", lambda: portal)
    assert worker._default_portal() is portal


@pytest.mark.anyio
async def test_the_weekly_job_gives_its_attempt_to_the_planner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The planner needs the attempt to stop an old worker (study-planner.md section 1)."""
    from app.db.models import Job
    from app.services.planner import worker

    calls: list[dict] = []

    async def fake_run(**kwargs) -> list[uuid.UUID]:
        calls.append(kwargs)
        return []

    monkeypatch.setattr(worker, "run_weekly_planning", fake_run)
    monkeypatch.setattr(worker, "_default_gateway", lambda: None)
    job = Job(id=_uid(9), type="weekly_planning", attempts=2)
    await worker.handle_weekly_planning(job, None)
    assert [(call["job_id"], call["attempt"]) for call in calls] == [(_uid(9), 2)]


@pytest.mark.anyio
async def test_a_planner_run_without_a_job_needs_no_owner_check() -> None:
    """The plans after a portal import have no job. The check must not read the database."""
    assert await service._owns_job(None, None, None)  # type: ignore[arg-type]


@pytest.mark.anyio
async def test_an_old_attempt_saves_no_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    class NoOwnerSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return None

        async def scalar(self, statement):
            assert "FROM jobs" in str(statement)  # No other table is read after the check.
            return None

    monkeypatch.setattr(service, "session_factory", lambda: NoOwnerSession)
    saved = await service._save_phase1_plan(
        _uid(1), date(2026, 11, 16), None, True, [], job_id=_uid(9), attempt=1
    )
    assert saved is None
    await service._replace_plan_steps(_uid(2), {}, {}, job_id=_uid(9), attempt=1)


@pytest.mark.anyio
async def test_an_old_attempt_writes_no_grades(monkeypatch: pytest.MonkeyPatch) -> None:
    """The check comes after the portal call and before the first write."""
    from app.db.models import SchoolClass

    events: list[str] = []

    class NoOwnerSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return None

        async def scalars(self, statement):
            assert "FROM classes" in str(statement)
            return [SchoolClass(id=_uid(5), portal_class_id="10-A")]

        async def scalar(self, statement):
            assert "FROM jobs" in str(statement)
            events.append("check")
            return None

        async def execute(self, statement):
            raise AssertionError("An old attempt must not write.")

        commit = execute

    class Portal:
        async def get_class_grades(self, class_id: str) -> dict:
            events.append("portal")
            return {"assessments": [], "grades": []}

    monkeypatch.setattr(service, "session_factory", lambda: NoOwnerSession)
    refreshed = await service.refresh_grades_from_portal(
        Portal(),  # type: ignore[arg-type]
        now=datetime(2026, 11, 16, tzinfo=UTC),
        job_id=_uid(9),
        attempt=1,
    )
    assert refreshed is False
    assert events == ["portal", "check"]

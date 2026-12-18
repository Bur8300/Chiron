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
            assert body["grades_read_at"] == "2026-11-16T03:00:00Z"
            assert body["items"][0]["class_average"] is None
            assert body["items"][0]["hours"] == 2
    finally:
        app.dependency_overrides.clear()

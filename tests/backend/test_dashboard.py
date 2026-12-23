"""Unit, contract and router tests for the dashboard API (WBS-7.2, FR-07, FR-32 to FR-34)."""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.api import deps
from app.db.models import User
from app.main import app
from app.services import dashboard as dashboard_service

ISTANBUL = ZoneInfo("Europe/Istanbul")


def _uid(n: int) -> uuid.UUID:
    return uuid.UUID(int=n)


def _user(role: str, user_id: int = 1, subject_id: int | None = None) -> User:
    return User(
        id=_uid(user_id),
        portal_id=f"USR-{user_id}",
        role=role,
        first_name="Test",
        last_name="User",
        subject_id=_uid(subject_id) if subject_id is not None else None,
    )


def test_date_range_window_is_inclusive_in_istanbul() -> None:
    start, end = dashboard_service.date_range_window(date(2026, 11, 10), date(2026, 11, 12))
    assert start == datetime(2026, 11, 10, 0, 0, tzinfo=ISTANBUL)
    assert end == datetime(2026, 11, 13, 0, 0, tzinfo=ISTANBUL)
    # 2026-11-09 21:00:00Z is 2026-11-10 00:00:00+03:00 (inside the window).
    assert start == datetime(2026, 11, 9, 21, 0, tzinfo=UTC)
    # 2026-11-12 20:59:59Z is 2026-11-12 23:59:59+03:00 (inside); 21:00:00Z is next day (outside).
    assert datetime(2026, 11, 12, 20, 59, 59, tzinfo=UTC) < end
    assert datetime(2026, 11, 12, 21, 0, 0, tzinfo=UTC) == end

    # Single-day window (from == to) covers [00:00, next-day 00:00) in Istanbul.
    one_start, one_end = dashboard_service.date_range_window(date(2026, 11, 10), date(2026, 11, 10))
    assert one_start == datetime(2026, 11, 10, 0, 0, tzinfo=ISTANBUL)
    assert one_end == datetime(2026, 11, 11, 0, 0, tzinfo=ISTANBUL)

    # Final Python date (9999-12-31) does not overflow and keeps that Istanbul day inclusive.
    max_start, max_end = dashboard_service.date_range_window(date(2026, 11, 10), date.max)
    assert max_start == datetime(2026, 11, 10, 0, 0, tzinfo=ISTANBUL)
    assert max_end == datetime(9999, 12, 31, 21, 0, 0, tzinfo=UTC)
    assert datetime(9999, 12, 31, 20, 59, 59, 999999, tzinfo=UTC) < max_end
    assert datetime(9999, 12, 31, 21, 0, 0, tzinfo=UTC) == max_end


def test_date_range_window_rejects_inverted_range() -> None:
    with pytest.raises(ValueError, match="from_date"):
        dashboard_service.date_range_window(date(2026, 11, 15), date(2026, 11, 10))


def test_compute_success_rate_rounds_weighted_percentage() -> None:
    assert dashboard_service.compute_success_rate(45, 100) == 45.0
    assert dashboard_service.compute_success_rate(Decimal("2"), Decimal("3")) == 66.67
    assert dashboard_service.compute_success_rate(1, 32) == 3.13
    assert dashboard_service.compute_success_rate(0, 50) == 0.0
    assert dashboard_service.compute_success_rate(80, 80) == 100.0


def test_dashboard_routes_require_authentication() -> None:
    async def dummy_session():
        yield None

    app.dependency_overrides[deps.get_session] = dummy_session
    try:
        with TestClient(app) as client:
            for url in (
                "/api/v1/dashboard/students",
                f"/api/v1/dashboard/students/{_uid(21)}",
                "/api/v1/dashboard/token-usage?from=2026-11-01&to=2026-11-30",
            ):
                response = client.get(url)
                assert response.status_code == 401, url
                assert response.json()["code"] == "unauthorized"
    finally:
        app.dependency_overrides.clear()


def test_dashboard_routes_forbid_students() -> None:
    async def student_user() -> User:
        return _user("student", 21)

    async def dummy_session():
        yield None

    app.dependency_overrides[deps.get_current_user] = student_user
    app.dependency_overrides[deps.get_session] = dummy_session
    try:
        with TestClient(app) as client:
            for url in (
                "/api/v1/dashboard/students",
                f"/api/v1/dashboard/students/{_uid(21)}",
                "/api/v1/dashboard/token-usage?from=2026-11-01&to=2026-11-30",
            ):
                response = client.get(url)
                assert response.status_code == 403, url
                assert response.json()["code"] == "forbidden"
    finally:
        app.dependency_overrides.clear()


def test_teacher_cannot_filter_another_subject() -> None:
    async def teacher_user() -> User:
        return _user("teacher", 31, subject_id=1)

    async def dummy_session():
        yield None

    app.dependency_overrides[deps.get_current_user] = teacher_user
    app.dependency_overrides[deps.get_session] = dummy_session
    try:
        with TestClient(app) as client:
            response = client.get(f"/api/v1/dashboard/students?subject_id={_uid(2)}")
            assert response.status_code == 403
            assert response.json()["code"] == "forbidden"
    finally:
        app.dependency_overrides.clear()


def test_token_usage_rejects_inverted_or_missing_dates() -> None:
    async def admin_user() -> User:
        return _user("administrator", 41)

    async def dummy_session():
        yield None

    app.dependency_overrides[deps.get_current_user] = admin_user
    app.dependency_overrides[deps.get_session] = dummy_session
    try:
        with TestClient(app) as client:
            missing = client.get("/api/v1/dashboard/token-usage")
            assert missing.status_code == 422
            assert missing.json()["code"] == "validation_error"

            inverted = client.get("/api/v1/dashboard/token-usage?from=2026-11-20&to=2026-11-10")
            assert inverted.status_code == 422
            assert inverted.json()["code"] == "validation_error"

            bad_date = client.get("/api/v1/dashboard/token-usage?from=not-a-date&to=2026-11-10")
            assert bad_date.status_code == 422
            assert bad_date.json()["code"] == "validation_error"

            for bad_url in (
                "/api/v1/dashboard/token-usage?from=0&to=2026-11-10",
                "/api/v1/dashboard/token-usage?from=2026-11-10&to=2026-11-10T00:00:00",
                "/api/v1/dashboard/token-usage?from=2026-02-30&to=2026-11-10",
            ):
                bad_resp = client.get(bad_url)
                assert bad_resp.status_code == 422, bad_url
                assert bad_resp.json()["code"] == "validation_error"

            bad_class = client.get(
                "/api/v1/dashboard/token-usage?from=2026-11-10&to=2026-11-12&class_id=not-a-uuid"
            )
            assert bad_class.status_code == 422
            assert bad_class.json()["code"] == "validation_error"

            bad_students_filter = client.get("/api/v1/dashboard/students?class_id=not-a-uuid")
            assert bad_students_filter.status_code == 422
            assert bad_students_filter.json()["code"] == "validation_error"
    finally:
        app.dependency_overrides.clear()


def test_dashboard_endpoints_delegate_and_serialize(monkeypatch: pytest.MonkeyPatch) -> None:
    student_ref = {"id": _uid(21), "full_name": "Elif Aksoy", "class_name": "10-A"}
    perf = {
        "student": student_ref,
        "topics": [
            {
                "topic": {"id": _uid(101), "name": "Mol Kavramı"},
                "subject": {"id": _uid(1), "name": "Kimya"},
                "success_rate": 45.0,
            }
        ],
    }
    usage = [{"student": student_ref, "total_tokens": 12500, "request_count": 3}]

    async def fake_list_perfs(session, staff, subject_id=None, class_id=None):
        return [perf]

    async def fake_get_perf(session, staff, student_id):
        return perf if student_id == _uid(21) else None

    async def fake_usage(session, staff, from_date, to_date, class_id=None):
        return usage

    monkeypatch.setattr(dashboard_service, "list_student_performances", fake_list_perfs)
    monkeypatch.setattr(dashboard_service, "get_student_performance", fake_get_perf)
    monkeypatch.setattr(dashboard_service, "list_token_usage", fake_usage)

    async def teacher_user() -> User:
        return _user("teacher", 31, subject_id=1)

    async def dummy_session():
        yield None

    app.dependency_overrides[deps.get_current_user] = teacher_user
    app.dependency_overrides[deps.get_session] = dummy_session
    try:
        with TestClient(app) as client:
            r_list = client.get("/api/v1/dashboard/students")
            assert r_list.status_code == 200
            assert r_list.json()[0]["student"]["full_name"] == "Elif Aksoy"
            assert r_list.json()[0]["topics"][0]["success_rate"] == 45.0

            r_own_subject = client.get(f"/api/v1/dashboard/students?subject_id={_uid(1)}")
            assert r_own_subject.status_code == 200

            r_one = client.get(f"/api/v1/dashboard/students/{_uid(21)}")
            assert r_one.status_code == 200
            assert r_one.json()["student"]["id"] == str(_uid(21))

            r_missing = client.get(f"/api/v1/dashboard/students/{_uid(999)}")
            assert r_missing.status_code == 404
            assert r_missing.json()["code"] == "not_found"

            r_bad_uuid = client.get("/api/v1/dashboard/students/not-a-uuid")
            assert r_bad_uuid.status_code == 404
            assert r_bad_uuid.json()["code"] == "not_found"

            r_tok = client.get("/api/v1/dashboard/token-usage?from=2026-11-01&to=2026-11-30")
            assert r_tok.status_code == 200
            assert r_tok.json() == [
                {
                    "student": {
                        "id": str(_uid(21)),
                        "full_name": "Elif Aksoy",
                        "class_name": "10-A",
                    },
                    "total_tokens": 12500,
                    "request_count": 3,
                }
            ]

            r_tok_max = client.get("/api/v1/dashboard/token-usage?from=2026-11-10&to=9999-12-31")
            assert r_tok_max.status_code == 200
    finally:
        app.dependency_overrides.clear()


@pytest.mark.anyio
async def test_service_aggregates_performances_and_token_usage() -> None:
    from types import SimpleNamespace

    elif_u = User(
        id=_uid(21),
        portal_id="OGR-1001",
        role="student",
        first_name="Elif",
        last_name="Aksoy",
    )
    derya_u = User(
        id=_uid(24),
        portal_id="OGR-1004",
        role="student",
        first_name="Derya",
        last_name="Kaya",
    )

    class FakeSession:
        def __init__(self, responses):
            self._responses = list(responses)
            self.queries = []

        async def execute(self, statement):
            self.queries.append(str(statement))
            return self._responses.pop(0)

    # 1. Empty group returns [] without running a second query.
    empty_session = FakeSession([[]])
    assert (
        await dashboard_service.list_student_performances(
            empty_session, _user("teacher", 31, subject_id=1)
        )
        == []
    )
    assert len(empty_session.queries) == 1

    # 2. Performances keep ungraded student with topics=[] and compute rounded weighted rates.
    rate_row = SimpleNamespace(
        student_id=_uid(21),
        topic_id=_uid(201),
        topic_name="Mol Kavramı",
        subject_id=_uid(1),
        subject_name="Kimya",
        earned=Decimal("36"),
        maximum=Decimal("80"),
    )
    # The answers in query order: students, grades for the trends, rates, assigned quizzes.
    perf_session = FakeSession([[(elif_u, "10-A"), (derya_u, None)], [], [rate_row], []])
    perfs = await dashboard_service.list_student_performances(
        perf_session, _user("administrator", 41), subject_id=_uid(1), class_id=_uid(5)
    )
    assert len(perfs) == 2
    assert perfs[0]["student"] == {"id": _uid(21), "full_name": "Elif Aksoy", "class_name": "10-A"}
    assert perfs[0]["topics"][0]["success_rate"] == 45.0
    assert perfs[1]["student"]["class_name"] == ""
    assert perfs[1]["topics"] == []

    # 2b. Unfiltered administrator query (subject_id=None) omits the subject filter.
    unfiltered_admin_session = FakeSession([[(elif_u, "10-A")], [], [rate_row], []])
    unfiltered = await dashboard_service.list_student_performances(
        unfiltered_admin_session, _user("administrator", 41)
    )
    assert len(unfiltered) == 1
    assert all("courses.subject_id =" not in q for q in unfiltered_admin_session.queries[1:])

    # 3. Single student lookup returns None when unassigned.
    none_session = FakeSession([[]])
    assert (
        await dashboard_service.get_student_performance(
            none_session, _user("teacher", 31, subject_id=1), _uid(999)
        )
        is None
    )

    # 4. Token usage fills zero totals for students with no rows in window.
    usage_row = SimpleNamespace(student_id=_uid(21), total_tokens=7500, request_count=2)
    tok_session = FakeSession([[(elif_u, "10-A"), (derya_u, None)], [usage_row]])
    usage = await dashboard_service.list_token_usage(
        tok_session,
        _user("administrator", 41),
        from_date=date(2026, 11, 10),
        to_date=date(2026, 11, 12),
    )
    assert [(u["student"]["id"], u["total_tokens"], u["request_count"]) for u in usage] == [
        (_uid(21), 7500, 2),
        (_uid(24), 0, 0),
    ]

    empty_tok_session = FakeSession([[]])
    assert (
        await dashboard_service.list_token_usage(
            empty_tok_session,
            _user("teacher", 31, subject_id=1),
            from_date=date(2026, 11, 10),
            to_date=date(2026, 11, 12),
        )
        == []
    )

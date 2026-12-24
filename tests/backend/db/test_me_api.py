"""Tests of getMe, the role check and the course check (WBS-2.3, FR-04, FR-06, NFR-03).

WBS-2.2 has the tests of the full access matrix.
"""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.ai.gateway.usage import month_window
from app.api.deps import get_own_course
from app.api.problems import ProblemError
from app.db.models import User
from app.db.session import session_factory
from app.main import app
from app.services.auth.sessions import create_access_token
from code_factory import add_code
from generation_fakes import use_fake_gateway

SUBJECT = "00000000-0000-0000-0000-000000000001"
CLASS = "00000000-0000-0000-0000-000000000002"
COURSE = "00000000-0000-0000-0000-000000000003"
OTHER_COURSE = "00000000-0000-0000-0000-000000000004"
STUDENT = "00000000-0000-0000-0000-000000000010"
TEACHER = "00000000-0000-0000-0000-000000000011"
ADMIN = "00000000-0000-0000-0000-000000000013"
NO_CLASS = "00000000-0000-0000-0000-000000000014"


@pytest.fixture
def db(app_database, redis_url, sql):
    sql(
        f"INSERT INTO subjects (id, name) VALUES ('{SUBJECT}', 'Kimya')",
        "INSERT INTO classes (id, portal_class_id, name, grade_level, section) "
        f"VALUES ('{CLASS}', '10-A', '10-A', 10, 'A')",
        "INSERT INTO courses (id, portal_course_id, name, subject_id, grade_level) VALUES "
        f"('{COURSE}', 'KIM10', 'Kimya 10', '{SUBJECT}', 10), "
        f"('{OTHER_COURSE}', 'KIM11', 'Kimya 11', '{SUBJECT}', 11)",
        f"INSERT INTO teaching_assignments (course_id, class_id) VALUES ('{COURSE}', '{CLASS}')",
        "INSERT INTO users (id, portal_id, role, first_name, last_name, class_id, subject_id) "
        f"VALUES ('{STUDENT}', 'OGR-1001', 'student', 'Elif', 'Aksoy', '{CLASS}', NULL), "
        f"('{NO_CLASS}', 'OGR-1002', 'student', 'Irmak', 'Yıldırım', NULL, NULL), "
        f"('{TEACHER}', 'OGT-2001', 'teacher', 'Murat', 'Ercan', NULL, '{SUBJECT}'), "
        f"('{ADMIN}', 'YON-3001', 'administrator', 'Ayşe', 'Tunç', NULL, NULL)",
    )
    return sql


@pytest.fixture
def client(db):
    with TestClient(app) as client:
        yield client


def bearer(user_id: str, role: str = "student") -> dict[str, str]:
    token = create_access_token(User(id=uuid.UUID(user_id), role=role))
    return {"Authorization": f"Bearer {token}"}


def me(client, headers=None):
    return client.get("/api/v1/me", headers=headers)


def assert_unauthorized(response) -> None:
    assert response.status_code == 401
    assert response.json()["code"] == "unauthorized"
    assert response.headers["www-authenticate"] == "Bearer"


def test_me_returns_a_student_and_an_administrator(client) -> None:
    assert me(client, bearer(STUDENT)).json() == {
        "id": STUDENT,
        "portal_id": "OGR-1001",
        "full_name": "Elif Aksoy",
        "role": "student",
    }
    assert me(client, bearer(ADMIN)).json()["role"] == "administrator"


def test_me_returns_the_subject_of_a_teacher(client) -> None:
    body = me(client, bearer(TEACHER)).json()
    assert body["subject"] == {"id": SUBJECT, "name": "Kimya"}


def test_calls_without_a_valid_token_are_refused(client) -> None:
    assert_unauthorized(me(client))
    assert_unauthorized(me(client, {"Authorization": "Bearer wrong"}))
    assert_unauthorized(me(client, {"Authorization": "Basic dXNlcjpwYXNz"}))


def test_a_deleted_user_is_refused(client, db) -> None:
    headers = bearer(STUDENT)
    assert me(client, headers).status_code == 200
    db(f"DELETE FROM users WHERE id = '{STUDENT}'")
    assert_unauthorized(me(client, headers))


def test_the_role_comes_from_the_database(client) -> None:
    """A token of an administrator role does not help a student."""
    headers = bearer(STUDENT, role="administrator")
    assert me(client, headers).json()["role"] == "student"


def test_a_role_that_is_not_allowed_is_forbidden(client) -> None:
    response = client.post(f"/api/v1/jobs/{uuid.uuid4()}/retry", headers=bearer(TEACHER, "teacher"))
    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"


def test_activated_user_reads_the_own_job(client, db) -> None:
    """The whole way: activate, then use the access token on another endpoint."""
    job = uuid.uuid4()
    db(
        "INSERT INTO jobs (id, user_id, type, status) "
        f"VALUES ('{job}', '{STUDENT}', 'quiz', 'waiting')"
    )
    body = {"portal_id": "OGR-1001", "password": "mavi-kalem-42"}
    body["activation_code"] = add_code(db, "OGR-1001")
    token = client.post("/api/v1/auth/activate", json=body).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get(f"/api/v1/jobs/{job}", headers=headers).json()["id"] == str(job)
    assert client.get(f"/api/v1/jobs/{job}", headers=bearer(NO_CLASS)).status_code == 404


def own_course(user_id: str, course_id: str):
    async def go():
        async with session_factory()() as session:
            user = await session.scalar(select(User).where(User.id == uuid.UUID(user_id)))
            return await get_own_course(uuid.UUID(course_id), user, session)

    session_factory.cache_clear()
    return asyncio.run(go())


def test_a_student_gets_a_course_of_the_class(db) -> None:
    assert own_course(STUDENT, COURSE).name == "Kimya 10"


@pytest.mark.parametrize(
    ("user_id", "course_id"),
    [(STUDENT, OTHER_COURSE), (STUDENT, STUDENT), (NO_CLASS, COURSE)],
    ids=["course of another class", "no course", "student without a class"],
)
def test_other_courses_are_not_found(db, user_id, course_id) -> None:
    with pytest.raises(ProblemError) as error:
        own_course(user_id, course_id)
    assert (error.value.status, error.value.code) == (404, "not_found")


def test_a_teacher_has_no_own_course(db) -> None:
    with pytest.raises(ProblemError) as error:
        own_course(TEACHER, COURSE)
    assert error.value.status == 404


# ---------------------------------------------------------------- token usage (FR-37, #252)


def add_usage(db, student: str, tokens: int, at: datetime) -> None:
    db(
        "INSERT INTO token_usage (id, student_id, purpose, provider, model, prompt_tokens, "
        "completion_tokens, cost_usd, created_at) VALUES "
        f"('{uuid.uuid4()}', '{student}', 'question', 'evren', 'test', {tokens - 10}, 10, 0, "
        f"'{at.isoformat()}')"
    )


def test_a_student_sees_the_own_token_usage_of_this_month(
    client, db, monkeypatch, fake_llm
) -> None:
    use_fake_gateway(monkeypatch, fake_llm, monthly_limit=1000)
    start, end = month_window(datetime.now(UTC), ZoneInfo("Europe/Istanbul"))
    add_usage(db, STUDENT, 400, start - timedelta(seconds=1))
    add_usage(db, STUDENT, 100, start)
    add_usage(db, STUDENT, 50, datetime.now(UTC))
    add_usage(db, NO_CLASS, 300, datetime.now(UTC))

    response = client.get("/api/v1/me/token-usage", headers=bearer(STUDENT))

    assert response.status_code == 200
    body = response.json()
    assert (body["used_tokens"], body["limit_tokens"]) == (150, 1000)
    assert datetime.fromisoformat(body["resets_at"]) == end


def test_the_token_usage_needs_only_one_database_connection(client, monkeypatch, fake_llm) -> None:
    """The gateway uses its own session. A request that also keeps the first connection can
    block the whole pool (#253)."""
    monkeypatch.setenv("DB_POOL_SIZE", "1")
    session_factory.cache_clear()
    use_fake_gateway(monkeypatch, fake_llm)
    # Without a free connection, the request fails after 1 second and not after 30.
    session_factory().kw["bind"].pool._timeout = 1

    response = client.get("/api/v1/me/token-usage", headers=bearer(STUDENT))

    assert response.status_code == 200
    assert response.json()["used_tokens"] == 0


def test_only_a_student_reads_the_own_token_usage(client) -> None:
    assert_unauthorized(client.get("/api/v1/me/token-usage"))
    for user, role in ((TEACHER, "teacher"), (ADMIN, "administrator")):
        response = client.get("/api/v1/me/token-usage", headers=bearer(user, role))
        assert response.status_code == 403
        assert response.json()["code"] == "forbidden"


# ---------------------------------------------------------------- shutdown (#222)


def test_the_application_closes_its_database_connections_at_shutdown(db) -> None:
    """An open connection keeps a read pending in the event loop of the application. On Windows,
    that loop then cannot close, and the TestClient waits forever (#222)."""
    with TestClient(app) as client:
        assert me(client, bearer(STUDENT)).status_code == 200
        engine = session_factory().kw["bind"]
        assert engine.pool.checkedin() == 1

    assert engine.pool.checkedin() == 0


def test_the_application_also_closes_an_engine_that_left_the_cache(db) -> None:
    """Tests clear the engine cache while a TestClient runs, for example to run a job in its own
    event loop (run_job). The engine of the TestClient must still close at shutdown (#222)."""
    with TestClient(app) as client:
        assert me(client, bearer(STUDENT)).status_code == 200
        first = session_factory().kw["bind"]
        session_factory.cache_clear()
        assert me(client, bearer(STUDENT)).status_code == 200
        second = session_factory().kw["bind"]
        assert first is not second
        assert first.pool.checkedin() == 1

    assert first.pool.checkedin() == 0
    assert second.pool.checkedin() == 0

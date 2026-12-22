"""Tests of the job endpoints: getJob and retryJob (WBS-1.7, FR-01, FR-25).

These tests replace `get_current_user` with a fixed user. The tests of WBS-2.3 check the
authentication (test_auth_api.py, test_me_api.py). These tests need PostgreSQL and Redis
(see test_job_queue.py).
"""

import asyncio
import json
import uuid
from types import SimpleNamespace

import pytest
from fastapi.exceptions import RequestValidationError
from fastapi.testclient import TestClient
from redis.asyncio import Redis

from app.ai.gateway import get_gateway
from app.api.deps import get_current_user
from app.api.problems import validation_problem
from app.main import app
from app.worker import queue

SUBJECT = "00000000-0000-0000-0000-000000000001"
COURSE = "00000000-0000-0000-0000-000000000003"
STUDENT = uuid.UUID("00000000-0000-0000-0000-000000000010")
OTHER_STUDENT = uuid.UUID("00000000-0000-0000-0000-000000000011")
ADMIN = uuid.UUID("00000000-0000-0000-0000-000000000013")

SEED = f"""
INSERT INTO subjects (id, name) VALUES ('{SUBJECT}', 'Kimya');
INSERT INTO courses (id, portal_course_id, name, subject_id, grade_level)
    VALUES ('{COURSE}', 'KIM10', 'Kimya 10', '{SUBJECT}', 10);
INSERT INTO users (id, portal_id, role, first_name, last_name)
    VALUES ('{STUDENT}', 'OGR-1001', 'student', 'Elif', 'Aksoy');
INSERT INTO users (id, portal_id, role, first_name, last_name)
    VALUES ('{OTHER_STUDENT}', 'OGR-1002', 'student', 'Can', 'Demir');
INSERT INTO users (id, portal_id, role, first_name, last_name)
    VALUES ('{ADMIN}', 'YON-3001', 'administrator', 'Ayse', 'Tunc');
"""

JOB_FIELDS = {"id", "type", "status", "error_code", "error_message", "created_at", "updated_at"}


@pytest.fixture
def db(app_database, redis_url, sql):
    sql(SEED)
    return sql


@pytest.fixture
def client():
    # The retry checks the token limit (FR-37). The cached gateway keeps the database of the
    # test that made it, so each test gets a new one.
    get_gateway.cache_clear()
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()
    get_gateway.cache_clear()


def login(user_id: uuid.UUID, role: str = "student") -> None:
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=user_id, role=role)


def add_job(sql, job_type="summary", status="failed", user_id=STUDENT) -> uuid.UUID:
    job_id = uuid.uuid4()
    owner = f"'{user_id}'" if user_id else "NULL"
    failed = status == "failed"
    error = (
        "'timeout', 'İşlem 2 dakikada bitmedi.', now(), now()"
        if failed
        else "NULL, NULL, NULL, NULL"
    )
    sql(
        "INSERT INTO jobs (id, user_id, type, status, error_code, error_message, started_at, "
        f"finished_at) VALUES ('{job_id}', {owner}, '{job_type}', '{status}', {error})"
    )
    return job_id


def add_summary(sql, job_id: uuid.UUID, *source_statuses: str) -> None:
    summary_id = uuid.uuid4()
    count = max(1, len(source_statuses))  # A summary has at least one selected source.
    sql(
        "INSERT INTO summaries (id, student_id, course_id, job_id, source_count) "
        f"VALUES ('{summary_id}', '{STUDENT}', '{COURSE}', '{job_id}', {count})"
    )
    for status in source_statuses:
        source_id = uuid.uuid4()
        sql(
            "INSERT INTO sources (id, student_id, course_id, file_name, format, size_bytes, "
            f"storage_key, status) VALUES ('{source_id}', '{STUDENT}', '{COURSE}', 'a.pdf', "
            f"'pdf', 100, 'key-{source_id}', '{status}')",
            f"INSERT INTO summary_sources VALUES ('{summary_id}', '{source_id}')",
        )


def queued(url: str) -> list[str]:
    async def go() -> list[str]:
        async with Redis.from_url(url, decode_responses=True) as redis:
            return await redis.lrange(queue.QUEUE_KEY, 0, -1)

    return asyncio.run(go())


def assert_problem(response, status: int, code: str) -> None:
    assert response.status_code == status
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert (body["status"], body["code"]) == (status, code)
    assert {"type", "title", "detail"} <= body.keys()


# ---------------------------------------------------------------- getJob


def test_without_login_the_api_answers_401(db, client) -> None:
    response = client.get(f"/api/v1/jobs/{uuid.uuid4()}")

    assert_problem(response, 401, "unauthorized")
    assert response.headers["www-authenticate"] == "Bearer"


# ---------------------------------------------------------------- errors of the framework
# Contract: all errors use the Problem schema, also the errors that FastAPI makes.


def test_a_job_id_that_is_not_a_uuid_is_not_found(db, client) -> None:
    # getJob and retryJob have no 422 in the contract. A bad id is a job that does not exist.
    login(STUDENT)

    assert_problem(client.get("/api/v1/jobs/not-a-uuid"), 404, "not_found")
    assert_problem(client.post("/api/v1/jobs/not-a-uuid/retry"), 404, "not_found")


def test_an_unknown_path_is_not_found(client) -> None:
    assert_problem(client.get("/api/v1/nothing-here"), 404, "not_found")


def test_a_wrong_method_is_a_problem(client) -> None:
    response = client.delete(f"/api/v1/jobs/{uuid.uuid4()}")

    assert_problem(response, 405, "method_not_allowed")
    assert response.headers["allow"] == "GET"


def test_a_bad_body_or_query_is_a_validation_error() -> None:
    # No endpoint has a body or a query yet, so call the handler directly.
    error = RequestValidationError(
        [{"loc": ("query", "limit"), "msg": "Input should be a valid integer", "type": "int"}]
    )

    response = asyncio.run(validation_problem(None, error))

    assert response.status_code == 422
    assert response.media_type == "application/problem+json"
    body = json.loads(response.body)
    assert body["code"] == "validation_error"
    assert body["errors"] == [{"field": "limit", "message": "Input should be a valid integer"}]


def test_get_own_job(db, client) -> None:
    job_id = add_job(db)
    login(STUDENT)

    response = client.get(f"/api/v1/jobs/{job_id}")

    assert response.status_code == 200
    body = response.json()
    assert body.keys() == JOB_FIELDS
    assert body["id"] == str(job_id)
    assert (body["type"], body["status"], body["error_code"]) == ("summary", "failed", "timeout")


def test_administrator_gets_own_import_job(db, client) -> None:
    job_id = add_job(db, "portal_import", "running", user_id=ADMIN)
    login(ADMIN, "administrator")

    assert client.get(f"/api/v1/jobs/{job_id}").json()["status"] == "running"


@pytest.mark.parametrize("owner", [OTHER_STUDENT, None], ids=["other-student", "system-job"])
def test_job_of_another_user_is_not_found(db, client, owner) -> None:
    # Proposal of the access and privacy design, section 6.1: 404, not 403, so the ids stay hidden.
    job_id = add_job(db, "weekly_planning" if owner is None else "summary", user_id=owner)
    login(STUDENT)

    assert_problem(client.get(f"/api/v1/jobs/{job_id}"), 404, "not_found")
    assert_problem(client.get(f"/api/v1/jobs/{uuid.uuid4()}"), 404, "not_found")


def test_teacher_gets_own_job_and_not_another_users_job(db, client) -> None:
    # Contract, getJob: x-roles [student, teacher, administrator], x-access own.
    own_job = add_job(db, "quiz", "running", user_id=STUDENT)
    other_job = add_job(db, "summary", "running", user_id=OTHER_STUDENT)
    login(STUDENT, "teacher")

    assert client.get(f"/api/v1/jobs/{own_job}").json()["status"] == "running"
    assert_problem(client.get(f"/api/v1/jobs/{other_job}"), 404, "not_found")


# ---------------------------------------------------------------- retryJob


def test_retry_a_failed_summary(db, client, redis_url) -> None:
    job_id = add_job(db)
    add_summary(db, job_id, "ready", "ready")
    login(STUDENT)

    response = client.post(f"/api/v1/jobs/{job_id}/retry")

    assert response.status_code == 202
    body = response.json()
    assert (body["status"], body["error_code"], body["error_message"]) == ("waiting", None, None)
    [row] = db(
        f"SELECT status, error_code, started_at, finished_at FROM jobs WHERE id = '{job_id}'"
    )
    assert tuple(row) == ("waiting", None, None, None)
    assert queued(redis_url) == [str(job_id)]


def test_retry_checks_the_limit_when_the_request_holds_no_connection(
    db, client, monkeypatch
) -> None:
    """The limit check opens its own connection. If the request still holds one, parallel
    retries wait for each other and the small pool runs out (deployment.md, section 4)."""
    from app.ai.gateway import Gateway
    from app.db.session import session_factory

    held: list[int] = []
    original = Gateway.check_limits

    async def check_limits(self, student_id):
        held.append(session_factory().kw["bind"].pool.checkedout())
        return await original(self, student_id)

    monkeypatch.setattr(Gateway, "check_limits", check_limits)
    job_id = add_job(db)
    add_summary(db, job_id, "ready", "ready")
    login(STUDENT)

    assert client.post(f"/api/v1/jobs/{job_id}/retry").status_code == 202
    assert held == [0]


def test_retry_a_failed_quiz(db, client) -> None:
    job_id = add_job(db, "quiz")
    quiz_id = uuid.uuid4()
    source_id = uuid.uuid4()
    db(
        f"INSERT INTO quizzes (id, student_id, course_id, job_id, source_count) "
        f"VALUES ('{quiz_id}', '{STUDENT}', '{COURSE}', '{job_id}', 1)",
        "INSERT INTO sources (id, student_id, course_id, file_name, format, size_bytes, "
        f"storage_key, status) VALUES ('{source_id}', '{STUDENT}', '{COURSE}', 'a.pdf', 'pdf', "
        "100, 'key', 'ready')",
        f"INSERT INTO quiz_sources VALUES ('{quiz_id}', '{source_id}')",
    )
    login(STUDENT)

    assert client.post(f"/api/v1/jobs/{job_id}/retry").status_code == 202


def test_retry_a_job_that_did_not_fail(db, client) -> None:
    job_id = add_job(db, status="done")
    add_summary(db, job_id, "ready")
    login(STUDENT)

    assert_problem(client.post(f"/api/v1/jobs/{job_id}/retry"), 409, "job_not_failed")


def test_retry_a_source_processing_job(db, client) -> None:
    # Contract, retryJob: a failed source is deleted and uploaded again (UC-04 E2).
    job_id = add_job(db, "source_processing")
    login(STUDENT)

    assert_problem(client.post(f"/api/v1/jobs/{job_id}/retry"), 409, "job_not_retryable")


@pytest.mark.parametrize(
    "source_statuses",
    [("ready", "processing"), ("ready", "failed"), ()],
    ids=["processing", "failed", "all-deleted"],
)
def test_retry_with_a_source_that_is_not_ready(db, client, source_statuses) -> None:
    job_id = add_job(db)
    add_summary(db, job_id, *source_statuses)
    login(STUDENT)

    assert_problem(client.post(f"/api/v1/jobs/{job_id}/retry"), 409, "source_not_ready")


@pytest.mark.parametrize("kind", ["summary", "quiz"])
def test_retry_after_one_of_two_sources_is_deleted(db, client, kind) -> None:
    """summary-quiz.md 1.2, rule 2: the cascade removes the link of the deleted source, so the
    retry compares the ready links with `source_count`. B alone must not run."""
    job_id = add_job(db, kind)
    table = "summaries" if kind == "summary" else "quizzes"
    links = "summary_sources" if kind == "summary" else "quiz_sources"
    row_id, kept, deleted = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    db(
        f"INSERT INTO {table} (id, student_id, course_id, job_id, source_count) "
        f"VALUES ('{row_id}', '{STUDENT}', '{COURSE}', '{job_id}', 2)"
    )
    for source_id in (kept, deleted):
        db(
            "INSERT INTO sources (id, student_id, course_id, file_name, format, size_bytes, "
            f"storage_key, status) VALUES ('{source_id}', '{STUDENT}', '{COURSE}', 'a.pdf', "
            f"'pdf', 100, 'key-{source_id}', 'ready')",
            f"INSERT INTO {links} VALUES ('{row_id}', '{source_id}')",
        )
    db(f"DELETE FROM sources WHERE id = '{deleted}'")
    login(STUDENT)

    assert_problem(client.post(f"/api/v1/jobs/{job_id}/retry"), 409, "source_not_ready")
    assert db(f"SELECT status FROM jobs WHERE id = '{job_id}'")[0][0] == "failed"


def test_retry_over_the_token_limit(db, client, redis_url) -> None:
    """summary-quiz.md 1.2, rule 3 and contract retryJob: 429 with `resets_at` (FR-37)."""
    job_id = add_job(db)
    add_summary(db, job_id, "ready")
    db(
        "INSERT INTO token_usage (student_id, purpose, provider, model, prompt_tokens, "
        f"completion_tokens) VALUES ('{STUDENT}', 'summary', 'evren', 'test', 100000000, 0)"
    )
    login(STUDENT)

    response = client.post(f"/api/v1/jobs/{job_id}/retry")

    assert_problem(response, 429, "token_limit_reached")
    assert response.json()["resets_at"]
    assert db(f"SELECT status FROM jobs WHERE id = '{job_id}'")[0][0] == "failed"
    assert queued(redis_url) == []


def test_retry_a_job_of_another_student(db, client) -> None:
    job_id = add_job(db, user_id=OTHER_STUDENT)
    login(STUDENT)

    assert_problem(client.post(f"/api/v1/jobs/{job_id}/retry"), 404, "not_found")


def test_administrator_cannot_retry(db, client) -> None:
    # Contract, retryJob: x-roles [student].
    job_id = add_job(db, "portal_import", user_id=ADMIN)
    login(ADMIN, "administrator")

    assert_problem(client.post(f"/api/v1/jobs/{job_id}/retry"), 403, "forbidden")

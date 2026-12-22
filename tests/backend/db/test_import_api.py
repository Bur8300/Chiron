"""Tests of startImport and the portal_import job (WBS-3.3, FR-12, UC-02 A2).

The access matrix (test_authorization.py) checks that only an administrator can call it.
These tests need PostgreSQL and Redis.
"""

import asyncio
import uuid

import pytest
from fastapi.testclient import TestClient
from redis.asyncio import Redis

from app.db.models import User
from app.db.session import session_factory
from app.main import app
from app.services.auth.sessions import create_access_token
from app.services.portal import MockPortal, setup
from app.worker import queue, runner


@pytest.fixture
def db(app_database, redis_url, sql):
    """The database after the setup import of the base data."""
    in_loop(import_setup())
    return sql


async def import_setup() -> None:
    async with session_factory()() as session:
        await setup.import_portal(session, MockPortal())


def in_loop(coro):
    """Each run has its own event loop. The cached engine belongs to one loop (test_job_queue)."""

    async def go():
        try:
            return await coro
        finally:
            await session_factory().kw["bind"].dispose()

    session_factory.cache_clear()  # The TestClient runs in its own loop and caches an engine.
    try:
        return asyncio.run(go())
    finally:
        session_factory.cache_clear()


def admin_id(sql) -> uuid.UUID:
    return sql("SELECT id FROM users WHERE portal_id = 'YON-3001'")[0][0]


def start_import(sql) -> dict:
    token = create_access_token(User(id=admin_id(sql), role="administrator"))
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/admin/imports", headers={"Authorization": f"Bearer {token}"}
        )
    assert response.status_code == 202, response.text
    return response.json()


def queued(url: str) -> list[str]:
    async def go() -> list[str]:
        async with Redis.from_url(url, decode_responses=True) as redis:
            return await redis.lrange(queue.QUEUE_KEY, 0, -1)

    return asyncio.run(go())


def job_row(sql, job_id: str):
    return sql(
        f"SELECT type, status, user_id, error_code, error_message FROM jobs WHERE id = '{job_id}'"
    )[0]


def test_start_import_creates_a_waiting_job_of_the_administrator(db, redis_url):
    job = start_import(db)

    assert (job["type"], job["status"]) == ("portal_import", "waiting")
    row = job_row(db, job["id"])
    assert (row["type"], row["status"], row["user_id"]) == (
        "portal_import",
        "waiting",
        admin_id(db),
    )
    assert queued(redis_url) == [job["id"]]


def test_the_job_adds_only_the_new_users(db, monkeypatch):
    """Portal data design, section 7.3: OGR-1031 and OGR-1032 are new. The portal moves
    OGR-1005 to OGT-2002 in Kimya, but the administrator's assignment stays (FR-08)."""
    monkeypatch.setattr(setup, "get_portal", lambda: MockPortal(snapshot="updated"))
    job = start_import(db)

    in_loop(runner.run_job(uuid.UUID(job["id"])))

    assert job_row(db, job["id"])["status"] == "done"
    assert db("SELECT count(*) FROM users WHERE portal_id IN ('OGR-1031', 'OGR-1032')")[0][0] == 2
    assert (
        db(
            "SELECT t.portal_id FROM student_teachers st JOIN users s ON s.id = st.student_id "
            "JOIN users t ON t.id = st.teacher_id JOIN courses c ON c.id = st.course_id "
            "WHERE s.portal_id = 'OGR-1005' AND c.portal_course_id = 'KIM10'"
        )[0][0]
        == "OGT-2001"
    )


def test_the_job_makes_plans_for_students_without_a_plan(db, monkeypatch):
    """study-planner.md section 1: new students do not wait for the next Monday."""
    calls = []

    async def plans(**kwargs):
        calls.append(kwargs)
        return []

    monkeypatch.setattr(setup, "get_portal", lambda: MockPortal(snapshot="updated"))
    monkeypatch.setattr(setup, "generate_plans_for_missing_students", plans)
    job = start_import(db)

    in_loop(runner.run_job(uuid.UUID(job["id"])))

    assert job_row(db, job["id"])["status"] == "done"
    assert calls == [{}]  # Once, for all students without a plan this week.


def test_a_plan_error_does_not_fail_the_saved_import(db, monkeypatch):
    """The users are saved. The weekly run makes the missing plans later."""

    async def broken(**kwargs):
        raise RuntimeError("planner")

    monkeypatch.setattr(setup, "get_portal", lambda: MockPortal(snapshot="updated"))
    monkeypatch.setattr(setup, "generate_plans_for_missing_students", broken)
    job = start_import(db)

    in_loop(runner.run_job(uuid.UUID(job["id"])))

    assert job_row(db, job["id"])["status"] == "done"
    assert db("SELECT count(*) FROM users WHERE portal_id = 'OGR-1031'")[0][0] == 1


def test_the_job_fails_when_the_portal_is_not_reachable(db, monkeypatch):
    """UC-02: the administrator sees why the import failed. Nothing changes."""
    users = db("SELECT count(*) FROM users")[0][0]
    monkeypatch.setattr(setup, "get_portal", lambda: MockPortal(unavailable=True))
    job = start_import(db)

    in_loop(runner.run_job(uuid.UUID(job["id"])))

    row = job_row(db, job["id"])
    assert (row["status"], row["error_code"]) == ("failed", "portal_unavailable")
    assert row["error_message"]
    assert db("SELECT count(*) FROM users")[0][0] == users

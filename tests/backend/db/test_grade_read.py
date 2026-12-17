"""Tests of the grade read at activation and login (WBS-3.3, FR-11, UC-01 step 4 and E3).

These tests need PostgreSQL and Redis (the rate limit of the login).
"""

import asyncio

import pytest
from fastapi.testclient import TestClient

from app.db.session import session_factory
from app.main import app
from app.services.portal import MockPortal, setup

AUTH = "/api/v1/auth"
PASSWORD = "mavi-kalem-42"
# Portal data design, section 6: term_update.json changes this grade from 12 to 20.
CHANGED_GRADE = """
SELECT g.points FROM grades g JOIN users u ON u.id = g.student_id
JOIN assessments a ON a.id = g.assessment_id JOIN topics t ON t.id = g.topic_id
WHERE u.portal_id = 'OGR-1016' AND a.portal_assessment_id = 'KIM10-10B-Y1'
    AND t.portal_topic_id = 'KIM10-U1-T1'
"""
READ_AT = "SELECT grades_read_at FROM users WHERE portal_id = '{}'"


@pytest.fixture
def db(app_database, redis_url, sql):
    """The database after the setup import of the base data."""

    async def go() -> None:
        try:
            async with session_factory()() as session:
                await setup.import_portal(session, MockPortal())
        finally:
            await session_factory().kw["bind"].dispose()

    asyncio.run(go())
    session_factory.cache_clear()
    return sql


@pytest.fixture
def client(db):
    with TestClient(app, base_url="https://testserver") as client:
        yield client


def use_portal(monkeypatch, **settings) -> None:
    monkeypatch.setattr(setup, "get_portal", lambda: MockPortal(**settings))


def send(client, action: str, portal_id: str) -> None:
    body = {"portal_id": portal_id, "password": PASSWORD, "client": "mobile"}
    response = client.post(f"{AUTH}/{action}", json=body)
    assert response.status_code == 200, response.text


def test_activation_reads_the_grades(client, db, monkeypatch):
    """UC-01 step 4. The updated portal has a new quiz (FIZ10-10A-KS2) with a grade of OGR-1001."""
    use_portal(monkeypatch, snapshot="updated")
    before = db(READ_AT.format("OGR-1001"))[0][0]

    send(client, "activate", "OGR-1001")

    assert db(
        "SELECT count(*) FROM grades g JOIN users u ON u.id = g.student_id "
        "JOIN assessments a ON a.id = g.assessment_id "
        "WHERE u.portal_id = 'OGR-1001' AND a.portal_assessment_id = 'FIZ10-10A-KS2'"
    )[0][0] == 1
    assert db(READ_AT.format("OGR-1001"))[0][0] > before


def test_login_reads_a_corrected_grade(client, db, monkeypatch):
    """FR-11 acceptance: a changed grade shows after the next login."""
    use_portal(monkeypatch)
    send(client, "activate", "OGR-1016")
    assert db(CHANGED_GRADE)[0][0] == 12

    use_portal(monkeypatch, snapshot="updated")
    send(client, "login", "OGR-1016")

    assert db(CHANGED_GRADE)[0][0] == 20


def test_login_works_with_the_last_grades_when_the_portal_is_down(client, db, monkeypatch):
    """UC-01 E3: the student is logged in and sees the grades and the time of the last read."""
    use_portal(monkeypatch)
    send(client, "activate", "OGR-1016")
    read_at = db(READ_AT.format("OGR-1016"))[0][0]

    use_portal(monkeypatch, snapshot="updated", unavailable=True)
    send(client, "login", "OGR-1016")

    assert db(CHANGED_GRADE)[0][0] == 12
    assert db(READ_AT.format("OGR-1016"))[0][0] == read_at


def test_a_teacher_login_does_not_read_grades(client, db, monkeypatch):
    calls = []
    monkeypatch.setattr(setup, "get_portal", lambda: calls.append(1) or MockPortal())

    send(client, "activate", "OGT-2001")

    assert calls == []

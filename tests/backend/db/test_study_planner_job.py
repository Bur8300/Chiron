"""Weekly plans from stored grades when the portal and the gateway fail (WBS-6.2)."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.ai.gateway import AiUnavailable, Gateway
from app.db.models import User
from app.main import app
from app.services.auth.sessions import create_access_token
from app.services.portal import MockPortal, PortalUnavailableError
from app.worker import __main__ as worker

URL = "/api/v1/study-plans/current"
READ_AT = datetime(2026, 11, 15, 12, tzinfo=UTC)
STUDENT = uuid.UUID(int=1)

# Each column is one student. A missing grade contributes neither points nor a class member.
# Scores are out of 10,000. Topic A also has a second assessment worth 5,000 points.
SCORES = {
    "A": (4000, 9000, 9000, 9000, 9000),
    "B": (5999, 6000, 6000, 6000, 6000),
    "C": (6000, 6000, 6000, 6000, 6000),
    "D": (7000, 8875, 8875, 8875, 8875),
    "E": (7000, 8875, 8875, 8875, 8870),
    "F": (7000, 9500, 9500, 9500, None),
    "G": (3500, 9000, 9000, 9000, 9000),
    "H": (2700, 9000, 9000, 9000, 9000),
    "I": (None, 9000, 9000, 9000, 9000),
}


@pytest.fixture
def school(app_database, sql):
    # Synthetic data only. Student 6 has no grades.
    sql(f"""
        INSERT INTO classes (id, portal_class_id, name, grade_level, section)
        VALUES ('{uuid.UUID(int=10)}', '10-A', '10-A', 10, 'A');
        INSERT INTO users (id, portal_id, first_name, last_name, role, class_id, grades_read_at)
        SELECT lpad(n::text, 32, '0')::uuid, 'S' || n, 'Test', 'S', 'student', c.id, '{READ_AT}'
        FROM classes c CROSS JOIN generate_series(1, 6) AS n;
        INSERT INTO subjects (name) VALUES ('Test');
        INSERT INTO users (id, portal_id, first_name, last_name, role, subject_id)
        SELECT '{uuid.UUID(int=7)}', 'T', 'Test', 'Teacher', 'teacher', id FROM subjects;
        INSERT INTO users (id, portal_id, first_name, last_name, role)
        VALUES ('{uuid.UUID(int=8)}', 'A', 'Test', 'Admin', 'administrator');
        INSERT INTO courses (portal_course_id, name, subject_id, grade_level)
        SELECT 'C', 'Test', id, 10 FROM subjects;
        INSERT INTO units (portal_unit_id, course_id, position, name)
        SELECT 'U', id, 1, 'Unit' FROM courses;
        INSERT INTO assessments (portal_assessment_id, course_id, class_id, title, type, date)
        SELECT label, c.id, s.id, label, 'exam', '2026-11-10'
        FROM courses c CROSS JOIN classes s CROSS JOIN (VALUES ('first'), ('second')) AS v(label);
    """)
    rows = []
    for position, (name, scores) in enumerate(SCORES.items(), 1):
        for student, score in enumerate(scores, 1):
            if score is not None:
                rows.append(f"('first', '{name}', {position}, '{uuid.UUID(int=student)}', {score})")
    rows.append(f"('second', 'A', 1, '{STUDENT}', 2750)")
    sql(f"""
        CREATE TEMP TABLE scores AS
        SELECT * FROM (VALUES {", ".join(rows)}) AS v(exam, topic, pos, student, points);
        INSERT INTO topics (unit_id, portal_topic_id, name, position)
        SELECT DISTINCT u.id, s.topic, s.topic, s.pos FROM units u CROSS JOIN scores s;
        INSERT INTO assessment_topics (assessment_id, topic_id, max_points)
        SELECT a.id, t.id, CASE WHEN a.portal_assessment_id = 'first' THEN 10000 ELSE 5000 END
        FROM assessments a CROSS JOIN topics t
        WHERE a.portal_assessment_id = 'first' OR t.name = 'A';
        INSERT INTO grades (assessment_id, topic_id, student_id, points)
        SELECT a.id, t.id, s.student::uuid, s.points FROM scores s
        JOIN assessments a ON a.portal_assessment_id = s.exam JOIN topics t ON t.name = s.topic;
    """)
    return sql


def test_stored_grades_match_hand_calculation(school):
    rows = school("""
        SELECT t.name, sum(g.points), sum(a.max_points)
        FROM grades g JOIN assessment_topics a USING (assessment_id, topic_id)
        JOIN topics t ON t.id = g.topic_id JOIN users u ON u.id = g.student_id
        WHERE u.portal_id = 'S1' GROUP BY t.name ORDER BY t.name
    """)
    assert [tuple(row) for row in rows] == [
        ("A", 6750, 15000),
        ("B", 5999, 10000),
        ("C", 6000, 10000),
        ("D", 7000, 10000),
        ("E", 7000, 10000),
        ("F", 7000, 10000),
        ("G", 3500, 10000),
        ("H", 2700, 10000),
    ]


def test_weekly_job_saves_ordered_plans_and_fallback_steps(school, monkeypatch):
    # Import the worker entry point to load the registered handlers.
    if "weekly_planning" not in worker.runner.HANDLERS:
        pytest.xfail("WBS-6.3 has not registered the weekly job yet")
    reads = [AsyncMock(side_effect=PortalUnavailableError()) for _ in range(2)]
    monkeypatch.setattr(MockPortal, "get_class_grades", reads[0])
    monkeypatch.setattr(MockPortal, "get_student_grades", reads[1])
    gateway = AsyncMock(side_effect=AiUnavailable())
    monkeypatch.setattr(Gateway, "complete", gateway)
    today = datetime.now(ZoneInfo("Europe/Istanbul")).date()
    monday = today - timedelta(days=today.weekday())
    jobs = [uuid.uuid4(), uuid.uuid4()]
    for job in jobs:
        school(
            f"INSERT INTO jobs (id, type, status) VALUES ('{job}', 'weekly_planning', 'waiting')"
        )

    with asyncio.Runner() as loop:
        for job in jobs:
            loop.run(worker.runner.run_job(job))
            assert school(f"SELECT status FROM jobs WHERE id = '{job}'")[0][0] == "done"
            check_plans(school, monday)

    assert any(read.await_count for read in reads)
    assert gateway.await_count > 0


def check_plans(school, monday):
    plans = school("""
        SELECT u.portal_id, p.week_start, p.status, p.plan_mode, p.grades_read_at, count(i.id)
        FROM study_plans p JOIN users u ON p.student_id = u.id
        LEFT JOIN study_plan_items i ON i.plan_id = p.id
        GROUP BY u.portal_id, p.id ORDER BY u.portal_id
    """)
    assert [tuple(row) for row in plans] == [
        ("S1", monday, "ready", "remediation", READ_AT, 5),
        *((f"S{n}", monday, "no_weak_topics", "maintenance", READ_AT, 3) for n in range(2, 6)),
        ("S6", monday, "no_grades", "remediation", READ_AT, 0),
    ]
    items = school(f"""
        SELECT t.name, i.hours, i.success_rate, i.reason, i.class_average, i.is_deferred
        FROM study_plan_items i
        JOIN study_plans p ON p.id = i.plan_id
        JOIN topics t ON t.id = i.topic_id
        WHERE p.student_id = '{STUDENT}'
        ORDER BY i.position
    """)
    assert [tuple(row) for row in items] == [
        ("H", 4, 27, "below_threshold", None, False),
        ("G", 3, 35, "below_threshold", None, False),
        ("A", 2, 45, "below_threshold", None, False),
        ("B", 1, Decimal("59.99"), "below_threshold", None, False),
        ("D", 1, 70, "below_class_average", 85, True),
    ]
    steps = school(f"""
        SELECT s.kind, s.text FROM study_plan_steps s
        JOIN study_plan_items i ON i.id = s.item_id
        JOIN study_plans p ON p.id = i.plan_id
        WHERE p.student_id = '{STUDENT}'
        ORDER BY i.position, s.position
    """)
    expected = []
    for name, hours, *_ in items:
        expected.extend(
            [
                (
                    "review_topic",
                    f"{name} konusunun ders notlarını ve özetini tekrar et "
                    f"({hours} saatlik planın ilk bölümü).",
                ),
                (
                    "practice_questions",
                    f"{name} konusu için kaynaklarından kısa sınav oluşturup "
                    "alıştırma sorularını çöz.",
                ),
            ]
        )
    assert [tuple(row) for row in steps] == expected


@pytest.mark.parametrize(
    "number,role,status,code",
    [
        (7, "teacher", 403, "forbidden"),
        (8, "administrator", 403, "forbidden"),
        (1, "student", 404, "plan_not_created"),
    ],
)
def test_current_plan_before_first_run(school, number, role, status, code):
    token = create_access_token(User(id=uuid.UUID(int=number), role=role))
    with TestClient(app) as client:
        response = client.get(URL, headers={"Authorization": f"Bearer {token}"})
    if URL not in app.openapi()["paths"] and response.status_code == 404:
        pytest.xfail("WBS-6.3 has not registered the current plan endpoint yet")
    assert response.status_code == status
    assert response.json()["code"] == code


@pytest.fixture
def saved_plan(school):
    # S2 has grades and no weak topic. Simulate a later successful grade read at login.
    today = datetime.now(ZoneInfo("Europe/Istanbul")).date()
    monday = today - timedelta(days=today.weekday())
    school(f"""
        INSERT INTO study_plans (student_id, week_start, status, grades_read_at)
        SELECT id, '{monday}', 'no_weak_topics', grades_read_at FROM users WHERE portal_id = 'S2';
        UPDATE users SET grades_read_at = '{READ_AT + timedelta(days=2)}' WHERE portal_id = 'S2';
    """)
    return monday


def test_plan_keeps_its_own_grade_date(school, saved_plan):
    rows = school("""
        SELECT p.week_start, p.grades_read_at, u.grades_read_at
        FROM study_plans p JOIN users u ON u.id = p.student_id WHERE u.portal_id = 'S2'
    """)
    assert [tuple(row) for row in rows] == [(saved_plan, READ_AT, READ_AT + timedelta(days=2))]


def test_current_plan_returns_the_saved_grade_date(saved_plan):
    token = create_access_token(User(id=uuid.UUID(int=2), role="student"))
    with TestClient(app) as client:
        response = client.get(URL, headers={"Authorization": f"Bearer {token}"})
    if URL not in app.openapi()["paths"] and response.status_code == 404:
        pytest.xfail("WBS-6.3 has not registered the current plan endpoint yet")
    assert response.status_code == 200
    plan = response.json()
    assert plan["week_start"] == saved_plan.isoformat()
    assert datetime.fromisoformat(plan["grades_read_at"]) == READ_AT
    assert (plan["status"], plan["items"]) == ("no_weak_topics", [])

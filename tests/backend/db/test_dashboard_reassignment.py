"""Dashboard access after an assignment change (WBS-7.1, FR-07, FR-08, FR-32 to FR-34)."""

import uuid

import pytest
from fastapi.testclient import TestClient

from app.db.models import User
from app.main import app
from app.services.auth.sessions import create_access_token


def uid(number: int) -> str:
    return str(uuid.UUID(int=number))


CHEM, MATH, CLASS = uid(1), uid(2), uid(3)
CHEM_COURSE, MATH_COURSE = uid(4), uid(5)
MOVED, STAYS = uid(6), uid(7)
OLD_TEACHER, NEW_TEACHER, MATH_TEACHER = uid(8), uid(9), uid(10)
OLD_ADMIN, NEW_ADMIN = uid(11), uid(12)
CHEM_TOPIC, MATH_TOPIC = uid(13), uid(14)
STUDENTS = "/api/v1/dashboard/students"
USAGE = "/api/v1/dashboard/token-usage?from=2026-11-10&to=2026-11-10"

# Both students stay in the same class. Only the individual assignment changes.
SEED = f"""
INSERT INTO subjects (id, name) VALUES ('{CHEM}', 'Kimya'), ('{MATH}', 'Matematik');
INSERT INTO classes (id, portal_class_id, name, grade_level, section)
    VALUES ('{CLASS}', '10-A', '10-A', 10, 'A');
INSERT INTO courses (id, portal_course_id, name, subject_id, grade_level) VALUES
    ('{CHEM_COURSE}', 'KIM10', 'Kimya', '{CHEM}', 10),
    ('{MATH_COURSE}', 'MAT10', 'Matematik', '{MATH}', 10);
INSERT INTO users (id, portal_id, role, first_name, last_name, class_id, subject_id) VALUES
    ('{MOVED}', 'S1', 'student', 'Elif', 'Aksoy', '{CLASS}', NULL),
    ('{STAYS}', 'S2', 'student', 'Can', 'Demir', '{CLASS}', NULL),
    ('{OLD_TEACHER}', 'T1', 'teacher', 'Murat', 'Ercan', NULL, '{CHEM}'),
    ('{NEW_TEACHER}', 'T2', 'teacher', 'Gülşen', 'Tekin', NULL, '{CHEM}'),
    ('{MATH_TEACHER}', 'T3', 'teacher', 'Hakan', 'Özer', NULL, '{MATH}'),
    ('{OLD_ADMIN}', 'A1', 'administrator', 'Ayşe', 'Tunç', NULL, NULL),
    ('{NEW_ADMIN}', 'A2', 'administrator', 'Kemal', 'Ersoy', NULL, NULL);
INSERT INTO teaching_assignments (course_id, class_id, teacher_id) VALUES
    ('{CHEM_COURSE}', '{CLASS}', '{OLD_TEACHER}'),
    ('{MATH_COURSE}', '{CLASS}', '{MATH_TEACHER}');
INSERT INTO student_teachers (student_id, course_id, teacher_id)
    SELECT u.id, t.course_id, t.teacher_id FROM users u
    JOIN teaching_assignments t ON t.class_id = u.class_id;
INSERT INTO teacher_administrators (teacher_id, administrator_id) VALUES
    ('{OLD_TEACHER}', '{OLD_ADMIN}'), ('{NEW_TEACHER}', '{OLD_ADMIN}'),
    ('{MATH_TEACHER}', '{OLD_ADMIN}');
INSERT INTO student_administrators (student_id, administrator_id) VALUES
    ('{MOVED}', '{OLD_ADMIN}'), ('{STAYS}', '{OLD_ADMIN}');
INSERT INTO units (id, portal_unit_id, course_id, name, position) VALUES
    ('{uid(15)}', 'K1', '{CHEM_COURSE}', 'Kimya', 1),
    ('{uid(16)}', 'M1', '{MATH_COURSE}', 'Matematik', 1);
INSERT INTO topics (id, unit_id, portal_topic_id, name, position) VALUES
    ('{CHEM_TOPIC}', '{uid(15)}', 'K1-T1', 'Mol', 1),
    ('{MATH_TOPIC}', '{uid(16)}', 'M1-T1', 'Fonksiyon', 1);
INSERT INTO assessments
    (id, portal_assessment_id, course_id, class_id, teacher_id, title, type, date) VALUES
    ('{uid(17)}', 'K', '{CHEM_COURSE}', '{CLASS}', '{OLD_TEACHER}', 'K', 'exam', '2026-11-01'),
    ('{uid(18)}', 'M', '{MATH_COURSE}', '{CLASS}', '{MATH_TEACHER}', 'M', 'exam', '2026-11-01');
INSERT INTO assessment_topics (assessment_id, topic_id, max_points) VALUES
    ('{uid(17)}', '{CHEM_TOPIC}', 10), ('{uid(18)}', '{MATH_TOPIC}', 10);
INSERT INTO grades (assessment_id, topic_id, student_id, points) VALUES
    ('{uid(17)}', '{CHEM_TOPIC}', '{MOVED}', 7), ('{uid(18)}', '{MATH_TOPIC}', '{MOVED}', 9);
INSERT INTO token_usage
    (id, student_id, purpose, provider, model, prompt_tokens, completion_tokens, created_at)
    VALUES ('{uid(19)}', '{MOVED}', 'question', 'fake', 'mock', 8, 5, '2026-11-10T10:00:00Z');
"""


def bearer(person: str, role: str) -> dict[str, str]:
    token = create_access_token(User(id=uuid.UUID(person), role=role))
    return {"Authorization": f"Bearer {token}"}


def check_scope(client: TestClient, headers: dict, students: set[str], subjects: set[str]) -> None:
    listing = client.get(STUDENTS, headers=headers)
    usage = client.get(USAGE, headers=headers)
    assert listing.status_code == 200, listing.text
    assert usage.status_code == 200, usage.text
    rows = listing.json()
    assert sorted(row["student"]["id"] for row in rows) == sorted(students)
    assert sorted(
        (row["student"]["id"], row["total_tokens"], row["request_count"]) for row in usage.json()
    ) == sorted((s, 13, 1) if s == MOVED else (s, 0, 0) for s in students)

    detail = client.get(f"{STUDENTS}/{MOVED}", headers=headers)
    if MOVED not in students:
        unknown = client.get(f"{STUDENTS}/{uid(999)}", headers=headers)
        assert detail.status_code == unknown.status_code == 404
        assert detail.json() == unknown.json()
        assert detail.json()["code"] == "not_found"
        return

    assert detail.status_code == 200
    assert detail.json() == next(row for row in rows if row["student"]["id"] == MOVED)
    expected = {CHEM: (CHEM_TOPIC, 70), MATH: (MATH_TOPIC, 90)}
    assert sorted(
        (item["subject"]["id"], item["topic"]["id"], item["success_rate"])
        for item in detail.json()["topics"]
    ) == sorted((s, *expected[s]) for s in subjects)


@pytest.mark.parametrize(
    "role,previous,target,subjects",
    [
        ("teacher", OLD_TEACHER, NEW_TEACHER, {CHEM}),
        ("administrator", OLD_ADMIN, NEW_ADMIN, {CHEM, MATH}),
    ],
    ids=["teacher", "administrator"],
)
def test_dashboard_follows_reassignment_with_existing_tokens(
    app_database, sql, role, previous, target, subjects
) -> None:
    sql(SEED)
    old = bearer(previous, role)
    new = bearer(target, role)
    maths = bearer(MATH_TEACHER, "teacher")
    with TestClient(app) as client:
        check_scope(client, old, {MOVED, STAYS}, subjects)
        check_scope(client, new, set(), subjects)
        check_scope(client, maths, {MOVED, STAYS}, {MATH})

        response = client.put(
            f"/api/v1/admin/students/{MOVED}/{role}",
            headers=bearer(OLD_ADMIN, "administrator"),
            json={f"{role}_id": target},
        )
        assert response.status_code == 204, response.text

        check_scope(client, old, {STAYS}, subjects)
        check_scope(client, new, {MOVED}, subjects)
        check_scope(client, maths, {MOVED, STAYS}, {MATH})

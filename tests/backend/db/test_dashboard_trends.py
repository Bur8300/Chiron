"""Trends and assigned-quiz scores on the student dashboard (#189, dashboard.md section 2.1)."""

import pytest
from fastapi.testclient import TestClient
from test_dashboard_api import (
    AYSE,
    CLASS_10A,
    ELIF,
    HAKAN,
    IRMAK,
    KIM10,
    MAT10,
    MURAT,
    SEED,
    TOPIC_MOL,
    bearer,
    uid,
)

from app.main import app

STUDENTS = "/api/v1/dashboard/students"


@pytest.fixture
def db(app_database, sql):
    sql(SEED)
    return sql


@pytest.fixture
def client(db):
    with TestClient(app) as client:
        yield client


def topics_of(body: list[dict], student: str) -> dict[str, dict]:
    row = next(r for r in body if r["student"]["id"] == student)
    return {t["topic"]["name"]: t for t in row["topics"]}


def add_mol_exam(sql, student: str, points: int) -> None:
    """A later Kimya assessment (1 November) with 100 points in Mol Kavramı."""
    sql(
        "INSERT INTO assessments (id, portal_assessment_id, course_id, class_id, teacher_id, "
        f"title, type, date) VALUES ('{uid(311)}', 'KIM10-S2', '{KIM10}', '{CLASS_10A}', "
        f"'{MURAT}', 'Kimya Sınav 2', 'exam', '2026-11-01')"
    )
    sql(f"INSERT INTO assessment_topics VALUES ('{uid(311)}', '{TOPIC_MOL}', 100)")
    sql(f"INSERT INTO grades VALUES ('{uid(311)}', '{TOPIC_MOL}', '{student}', {points})")


# ---------------------------------------------------------------- trend


def test_trend_compares_the_last_two_assessments_of_a_topic(client):
    body = client.get(STUDENTS, headers=bearer(MURAT, "teacher")).json()

    elif_topics = topics_of(body, ELIF)
    # Mol Kavramı: 20/50 = 40% on 15 October, 16/30 = 53.33% on 25 October.
    assert elif_topics["Mol Kavramı"]["trend"] == "up"
    # Only one assessment: nothing to compare, so no trend.
    assert "trend" not in elif_topics["Kimyanın Temel Kanunları"]


@pytest.mark.parametrize(
    ("points", "trend"),
    [(84, "flat"), (85, "up"), (76, "flat"), (75, "down")],
)
def test_a_change_under_5_points_is_flat(client, db, points, trend):
    """Decision of Berkay, 21.12.2026: under 5 points up or down is flat."""
    add_mol_exam(db, IRMAK, points)  # Irmak had 40/50 = 80% before.

    body = client.get(STUDENTS, headers=bearer(MURAT, "teacher")).json()

    assert topics_of(body, IRMAK)["Mol Kavramı"]["trend"] == trend


def test_the_single_student_view_has_the_trend(client):
    body = client.get(f"{STUDENTS}/{ELIF}", headers=bearer(MURAT, "teacher")).json()

    assert topics_of([body], ELIF)["Mol Kavramı"]["trend"] == "up"


# ---------------------------------------------------------------- assigned quizzes


def add_quiz(sql, n: int, owner: str, course: str, score: float | None) -> str:
    quiz, job = uid(1000 + n), uid(2000 + n)
    sql(f"INSERT INTO jobs (id, user_id, type, status) VALUES ('{job}', '{owner}', 'quiz', 'done')")
    value = "NULL" if score is None else score
    sql(
        "INSERT INTO quizzes (id, student_id, course_id, job_id, score, source_count) "
        f"VALUES ('{quiz}', '{owner}', '{course}', '{job}', {value}, 1)"
    )
    return quiz


def assign(sql, n: int, teacher: str, course: str, scores: dict[str, float | None]) -> None:
    """A quiz of the teacher, assigned to students. Each student has a copy with a score."""
    source = add_quiz(sql, n, teacher, course, None)
    assignment = uid(3000 + n)
    sql(
        "INSERT INTO quiz_assignments (id, teacher_id, course_id, source_quiz_id) "
        f"VALUES ('{assignment}', '{teacher}', '{course}', '{source}')"
    )
    for i, (student, score) in enumerate(scores.items(), start=1):
        copy = add_quiz(sql, n * 10 + i, student, course, score)
        sql(
            "INSERT INTO quiz_attempts (assignment_id, student_id, quiz_id) "
            f"VALUES ('{assignment}', '{student}', '{copy}')"
        )


@pytest.fixture
def quizzes(db):
    assign(db, 1, MURAT, KIM10, {ELIF: 80, IRMAK: None})  # Irmak did not submit.
    assign(db, 2, MURAT, KIM10, {ELIF: 60})
    assign(db, 3, HAKAN, MAT10, {ELIF: 100})
    add_quiz(db, 4, ELIF, KIM10, 10)  # Her own quiz, not assigned: not in the average.


def test_teacher_sees_the_assigned_quiz_average_of_the_own_subject(client, quizzes):
    body = client.get(STUDENTS, headers=bearer(MURAT, "teacher")).json()

    by_id = {row["student"]["id"]: row for row in body}
    assert by_id[ELIF]["assigned_quiz_average"] == 70.0  # (80 + 60) / 2, not Matematik.
    assert by_id[IRMAK]["assigned_quiz_average"] is None  # No submitted assigned quiz.


def test_administrator_sees_the_assigned_quiz_average_of_all_subjects(client, quizzes):
    body = client.get(STUDENTS, headers=bearer(AYSE, "administrator")).json()

    elif_row = next(row for row in body if row["student"]["id"] == ELIF)
    assert elif_row["assigned_quiz_average"] == 80.0  # (80 + 60 + 100) / 3

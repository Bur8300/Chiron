"""A teacher never sees the private data of a student (#196; FR-07, access-privacy.md 6.2).

"Nobody sees the uploaded files, the questions or the answers of another user." This holds
also for the teacher of the student. Teachers see success rates, token totals and the
results of the quizzes that they assigned, and nothing else.

The role matrix (test_authorization.py) checks every route with random IDs. These tests use
the real data of an assigned student, so a role check that looks up the data first and
leaks it is also caught.

Part A runs on main today. Parts B to D need features that are not built yet and are
strict xfails: when the feature lands, the test passes, CI fails on XPASS, and the feature
PR removes the marker.
"""

import pytest
from fastapi.testclient import TestClient
from test_dashboard_api import AYSE, ELIF, HAKAN, KIM10, MURAT, SEED, bearer, uid

from app.main import app

JOB = uid(901)
SOURCE, SUMMARY, OWN_QUIZ = uid(902), uid(903), uid(904)
TEACHER_QUIZ, COPY, ASSIGNMENT = uid(905), uid(906), uid(907)
CONVERSATION = uid(908)
# Elif's private data in Kimya 10, the course of her teacher Murat.
PRIVATE = f"""
INSERT INTO jobs (id, user_id, type, status) VALUES ('{JOB}', '{ELIF}', 'quiz', 'done');
INSERT INTO sources (id, student_id, course_id, file_name, format, size_bytes, storage_key, status)
VALUES ('{SOURCE}', '{ELIF}', '{KIM10}', 'notlarim.pdf', 'pdf', 1, 'elif-notes', 'ready');
INSERT INTO summaries (id, student_id, course_id, job_id, pdf_storage_key, source_count)
VALUES ('{SUMMARY}', '{ELIF}', '{KIM10}', '{JOB}', 'elif-summary', 1);
-- A self-study quiz with a low score.
INSERT INTO quizzes (id, student_id, course_id, job_id, submitted_at, score, source_count)
VALUES ('{OWN_QUIZ}', '{ELIF}', '{KIM10}', '{JOB}', now(), 20, 1);
INSERT INTO questions (student_id, course_id, question, answer, has_answer)
VALUES ('{ELIF}', '{KIM10}', 'Özel sorum', 'Özel yanıt', true);
"""
# A quiz that Murat assigned to Elif, and her copy with a score of 70.
ASSIGNED = f"""
INSERT INTO quizzes (id, student_id, course_id, job_id, source_count)
VALUES ('{TEACHER_QUIZ}', '{MURAT}', '{KIM10}', '{JOB}', 1);
INSERT INTO quizzes (id, student_id, course_id, job_id, submitted_at, score, source_count)
VALUES ('{COPY}', '{ELIF}', '{KIM10}', '{JOB}', now(), 70, 1);
INSERT INTO quiz_assignments (id, teacher_id, course_id, source_quiz_id, title, published_at)
VALUES ('{ASSIGNMENT}', '{MURAT}', '{KIM10}', '{TEACHER_QUIZ}', 'Mol testi', now());
INSERT INTO quiz_attempts (assignment_id, student_id, quiz_id)
VALUES ('{ASSIGNMENT}', '{ELIF}', '{COPY}');
"""


@pytest.fixture
def db(app_database, sql):
    sql(SEED)
    sql(PRIVATE)
    return sql


@pytest.fixture
def client(db):
    with TestClient(app) as client:
        yield client


# ---------------------------------------------------------------- A: student data (main)


@pytest.mark.parametrize(
    "path",
    [
        f"/api/v1/sources/{SOURCE}",
        f"/api/v1/sources/{SOURCE}/file",
        f"/api/v1/courses/{KIM10}/sources",
        f"/api/v1/courses/{KIM10}/questions",
        f"/api/v1/summaries/{SUMMARY}",
        f"/api/v1/summaries/{SUMMARY}/pdf",
        f"/api/v1/quizzes/{OWN_QUIZ}",
    ],
)
@pytest.mark.parametrize(("staff", "role"), [(MURAT, "teacher"), (AYSE, "administrator")])
def test_staff_cannot_open_the_private_data_of_an_assigned_student(client, path, staff, role):
    response = client.get(path, headers=bearer(staff, role))

    assert response.status_code == 403, response.text
    assert "notlarim" not in response.text
    assert "Özel" not in response.text


# ---------------------------------------------------------------- B: assigned quizzes (#185)


@pytest.mark.xfail(strict=True, reason="#185: teacher quiz assignments are not built yet")
def test_assignment_results_have_only_the_assigned_quiz(client, db):
    db(ASSIGNED)

    response = client.get(
        f"/api/v1/teacher/quiz-assignments/{ASSIGNMENT}/results", headers=bearer(MURAT, "teacher")
    )

    assert response.status_code == 200, response.text
    attempts = response.json()["attempts"]
    assert [(a["student"]["id"], a["submitted"], a["score"]) for a in attempts] == [
        (ELIF, True, 70)
    ]
    # The self-study quiz (score 20) stays private.
    assert OWN_QUIZ not in response.text


@pytest.mark.xfail(strict=True, reason="#185: teacher quiz assignments are not built yet")
def test_the_assignment_list_has_no_self_study_quizzes(client, db):
    db(ASSIGNED)

    response = client.get("/api/v1/teacher/quiz-assignments", headers=bearer(MURAT, "teacher"))

    assert response.status_code == 200, response.text
    assert [a["id"] for a in response.json()] == [ASSIGNMENT]
    assert OWN_QUIZ not in response.text


@pytest.mark.xfail(strict=True, reason="#185: teacher quiz assignments are not built yet")
def test_another_teacher_cannot_see_the_assignment_results(client, db):
    db(ASSIGNED)
    path = f"/api/v1/teacher/quiz-assignments/{ASSIGNMENT}/results"
    assert client.get(path, headers=bearer(MURAT, "teacher")).status_code == 200

    response = client.get(path, headers=bearer(HAKAN, "teacher"))

    assert response.status_code == 404, response.text
    assert "Elif" not in response.text


# ---------------------------------------------------------------- C: teacher sources (#187)


@pytest.mark.xfail(strict=True, reason="#187: teacher sources are not built yet")
def test_the_teacher_source_list_has_no_student_sources(client):
    response = client.get(
        f"/api/v1/teacher/courses/{KIM10}/sources", headers=bearer(MURAT, "teacher")
    )

    assert response.status_code == 200, response.text
    assert response.json() == []
    assert SOURCE not in response.text


# ---------------------------------------------------------------- D: conversations (#204)


def test_a_teacher_cannot_open_the_conversation_of_a_student(client, db):
    db(
        "INSERT INTO conversations (id, student_id, course_id, title) "
        f"VALUES ('{CONVERSATION}', '{ELIF}', '{KIM10}', 'Mol sorularım');"
        "INSERT INTO questions (student_id, course_id, conversation_id, question, answer, "
        f"has_answer) VALUES ('{ELIF}', '{KIM10}', '{CONVERSATION}', 'Mol nedir?', "
        "'Mol bir miktar birimidir.', true)"
    )
    path = f"/api/v1/conversations/{CONVERSATION}/questions"
    own = client.get(path, headers=bearer(ELIF, "student"))
    assert own.status_code == 200, own.text
    assert "Mol nedir?" in own.text

    for staff, role in [(MURAT, "teacher"), (AYSE, "administrator")]:
        response = client.get(path, headers=bearer(staff, role))
        assert response.status_code == 403, response.text
        assert "Mol nedir?" not in response.text

"""A teacher writes study plan notes only in the own subject (#196; #186, FR-07).

Contract: createStudyPlanNote (`x-roles: [teacher]`, `x-access: assigned`) and
CreateStudyPlanNoteRequest (note_text 1 to 500 characters).

#186 builds the notes. Until then every test fails, so the module is a strict xfail: when
#186 lands, the tests pass, CI fails on XPASS, and the #186 PR removes `pytestmark`.
"""

import pytest
from fastapi.testclient import TestClient
from test_dashboard_api import CAN, ELIF, KIM10, MAT10, MURAT, SEED, bearer, uid

from app.main import app

pytestmark = pytest.mark.xfail(strict=True, reason="#186: study plan notes are not built yet")

WEEK = "2026-12-21"
PLAN = uid(950)


@pytest.fixture
def db(app_database, sql):
    sql(SEED)
    sql(
        "INSERT INTO study_plans (id, student_id, week_start, status) "
        f"VALUES ('{PLAN}', '{ELIF}', '{WEEK}', 'ready'), "
        f"('{uid(951)}', '{CAN}', '{WEEK}', 'ready')"
    )
    return sql


@pytest.fixture
def client(db):
    with TestClient(app) as client:
        yield client


def note(client, student, course=KIM10, text="Mol konusunu bu hafta tekrar et.", user=MURAT):
    role = "student" if user == student else "teacher"
    return client.post(
        f"/api/v1/teacher/students/{student}/study-plan-notes",
        json={"course_id": course, "week_start": WEEK, "note_text": text},
        headers=bearer(user, role),
    )


def notes_in_db(db) -> int:
    return len(db("SELECT id FROM study_plan_notes"))


def test_a_teacher_writes_a_note_in_the_own_subject(client, db):
    response = note(client, ELIF)

    assert response.status_code == 201, response.text
    body = response.json()
    assert (body["teacher_id"], body["teacher_name"]) == (MURAT, "Murat Ercan")
    assert (body["course_id"], body["week_start"]) == (KIM10, WEEK)
    assert notes_in_db(db) == 1


def test_a_teacher_cannot_write_a_note_in_another_subject(client, db):
    assert note(client, ELIF).status_code == 201

    # Murat (Kimya) and Matematik 10. The contract allows 403 or 404 here.
    response = note(client, ELIF, course=MAT10)

    assert response.status_code in (403, 404), response.text
    assert notes_in_db(db) == 1


def test_a_teacher_cannot_write_a_note_for_a_student_of_another_teacher(client, db):
    assert note(client, ELIF).status_code == 201

    # Can is in Kimya 10, but his Kimya teacher is Nurcan.
    response = note(client, CAN)

    assert response.status_code == 404, response.text
    assert notes_in_db(db) == 1


def test_a_note_has_at_most_500_characters(client, db):
    assert note(client, ELIF, text="a" * 500).status_code == 201

    assert note(client, ELIF, text="a" * 501).status_code == 422
    assert note(client, ELIF, text="").status_code == 422
    assert notes_in_db(db) == 1


def test_a_student_cannot_write_a_note(client, db):
    assert note(client, ELIF).status_code == 201

    assert note(client, ELIF, user=ELIF).status_code == 403
    assert notes_in_db(db) == 1

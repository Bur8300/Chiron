"""Course-level token analytics (#189, dashboard.md section 3.1; FR-07, FR-34)."""

import csv
import io

import pytest
from fastapi.testclient import TestClient
from test_dashboard_api import (
    AYSE,
    CAN,
    CLASS_10A,
    CLASS_10B,
    DERYA,
    ELIF,
    HAKAN,
    IRMAK,
    KIM10,
    MAT10,
    MURAT,
    NURCAN,
    SEED,
    bearer,
    uid,
)

from app.ai.gateway import load_settings
from app.main import app

URL = "/api/v1/dashboard/token-analytics"
PERIOD = "from=2026-11-20&to=2026-11-21"

# Rows of the period (Europe/Istanbul = UTC+3; 09:00Z is noon in Istanbul). The rows of SEED
# are on 9 to 13 November, so they are outside the period.
ANALYTICS = f"""
INSERT INTO token_usage
    (id, student_id, course_id, purpose, provider, model, prompt_tokens, completion_tokens,
     cost_usd, created_at)
VALUES
    ('{uid(501)}', '{ELIF}', '{KIM10}', 'question', 'evren', 'm', 1000, 0, 0, '2026-11-20T09:00Z'),
    ('{uid(502)}', '{ELIF}', '{MAT10}', 'question', 'evren', 'm', 2000, 0, 0, '2026-11-20T09:00Z'),
    ('{uid(503)}', '{IRMAK}', '{KIM10}', 'quiz', 'evren', 'm', 3000, 0, 0, '2026-11-21T09:00Z'),
    ('{uid(504)}', '{ELIF}', NULL, 'study_plan', 'evren', 'm', 500, 0, 0, '2026-11-21T09:00Z'),
    ('{uid(505)}', '{CAN}', '{KIM10}', 'question', 'evren', 'm', 4000, 0, 0, '2026-11-21T09:00Z');
"""


@pytest.fixture
def db(app_database, sql):
    sql(SEED)
    sql(ANALYTICS)
    return sql


@pytest.fixture
def client(db):
    with TestClient(app) as client:
        yield client


def report(client: TestClient, user: str, role: str, query: str = PERIOD):
    response = client.get(f"{URL}?{query}", headers=bearer(user, role))
    assert response.status_code == 200, response.text
    return response.json()


def add_students(sql, count: int, tokens: int = 100) -> None:
    """Students of the school with usage in Kimya 10, not assigned to anybody."""
    for n in range(count):
        student, row = uid(600 + n), uid(700 + n)
        sql(
            "INSERT INTO users (id, portal_id, role, first_name, last_name) VALUES "
            f"('{student}', 'OGR-9{n:03}', 'student', 'Ek', 'Öğrenci')"
        )
        sql(
            "INSERT INTO token_usage (id, student_id, course_id, purpose, provider, model, "
            "prompt_tokens, completion_tokens, cost_usd, created_at) VALUES "
            f"('{row}', '{student}', '{KIM10}', 'question', 'evren', 'm', {tokens}, 0, 0, "
            "'2026-11-20T09:00Z')"
        )


# ---------------------------------------------------------------- teacher (FR-07)


def test_teacher_sees_only_the_courses_of_the_own_subject(client):
    body = report(client, MURAT, "teacher")

    # Murat (Kimya): Elif and Irmak in Kimya 10. Not Elif's Matematik or study plan, not Can.
    assert (body["from"], body["to"]) == ("2026-11-20", "2026-11-21")
    assert (body["total_tokens"], body["request_count"]) == (4000, 2)
    assert body["by_course"] == [
        {
            "course_id": KIM10,
            "course_name": "Kimya 10",
            "total_tokens": 4000,
            "average_tokens": 2000.0,
            "request_count": 2,
        }
    ]
    assert [
        (s["student"]["id"], s["total_tokens"], s["request_count"]) for s in body["by_student"]
    ] == [
        (ELIF, 1000, 1),
        (IRMAK, 3000, 1),
    ]


def test_teacher_report_has_classes_and_days(client):
    body = report(client, MURAT, "teacher")

    assert body["by_class"] == [
        {
            "class_id": CLASS_10A,
            "class_name": "10-A",
            "total_tokens": 1000,
            "average_tokens": 1000.0,
            "student_count": 1,
        },
        {
            "class_id": CLASS_10B,
            "class_name": "10-B",
            "total_tokens": 3000,
            "average_tokens": 3000.0,
            "student_count": 1,
        },
    ]
    assert body["daily_series"] == [
        {
            "date": "2026-11-20",
            "total_tokens": 1000,
            "request_count": 1,
            "by_course": [{"course_id": KIM10, "total_tokens": 1000}],
        },
        {
            "date": "2026-11-21",
            "total_tokens": 3000,
            "request_count": 1,
            "by_course": [{"course_id": KIM10, "total_tokens": 3000}],
        },
    ]
    assert body["by_purpose"] == [
        {"purpose": "question", "total_tokens": 1000, "request_count": 1},
        {"purpose": "quiz", "total_tokens": 3000, "request_count": 1},
    ]
    assert [s["top_course_name"] for s in body["by_student"]] == ["Kimya 10", "Kimya 10"]


def test_teacher_sees_the_overall_monthly_quota_percent(client, db):
    """FR-34: the overall percentage, with the usage of all subjects, without their details."""
    db(
        "INSERT INTO token_usage (id, student_id, course_id, purpose, provider, model, "
        "prompt_tokens, completion_tokens, cost_usd, created_at) VALUES "
        f"('{uid(801)}', '{ELIF}', '{MAT10}', 'question', 'evren', 'm', 50000, 0, 0, now()), "
        f"('{uid(802)}', '{ELIF}', '{KIM10}', 'question', 'evren', 'm', 25000, 0, 0, now())"
    )

    body = report(client, MURAT, "teacher")

    limit = load_settings().monthly_token_limit
    elif_row = next(s for s in body["by_student"] if s["student"]["id"] == ELIF)
    assert elif_row["monthly_quota_percent"] == pytest.approx(75000 * 100 / limit)
    irmak_row = next(s for s in body["by_student"] if s["student"]["id"] == IRMAK)
    assert irmak_row["monthly_quota_percent"] == 0


def test_teacher_cannot_use_the_role_filter(client):
    response = client.get(f"{URL}?{PERIOD}&role=student", headers=bearer(MURAT, "teacher"))

    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"


def test_teacher_cannot_filter_a_course_of_another_subject(client):
    response = client.get(f"{URL}?{PERIOD}&course_id={MAT10}", headers=bearer(MURAT, "teacher"))

    assert response.status_code == 403


def test_maths_teacher_sees_only_maths(client):
    body = report(client, HAKAN, "teacher")

    assert [c["course_id"] for c in body["by_course"]] == [MAT10]
    assert body["total_tokens"] == 2000


# ---------------------------------------------------------------- administrator


def test_administrator_sees_all_courses_of_the_assigned_students(client):
    body = report(client, AYSE, "administrator")

    # Ayşe: Elif, Irmak, Derya. Not Can (Kemal). The study plan has no course and comes last.
    assert (body["total_tokens"], body["request_count"]) == (6500, 4)
    assert [
        (c["course_id"], c["total_tokens"], c["average_tokens"]) for c in body["by_course"]
    ] == [
        (KIM10, 4000, 2000.0),
        (MAT10, 2000, 2000.0),
        (None, 500, 500.0),
    ]
    # Every assigned student is in the list, also without usage (UC-10 A1).
    assert [(s["student"]["id"], s["total_tokens"]) for s in body["by_student"]] == [
        (DERYA, 0),
        (ELIF, 3500),
        (IRMAK, 3000),
    ]


def test_administrator_report_has_purposes_course_days_and_top_courses(client):
    body = report(client, AYSE, "administrator")

    # The purposes in the order of the gateway, only with usage (UI-10 purpose chart).
    assert body["by_purpose"] == [
        {"purpose": "question", "total_tokens": 3000, "request_count": 2},
        {"purpose": "quiz", "total_tokens": 3000, "request_count": 1},
        {"purpose": "study_plan", "total_tokens": 500, "request_count": 1},
    ]
    # Each day split by course, in the order of by_course (UI-10 daily chart).
    assert [(d["date"], d["by_course"]) for d in body["daily_series"]] == [
        (
            "2026-11-20",
            [
                {"course_id": KIM10, "total_tokens": 1000},
                {"course_id": MAT10, "total_tokens": 2000},
            ],
        ),
        (
            "2026-11-21",
            [
                {"course_id": KIM10, "total_tokens": 3000},
                {"course_id": None, "total_tokens": 500},
            ],
        ),
    ]
    # The course with the most tokens. Usage without a course does not count.
    assert [(s["student"]["id"], s["top_course_name"]) for s in body["by_student"]] == [
        (DERYA, None),
        (ELIF, "Matematik 10"),
        (IRMAK, "Kimya 10"),
    ]


def test_top_course_is_none_with_only_study_plan_usage(client):
    body = report(client, AYSE, "administrator", f"{PERIOD}&purpose=study_plan")

    elif_row = next(s for s in body["by_student"] if s["student"]["id"] == ELIF)
    assert (elif_row["total_tokens"], elif_row["top_course_name"]) == (500, None)


@pytest.mark.parametrize(
    ("query", "total"),
    [
        (f"course_id={MAT10}", 2000),
        ("purpose=study_plan", 500),
        (f"class_id={CLASS_10B}", 3000),
        (f"student_id={ELIF}", 3500),
        ("role=student", 6500),
    ],
)
def test_administrator_filters(client, query, total):
    assert report(client, AYSE, "administrator", f"{PERIOD}&{query}")["total_tokens"] == total


def test_a_student_not_assigned_gives_an_empty_report(client):
    body = report(client, AYSE, "administrator", f"{PERIOD}&student_id={CAN}")

    assert (body["total_tokens"], body["by_student"]) == (0, [])


def test_administrator_with_role_teacher_sees_the_teachers_of_the_assigned_students(client, db):
    """Decision of Berkay, 21.12.2026: the teachers who teach an assigned student."""
    db(
        "INSERT INTO token_usage (id, student_id, course_id, purpose, provider, model, "
        "prompt_tokens, completion_tokens, cost_usd, created_at) VALUES "
        f"('{uid(901)}', '{MURAT}', '{KIM10}', 'teacher_quiz', 'evren', 'm', 600, 0, 0, "
        "'2026-11-20T09:00Z'), "
        f"('{uid(902)}', '{HAKAN}', '{MAT10}', 'teacher_summary', 'evren', 'm', 400, 0, 0, "
        "'2026-11-20T09:00Z'), "
        f"('{uid(903)}', '{NURCAN}', '{KIM10}', 'teacher_quiz', 'evren', 'm', 900, 0, 0, "
        "'2026-11-20T09:00Z'), "
        f"('{uid(904)}', '{MURAT}', '{KIM10}', 'teacher_quiz', 'evren', 'm', 700, 0, 0, now())"
    )

    teachers = report(client, AYSE, "administrator", f"{PERIOD}&role=teacher")
    students = report(client, AYSE, "administrator")

    # Ayşe's students have Murat (Kimya) and Hakan (Matematik). Nurcan teaches only Can.
    assert [(t["student"]["id"], t["total_tokens"]) for t in teachers["by_student"]] == [
        (HAKAN, 400),
        (MURAT, 600),
    ]
    assert teachers["total_tokens"] == 1000
    assert teachers["global_average_tokens"] is None
    # #215, decision 3: a teacher has the same monthly limit as a student. Only the 700
    # tokens of Murat are in the current month.
    limit = load_settings().monthly_token_limit
    assert [t["monthly_quota_percent"] for t in teachers["by_student"]] == [
        0,
        round(700 * 100 / limit, 2),
    ]
    # Without the role filter the report has only the students.
    assert students["total_tokens"] == 6500


# ---------------------------------------------------------------- global average


def test_no_global_average_with_14_active_students(client, db):
    add_students(db, 11)  # 11 + Elif, Irmak and Can = 14 students with usage.

    assert report(client, AYSE, "administrator")["global_average_tokens"] is None
    assert report(client, MURAT, "teacher")["global_average_tokens"] is None


def test_global_average_with_15_active_students(client, db):
    add_students(db, 12)  # 12 + Elif, Irmak and Can = 15 students with usage.

    # All students of the school, not only the assigned ones.
    admin = report(client, AYSE, "administrator")
    assert admin["global_average_tokens"] == round((1200 + 3500 + 3000 + 4000) / 15, 2)
    # The teacher gets the average of the own subject: Kimya 10 only.
    teacher = report(client, MURAT, "teacher")
    assert teacher["global_average_tokens"] == round((1200 + 1000 + 3000 + 4000) / 15, 2)


# ---------------------------------------------------------------- CSV and errors


@pytest.mark.parametrize(
    ("query", "headers"), [(f"{PERIOD}&format=csv", {}), (PERIOD, {"Accept": "text/csv"})]
)
def test_csv_export_has_one_row_for_each_student(client, query, headers):
    response = client.get(f"{URL}?{query}", headers=bearer(AYSE, "administrator") | headers)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    text = response.content.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    assert len(rows) == 4  # The header and Derya, Elif, Irmak.
    assert rows[2][:4] == ["Elif Aksoy", "10-A", "3500", "3"]


def test_a_student_cannot_see_the_analytics(client):
    response = client.get(f"{URL}?{PERIOD}", headers=bearer(ELIF, "student"))

    assert response.status_code == 403


def test_from_after_to_is_a_validation_error(client):
    response = client.get(
        f"{URL}?from=2026-11-22&to=2026-11-21", headers=bearer(AYSE, "administrator")
    )

    assert response.status_code == 422

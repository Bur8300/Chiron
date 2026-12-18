"""PostgreSQL integration tests for the dashboard API (WBS-7.2, FR-07, FR-27, FR-32 to FR-34)."""

import uuid

import pytest
from fastapi.testclient import TestClient

from app.db.models import User
from app.main import app
from app.services.auth.sessions import create_access_token


def uid(number: int) -> str:
    return str(uuid.UUID(int=number))


CHEMISTRY, MATHS = uid(1), uid(2)
CLASS_10A, CLASS_10B = uid(5), uid(6)
KIM10, MAT10, KIM10_EXTRA = uid(11), uid(12), uid(13)
UNIT_KIM, UNIT_MAT = uid(101), uid(102)
TOPIC_MOL, TOPIC_KANUN, TOPIC_FONK = uid(201), uid(202), uid(203)
ASSESS_K1, ASSESS_K2, ASSESS_M1 = uid(301), uid(302), uid(303)

ELIF, IRMAK, CAN, DERYA = uid(21), uid(22), uid(23), uid(24)
MURAT, GULSEN, HAKAN, NURCAN = uid(31), uid(32), uid(33), uid(34)
AYSE, KEMAL = uid(41), uid(42)

# Assignments:
# - Admin Ayşe: Elif (10-A), Irmak (10-B), Derya (no class, no grades).
# - Admin Kemal: Can (10-A).
# - Teacher Murat (Chemistry): Elif, Irmak.
# - Teacher Gülşen (Chemistry): no students (UC-09 A1).
# - Teacher Hakan (Maths): Elif, Irmak, Can.
# - Teacher Nurcan (Chemistry): Can.
SEED = f"""
INSERT INTO subjects (id, name) VALUES
    ('{CHEMISTRY}', 'Kimya'),
    ('{MATHS}', 'Matematik');
INSERT INTO classes (id, portal_class_id, name, grade_level, section) VALUES
    ('{CLASS_10A}', '10-A', '10-A', 10, 'A'),
    ('{CLASS_10B}', '10-B', '10-B', 10, 'B');
INSERT INTO courses (id, portal_course_id, name, subject_id, grade_level) VALUES
    ('{KIM10}', 'KIM10', 'Kimya 10', '{CHEMISTRY}', 10),
    ('{MAT10}', 'MAT10', 'Matematik 10', '{MATHS}', 10),
    ('{KIM10_EXTRA}', 'KIM10S', 'Seçmeli Kimya 10', '{CHEMISTRY}', 10);
INSERT INTO units (id, portal_unit_id, course_id, name, position) VALUES
    ('{UNIT_KIM}', 'KIM10-U1', '{KIM10}', 'Kimyanın Temel Kanunları', 1),
    ('{UNIT_MAT}', 'MAT10-U1', '{MAT10}', 'Fonksiyonlar', 1);
INSERT INTO topics (id, unit_id, portal_topic_id, name, position) VALUES
    ('{TOPIC_MOL}', '{UNIT_KIM}', 'KIM10-U1-T2', 'Mol Kavramı', 2),
    ('{TOPIC_KANUN}', '{UNIT_KIM}', 'KIM10-U1-T1', 'Kimyanın Temel Kanunları', 1),
    ('{TOPIC_FONK}', '{UNIT_MAT}', 'MAT10-U1-T1', 'Fonksiyon Kavramı', 1);
INSERT INTO users (id, portal_id, role, first_name, last_name, class_id, subject_id) VALUES
    ('{ELIF}', 'OGR-1001', 'student', 'Elif', 'Aksoy', '{CLASS_10A}', NULL),
    ('{IRMAK}', 'OGR-1002', 'student', 'Irmak', 'Yıldırım', '{CLASS_10B}', NULL),
    ('{CAN}', 'OGR-1003', 'student', 'Can', 'Demir', '{CLASS_10A}', NULL),
    ('{DERYA}', 'OGR-1004', 'student', 'Derya', 'Kaya', NULL, NULL),
    ('{MURAT}', 'OGT-2001', 'teacher', 'Murat', 'Ercan', NULL, '{CHEMISTRY}'),
    ('{GULSEN}', 'OGT-2002', 'teacher', 'Gülşen', 'Tekin', NULL, '{CHEMISTRY}'),
    ('{HAKAN}', 'OGT-2003', 'teacher', 'Hakan', 'Özer', NULL, '{MATHS}'),
    ('{NURCAN}', 'OGT-2004', 'teacher', 'Nurcan', 'Bulut', NULL, '{CHEMISTRY}'),
    ('{AYSE}', 'YON-3001', 'administrator', 'Ayşe', 'Tunç', NULL, NULL),
    ('{KEMAL}', 'YON-3002', 'administrator', 'Kemal', 'Ersoy', NULL, NULL);
INSERT INTO student_teachers (student_id, course_id, teacher_id) VALUES
    ('{ELIF}', '{KIM10}', '{MURAT}'),
    ('{ELIF}', '{KIM10_EXTRA}', '{MURAT}'),
    ('{IRMAK}', '{KIM10}', '{MURAT}'),
    ('{CAN}', '{KIM10}', '{NURCAN}'),
    ('{ELIF}', '{MAT10}', '{HAKAN}'),
    ('{IRMAK}', '{MAT10}', '{HAKAN}'),
    ('{CAN}', '{MAT10}', '{HAKAN}');
INSERT INTO student_administrators (student_id, administrator_id) VALUES
    ('{ELIF}', '{AYSE}'),
    ('{IRMAK}', '{AYSE}'),
    ('{DERYA}', '{AYSE}'),
    ('{CAN}', '{KEMAL}');
INSERT INTO assessments
    (id, portal_assessment_id, course_id, class_id, teacher_id, title, type, date)
VALUES
    ('{ASSESS_K1}', 'KIM10-S1', '{KIM10}', '{CLASS_10A}', '{MURAT}',
     'Kimya Sınav 1', 'exam', '2026-10-15'),
    ('{ASSESS_K2}', 'KIM10-KS1', '{KIM10}', '{CLASS_10A}', '{MURAT}',
     'Kimya Kısa Sınav 1', 'quiz', '2026-10-25'),
    ('{ASSESS_M1}', 'MAT10-S1', '{MAT10}', '{CLASS_10A}', '{HAKAN}',
     'Matematik Sınav 1', 'exam', '2026-10-20');
INSERT INTO assessment_topics (assessment_id, topic_id, max_points) VALUES
    ('{ASSESS_K1}', '{TOPIC_KANUN}', 50),
    ('{ASSESS_K1}', '{TOPIC_MOL}', 50),
    ('{ASSESS_K2}', '{TOPIC_MOL}', 30),
    ('{ASSESS_M1}', '{TOPIC_FONK}', 100);
-- Elif:
--   Kimyanın Temel Kanunları: 35 / 50 = 70.0%
--   Mol Kavramı: (20 + 16) / (50 + 30) = 36 / 80 = 45.0%
--   Fonksiyon Kavramı: 82 / 100 = 82.0%
-- Irmak (absent from ASSESS_K2, so denominator for Mol Kavramı is 50 only):
--   Mol Kavramı: 40 / 50 = 80.0%
-- Can (belongs to Nurcan / Kemal):
--   Mol Kavramı: 25 / 50 = 50.0%
INSERT INTO grades (assessment_id, topic_id, student_id, points) VALUES
    ('{ASSESS_K1}', '{TOPIC_KANUN}', '{ELIF}', 35),
    ('{ASSESS_K1}', '{TOPIC_MOL}', '{ELIF}', 20),
    ('{ASSESS_K2}', '{TOPIC_MOL}', '{ELIF}', 16),
    ('{ASSESS_M1}', '{TOPIC_FONK}', '{ELIF}', 82),
    ('{ASSESS_K1}', '{TOPIC_MOL}', '{IRMAK}', 40),
    ('{ASSESS_K1}', '{TOPIC_MOL}', '{CAN}', 25);
-- Token usage (Europe/Istanbul = UTC+3):
--   2026-11-09T20:59:59Z = 2026-11-09 23:59:59+03:00 (before 2026-11-10)
--   2026-11-09T21:00:00Z = 2026-11-10 00:00:00+03:00 (start of 2026-11-10)
--   2026-11-12T20:59:59Z = 2026-11-12 23:59:59+03:00 (end of 2026-11-12)
--   2026-11-12T21:00:00Z = 2026-11-13 00:00:00+03:00 (after 2026-11-12)
INSERT INTO token_usage
    (id, student_id, purpose, provider, model, prompt_tokens, completion_tokens, cost_usd,
     created_at)
VALUES
    ('{uid(401)}', '{ELIF}', 'question', 'evren', 'deepseek', 1000, 200, 0, '2026-11-09T20:59:59Z'),
    ('{uid(402)}', '{ELIF}', 'question', 'evren', 'deepseek', 2000, 500, 0, '2026-11-09T21:00:00Z'),
    ('{uid(403)}', '{ELIF}', 'summary', 'evren', 'deepseek', 4000, 1000, 0, '2026-11-12T20:59:59Z'),
    ('{uid(404)}', '{ELIF}', 'quiz', 'evren', 'deepseek', 3000, 600, 0, '2026-11-12T21:00:00Z'),
    ('{uid(405)}', '{CAN}', 'question', 'evren', 'deepseek', 5000, 400, 0, '2026-11-11T10:00:00Z');
"""


@pytest.fixture
def db(app_database, sql):
    sql(SEED)
    return sql


@pytest.fixture
def client(db):
    with TestClient(app) as client:
        yield client


def bearer(user_id: str, role: str) -> dict[str, str]:
    token = create_access_token(User(id=uuid.UUID(user_id), role=role))
    return {"Authorization": f"Bearer {token}"}


def test_teacher_sees_only_assigned_students_and_own_subject(client: TestClient) -> None:
    response = client.get("/api/v1/dashboard/students", headers=bearer(MURAT, "teacher"))
    assert response.status_code == 200
    body = response.json()
    assert [row["student"]["id"] for row in body] == [ELIF, IRMAK]
    assert [row["student"]["class_name"] for row in body] == ["10-A", "10-B"]

    # Elif has both Chemistry topics in position order, and NO Maths topic.
    elif_topics = body[0]["topics"]
    assert [(t["topic"]["name"], t["subject"]["name"], t["success_rate"]) for t in elif_topics] == [
        ("Kimyanın Temel Kanunları", "Kimya", 70.0),
        ("Mol Kavramı", "Kimya", 45.0),
    ]
    # Irmak was absent from ASSESS_K2, so her Mol Kavramı rate is 40/50 = 80.0%.
    irmak_topics = body[1]["topics"]
    assert [(t["topic"]["name"], t["success_rate"]) for t in irmak_topics] == [
        ("Mol Kavramı", 80.0),
    ]


def test_teacher_with_no_assigned_students_gets_empty_list(client: TestClient) -> None:
    response = client.get("/api/v1/dashboard/students", headers=bearer(GULSEN, "teacher"))
    assert response.status_code == 200
    assert response.json() == []


def test_teacher_class_filter_and_subject_guard(client: TestClient) -> None:
    filtered = client.get(
        f"/api/v1/dashboard/students?class_id={CLASS_10B}", headers=bearer(MURAT, "teacher")
    )
    assert filtered.status_code == 200
    assert [row["student"]["id"] for row in filtered.json()] == [IRMAK]

    forbidden = client.get(
        f"/api/v1/dashboard/students?subject_id={MATHS}", headers=bearer(MURAT, "teacher")
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["code"] == "forbidden"


def test_admin_sees_only_assigned_students_across_all_subjects(client: TestClient) -> None:
    response = client.get("/api/v1/dashboard/students", headers=bearer(AYSE, "administrator"))
    assert response.status_code == 200
    body = response.json()
    # Ordered by first_name, last_name: Derya Kaya, Elif Aksoy, Irmak Yıldırım (never Can).
    assert [row["student"]["id"] for row in body] == [DERYA, ELIF, IRMAK]
    assert body[0]["student"]["class_name"] == ""
    assert body[0]["topics"] == []

    # Elif includes both Kimya and Matematik topics.
    elif_subjects = {t["subject"]["name"] for t in body[1]["topics"]}
    assert elif_subjects == {"Kimya", "Matematik"}

    # Admin subject_id + class_id filter.
    maths_10a = client.get(
        f"/api/v1/dashboard/students?subject_id={MATHS}&class_id={CLASS_10A}",
        headers=bearer(AYSE, "administrator"),
    )
    assert maths_10a.status_code == 200
    rows = maths_10a.json()
    assert [row["student"]["id"] for row in rows] == [ELIF]
    assert [(t["topic"]["name"], t["success_rate"]) for t in rows[0]["topics"]] == [
        ("Fonksiyon Kavramı", 82.0),
    ]


def test_get_single_student_enforces_assignment_and_subject_scope(client: TestClient) -> None:
    # Murat (Chemistry) gets Elif with Chemistry topics only.
    ok_teacher = client.get(f"/api/v1/dashboard/students/{ELIF}", headers=bearer(MURAT, "teacher"))
    assert ok_teacher.status_code == 200
    assert {t["subject"]["name"] for t in ok_teacher.json()["topics"]} == {"Kimya"}

    # Murat cannot read Can (assigned to Nurcan) -> 404 (same as unknown ID).
    unassigned_teacher = client.get(
        f"/api/v1/dashboard/students/{CAN}", headers=bearer(MURAT, "teacher")
    )
    assert unassigned_teacher.status_code == 404
    assert unassigned_teacher.json()["code"] == "not_found"

    # Ayşe (Admin) gets Elif with all subjects, and 404 for Can (assigned to Kemal).
    ok_admin = client.get(
        f"/api/v1/dashboard/students/{ELIF}", headers=bearer(AYSE, "administrator")
    )
    assert ok_admin.status_code == 200
    assert {t["subject"]["name"] for t in ok_admin.json()["topics"]} == {"Kimya", "Matematik"}

    unassigned_admin = client.get(
        f"/api/v1/dashboard/students/{CAN}", headers=bearer(AYSE, "administrator")
    )
    assert unassigned_admin.status_code == 404
    assert unassigned_admin.json()["code"] == "not_found"

    # Unknown student UUID returns the exact same 404 problem (access-privacy.md §6.1).
    unknown_id = uid(9999)
    for staff_id, role in ((MURAT, "teacher"), (AYSE, "administrator")):
        unknown_resp = client.get(
            f"/api/v1/dashboard/students/{unknown_id}", headers=bearer(staff_id, role)
        )
        assert unknown_resp.status_code == 404
        assert unknown_resp.json()["code"] == "not_found"


def test_token_usage_uses_inclusive_istanbul_dates_and_zero_totals(client: TestClient) -> None:
    # Window 2026-11-10..2026-11-12 includes rows 402 (2500) + 403 (5000) = 7500 for Elif,
    # excludes 401 (Nov 9 23:59:59 TR) and 404 (Nov 13 00:00:00 TR).
    # Irmak has zero usage in the period (UC-10 A1). Can belongs to Nurcan, not Murat.
    teacher_resp = client.get(
        "/api/v1/dashboard/token-usage?from=2026-11-10&to=2026-11-12",
        headers=bearer(MURAT, "teacher"),
    )
    assert teacher_resp.status_code == 200
    assert [
        (r["student"]["id"], r["total_tokens"], r["request_count"]) for r in teacher_resp.json()
    ] == [
        (ELIF, 7500, 2),
        (IRMAK, 0, 0),
    ]

    # Empty period gives zero totals for all assigned students of Ayşe.
    empty_resp = client.get(
        "/api/v1/dashboard/token-usage?from=2026-12-01&to=2026-12-05",
        headers=bearer(AYSE, "administrator"),
    )
    assert empty_resp.status_code == 200
    assert [
        (r["student"]["id"], r["total_tokens"], r["request_count"]) for r in empty_resp.json()
    ] == [
        (DERYA, 0, 0),
        (ELIF, 0, 0),
        (IRMAK, 0, 0),
    ]

    # Class filter for Kemal sees Can's 5400 tokens in 10-A.
    kemal_resp = client.get(
        f"/api/v1/dashboard/token-usage?from=2026-11-10&to=2026-11-12&class_id={CLASS_10A}",
        headers=bearer(KEMAL, "administrator"),
    )
    assert kemal_resp.status_code == 200
    assert [
        (r["student"]["id"], r["total_tokens"], r["request_count"]) for r in kemal_resp.json()
    ] == [(CAN, 5400, 1)]

    # Single-day inclusive window (from == to) counts only 2026-11-10 TR (row 402 = 2500 tokens).
    single_day = client.get(
        "/api/v1/dashboard/token-usage?from=2026-11-10&to=2026-11-10",
        headers=bearer(MURAT, "teacher"),
    )
    assert single_day.status_code == 200
    assert [
        (r["student"]["id"], r["total_tokens"], r["request_count"]) for r in single_day.json()
    ] == [(ELIF, 2500, 1), (IRMAK, 0, 0)]

    # Teacher class_id filter and empty-group teacher on /token-usage.
    teacher_class = client.get(
        f"/api/v1/dashboard/token-usage?from=2026-11-10&to=2026-11-12&class_id={CLASS_10B}",
        headers=bearer(MURAT, "teacher"),
    )
    assert teacher_class.status_code == 200
    assert [
        (r["student"]["id"], r["total_tokens"], r["request_count"]) for r in teacher_class.json()
    ] == [(IRMAK, 0, 0)]

    empty_teacher = client.get(
        "/api/v1/dashboard/token-usage?from=2026-11-10&to=2026-11-12",
        headers=bearer(GULSEN, "teacher"),
    )
    assert empty_teacher.status_code == 200
    assert empty_teacher.json() == []


def test_token_usage_handles_max_date_and_rejects_non_iso_dates(db, client: TestClient) -> None:
    # Seed rows on the final Istanbul microsecond of 9999-12-31 (included) and the first
    # microsecond of 10000-01-01 Istanbul (excluded).
    db(
        f"""
        INSERT INTO token_usage
            (id, student_id, purpose, provider, model, prompt_tokens, completion_tokens, cost_usd,
             created_at)
        VALUES
            ('{uid(406)}', '{ELIF}', 'question', 'evren', 'deepseek', 100, 50, 0,
             '9999-12-31T20:59:59.999999Z'),
            ('{uid(407)}', '{ELIF}', 'question', 'evren', 'deepseek', 900, 100, 0,
             '9999-12-31T21:00:00Z');
        """
    )

    max_resp = client.get(
        "/api/v1/dashboard/token-usage?from=2026-11-10&to=9999-12-31",
        headers=bearer(AYSE, "administrator"),
    )
    assert max_resp.status_code == 200
    # Elif gets rows 402 (2500) + 403 (5000) + 404 (3600) + 406 (150) = 11250 across 4 requests.
    assert [
        (r["student"]["id"], r["total_tokens"], r["request_count"]) for r in max_resp.json()
    ] == [
        (DERYA, 0, 0),
        (ELIF, 11250, 4),
        (IRMAK, 0, 0),
    ]

    # Minimum Python date (0001-01-01) must not overflow asyncpg UTC conversion.
    # Elif gets rows 401 (1200) + 402 (2500) = 3700 across 2 requests; Derya and Irmak get 0.
    min_resp = client.get(
        "/api/v1/dashboard/token-usage?from=0001-01-01&to=2026-11-10",
        headers=bearer(AYSE, "administrator"),
    )
    assert min_resp.status_code == 200
    assert [
        (r["student"]["id"], r["total_tokens"], r["request_count"]) for r in min_resp.json()
    ] == [
        (DERYA, 0, 0),
        (ELIF, 3700, 2),
        (IRMAK, 0, 0),
    ]

    for bad_url in (
        "/api/v1/dashboard/token-usage?from=0&to=2026-11-10",
        "/api/v1/dashboard/token-usage?from=2026-11-10&to=2026-11-10T00:00:00",
    ):
        resp = client.get(bad_url, headers=bearer(AYSE, "administrator"))
        assert resp.status_code == 422, bad_url
        assert resp.json()["code"] == "validation_error"


def test_student_gets_403_on_all_dashboard_endpoints(client: TestClient) -> None:
    for url in (
        "/api/v1/dashboard/students",
        f"/api/v1/dashboard/students/{ELIF}",
        "/api/v1/dashboard/token-usage?from=2026-11-01&to=2026-11-30",
    ):
        response = client.get(url, headers=bearer(ELIF, "student"))
        assert response.status_code == 403, url
        assert response.json()["code"] == "forbidden"

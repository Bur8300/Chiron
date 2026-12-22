"""The teacher source endpoints of the contract (#187, FR-42, FR-07; sources.md 5.6).

The people come from test_dashboard_api.py. Murat teaches both chemistry courses: Kimya 10 to
Elif (10-A) and Irmak (10-B), and Seçmeli Kimya 10 only to Elif. Can (10-A) has Nurcan.
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from redis import Redis
from test_dashboard_api import (
    CAN,
    CHEMISTRY,
    CLASS_10A,
    CLASS_10B,
    ELIF,
    GULSEN,
    IRMAK,
    KIM10,
    KIM10_EXTRA,
    MAT10,
    MURAT,
    NURCAN,
    SEED,
    bearer,
    uid,
)

from app.ai.rag.office import detect_format
from app.api import sources
from app.db.models import MAX_SOURCE_BYTES
from app.db.session import session_factory
from app.main import app
from app.worker import queue

PDF = b"%PDF-1.7 test"
KIM10_REF = {"id": KIM10, "name": "Kimya 10", "subject": {"id": CHEMISTRY, "name": "Kimya"}}
EXTRA_REF = {**KIM10_REF, "id": KIM10_EXTRA, "name": "Seçmeli Kimya 10"}
REF_10A, REF_10B = {"id": CLASS_10A, "name": "10-A"}, {"id": CLASS_10B, "name": "10-B"}


@pytest.fixture
def db(app_database, redis_url, sql, tmp_path, monkeypatch):
    monkeypatch.delenv("GCS_BUCKET", raising=False)
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path))
    sql(SEED)
    return sql


@pytest.fixture
def client(db):
    with TestClient(app) as client:
        yield client


def path(course: str = KIM10) -> str:
    return f"/api/v1/teacher/courses/{course}/sources"


def upload(client, target: dict, *, teacher=MURAT, course=KIM10, data=PDF, name="ders.pdf"):
    return client.post(
        path(course), files={"file": (name, data)}, data=target, headers=bearer(teacher, "teacher")
    )


def add_source(sql, owner: str, number: int, course: str = KIM10) -> str:
    source = uid(number)
    sql(
        "INSERT INTO sources (id, student_id, course_id, file_name, format, size_bytes, "
        f"storage_key, status) VALUES ('{source}', '{owner}', '{course}', 'ders.pdf', 'pdf', 1, "
        f"'key-{number}', 'ready')"
    )
    return source


def shares(sql) -> list[tuple]:
    rows = sql("SELECT source_id, course_id, shared_by, class_id, student_id FROM source_shares")
    return sorted(tuple(value and str(value) for value in row) for row in rows)


def assert_problem(response, status: int, code: str) -> None:
    assert (response.status_code, response.json()["code"]) == (status, code), response.text


def assert_nothing_saved(sql, tmp_path) -> None:
    for table in ("sources", "source_shares", "jobs", "storage_deletions"):
        assert sql(f"SELECT 1 FROM {table}") == [], table
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []


# ---------------------------------------------------------------- listTeacherCourses


def test_the_teacher_lists_the_courses_of_the_subject(client):
    def courses(teacher: str) -> list[dict]:
        response = client.get("/api/v1/teacher/courses", headers=bearer(teacher, "teacher"))
        assert response.status_code == 200, response.text
        return response.json()

    assert courses(MURAT) == [
        {**KIM10_REF, "classes": [REF_10A, REF_10B]},
        {**EXTRA_REF, "classes": [REF_10A]},
    ]
    # A teacher with no assigned student sees the courses with no class (UC-09 A1).
    assert courses(GULSEN) == [{**KIM10_REF, "classes": []}, {**EXTRA_REF, "classes": []}]


# ---------------------------------------------------------------- uploadTeacherSource


def test_upload_shares_with_a_class(client, db, tmp_path, redis_url):
    response = upload(client, {"class_id": CLASS_10A})

    assert response.status_code == 202, response.text
    body = response.json()
    assert (body["course_id"], body["file_name"], body["format"]) == (KIM10, "ders.pdf", "pdf")
    assert (body["status"], body["shared_by"]) == ("processing", None)
    [source] = db("SELECT id, student_id, storage_key, job_id FROM sources")
    assert (str(source["id"]), str(source["student_id"])) == (body["id"], MURAT)
    assert (tmp_path / source["storage_key"]).read_bytes() == PDF
    assert db("SELECT 1 FROM storage_deletions") == []
    assert shares(db) == [(body["id"], KIM10, MURAT, CLASS_10A, None)]

    [job] = db("SELECT id, user_id, type, status FROM jobs")
    assert (str(job["id"]), str(job["user_id"])) == (body["job_id"], MURAT)
    assert (job["type"], job["status"]) == ("source_processing", "waiting")
    with Redis.from_url(redis_url, decode_responses=True) as redis:
        assert redis.lrange(queue.QUEUE_KEY, 0, -1) == [body["job_id"]]


def test_upload_shares_with_students(client, db):
    response = upload(client, {"student_ids": [ELIF, IRMAK]})

    assert response.status_code == 202, response.text
    source = response.json()["id"]
    assert shares(db) == [
        (source, KIM10, MURAT, None, ELIF),
        (source, KIM10, MURAT, None, IRMAK),
    ]


@pytest.mark.parametrize(
    "target",
    [
        {},
        {"class_id": CLASS_10A, "student_ids": [ELIF]},
        {"class_id": "10-A"},
        {"class_id": [CLASS_10A, CLASS_10B]},
        {"student_ids": [ELIF, "Irmak"]},
        {"student_ids": [ELIF, ELIF]},
    ],
    ids=["none", "both", "class not a UUID", "two classes", "student not a UUID", "same student"],
)
def test_a_wrong_target_is_a_validation_error(client, db, tmp_path, target):
    assert_problem(upload(client, target), 422, "validation_error")
    assert_nothing_saved(db, tmp_path)


@pytest.mark.parametrize(
    ("course", "target"),
    [
        (KIM10, {"student_ids": [CAN]}),
        (KIM10, {"student_ids": [ELIF, CAN]}),
        (KIM10, {"student_ids": [uid(999)]}),
        (KIM10_EXTRA, {"student_ids": [IRMAK]}),
        (KIM10, {"class_id": uid(999)}),
        (KIM10_EXTRA, {"class_id": CLASS_10B}),
    ],
    ids=[
        "student of another teacher",
        "one student of another teacher",
        "unknown student",
        "student of another course",
        "unknown class",
        "class with no student in the course",
    ],
)
def test_a_target_outside_the_scope_is_not_found(client, db, tmp_path, course, target):
    assert_problem(upload(client, target, course=course), 404, "not_found")
    assert_nothing_saved(db, tmp_path)


@pytest.mark.parametrize("course", [MAT10, uid(999)])
def test_a_course_of_another_subject_is_not_found(client, db, tmp_path, course):
    assert_problem(upload(client, {"class_id": CLASS_10A}, course=course), 404, "not_found")
    listed = client.get(path(course), headers=bearer(MURAT, "teacher"))
    assert_problem(listed, 404, "not_found")
    assert_nothing_saved(db, tmp_path)


def test_the_teacher_has_the_limits_of_a_student(client, db, tmp_path):
    target = {"class_id": CLASS_10A}
    too_large = upload(client, target, data=PDF.ljust(MAX_SOURCE_BYTES + 1, b"x"))
    assert_problem(too_large, 413, "file_too_large")
    assert_problem(upload(client, target, name="ders.txt"), 415, "unsupported_format")
    assert_nothing_saved(db, tmp_path)

    for number in range(820, 839):  # 19 sources. The other course does not count.
        add_source(db, MURAT, number)
    add_source(db, MURAT, 839, KIM10_EXTRA)
    assert upload(client, target).status_code == 202
    assert_problem(upload(client, target), 409, "source_limit_reached")


def test_a_file_at_the_limit_with_200_students_is_accepted(client, db):
    students = [str(uuid.uuid4()) for _ in range(200)]
    users = ", ".join(
        f"('{student}', 'OGR-{number}', 'student', 'Ad', 'Soyad', '{CLASS_10A}')"
        for number, student in enumerate(students, start=5000)
    )
    db(
        "INSERT INTO users (id, portal_id, role, first_name, last_name, class_id) VALUES " + users,
        "INSERT INTO student_teachers (student_id, course_id, teacher_id) VALUES "
        + ", ".join(f"('{student}', '{KIM10}', '{MURAT}')" for student in students),
    )

    response = upload(client, {"student_ids": students}, data=PDF.ljust(MAX_SOURCE_BYTES, b"x"))

    assert response.status_code == 202, response.text
    assert len(shares(db)) == 200


def test_the_file_check_keeps_no_database_connection(client, monkeypatch):
    """The check can take seconds, and the pool has 6 connections (deployment.md, section 4)."""
    in_use = []

    def check(data: bytes):
        in_use.append(session_factory().kw["bind"].pool.checkedout())
        return detect_format(data)

    monkeypatch.setattr(sources, "detect_format", check)

    assert upload(client, {"class_id": CLASS_10A}).status_code == 202
    assert in_use == [0]


# ---------------------------------------------------------------- list and delete


def test_the_list_has_only_the_own_sources(client, db):
    own = add_source(db, MURAT, 801)
    add_source(db, MURAT, 802, KIM10_EXTRA)
    add_source(db, ELIF, 803)
    add_source(db, NURCAN, 804)

    def listed(teacher: str) -> list[str]:
        response = client.get(path(), headers=bearer(teacher, "teacher"))
        assert response.status_code == 200, response.text
        return [source["id"] for source in response.json()]

    assert listed(MURAT) == [own]
    assert listed(GULSEN) == []


def test_the_teacher_deletes_a_source_with_its_shares(client, db):
    source = upload(client, {"class_id": CLASS_10A}).json()["id"]
    db(f"INSERT INTO passages (source_id, position, text, page) VALUES ('{source}', 1, 'Mol', 1)")
    [row] = db("SELECT storage_key FROM sources")

    response = client.delete(f"/api/v1/teacher/sources/{source}", headers=bearer(MURAT, "teacher"))

    assert response.status_code == 204, response.text
    for table in ("sources", "passages", "source_shares"):
        assert db(f"SELECT 1 FROM {table}") == [], table
    assert [r["storage_key"] for r in db("SELECT storage_key FROM storage_deletions")] == [
        row["storage_key"]
    ]


def test_a_teacher_cannot_delete_a_source_of_another_user(client, db):
    for source in (add_source(db, ELIF, 803), add_source(db, NURCAN, 804)):
        response = client.delete(
            f"/api/v1/teacher/sources/{source}", headers=bearer(MURAT, "teacher")
        )
        assert_problem(response, 404, "not_found")
    assert len(db("SELECT 1 FROM sources")) == 2

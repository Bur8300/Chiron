"""Tests of the assignments and the account deletion (WBS-2.3, FR-07 to FR-09, UC-02)."""

import asyncio
import threading
import time
import uuid
from contextlib import contextmanager

import asyncpg
import pytest
from fastapi.testclient import TestClient

from app.db.models import User
from app.main import app
from app.services.auth.sessions import create_access_token
from app.worker import queue, runner


def uid(number: int) -> str:
    return str(uuid.UUID(int=number))


CHEMISTRY, MATHS, PHYSICS = uid(1), uid(2), uid(3)
CLASS = uid(5)
KIM10, MAT10, KIM_EXTRA, FIZ10 = uid(11), uid(12), uid(13), uid(14)
ELIF, IRMAK, OTHER, NO_CLASS = uid(21), uid(22), uid(23), uid(24)
MURAT, GULSEN, HAKAN, NURCAN = uid(31), uid(32), uid(33), uid(34)
AYSE, KEMAL = uid(41), uid(42)
JOB = uid(51)

# Ayşe has Murat and Gülşen (chemistry), Hakan (maths) and the students Elif, Irmak and NO_CLASS.
# Kemal has Nurcan (chemistry) and the student OTHER.
SEED = f"""
INSERT INTO subjects (id, name) VALUES
    ('{CHEMISTRY}', 'Kimya'), ('{MATHS}', 'Matematik'), ('{PHYSICS}', 'Fizik');
INSERT INTO classes (id, portal_class_id, name, grade_level, section)
    VALUES ('{CLASS}', '10-A', '10-A', 10, 'A');
INSERT INTO courses (id, portal_course_id, name, subject_id, grade_level) VALUES
    ('{KIM10}', 'KIM10', 'Kimya 10', '{CHEMISTRY}', 10),
    ('{MAT10}', 'MAT10', 'Matematik 10', '{MATHS}', 10),
    ('{KIM_EXTRA}', 'KIM10S', 'Seçmeli Kimya 10', '{CHEMISTRY}', 10),
    ('{FIZ10}', 'FIZ10', 'Fizik 10', '{PHYSICS}', 10);
INSERT INTO users (id, portal_id, role, first_name, last_name, class_id, subject_id) VALUES
    ('{ELIF}', 'OGR-1001', 'student', 'Elif', 'Aksoy', '{CLASS}', NULL),
    ('{IRMAK}', 'OGR-1002', 'student', 'Irmak', 'Yıldırım', '{CLASS}', NULL),
    ('{OTHER}', 'OGR-1003', 'student', 'Can', 'Demir', '{CLASS}', NULL),
    ('{NO_CLASS}', 'OGR-1004', 'student', 'Derya', 'Kaya', NULL, NULL),
    ('{MURAT}', 'OGT-2001', 'teacher', 'Murat', 'Ercan', NULL, '{CHEMISTRY}'),
    ('{GULSEN}', 'OGT-2002', 'teacher', 'Gülşen', 'Tekin', NULL, '{CHEMISTRY}'),
    ('{HAKAN}', 'OGT-2003', 'teacher', 'Hakan', 'Özer', NULL, '{MATHS}'),
    ('{NURCAN}', 'OGT-2004', 'teacher', 'Nurcan', 'Bulut', NULL, '{CHEMISTRY}'),
    ('{AYSE}', 'YON-3001', 'administrator', 'Ayşe', 'Tunç', NULL, NULL),
    ('{KEMAL}', 'YON-3002', 'administrator', 'Kemal', 'Ersoy', NULL, NULL);
INSERT INTO teaching_assignments (course_id, class_id, teacher_id) VALUES
    ('{KIM10}', '{CLASS}', '{MURAT}'), ('{KIM_EXTRA}', '{CLASS}', '{MURAT}'),
    ('{MAT10}', '{CLASS}', '{HAKAN}');
INSERT INTO student_teachers (student_id, course_id, teacher_id)
    SELECT s.id, t.course_id, t.teacher_id FROM users s, teaching_assignments t
    WHERE s.class_id IS NOT NULL;
INSERT INTO teacher_administrators (teacher_id, administrator_id) VALUES
    ('{MURAT}', '{AYSE}'), ('{GULSEN}', '{AYSE}'), ('{HAKAN}', '{AYSE}'), ('{NURCAN}', '{KEMAL}');
INSERT INTO student_administrators (student_id, administrator_id) VALUES
    ('{ELIF}', '{AYSE}'), ('{IRMAK}', '{AYSE}'), ('{NO_CLASS}', '{AYSE}'), ('{OTHER}', '{KEMAL}');
"""


@pytest.fixture
def db(app_database, redis_url, sql):
    sql(SEED)
    return sql


@pytest.fixture
def client(db):
    with TestClient(app) as client:
        yield client


def bearer(user_id: str = AYSE) -> dict[str, str]:
    token = create_access_token(User(id=uuid.UUID(user_id), role="administrator"))
    return {"Authorization": f"Bearer {token}"}


def tree(client, admin: str = AYSE) -> dict:
    response = client.get("/api/v1/admin/assignments", headers=bearer(admin))
    assert response.status_code == 200, response.text
    return response.json()


def students_of(body: dict, teacher: str) -> list[str]:
    return [s["id"] for t in body["teachers"] if t["id"] == teacher for s in t["students"]]


def missing(body: dict) -> dict[str, dict[str, str | None]]:
    """The unassigned students: subject name -> name of the teacher in another group."""
    return {
        student["id"]: {
            item["subject"]["name"]: item.get("teacher_name") for item in student["subjects"]
        }
        for student in body["unassigned_students"]
    }


def set_teacher(client, student: str, teacher: str, admin: str = AYSE):
    return client.put(
        f"/api/v1/admin/students/{student}/teacher",
        json={"teacher_id": teacher},
        headers=bearer(admin),
    )


def set_administrator(client, kind: str, person: str, target: str, admin: str = AYSE):
    return client.put(
        f"/api/v1/admin/{kind}/{person}/administrator",
        json={"administrator_id": target},
        headers=bearer(admin),
    )


def delete_user(client, user: str, admin: str = AYSE):
    return client.delete(f"/api/v1/admin/users/{user}", headers=bearer(admin))


def teachers_in_db(db, student: str) -> dict[str, str]:
    rows = db(f"SELECT course_id, teacher_id FROM student_teachers WHERE student_id = '{student}'")
    return {str(row["course_id"]): str(row["teacher_id"]) for row in rows}


def count(db, table: str, where: str = "true") -> int:
    return db(f"SELECT count(*) AS n FROM {table} WHERE {where}")[0]["n"]


def assert_problem(response, status: int, code: str) -> None:
    assert response.status_code == status, response.text
    assert response.json()["code"] == code


# ---------------------------------------------------------------- getAssignments


def test_tree_has_the_teachers_of_the_group_in_the_order_of_the_names(client) -> None:
    body = tree(client)
    assert [t["full_name"] for t in body["teachers"]] == [
        "Gülşen Tekin",
        "Hakan Özer",
        "Murat Ercan",
    ]
    assert body["teachers"][1]["subject"] == {"id": MATHS, "name": "Matematik"}
    assert body["administrators"] == [{"id": KEMAL, "full_name": "Kemal Ersoy"}]


def test_tree_shows_only_the_students_of_the_administrator(client) -> None:
    """Murat also teaches OTHER, but OTHER has another administrator (FR-07)."""
    body = tree(client)
    assert students_of(body, MURAT) == [ELIF, IRMAK]
    assert students_of(body, GULSEN) == []
    assert body["teachers"][2]["students"][0] == {
        "id": ELIF,
        "full_name": "Elif Aksoy",
        "class_name": "10-A",
    }
    assert OTHER not in str(body)


def test_a_student_with_no_class_is_in_the_unassigned_list(client) -> None:
    body = tree(client)
    assert body["unassigned_students"] == [
        {"id": NO_CLASS, "full_name": "Derya Kaya", "class_name": "", "subjects": []}
    ]


def test_a_student_without_a_teacher_has_the_subject(client, db) -> None:
    db(f"DELETE FROM student_teachers WHERE student_id = '{ELIF}' AND course_id = '{MAT10}'")
    body = tree(client)
    assert missing(body)[ELIF] == {"Matematik": None}
    assert students_of(body, MURAT) == [ELIF, IRMAK]
    assert students_of(body, HAKAN) == [IRMAK]


def test_a_student_with_a_teacher_of_another_group_stays_visible(client) -> None:
    """Kemal sees OTHER. Murat and Hakan teach OTHER, but they are in the group of Ayşe."""
    assert missing(tree(client, KEMAL)) == {
        OTHER: {"Kimya": "Murat Ercan", "Matematik": "Hakan Özer"}
    }


# ---------------------------------------------------------------- setStudentTeacher


def test_student_moves_to_another_teacher_in_all_courses_of_the_subject(client, db) -> None:
    assert set_teacher(client, ELIF, GULSEN).status_code == 204
    assert teachers_in_db(db, ELIF) == {KIM10: GULSEN, KIM_EXTRA: GULSEN, MAT10: HAKAN}
    assert teachers_in_db(db, IRMAK)[KIM10] == MURAT
    body = tree(client)
    assert students_of(body, GULSEN) == [ELIF]
    assert students_of(body, MURAT) == [IRMAK]


def test_student_gets_no_course_of_other_classes_or_students(client, db) -> None:
    other_class, other_course, old_course = uid(6), uid(15), uid(16)
    db(
        "INSERT INTO classes (id, portal_class_id, name, grade_level, section) "
        f"VALUES ('{other_class}', '11-A', '11-A', 11, 'A')",
        "INSERT INTO courses (id, portal_course_id, name, subject_id, grade_level) VALUES "
        f"('{other_course}', 'KIM11', 'Kimya 11', '{CHEMISTRY}', 11), "
        f"('{old_course}', 'KIM09', 'Kimya 9', '{CHEMISTRY}', 9)",
        f"UPDATE users SET class_id = '{other_class}' WHERE id = '{OTHER}'",
        "INSERT INTO teaching_assignments (course_id, class_id, teacher_id) "
        f"VALUES ('{other_course}', '{other_class}', '{MURAT}')",
        "INSERT INTO student_teachers (student_id, course_id, teacher_id) "
        f"VALUES ('{OTHER}', '{old_course}', '{MURAT}')",
    )
    assert set_teacher(client, ELIF, GULSEN).status_code == 204
    assert teachers_in_db(db, ELIF) == {KIM10: GULSEN, KIM_EXTRA: GULSEN, MAT10: HAKAN}


def test_student_without_a_teacher_gets_one(client, db) -> None:
    db(f"DELETE FROM student_teachers WHERE student_id = '{ELIF}'")
    assert set_teacher(client, ELIF, GULSEN).status_code == 204
    assert teachers_in_db(db, ELIF) == {KIM10: GULSEN, KIM_EXTRA: GULSEN}


def test_old_rows_of_the_subject_move_too(client, db) -> None:
    """The student changed the class. The old teacher must not see the student (UC-02)."""
    db(f"DELETE FROM teaching_assignments WHERE course_id = '{KIM_EXTRA}'")
    assert set_teacher(client, ELIF, GULSEN).status_code == 204
    assert teachers_in_db(db, ELIF)[KIM_EXTRA] == GULSEN


@pytest.mark.parametrize("teacher", [NURCAN, IRMAK, AYSE, uid(999)])
def test_teacher_outside_the_group_is_refused(client, db, teacher) -> None:
    before = teachers_in_db(db, ELIF)
    assert_problem(set_teacher(client, ELIF, teacher), 409, "teacher_not_in_group")
    assert teachers_in_db(db, ELIF) == before


@pytest.mark.parametrize("student", [OTHER, MURAT, uid(999)])
def test_student_outside_the_group_is_not_found(client, db, student) -> None:
    before = teachers_in_db(db, OTHER)
    assert_problem(set_teacher(client, student, GULSEN), 404, "not_found")
    assert teachers_in_db(db, OTHER) == before


def test_student_without_a_course_in_the_subject_is_not_found(client, db) -> None:
    db(f"UPDATE users SET subject_id = '{PHYSICS}' WHERE id = '{GULSEN}'")
    assert_problem(set_teacher(client, ELIF, GULSEN), 404, "not_found")


# ---------------------------------------------------------------- administrators


def test_teacher_moves_and_the_students_stay(client, db) -> None:
    """UC-02 A3."""
    assert set_administrator(client, "teachers", MURAT, KEMAL).status_code == 204
    body = tree(client)
    assert MURAT not in [t["id"] for t in body["teachers"]]
    assert missing(body)[ELIF] == {"Kimya": "Murat Ercan"}
    assert teachers_in_db(db, ELIF)[KIM10] == MURAT
    assert students_of(tree(client, KEMAL), MURAT) == [OTHER]


def test_student_moves_and_the_teachers_stay(client, db) -> None:
    before = teachers_in_db(db, ELIF)
    assert set_administrator(client, "students", ELIF, KEMAL).status_code == 204
    assert ELIF not in str(tree(client))
    assert ELIF in missing(tree(client, KEMAL))
    assert teachers_in_db(db, ELIF) == before


@pytest.mark.parametrize(
    ("kind", "person"),
    [("teachers", NURCAN), ("teachers", ELIF), ("students", OTHER), ("students", MURAT)],
)
def test_a_person_outside_the_group_does_not_move(client, db, kind, person) -> None:
    assert_problem(set_administrator(client, kind, person, AYSE), 404, "not_found")
    assert count(db, "teacher_administrators", f"administrator_id = '{AYSE}'") == 3
    assert count(db, "student_administrators", f"administrator_id = '{AYSE}'") == 3


@pytest.mark.parametrize(("kind", "person"), [("teachers", MURAT), ("students", ELIF)])
@pytest.mark.parametrize("target", [HAKAN, uid(999)])
def test_the_target_must_be_an_administrator(client, kind, person, target) -> None:
    assert_problem(set_administrator(client, kind, person, target), 404, "not_found")


# ---------------------------------------------------------------- deleteUser


def add_files(db) -> None:
    db(
        f"INSERT INTO jobs (id, user_id, type, status) "
        f"VALUES ('{JOB}', '{ELIF}', 'summary', 'done')",
        "INSERT INTO sources (student_id, course_id, file_name, format, size_bytes, storage_key, "
        f"status) VALUES ('{ELIF}', '{KIM10}', 'a.pdf', 'pdf', 1, 'elif-source', 'ready'), "
        f"('{IRMAK}', '{KIM10}', 'b.pdf', 'pdf', 1, 'irmak-source', 'ready')",
        "INSERT INTO summaries (student_id, course_id, job_id, pdf_storage_key, source_count) "
        f"VALUES ('{ELIF}', '{KIM10}', '{JOB}', 'elif-summary', 1), "
        f"('{ELIF}', '{KIM10}', '{JOB}', NULL, 1)",
    )


def test_deleting_a_student_keeps_the_keys_of_the_files(client, db) -> None:
    add_files(db)
    assert delete_user(client, ELIF).status_code == 204
    assert count(db, "users", f"id = '{ELIF}'") == 0
    assert count(db, "sources") == 1
    keys = {row["storage_key"] for row in db("SELECT storage_key FROM storage_deletions")}
    assert keys == {"elif-source", "elif-summary"}


def test_deleted_student_cannot_use_the_session(client) -> None:
    headers = bearer(ELIF)
    assert client.get("/api/v1/me", headers=headers).status_code == 200
    delete_user(client, ELIF)
    assert client.get("/api/v1/me", headers=headers).status_code == 401


def test_deleting_a_teacher_leaves_the_students_without_a_teacher(client) -> None:
    assert delete_user(client, MURAT).status_code == 204
    assert missing(tree(client))[ELIF] == {"Kimya": None}


def test_deleting_a_teacher_deletes_the_shared_sources(client, db) -> None:
    """The answer of the student stays without the citation (#187, sources.md 5.6)."""
    source, passage, question = uid(901), uid(902), uid(903)
    db(
        "INSERT INTO sources (id, student_id, course_id, file_name, format, size_bytes, "
        f"storage_key, status) VALUES ('{source}', '{MURAT}', '{KIM10}', 'ders.pdf', 'pdf', 1, "
        "'murat-source', 'ready')",
        "INSERT INTO source_shares (source_id, course_id, shared_by, student_id) "
        f"VALUES ('{source}', '{KIM10}', '{MURAT}', '{ELIF}')",
        "INSERT INTO passages (id, source_id, position, text, page) "
        f"VALUES ('{passage}', '{source}', 1, 'Mol', 1)",
        "INSERT INTO questions (id, student_id, course_id, question, answer, has_answer) "
        f"VALUES ('{question}', '{ELIF}', '{KIM10}', 'Mol nedir?', 'Bir birimdir [1].', true)",
        "INSERT INTO question_citations (question_id, marker, passage_id) "
        f"VALUES ('{question}', 1, '{passage}')",
    )

    assert delete_user(client, MURAT).status_code == 204

    for table in ("sources", "source_shares", "passages", "question_citations"):
        assert count(db, table) == 0, table
    assert count(db, "questions", f"id = '{question}'") == 1
    assert [r["storage_key"] for r in db("SELECT storage_key FROM storage_deletions")] == [
        "murat-source"
    ]


@pytest.mark.parametrize("user", [AYSE, KEMAL])
def test_administrator_accounts_cannot_be_deleted(client, db, user) -> None:
    assert_problem(delete_user(client, user), 403, "forbidden")
    assert count(db, "users", "role = 'administrator'") == 2


@pytest.mark.parametrize("user", [OTHER, NURCAN, uid(999)])
def test_accounts_outside_the_group_are_not_found(client, db, user) -> None:
    assert_problem(delete_user(client, user), 404, "not_found")
    assert count(db, "users") == 10


@contextmanager
def open_transaction(database_url: str, *statements: str):
    """Another process: it runs the first statement, and the others after 0.7 seconds.

    Then it commits. The block runs after the first statement. Errors of the process fail the test.
    """
    first_done, errors = threading.Event(), []

    async def go() -> None:
        connection = await asyncpg.connect(database_url.replace("postgresql+asyncpg", "postgresql"))
        try:
            async with connection.transaction():
                await connection.execute(statements[0])
                first_done.set()
                await asyncio.sleep(0.7)
                for statement in statements[1:]:
                    await connection.execute(statement)
        except asyncpg.PostgresError as error:
            errors.append(error)
        finally:
            await connection.close()

    thread = threading.Thread(target=lambda: asyncio.run(go()))
    thread.start()
    assert first_done.wait(5)
    yield
    thread.join()
    assert errors == []


def test_a_file_that_a_job_saves_during_the_deletion_is_not_lost(client, db, app_database) -> None:
    add_files(db)
    late = "UPDATE summaries SET pdf_storage_key = 'late' WHERE pdf_storage_key IS NULL"
    with open_transaction(app_database, late):
        assert delete_user(client, ELIF).status_code == 204
    assert count(db, "storage_deletions", "storage_key = 'late'") == 1


def test_an_upload_during_the_deletion_is_not_lost(client, db, app_database) -> None:
    upload = (
        "INSERT INTO sources (student_id, course_id, file_name, format, size_bytes, storage_key, "
        f"status) VALUES ('{ELIF}', '{KIM10}', 'a.pdf', 'pdf', 1, 'late', 'processing')"
    )
    with open_transaction(app_database, upload):
        assert delete_user(client, ELIF).status_code == 204
    assert count(db, "sources") == 0
    assert count(db, "storage_deletions", "storage_key = 'late'") == 1


def test_deletion_and_a_failing_job_do_not_block_each_other(client, db, app_database) -> None:
    """The worker locks the job first and then its source."""
    add_files(db)
    with open_transaction(
        app_database,
        f"UPDATE jobs SET status = 'failed' WHERE id = '{JOB}'",
        f"UPDATE sources SET status = 'failed' WHERE student_id = '{ELIF}'",
    ):
        assert delete_user(client, ELIF).status_code == 204


def test_deletion_and_the_token_record_of_a_job_do_not_block_each_other(
    client, db, app_database
) -> None:
    """The insert locks the job first and then the user (the order of its foreign keys)."""
    add_files(db)
    with open_transaction(
        app_database,
        f"SELECT 1 FROM jobs WHERE id = '{JOB}' FOR KEY SHARE",
        "INSERT INTO token_usage (student_id, job_id, purpose, provider, model, prompt_tokens, "
        f"completion_tokens) VALUES ('{ELIF}', '{JOB}', 'summary', 'p', 'm', 1, 1)",
    ):
        assert delete_user(client, ELIF).status_code == 204


def test_deletion_locks_the_jobs_in_the_order_of_the_ids(client, db, app_database) -> None:
    """The sweeper uses the same order, so the two cannot wait for each other."""
    low, high = uid(60), uid(61)
    # The high ID is first in the table. Without ORDER BY, the deletion locks it first.
    for job in (high, low):
        db(
            "INSERT INTO jobs (id, user_id, type, status) "
            f"VALUES ('{job}', '{ELIF}', 'quiz', 'running')"
        )
    with open_transaction(
        app_database,
        f"SELECT 1 FROM jobs WHERE id = '{low}' FOR UPDATE",
        f"SELECT 1 FROM jobs WHERE id = '{high}' FOR UPDATE",
    ):
        assert delete_user(client, ELIF).status_code == 204


def test_the_sweeper_locks_the_jobs_in_the_order_of_the_ids(db, redis_url, app_database) -> None:
    low, high = uid(60), uid(61)
    for job in (high, low):
        db(
            "INSERT INTO jobs (id, user_id, type, status, started_at) "
            f"VALUES ('{job}', '{ELIF}', 'quiz', 'running', now() - interval '1 hour')"
        )

    async def sweep() -> None:
        async with queue.connect() as redis:
            await runner.sweep(redis)

    with open_transaction(
        app_database,
        f"SELECT 1 FROM jobs WHERE id = '{low}' FOR UPDATE",
        f"SELECT 1 FROM jobs WHERE id = '{high}' FOR UPDATE",
    ):
        asyncio.run(sweep())
    assert count(db, "jobs", "status = 'failed'") == 2


def test_a_student_cannot_move_during_the_deletion(client, db, app_database) -> None:
    """Otherwise the administrator deletes a student of another administrator."""
    moved = []
    with open_transaction(app_database, f"SELECT 1 FROM users WHERE id = '{ELIF}' FOR KEY SHARE"):
        deletion = threading.Thread(target=lambda: moved.append(delete_user(client, ELIF)))
        deletion.start()
        time.sleep(0.3)
        moved.append(set_administrator(client, "students", ELIF, KEMAL))
        deletion.join()
    assert sorted(response.status_code for response in moved) == [204, 404]
    assert count(db, "users", f"id = '{ELIF}'") == 0


# ---------------------------------------------------------------- roles


@pytest.mark.parametrize("user", [ELIF, MURAT])
def test_only_administrators_can_call_these_endpoints(client, db, user) -> None:
    calls = [
        client.get("/api/v1/admin/assignments", headers=bearer(user)),
        set_teacher(client, ELIF, GULSEN, user),
        set_administrator(client, "teachers", MURAT, KEMAL, user),
        set_administrator(client, "students", ELIF, KEMAL, user),
        delete_user(client, IRMAK, user),
    ]
    for response in calls:
        assert_problem(response, 403, "forbidden")
    assert client.get("/api/v1/admin/assignments").status_code == 401
    assert count(db, "users") == 10

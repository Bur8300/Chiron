"""NFR-06: an account deletion removes all personal data of the user (WBS-10.3, FR-09).

The check of the Requirements Specification is "a deletion test that checks the database and
the file storage". The access and privacy design, section 7.4, gives the steps:

1. The API deletes the user and all rows of the user in one transaction.
2. In the same transaction, it writes the storage keys of the user's files to
   `storage_deletions`.
3. A loop of the worker deletes these files (WBS-4.3, `app/worker/cleanup.py`).
"""

import asyncio

from app.db.session import session_factory
from app.services.storage import LocalStorage
from app.worker.cleanup import cleanup_once
from code_factory import add_code
from security_db import (
    AUTH,
    AYSE,
    ELIF,
    IRMAK,
    KIM10,
    TOPIC,
    bearer,
    find_text,
    tables,
    uid,
)

PASSWORD = "Kırmızı-kalem-2026"

# Data of the school portal. No row belongs to one student only.
PORTAL_TABLES = {
    "subjects",
    "classes",
    "courses",
    "units",
    "topics",
    "teaching_assignments",
    "teacher_administrators",
    "assessments",
    "assessment_topics",
}
# The seed already has rows of the student in these tables.
SEED_TABLES = {"users", "student_teachers", "student_administrators"}
# add_student_data writes at least one row to each of these tables.
STUDENT_TABLES = {
    "refresh_tokens",
    "activation_codes",
    "grades",
    "jobs",
    "sources",
    "source_shares",
    "passages",
    "source_toc_entries",
    "conversations",
    "questions",
    "question_sources",
    "question_citations",
    "summaries",
    "summary_sources",
    "summary_topics",
    "summary_shares",
    "quizzes",
    "quiz_sources",
    "quiz_questions",
    "quiz_options",
    "quiz_answers",
    "quiz_assignments",
    "quiz_attempts",
    "study_plans",
    "study_plan_items",
    "study_plan_steps",
    "study_plan_notes",
    "token_usage",
}


def add_student_data(db, student: str, base: int) -> list[str]:
    """One row in each table of STUDENT_TABLES. Returns the storage keys of the files."""
    job, source, passage, question, summary = (uid(base + n) for n in range(5))
    quiz, quiz_question, option, plan, item = (uid(base + n) for n in range(5, 10))
    conversation, assignment = uid(base + 10), uid(base + 11)
    source_key, summary_key = f"sources/{source}", f"summaries/{summary}.pdf"
    db(
        f"INSERT INTO refresh_tokens (user_id, family_id, token_hash, expires_at) VALUES "
        f"('{student}', gen_random_uuid(), 'hash-{base}', now() + interval '1 day')",
        f"INSERT INTO activation_codes (user_id, code_hash, purpose, expires_at) VALUES "
        f"('{student}', 'code-hash-{base}', 'activation', now() + interval '14 days')",
        f"INSERT INTO grades (assessment_id, topic_id, student_id, points) "
        f"SELECT assessment_id, topic_id, '{student}', 12 FROM assessment_topics",
        f"INSERT INTO jobs (id, user_id, type, status) VALUES ('{job}', '{student}', 'quiz', "
        "'done')",
        "INSERT INTO sources (id, student_id, course_id, file_name, format, size_bytes, "
        f"storage_key, status, job_id) VALUES ('{source}', '{student}', '{KIM10}', "
        f"'atom-notlarim-{base}.pdf', 'pdf', 1000, '{source_key}', 'ready', '{job}')",
        "INSERT INTO source_shares (source_id, course_id, shared_by, student_id) VALUES "
        f"('{source}', '{KIM10}', '{student}', '{student}')",
        f"INSERT INTO passages (id, source_id, position, text, page) VALUES ('{passage}', "
        f"'{source}', 0, 'Rutherford atom modeli notu {base}.', 1)",
        "INSERT INTO source_toc_entries (source_id, position, level, title, page) VALUES "
        f"('{source}', 0, 1, 'Atom', 1)",
        "INSERT INTO conversations (id, student_id, course_id, title) VALUES "
        f"('{conversation}', '{student}', '{KIM10}', 'Atom sohbeti {base}')",
        "INSERT INTO questions (id, student_id, course_id, conversation_id, question, answer, "
        f"has_answer) VALUES ('{question}', '{student}', '{KIM10}', '{conversation}', "
        f"'Atom modeli nedir {base}?', 'Bir model [1].', true)",
        f"INSERT INTO question_sources VALUES ('{question}', '{source}')",
        "INSERT INTO question_citations (question_id, marker, passage_id) VALUES "
        f"('{question}', 1, '{passage}')",
        "INSERT INTO summaries (id, student_id, course_id, job_id, pdf_storage_key, "
        f"source_count) VALUES ('{summary}', '{student}', '{KIM10}', '{job}', '{summary_key}', 1)",
        f"INSERT INTO summary_sources VALUES ('{summary}', '{source}')",
        f"INSERT INTO summary_topics VALUES ('{summary}', '{TOPIC}')",
        f"INSERT INTO summary_shares (summary_id, student_id, shared_by) VALUES "
        f"('{summary}', '{student}', '{student}')",
        "INSERT INTO quizzes (id, student_id, course_id, job_id, submitted_at, score, "
        f"source_count) VALUES ('{quiz}', '{student}', '{KIM10}', '{job}', now(), 100, 1)",
        f"INSERT INTO quiz_sources VALUES ('{quiz}', '{source}')",
        "INSERT INTO quiz_questions (id, quiz_id, position, text, topic_id, passage_id) VALUES "
        f"('{quiz_question}', '{quiz}', 0, 'Hangisi doğru?', '{TOPIC}', '{passage}')",
        "INSERT INTO quiz_options (id, question_id, position, text, is_correct) VALUES "
        f"('{option}', '{quiz_question}', 0, 'Çekirdek', true)",
        f"INSERT INTO quiz_answers VALUES ('{quiz_question}', '{option}')",
        "INSERT INTO quiz_assignments (id, teacher_id, course_id, source_quiz_id, title) VALUES "
        f"('{assignment}', '{student}', '{KIM10}', '{quiz}', 'Odev {base}')",
        "INSERT INTO quiz_attempts (assignment_id, student_id, quiz_id) VALUES "
        f"('{assignment}', '{student}', '{quiz}')",
        f"INSERT INTO study_plans (id, student_id, week_start, status) VALUES ('{plan}', "
        f"'{student}', '2026-12-14', 'ready')",
        "INSERT INTO study_plan_items (id, plan_id, position, topic_id, course_id, reason, "
        f"success_rate, hours) VALUES ('{item}', '{plan}', 0, '{TOPIC}', '{KIM10}', "
        "'below_threshold', 40, 2)",
        "INSERT INTO study_plan_steps (item_id, position, kind, text) VALUES "
        f"('{item}', 0, 'review_topic', 'Atom modellerini tekrar et.')",
        "INSERT INTO study_plan_notes (plan_id, teacher_id, course_id, topic_id, note_text) "
        f"VALUES ('{plan}', '{student}', '{KIM10}', '{TOPIC}', 'Ek tekrar notu {base}.')",
        "INSERT INTO token_usage (student_id, job_id, purpose, provider, model, prompt_tokens, "
        f"completion_tokens) VALUES ('{student}', '{job}', 'quiz', 'evren', 'test-model', 10, 5)",
    )
    return [source_key, summary_key]


def rows(db) -> dict[str, set[str]]:
    """All rows of all tables as text."""
    return {
        table: {r["row"] for r in db(f'SELECT t::text AS row FROM "{table}" t')}
        for table in tables(db)
    }


def delete_user(client, user: str):
    return client.delete(f"/api/v1/admin/users/{user}", headers=bearer(AYSE, "administrator"))


def test_the_test_data_covers_every_table(db) -> None:
    # A new table must be in one of the lists. Then this file tests its deletion too.
    known = PORTAL_TABLES | SEED_TABLES | STUDENT_TABLES | {"storage_deletions"}
    assert set(tables(db)) == known
    before = {table: len(r) for table, r in rows(db).items()}
    add_student_data(db, ELIF, 100)
    after = {table: len(r) for table, r in rows(db).items()}
    assert {t for t in after if after[t] > before[t]} == STUDENT_TABLES


def test_deletion_removes_every_row_of_the_student_and_no_other_row(client, db) -> None:
    add_student_data(db, IRMAK, 200)
    before = rows(db)
    add_student_data(db, ELIF, 100)

    assert delete_user(client, ELIF).status_code == 204

    after = rows(db)
    # The next test checks storage_deletions.
    for table in before.keys() - {"storage_deletions"}:
        expected = before[table]
        if table in SEED_TABLES:
            expected = {row for row in expected if ELIF not in row}
        assert after[table] == expected, table


def test_no_value_of_the_student_is_left(client, db) -> None:
    add_student_data(db, ELIF, 100)
    assert delete_user(client, ELIF).status_code == 204
    for table, values in rows(db).items():
        assert not [row for row in values if ELIF in row], table
    for needle in ("OGR-1001", "Aksoy", "atom-notlarim-100.pdf", "Atom modeli nedir 100?"):
        assert find_text(db, needle) == [], needle


def test_the_keys_of_all_files_of_the_student_wait_for_the_deletion(client, db) -> None:
    add_student_data(db, IRMAK, 200)
    keys = add_student_data(db, ELIF, 100)
    assert delete_user(client, ELIF).status_code == 204
    stored = {r["storage_key"] for r in db("SELECT storage_key FROM storage_deletions")}
    assert stored == set(keys)


def test_the_deleted_account_cannot_log_in_or_refresh(client, db) -> None:
    body = {"portal_id": "OGR-1001", "password": PASSWORD}
    activation = body | {"activation_code": add_code(db, "OGR-1001")}
    pair = client.post(f"{AUTH}/activate", json=activation).json()

    assert delete_user(client, ELIF).status_code == 204

    assert client.post(f"{AUTH}/login", json=body).status_code == 401
    refresh = client.post(f"{AUTH}/refresh", json={"refresh_token": pair["refresh_token"]})
    assert refresh.status_code == 401
    me = client.get("/api/v1/me", headers={"Authorization": f"Bearer {pair['access_token']}"})
    assert me.status_code == 401
    assert client.post(f"{AUTH}/activate", json=activation).status_code == 400


def test_the_worker_deletes_the_files_from_the_storage(client, db, tmp_path) -> None:
    storage = LocalStorage(tmp_path)
    elif_keys = add_student_data(db, ELIF, 100)
    irmak_keys = add_student_data(db, IRMAK, 200)
    for key in elif_keys + irmak_keys:
        asyncio.run(storage.write(key, b"%PDF-1.4 test"))

    assert delete_user(client, ELIF).status_code == 204
    # The loop deletes only old rows (an upload can still use a new row).
    db("UPDATE storage_deletions SET created_at = now() - interval '1 hour'")
    # The engine of the API belongs to the event loop of the test client. The worker has its own.
    session_factory.cache_clear()
    assert asyncio.run(cleanup_once(storage)) == len(elif_keys)

    left = {path.relative_to(tmp_path).as_posix() for path in tmp_path.rglob("*") if path.is_file()}
    assert left == set(irmak_keys)
    assert db("SELECT count(*) AS n FROM storage_deletions")[0]["n"] == 0

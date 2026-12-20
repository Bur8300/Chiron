"""Tests for the database schema and the Alembic migrations (WBS-1.2).

These tests need PostgreSQL with pgvector. Set DATABASE_URL, for example:
postgresql+asyncpg://chiron:chiron@localhost:5432/chiron
"""

import asyncio

import asyncpg
import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy.ext.asyncio import create_async_engine

from alembic import command
from app.db.models import Base

EXPECTED_TABLES = {
    "subjects",
    "classes",
    "users",
    "courses",
    "units",
    "topics",
    "teaching_assignments",
    "student_teachers",
    "teacher_administrators",
    "student_administrators",
    "assessments",
    "assessment_topics",
    "grades",
    "refresh_tokens",
    "activation_codes",
    "jobs",
    "storage_deletions",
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

SUBJECT = "00000000-0000-0000-0000-000000000001"
CLASS = "00000000-0000-0000-0000-000000000002"
COURSE = "00000000-0000-0000-0000-000000000003"
UNIT = "00000000-0000-0000-0000-000000000004"
TOPIC = "00000000-0000-0000-0000-000000000005"
STUDENT = "00000000-0000-0000-0000-000000000010"
TEACHER = "00000000-0000-0000-0000-000000000011"
TEACHER_2 = "00000000-0000-0000-0000-000000000012"
ADMIN = "00000000-0000-0000-0000-000000000013"
JOB = "00000000-0000-0000-0000-000000000020"
SOURCE = "00000000-0000-0000-0000-000000000021"
QUIZ = "00000000-0000-0000-0000-000000000030"
QUIZ_QUESTION = "00000000-0000-0000-0000-000000000031"
PLAN = "00000000-0000-0000-0000-000000000040"

SEED = f"""
INSERT INTO subjects (id, name) VALUES ('{SUBJECT}', 'Kimya');
INSERT INTO classes (id, portal_class_id, name, grade_level, section)
    VALUES ('{CLASS}', '10-A', '10-A', 10, 'A');
INSERT INTO courses (id, portal_course_id, name, subject_id, grade_level)
    VALUES ('{COURSE}', 'KIM10', 'Kimya 10', '{SUBJECT}', 10);
INSERT INTO units (id, portal_unit_id, course_id, position, name)
    VALUES ('{UNIT}', 'KIM10-U1', '{COURSE}', 1, 'Unit');
INSERT INTO topics (id, portal_topic_id, unit_id, position, name)
    VALUES ('{TOPIC}', 'KIM10-U1-T1', '{UNIT}', 1, 'Topic');
INSERT INTO users (id, portal_id, role, first_name, last_name, class_id)
    VALUES ('{STUDENT}', 'OGR-1001', 'student', 'Elif', 'Aksoy', '{CLASS}');
INSERT INTO users (id, portal_id, role, first_name, last_name, subject_id)
    VALUES ('{TEACHER}', 'OGT-2001', 'teacher', 'Murat', 'Ercan', '{SUBJECT}');
INSERT INTO users (id, portal_id, role, first_name, last_name, subject_id)
    VALUES ('{TEACHER_2}', 'OGT-2002', 'teacher', 'Gulsen', 'Tekin', '{SUBJECT}');
INSERT INTO users (id, portal_id, role, first_name, last_name)
    VALUES ('{ADMIN}', 'YON-3001', 'administrator', 'Ayse', 'Tunc');
INSERT INTO jobs (id, user_id, type, status) VALUES ('{JOB}', '{STUDENT}', 'quiz', 'waiting');
"""


ASSESSMENT = (
    "INSERT INTO assessments (id, portal_assessment_id, course_id, class_id, title, type, date) "
    f"VALUES ('{QUIZ}', 'KIM10-10A-KS1', '{COURSE}', '{CLASS}', 'Quiz', 'quiz', '2026-11-01')"
)

READY_SOURCE = (
    "INSERT INTO sources (id, student_id, course_id, file_name, format, size_bytes, "
    f"storage_key, status, job_id) VALUES ('{SOURCE}', '{STUDENT}', '{COURSE}', 'a.pdf', "
    f"'pdf', 100, 'key', 'ready', '{JOB}')"
)


def toc_entry(position: int = 1, level: int = 1, page: int = 1) -> str:
    return (
        "INSERT INTO source_toc_entries (source_id, position, level, title, page) "
        f"VALUES ('{SOURCE}', {position}, {level}, '1. Ünite', {page})"
    )


def upgrade(alembic_config) -> None:
    command.upgrade(alembic_config, "head")


def tables(sql) -> set[str]:
    rows = sql("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    return {row["tablename"] for row in rows} - {"alembic_version"}


def assert_rejected(sql, constraint: str, *statements: str) -> None:
    """The statements fail on the given constraint, not on another error."""
    with pytest.raises(asyncpg.IntegrityConstraintViolationError) as error:
        sql(SEED, *statements)
    assert error.value.constraint_name == constraint


# ---------------------------------------------------------------- migrations


def test_upgrade_creates_all_tables(alembic_config, sql) -> None:
    upgrade(alembic_config)
    assert tables(sql) == EXPECTED_TABLES


def test_upgrade_installs_pgvector(alembic_config, sql) -> None:
    upgrade(alembic_config)
    rows = sql("SELECT extname FROM pg_extension WHERE extname = 'vector'")
    assert len(rows) == 1


def test_downgrade_removes_all_tables(alembic_config, sql) -> None:
    upgrade(alembic_config)
    command.downgrade(alembic_config, "base")
    assert tables(sql) == set()


def test_downgrade_to_0001_removes_the_rag_changes(alembic_config, sql) -> None:
    """Migration 0002 (WBS-4.1): the downgrade removes is_short and the TOC table."""
    upgrade(alembic_config)
    command.downgrade(alembic_config, "0001")
    assert "source_toc_entries" not in tables(sql)
    rows = sql(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name = 'passages' AND column_name = 'is_short'"
    )
    assert rows == []


def test_old_refresh_tokens_get_their_own_family(alembic_config, sql) -> None:
    """Migration 0004 (WBS-2.3): each existing token becomes its own family."""
    command.upgrade(alembic_config, "0003")
    sql(
        SEED,
        "INSERT INTO refresh_tokens (user_id, token_hash, expires_at) VALUES "
        f"('{STUDENT}', 'a', now()), ('{STUDENT}', 'b', now())",
    )
    upgrade(alembic_config)
    families = [row["family_id"] for row in sql("SELECT family_id FROM refresh_tokens")]
    assert None not in families
    assert len(set(families)) == 2


def test_models_match_migrations(alembic_config, database_url) -> None:
    upgrade(alembic_config)

    async def diff() -> list:
        engine = create_async_engine(database_url)
        try:
            async with engine.connect() as connection:
                return await connection.run_sync(
                    lambda sync: compare_metadata(MigrationContext.configure(sync), Base.metadata)
                )
        finally:
            await engine.dispose()

    assert asyncio.run(diff()) == []


# ---------------------------------------------------------------- constraints


def test_seed_is_valid(alembic_config, sql) -> None:
    upgrade(alembic_config)
    sql(SEED)


def test_portal_id_is_unique(alembic_config, sql) -> None:
    upgrade(alembic_config)
    assert_rejected(
        sql,
        "uq_users_portal_id",
        "INSERT INTO users (portal_id, role, first_name, last_name) "
        "VALUES ('OGR-1001', 'student', 'X', 'Y')",
    )


def test_password_hash_needs_activation_time(alembic_config, sql) -> None:
    upgrade(alembic_config)
    assert_rejected(
        sql,
        "ck_users_password_with_activation",
        f"UPDATE users SET password_hash = 'hash' WHERE id = '{STUDENT}'",
    )


def test_only_teachers_have_a_subject(alembic_config, sql) -> None:
    upgrade(alembic_config)
    assert_rejected(
        sql,
        "ck_users_subject_only_for_teacher",
        f"UPDATE users SET subject_id = '{SUBJECT}' WHERE id = '{STUDENT}'",
    )


def test_each_teacher_has_a_subject(alembic_config, sql) -> None:
    """The assignments page and the dashboards need the subject (FR-07, FR-08)."""
    upgrade(alembic_config)
    assert_rejected(
        sql,
        "ck_users_teacher_has_subject",
        "INSERT INTO users (portal_id, role, first_name, last_name) "
        "VALUES ('OGT-2009', 'teacher', 'Ali', 'Can')",
    )


def test_student_has_one_teacher_for_each_course(alembic_config, sql) -> None:
    upgrade(alembic_config)
    assert_rejected(
        sql,
        "pk_student_teachers",
        f"INSERT INTO student_teachers (student_id, course_id, teacher_id) "
        f"VALUES ('{STUDENT}', '{COURSE}', '{TEACHER}')",
        f"INSERT INTO student_teachers (student_id, course_id, teacher_id) "
        f"VALUES ('{STUDENT}', '{COURSE}', '{TEACHER_2}')",
    )


def test_teacher_has_one_administrator(alembic_config, sql) -> None:
    upgrade(alembic_config)
    assert_rejected(
        sql,
        "pk_teacher_administrators",
        f"INSERT INTO teacher_administrators (teacher_id, administrator_id) "
        f"VALUES ('{TEACHER}', '{ADMIN}')",
        f"INSERT INTO teacher_administrators (teacher_id, administrator_id) "
        f"VALUES ('{TEACHER}', '{ADMIN}')",
    )


def test_grade_needs_a_topic_of_the_assessment(alembic_config, sql) -> None:
    upgrade(alembic_config)
    assert_rejected(
        sql,
        "fk_grades_assessment_id_assessment_topics",
        ASSESSMENT,
        f"INSERT INTO grades (assessment_id, topic_id, student_id, points) "
        f"VALUES ('{QUIZ}', '{TOPIC}', '{STUDENT}', 5)",
    )


def test_grade_points_are_not_negative(alembic_config, sql) -> None:
    upgrade(alembic_config)
    assert_rejected(
        sql,
        "ck_grades_points_not_negative",
        ASSESSMENT,
        f"INSERT INTO assessment_topics (assessment_id, topic_id, max_points) "
        f"VALUES ('{QUIZ}', '{TOPIC}', 10)",
        f"INSERT INTO grades (assessment_id, topic_id, student_id, points) "
        f"VALUES ('{QUIZ}', '{TOPIC}', '{STUDENT}', -1)",
    )


def source_of_size(size_bytes: int) -> str:
    return (
        "INSERT INTO sources (student_id, course_id, file_name, format, size_bytes, "
        f"storage_key, status, job_id) VALUES ('{STUDENT}', '{COURSE}', 'a.pdf', 'pdf', "
        f"{size_bytes}, 'key', 'processing', '{JOB}')"
    )


def test_source_size_is_at_most_32_000_000_bytes(alembic_config, sql) -> None:
    """Team decision, 06.12.2026: 32 MB in decimal bytes (rag.md, sections 1 and 11)."""
    upgrade(alembic_config)
    assert_rejected(sql, "ck_sources_size_limit", source_of_size(32_000_001))


def test_source_of_32_000_000_bytes_is_accepted(alembic_config, sql) -> None:
    upgrade(alembic_config)
    sql(SEED, source_of_size(32_000_000))
    assert sql("SELECT size_bytes FROM sources")[0]["size_bytes"] == 32_000_000


def test_source_format_is_checked(alembic_config, sql) -> None:
    upgrade(alembic_config)
    assert_rejected(
        sql,
        "ck_sources_source_format",
        f"INSERT INTO sources (student_id, course_id, file_name, format, size_bytes, "
        f"storage_key, status, job_id) VALUES ('{STUDENT}', '{COURSE}', 'a.doc', 'doc', "
        f"100, 'key', 'processing', '{JOB}')",
    )


def test_short_passage_flag_defaults_to_false(alembic_config, sql) -> None:
    upgrade(alembic_config)
    sql(
        SEED,
        READY_SOURCE,
        f"INSERT INTO passages (source_id, position, text, page) VALUES ('{SOURCE}', 1, 'x', 1)",
    )
    assert sql("SELECT is_short FROM passages")[0]["is_short"] is False


def test_toc_entry_page_starts_at_1(alembic_config, sql) -> None:
    """The page is the PDF page index from 1, not the printed page number."""
    upgrade(alembic_config)
    assert_rejected(sql, "ck_source_toc_entries_page_positive", READY_SOURCE, toc_entry(page=0))


def test_toc_entry_level_starts_at_1(alembic_config, sql) -> None:
    upgrade(alembic_config)
    assert_rejected(sql, "ck_source_toc_entries_level_positive", READY_SOURCE, toc_entry(level=0))


def test_toc_entry_position_is_unique(alembic_config, sql) -> None:
    upgrade(alembic_config)
    assert_rejected(
        sql,
        "uq_source_toc_entries_source_id_position",
        READY_SOURCE,
        toc_entry(position=1),
        toc_entry(position=1, page=2),
    )


def test_quiz_question_has_one_correct_option(alembic_config, sql) -> None:
    upgrade(alembic_config)
    assert_rejected(
        sql,
        "uq_quiz_options_one_correct",
        f"INSERT INTO quizzes (id, student_id, course_id, job_id, source_count) "
        f"VALUES ('{QUIZ}', '{STUDENT}', '{COURSE}', '{JOB}', 1)",
        f"INSERT INTO quiz_questions (id, quiz_id, position, text, topic_id) "
        f"VALUES ('{QUIZ_QUESTION}', '{QUIZ}', 1, 'Q', '{TOPIC}')",
        f"INSERT INTO quiz_options (question_id, position, text, is_correct) "
        f"VALUES ('{QUIZ_QUESTION}', 1, 'A', true)",
        f"INSERT INTO quiz_options (question_id, position, text, is_correct) "
        f"VALUES ('{QUIZ_QUESTION}', 2, 'B', true)",
    )


def test_study_hours_are_between_1_and_4(alembic_config, sql) -> None:
    upgrade(alembic_config)
    assert_rejected(
        sql,
        "ck_study_plan_items_hours_range",
        f"INSERT INTO study_plans (id, student_id, week_start, status) "
        f"VALUES ('{PLAN}', '{STUDENT}', '2026-11-16', 'ready')",
        f"INSERT INTO study_plan_items (plan_id, position, topic_id, course_id, reason, "
        f"success_rate, hours) VALUES ('{PLAN}', 1, '{TOPIC}', '{COURSE}', "
        f"'below_threshold', 45, 5)",
    )


def test_a_plan_keeps_the_date_of_its_grades(alembic_config, sql) -> None:
    """UC-12 A1: a later grade read of the student does not change the date in the plan."""
    upgrade(alembic_config)
    sql(
        SEED,
        f"UPDATE users SET grades_read_at = '2026-11-13T08:00Z' WHERE id = '{STUDENT}'",
        "INSERT INTO study_plans (student_id, week_start, status, grades_read_at) "
        f"SELECT id, '2026-11-16', 'no_weak_topics', grades_read_at FROM users "
        f"WHERE id = '{STUDENT}'",
        f"UPDATE users SET grades_read_at = '2026-11-17T08:00Z' WHERE id = '{STUDENT}'",
    )
    (plan,) = sql("SELECT grades_read_at FROM study_plans")
    assert plan["grades_read_at"].isoformat() == "2026-11-13T08:00:00+00:00"


def test_one_study_plan_for_each_student_and_week(alembic_config, sql) -> None:
    upgrade(alembic_config)
    assert_rejected(
        sql,
        "uq_study_plans_student_id_week_start",
        f"INSERT INTO study_plans (student_id, week_start, status) "
        f"VALUES ('{STUDENT}', '2026-11-16', 'ready')",
        f"INSERT INTO study_plans (student_id, week_start, status) "
        f"VALUES ('{STUDENT}', '2026-11-16', 'ready')",
    )


def test_deleting_a_user_deletes_the_personal_data(alembic_config, sql) -> None:
    """FR-09, NFR-06: no row of a deleted student stays in the database."""
    upgrade(alembic_config)
    sql(
        SEED,
        READY_SOURCE,
        f"INSERT INTO passages (source_id, position, text, page) VALUES ('{SOURCE}', 1, 'x', 1)",
        toc_entry(),
        f"INSERT INTO refresh_tokens (user_id, family_id, token_hash, expires_at) "
        f"VALUES ('{STUDENT}', gen_random_uuid(), 'h', now() + interval '1 day')",
        f"INSERT INTO token_usage (student_id, purpose, provider, model, prompt_tokens, "
        f"completion_tokens) VALUES ('{STUDENT}', 'question', 'p', 'm', 10, 5)",
        f"INSERT INTO student_teachers (student_id, course_id, teacher_id) "
        f"VALUES ('{STUDENT}', '{COURSE}', '{TEACHER}')",
        f"INSERT INTO student_administrators (student_id, administrator_id) "
        f"VALUES ('{STUDENT}', '{ADMIN}')",
        f"INSERT INTO study_plans (student_id, week_start, status) "
        f"VALUES ('{STUDENT}', '2026-11-16', 'no_grades')",
        ASSESSMENT,
        f"INSERT INTO assessment_topics (assessment_id, topic_id, max_points) "
        f"VALUES ('{QUIZ}', '{TOPIC}', 10)",
        f"INSERT INTO grades (assessment_id, topic_id, student_id, points) "
        f"VALUES ('{QUIZ}', '{TOPIC}', '{STUDENT}', 5)",
        f"INSERT INTO questions (student_id, course_id, question, answer, has_answer) "
        f"VALUES ('{STUDENT}', '{COURSE}', 'q', 'a', true)",
        f"INSERT INTO summaries (student_id, course_id, job_id, source_count) "
        f"VALUES ('{STUDENT}', '{COURSE}', '{JOB}', 1)",
        f"INSERT INTO quizzes (student_id, course_id, job_id, source_count) "
        f"VALUES ('{STUDENT}', '{COURSE}', '{JOB}', 1)",
        f"DELETE FROM users WHERE id = '{STUDENT}'",
    )
    for table in [
        "sources",
        "passages",
        "source_toc_entries",
        "refresh_tokens",
        "token_usage",
        "student_teachers",
        "student_administrators",
        "study_plans",
        "grades",
        "questions",
        "summaries",
        "quizzes",
        "jobs",
    ]:
        assert sql(f"SELECT count(*) AS n FROM {table}")[0]["n"] == 0, table


def test_deleting_a_source_deletes_its_toc_entries(alembic_config, sql) -> None:
    """FR-17: no table of contents entry of a deleted source stays."""
    upgrade(alembic_config)
    sql(SEED, READY_SOURCE, toc_entry(), f"DELETE FROM sources WHERE id = '{SOURCE}'")
    assert sql("SELECT count(*) AS n FROM source_toc_entries")[0]["n"] == 0


def test_deleting_a_teacher_keeps_the_students(alembic_config, sql) -> None:
    """The students of a deleted teacher become unassigned in that course."""
    upgrade(alembic_config)
    sql(
        SEED,
        f"INSERT INTO student_teachers (student_id, course_id, teacher_id) "
        f"VALUES ('{STUDENT}', '{COURSE}', '{TEACHER}')",
        f"DELETE FROM users WHERE id = '{TEACHER}'",
    )
    assert sql(f"SELECT count(*) AS n FROM users WHERE id = '{STUDENT}'")[0]["n"] == 1
    assert sql("SELECT count(*) AS n FROM student_teachers")[0]["n"] == 0


@pytest.mark.parametrize(
    ("table", "member", "constraint"),
    [
        (
            "teacher_administrators",
            "teacher_id",
            "fk_teacher_administrators_administrator_id_users",
        ),
        (
            "student_administrators",
            "student_id",
            "fk_student_administrators_administrator_id_users",
        ),
    ],
)
def test_administrator_with_assignments_cannot_be_deleted(
    alembic_config, sql, table: str, member: str, constraint: str
) -> None:
    """Each teacher and student keeps one administrator. Move the assignments first."""
    upgrade(alembic_config)
    user = TEACHER if member == "teacher_id" else STUDENT
    assert_rejected(
        sql,
        constraint,
        f"INSERT INTO {table} ({member}, administrator_id) VALUES ('{user}', '{ADMIN}')",
        f"DELETE FROM users WHERE id = '{ADMIN}'",
    )


def test_existing_summaries_and_quizzes_get_their_source_count(alembic_config, sql) -> None:
    """Migration 0009 (WBS-5.3): the count of the links that are left, at least 1."""
    command.upgrade(alembic_config, "0008")
    sql(
        SEED,
        READY_SOURCE,
        "INSERT INTO summaries (id, student_id, course_id, job_id) VALUES "
        f"('{PLAN}', '{STUDENT}', '{COURSE}', '{JOB}'), "
        f"('{QUIZ_QUESTION}', '{STUDENT}', '{COURSE}', '{JOB}')",
        f"INSERT INTO summary_sources VALUES ('{PLAN}', '{SOURCE}')",
        f"INSERT INTO quizzes (id, student_id, course_id, job_id) "
        f"VALUES ('{QUIZ}', '{STUDENT}', '{COURSE}', '{JOB}')",
    )
    upgrade(alembic_config)

    counts = {str(r[0]): r[1] for r in sql("SELECT id, source_count FROM summaries")}
    assert counts == {PLAN: 1, QUIZ_QUESTION: 1}
    assert sql("SELECT source_count FROM quizzes")[0][0] == 1


def test_source_count_is_positive(alembic_config, sql) -> None:
    upgrade(alembic_config)
    assert_rejected(
        sql,
        "ck_summaries_source_count_positive",
        "INSERT INTO summaries (student_id, course_id, job_id, source_count) "
        f"VALUES ('{STUDENT}', '{COURSE}', '{JOB}', 0)",
    )


def test_summary_custom_prompt_limit(alembic_config, sql) -> None:
    upgrade(alembic_config)
    long_prompt = "a" * 801
    assert_rejected(
        sql,
        "ck_summaries_custom_prompt_limit",
        "INSERT INTO summaries (student_id, course_id, job_id, source_count, custom_prompt) "
        f"VALUES ('{STUDENT}', '{COURSE}', '{JOB}', 1, '{long_prompt}')",
    )


def test_weekly_hour_cap_range(alembic_config, sql) -> None:
    upgrade(alembic_config)
    assert_rejected(
        sql,
        "ck_users_weekly_hour_cap_range",
        f"UPDATE users SET weekly_hour_cap = 1 WHERE id = '{STUDENT}'",
    )


def test_v1_1_user_data_cascades_on_delete(alembic_config, sql) -> None:
    """NFR-06: deleting a student removes activation codes and conversations."""
    upgrade(alembic_config)
    sql(
        SEED,
        f"INSERT INTO activation_codes (user_id, code_hash, purpose, expires_at) "
        f"VALUES ('{STUDENT}', 'hash-1', 'activation', now() + interval '14 days')",
        f"INSERT INTO conversations (student_id, course_id, title) "
        f"VALUES ('{STUDENT}', '{COURSE}', 'Mol Kavrami')",
        f"DELETE FROM users WHERE id = '{STUDENT}'",
    )
    assert sql("SELECT count(*) AS n FROM activation_codes")[0]["n"] == 0
    assert sql("SELECT count(*) AS n FROM conversations")[0]["n"] == 0


STUDENT_2 = "00000000-0000-0000-0000-000000000014"
ASSIGNMENT = "00000000-0000-0000-0000-000000000050"
QUIZ_2 = "00000000-0000-0000-0000-000000000032"
QUIZ_3 = "00000000-0000-0000-0000-000000000033"


def test_one_quiz_assignment_has_several_students(alembic_config, sql) -> None:
    """The students of an assignment are its quiz_attempts rows, one quiz copy for each."""
    upgrade(alembic_config)
    columns = sql(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name = 'quiz_assignments' AND column_name = 'student_id'"
    )
    assert columns == []
    sql(
        SEED,
        "INSERT INTO users (id, portal_id, role, first_name, last_name, class_id) "
        f"VALUES ('{STUDENT_2}', 'OGR-1002', 'student', 'Defne', 'Yilmaz', '{CLASS}')",
        "INSERT INTO quizzes (id, student_id, course_id, job_id, source_count) VALUES "
        f"('{QUIZ}', '{TEACHER}', '{COURSE}', '{JOB}', 1), "
        f"('{QUIZ_2}', '{STUDENT}', '{COURSE}', '{JOB}', 1), "
        f"('{QUIZ_3}', '{STUDENT_2}', '{COURSE}', '{JOB}', 1)",
        "INSERT INTO quiz_assignments (id, teacher_id, course_id, source_quiz_id) "
        f"VALUES ('{ASSIGNMENT}', '{TEACHER}', '{COURSE}', '{QUIZ}')",
        "INSERT INTO quiz_attempts (assignment_id, student_id, quiz_id) VALUES "
        f"('{ASSIGNMENT}', '{STUDENT}', '{QUIZ_2}'), ('{ASSIGNMENT}', '{STUDENT_2}', '{QUIZ_3}')",
    )
    rows = sql(f"SELECT student_id FROM quiz_attempts WHERE assignment_id = '{ASSIGNMENT}'")
    assert len(rows) == 2


def test_maintenance_item_has_its_own_reason(alembic_config, sql) -> None:
    """A strong topic of a maintenance plan is not `below_class_average`."""
    upgrade(alembic_config)
    sql(
        SEED,
        f"INSERT INTO study_plans (id, student_id, week_start, status, plan_mode) "
        f"VALUES ('{PLAN}', '{STUDENT}', '2026-11-16', 'ready', 'maintenance')",
        f"INSERT INTO study_plan_items (plan_id, position, topic_id, course_id, reason, "
        f"success_rate, hours) VALUES ('{PLAN}', 1, '{TOPIC}', '{COURSE}', 'maintenance', 85, 1)",
    )
    assert sql("SELECT reason FROM study_plan_items")[0]["reason"] == "maintenance"


def test_downgrade_to_0009_keeps_the_v1_0_rows(alembic_config, sql) -> None:
    """#182: the downgrade works with teacher token usage and maintenance items in the tables."""
    upgrade(alembic_config)
    sql(
        SEED,
        "INSERT INTO token_usage (student_id, purpose, provider, model, prompt_tokens, "
        f"completion_tokens) VALUES ('{TEACHER}', 'teacher_quiz', 'evren', 'm', 10, 5), "
        f"('{TEACHER}', 'teacher_summary', 'evren', 'm', 20, 5)",
        f"INSERT INTO study_plans (id, student_id, week_start, status) "
        f"VALUES ('{PLAN}', '{STUDENT}', '2026-11-16', 'ready')",
        f"INSERT INTO study_plan_items (plan_id, position, topic_id, course_id, reason, "
        f"success_rate, hours) VALUES ('{PLAN}', 1, '{TOPIC}', '{COURSE}', 'maintenance', 85, 1)",
    )

    command.downgrade(alembic_config, "0009")

    purposes = sql("SELECT purpose FROM token_usage ORDER BY prompt_tokens")
    assert [row["purpose"] for row in purposes] == ["quiz", "summary"]
    assert sql("SELECT reason FROM study_plan_items")[0]["reason"] == "below_class_average"

"""The token usage store of the LLM gateway on the real database (gateway design, section 5)."""

import asyncio
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from alembic import command
from app.ai.gateway.usage import SqlUsageStore, UsageRecord

STUDENT = uuid.UUID("00000000-0000-0000-0000-000000000101")
OTHER = uuid.UUID("00000000-0000-0000-0000-000000000102")
NOW = datetime(2026, 11, 15, 9, 0, tzinfo=UTC)


def row(student_id, tokens: int, at: datetime, provider: str = "evren") -> UsageRecord:
    return UsageRecord(
        student_id=student_id,
        purpose="question",
        job_id=None,
        provider=provider,
        model="openai/deepseek-v4.1-flash",
        prompt_tokens=tokens - 10,
        completion_tokens=10,
        cost_usd=Decimal(0),
        created_at=at,
    )


def test_the_store_records_rows_and_adds_the_tokens_since_a_time(alembic_config, sql, database_url):
    command.upgrade(alembic_config, "head")
    sql(
        "INSERT INTO users (id, portal_id, role, first_name, last_name) VALUES "
        f"('{STUDENT}', 'S-1', 'student', 'Test', 'Bir'), "
        f"('{OTHER}', 'S-2', 'student', 'Test', 'Iki')"
    )

    async def go():
        engine = create_async_engine(database_url)
        try:
            store = SqlUsageStore(async_sessionmaker(engine, expire_on_commit=False))
            await store.record(row(STUDENT, 100, NOW - timedelta(days=40)))
            await store.record(row(STUDENT, 200, NOW - timedelta(hours=1)))
            await store.record(row(OTHER, 300, NOW - timedelta(hours=1)))
            await store.record(row(OTHER, 400, NOW - timedelta(hours=1), provider="external"))
            since = NOW - timedelta(days=1)
            return (
                await store.student_tokens_since(STUDENT, since),
                await store.student_tokens_since(uuid.uuid4(), since),
                await store.provider_tokens_since("evren", since),
            )
        finally:
            await engine.dispose()

    assert asyncio.run(go()) == (200, 0, 500)
    [stored] = sql(
        "SELECT purpose, provider, prompt_tokens, completion_tokens, cost_usd, created_at "
        f"FROM token_usage WHERE student_id = '{STUDENT}' ORDER BY created_at DESC LIMIT 1"
    )
    assert stored["purpose"] == "question"
    assert stored["provider"] == "evren"
    assert (stored["prompt_tokens"], stored["completion_tokens"]) == (190, 10)
    assert stored["cost_usd"] == Decimal(0)
    assert stored["created_at"] == NOW - timedelta(hours=1)


def test_the_store_records_the_course_of_a_row(alembic_config, sql, database_url):
    """#189: the course of the request, or no course for a study plan."""
    command.upgrade(alembic_config, "head")
    course = uuid.UUID("00000000-0000-0000-0000-000000000301")
    subject = "00000000-0000-0000-0000-000000000201"
    sql(
        "INSERT INTO users (id, portal_id, role, first_name, last_name) VALUES "
        f"('{STUDENT}', 'S-1', 'student', 'Test', 'Bir')"
    )
    sql(f"INSERT INTO subjects (id, name) VALUES ('{subject}', 'Fizik')")
    sql(
        "INSERT INTO courses (id, portal_course_id, name, subject_id, grade_level) VALUES "
        f"('{course}', 'C-1', 'Fizik 10', '{subject}', 10)"
    )

    async def go():
        engine = create_async_engine(database_url)
        try:
            store = SqlUsageStore(async_sessionmaker(engine, expire_on_commit=False))
            await store.record(replace(row(STUDENT, 100, NOW), course_id=course))
            await store.record(replace(row(STUDENT, 50, NOW), purpose="study_plan"))
        finally:
            await engine.dispose()

    asyncio.run(go())
    stored = sql("SELECT purpose, course_id FROM token_usage ORDER BY purpose")
    assert [(r["purpose"], r["course_id"]) for r in stored] == [
        ("question", course),
        ("study_plan", None),
    ]

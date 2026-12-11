"""Tests of the job queue and the worker (WBS-1.7).

These tests need PostgreSQL and Redis. Start infra/docker-compose.yml and set, for example:
DATABASE_URL=postgresql+asyncpg://chiron:chiron@localhost:5432/chiron
REDIS_URL=redis://localhost:6379/0
"""

import asyncio
import uuid
from datetime import datetime, timedelta

import pytest
from redis.asyncio import Redis
from sqlalchemy import select

from app.db.models import Job
from app.db.session import session_factory
from app.worker import queue, runner
from app.worker.runner import JobError

SUBJECT = "00000000-0000-0000-0000-000000000001"
COURSE = "00000000-0000-0000-0000-000000000003"
STUDENT = uuid.UUID("00000000-0000-0000-0000-000000000010")
SEED_STUDENT = f"""
INSERT INTO subjects (id, name) VALUES ('{SUBJECT}', 'Kimya');
INSERT INTO courses (id, portal_course_id, name, subject_id, grade_level)
    VALUES ('{COURSE}', 'KIM10', 'Kimya 10', '{SUBJECT}', 10);
INSERT INTO users (id, portal_id, role, first_name, last_name)
    VALUES ('{STUDENT}', 'OGR-1001', 'student', 'Elif', 'Aksoy');
"""

LIMIT = timedelta(seconds=0.5)


@pytest.fixture
def db(app_database, redis_url, sql):
    sql(SEED_STUDENT)
    return sql


def add_job(
    sql, job_type: str = "summary", status: str = "waiting", ago: timedelta | None = None
) -> uuid.UUID:
    """Add a job. `ago`: the job started (running) or was last changed (waiting) that long ago."""
    job_id = uuid.uuid4()
    when = f"now() - interval '{ago.total_seconds()} seconds'" if ago else "now()"
    started = when if status == "running" else "NULL"
    sql(
        "INSERT INTO jobs (id, user_id, type, status, started_at, updated_at) "
        f"VALUES ('{job_id}', '{STUDENT}', '{job_type}', '{status}', {started}, {when})"
    )
    return job_id


def add_source(sql, job_id: uuid.UUID, status: str = "processing") -> uuid.UUID:
    source_id = uuid.uuid4()
    sql(
        "INSERT INTO sources (id, student_id, course_id, file_name, format, size_bytes, "
        f"storage_key, status, job_id) VALUES ('{source_id}', '{STUDENT}', '{COURSE}', 'a.pdf', "
        f"'pdf', 100, 'key-{source_id}', '{status}', '{job_id}')"
    )
    return source_id


def source_row(sql, source_id: uuid.UUID):
    [row] = sql(
        f"SELECT status, failure_code, failure_message FROM sources WHERE id = '{source_id}'"
    )
    return tuple(row)


def job_row(sql, job_id: uuid.UUID):
    [row] = sql(f"SELECT * FROM jobs WHERE id = '{job_id}'")
    return row


def queued(url: str) -> list[str]:
    async def go() -> list[str]:
        async with Redis.from_url(url, decode_responses=True) as redis:
            return await redis.lrange(queue.QUEUE_KEY, 0, -1)

    return asyncio.run(go())


def in_loop(coro):
    """Run a coroutine in a new event loop.

    The cached database engine belongs to one event loop. Close it at the end of the loop, so
    the next asyncio.run of the same test gets a new engine.
    """

    async def go():
        try:
            return await coro
        finally:
            await session_factory().kw["bind"].dispose()

    try:
        return asyncio.run(go())
    finally:
        session_factory.cache_clear()


def handle(monkeypatch, job_type: str, handler) -> None:
    monkeypatch.setitem(runner.HANDLERS, job_type, handler)


def run(job_id: uuid.UUID, limit: timedelta = LIMIT) -> None:
    in_loop(runner.run_job(job_id, time_limit=limit))


# ---------------------------------------------------------------- queue


def test_enqueue_adds_the_job_id_once(redis_url) -> None:
    job_id = uuid.uuid4()

    async def go() -> list[bool]:
        async with queue.connect() as redis:
            return [await queue.enqueue(redis, job_id), await queue.enqueue(redis, job_id)]

    assert asyncio.run(go()) == [True, True]
    assert queued(redis_url) == [str(job_id)]


def test_enqueue_does_not_raise_when_redis_is_down(monkeypatch) -> None:
    # The job row is already committed. The sweeper adds the job to the queue later.
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:1/0")

    async def go() -> bool:
        async with queue.connect() as redis:
            return await queue.enqueue(redis, uuid.uuid4())

    assert asyncio.run(go()) is False


# ---------------------------------------------------------------- one job


def test_job_runs_and_becomes_done(db, monkeypatch) -> None:
    seen = []

    async def handler(job: Job, deadline: datetime | None) -> None:
        seen.append((job.status, job.attempts))

    handle(monkeypatch, "summary", handler)
    job_id = add_job(db)

    run(job_id)

    assert seen == [("running", 1)]
    row = job_row(db, job_id)
    assert row["status"] == "done"
    assert row["attempts"] == 1
    assert row["started_at"] is not None and row["finished_at"] >= row["started_at"]
    assert row["error_code"] is None


def test_worker_logs_the_wait_time_in_the_queue(db, monkeypatch, caplog) -> None:
    # WBS-10.3 measures the wait time of the jobs from this log.
    async def handler(job: Job, deadline: datetime | None) -> None:
        pass

    handle(monkeypatch, "summary", handler)
    job_id = add_job(db, ago=timedelta(seconds=30))

    with caplog.at_level("INFO", logger=runner.__name__):
        run(job_id)

    [message] = [r.getMessage() for r in caplog.records if "in the queue" in r.getMessage()]
    assert message.startswith(f"Job {job_id} (summary) started after 3")


def test_handler_gets_the_deadline(db, monkeypatch) -> None:
    deadlines = {}

    async def handler(job: Job, deadline: datetime | None) -> None:
        deadlines[job.type] = (job.started_at, deadline)

    for job_type in ("summary", "portal_import", "weekly_planning"):
        handle(monkeypatch, job_type, handler)
        run(add_job(db, job_type), limit=timedelta(minutes=2))

    started, deadline = deadlines["summary"]
    assert deadline == started + timedelta(minutes=2)
    assert deadlines["portal_import"][1] is None
    assert deadlines["weekly_planning"][1] is None


def test_job_that_is_not_waiting_does_not_run(db, monkeypatch) -> None:
    calls = []

    async def handler(job: Job, deadline: datetime | None) -> None:
        calls.append(job.id)

    handle(monkeypatch, "summary", handler)
    done = add_job(db, status="done")

    run(done)
    run(uuid.uuid4())  # A job id that does not exist.

    assert calls == []
    assert job_row(db, done)["status"] == "done"


def test_a_job_id_twice_in_the_queue_runs_one_time(db, monkeypatch) -> None:
    calls = []

    async def handler(job: Job, deadline: datetime | None) -> None:
        calls.append(job.id)
        await asyncio.sleep(0.1)

    handle(monkeypatch, "summary", handler)
    job_id = add_job(db)

    async def both() -> None:
        await asyncio.gather(
            runner.run_job(job_id, time_limit=LIMIT), runner.run_job(job_id, time_limit=LIMIT)
        )

    in_loop(both())

    assert calls == [job_id]


def test_job_error_sets_the_code_and_the_message(db, monkeypatch) -> None:
    async def handler(job: Job, deadline: datetime | None) -> None:
        raise JobError("pdf_compile_failed", "Özet PDF'e dönüştürülemedi.")

    handle(monkeypatch, "summary", handler)
    job_id = add_job(db)

    run(job_id)

    row = job_row(db, job_id)
    assert (row["status"], row["error_code"]) == ("failed", "pdf_compile_failed")
    assert row["error_message"] == "Özet PDF'e dönüştürülemedi."
    assert row["finished_at"] is not None


def test_unexpected_error_fails_the_job(db, monkeypatch) -> None:
    async def handler(job: Job, deadline: datetime | None) -> None:
        raise RuntimeError("bug")

    handle(monkeypatch, "summary", handler)
    job_id = add_job(db)

    run(job_id)

    row = job_row(db, job_id)
    assert (row["status"], row["error_code"]) == ("failed", "internal_error")
    assert row["error_message"] == runner.MESSAGES["internal_error"]
    assert "bug" not in row["error_message"]


def test_job_over_the_time_limit_fails(db, monkeypatch) -> None:
    async def handler(job: Job, deadline: datetime | None) -> None:
        await asyncio.sleep(5)

    handle(monkeypatch, "summary", handler)
    job_id = add_job(db)

    run(job_id)

    row = job_row(db, job_id)
    assert (row["status"], row["error_code"]) == ("failed", "timeout")
    assert row["error_message"] == runner.MESSAGES["timeout"]


def test_failed_processing_job_fails_its_source(db, monkeypatch) -> None:
    # The client shows sources.status (architecture note, section 2.1). A handler that is
    # cancelled at the time limit cannot set it, so the worker does.
    async def handler(job: Job, deadline: datetime | None) -> None:
        await asyncio.sleep(5)

    handle(monkeypatch, "source_processing", handler)
    job_id = add_job(db, "source_processing")
    source = add_source(db, job_id)
    other_job = add_job(db, "source_processing")
    ready = add_source(db, other_job, "ready")

    run(job_id)

    assert source_row(db, source) == ("failed", "timeout", runner.MESSAGES["timeout"])
    assert source_row(db, ready) == ("ready", None, None)


@pytest.mark.parametrize("job_type", ["portal_import", "weekly_planning"])
def test_only_processing_summary_and_quiz_have_the_time_limit(db, monkeypatch, job_type) -> None:
    # Contract, JobStatus: the 2-minute limit is for source_processing, summary and quiz.
    async def handler(job: Job, deadline: datetime | None) -> None:
        await asyncio.sleep(LIMIT.total_seconds() * 2)

    handle(monkeypatch, job_type, handler)
    job_id = add_job(db, job_type)

    run(job_id)

    assert job_row(db, job_id)["status"] == "done"


@pytest.mark.parametrize("job_type", ["summary", "portal_import"])
def test_a_time_out_inside_the_handler_is_an_internal_error(db, monkeypatch, job_type) -> None:
    # Only the time limit of the job gives `timeout`. A socket time-out is another error.
    async def handler(job: Job, deadline: datetime | None) -> None:
        raise TimeoutError("socket")

    handle(monkeypatch, job_type, handler)
    job_id = add_job(db, job_type)

    run(job_id)

    assert job_row(db, job_id)["error_code"] == "internal_error"


@pytest.mark.parametrize("fails", [False, True], ids=["done", "failed"])
def test_an_old_attempt_does_not_overwrite_a_new_attempt(db, monkeypatch, fails) -> None:
    # Worker A is slow. The sweeper fails the job, the student retries it and worker B starts
    # attempt 2. The end of attempt 1 must not change the job or its source.
    async def handler(job: Job, deadline: datetime | None) -> None:
        await asyncio.to_thread(db, f"UPDATE jobs SET attempts = 2 WHERE id = '{job.id}'")
        if fails:
            raise JobError("parse_failed", "Dosya okunamadı.")

    handle(monkeypatch, "source_processing", handler)
    job_id = add_job(db, "source_processing")
    source = add_source(db, job_id)

    run(job_id)

    row = job_row(db, job_id)
    assert (row["status"], row["attempts"], row["finished_at"]) == ("running", 2, None)
    assert source_row(db, source)[0] == "processing"


def test_job_type_without_a_handler_fails(db, monkeypatch) -> None:
    monkeypatch.delitem(runner.HANDLERS, "quiz", raising=False)
    job_id = add_job(db, "quiz")

    run(job_id)

    assert job_row(db, job_id)["error_code"] == "internal_error"


# ---------------------------------------------------------------- sweeper


def sweep() -> None:
    async def go() -> None:
        async with queue.connect() as redis:
            await runner.sweep(redis, time_limit=LIMIT)

    in_loop(go())


def test_sweep_fails_a_running_job_of_a_stopped_worker(db) -> None:
    # A worker that crashed never sets the status. The sweeper ends the job. The result of the
    # job is not known, so the code is `internal_error`, not `timeout`.
    lost = runner.LOST_WORKER_LIMIT
    old = add_job(db, status="running", ago=LIMIT + runner.SWEEP_GRACE + timedelta(seconds=5))
    recent = add_job(db, status="running", ago=timedelta(0))
    old_import = add_job(db, "portal_import", "running", ago=lost + timedelta(minutes=1))
    old_planning = add_job(db, "weekly_planning", "running", ago=lost + timedelta(minutes=1))
    long_import = add_job(db, "portal_import", "running", ago=lost - timedelta(minutes=1))

    sweep()

    for job_id in (old, old_import, old_planning):
        row = job_row(db, job_id)
        assert (row["status"], row["error_code"]) == ("failed", "internal_error")
        assert row["error_message"] == runner.MESSAGES["internal_error"]
    assert job_row(db, recent)["status"] == "running"
    assert job_row(db, long_import)["status"] == "running"


def test_sweep_fails_the_source_of_a_stopped_processing_job(db) -> None:
    old = add_job(
        db, "source_processing", "running", ago=LIMIT + runner.SWEEP_GRACE + timedelta(seconds=5)
    )
    source = add_source(db, old)
    recent = add_job(db, "source_processing", "running", ago=timedelta(0))
    recent_source = add_source(db, recent)

    sweep()

    assert source_row(db, source) == (
        "failed",
        "internal_error",
        runner.MESSAGES["internal_error"],
    )
    assert source_row(db, recent_source)[0] == "processing"


def test_sweep_adds_lost_waiting_jobs_to_the_queue(db, redis_url) -> None:
    # The API committed the job, but the job id never reached Redis.
    lost = add_job(db, ago=runner.REQUEUE_AFTER + timedelta(seconds=5))
    new = add_job(db, ago=timedelta(0))

    sweep()
    sweep()

    assert queued(redis_url) == [str(lost)]
    assert str(new) not in queued(redis_url)


# ---------------------------------------------------------------- worker loop


@pytest.mark.parametrize("bad_item", [False, True], ids=["normal", "after-a-bad-item"])
def test_worker_takes_jobs_from_the_queue(db, monkeypatch, bad_item) -> None:
    # A bad item in the queue must not stop the worker.
    async def handler(job: Job, deadline: datetime | None) -> None:
        pass

    handle(monkeypatch, "summary", handler)
    jobs = [add_job(db) for _ in range(3)]

    async def go() -> None:
        stop = asyncio.Event()
        async with queue.connect() as redis:
            if bad_item:
                await redis.lpush(queue.QUEUE_KEY, "not-a-job-id")
            for job_id in jobs:
                await queue.enqueue(redis, job_id)
            worker = asyncio.create_task(runner.work(redis, stop, time_limit=LIMIT))
            async with session_factory()() as session:
                for _ in range(100):
                    statuses = await session.scalars(
                        select(Job.status)
                        .where(Job.id.in_(jobs))
                        .execution_options(populate_existing=True)
                    )
                    if set(statuses) == {"done"}:
                        break
                    await session.rollback()
                    await asyncio.sleep(0.05)
            stop.set()
            await asyncio.wait_for(worker, timeout=10)

    in_loop(go())

    assert {job_row(db, job_id)["status"] for job_id in jobs} == {"done"}


def test_sweeper_runs_when_all_slots_are_busy(db, monkeypatch, redis_url) -> None:
    # One long job fills the only slot. The sweeper must still find a lost job.
    monkeypatch.setattr(runner, "CONCURRENCY", 1)
    monkeypatch.setattr(runner, "SWEEP_EVERY_SECONDS", 0.05)
    started = asyncio.Event()

    async def long_handler(job: Job, deadline: datetime | None) -> None:
        started.set()
        await asyncio.sleep(1)

    async def handler(job: Job, deadline: datetime | None) -> None:
        pass

    handle(monkeypatch, "portal_import", long_handler)
    handle(monkeypatch, "summary", handler)
    long_job = add_job(db, "portal_import")

    async def go() -> tuple[uuid.UUID, list[str]]:
        stop = asyncio.Event()
        async with queue.connect() as redis:
            await queue.enqueue(redis, long_job)
            worker = asyncio.create_task(runner.work(redis, stop, time_limit=LIMIT))
            await asyncio.wait_for(started.wait(), timeout=5)
            lost = await asyncio.to_thread(
                add_job, db, ago=runner.REQUEUE_AFTER + timedelta(seconds=5)
            )
            for _ in range(40):
                if str(lost) in await redis.lrange(queue.QUEUE_KEY, 0, -1):
                    break
                await asyncio.sleep(0.05)
            seen = await redis.lrange(queue.QUEUE_KEY, 0, -1)
            stop.set()
            await asyncio.wait_for(worker, timeout=10)
            return lost, seen

    lost, seen = in_loop(go())

    assert str(lost) in seen

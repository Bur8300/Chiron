"""The worker: runs the background jobs (WBS-1.7, FR-01, FR-25, NFR-18).

- `run_job` claims a `waiting` job, runs its handler and sets `done` or `failed`.
- `sweep` fails `running` jobs of a stopped worker and adds lost `waiting` jobs to the queue.
- `work` takes job ids from the queue and runs some jobs at the same time.

The feature activities add their handlers to `HANDLERS`, for example
`HANDLERS["source_processing"] = process_source` (WBS-4.3). `app/worker/__main__.py` must
import the module of each handler.

Rules for a handler:
- Run CPU work (for example pypdf parsing) in `asyncio.to_thread`, so the other jobs of the
  worker continue.
- The time limit cannot stop a thread. Code in a thread checks the deadline itself, for
  example between two pages, and stops when it is over.
"""

import asyncio
import logging
import os
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import func, select, update

from app.db.models import Job, Source
from app.db.session import session_factory
from app.worker.queue import QUEUE_KEY, enqueue

# NFR-18 and contract `JobStatus`. The limit starts when the worker starts the job.
TIME_LIMIT = timedelta(minutes=2)
NO_TIME_LIMIT = ("portal_import",)
# A running job older than the limit plus this grace belongs to a stopped worker.
SWEEP_GRACE = timedelta(seconds=30)
# A waiting job unchanged for this long is maybe not in the queue. The sweeper adds it again.
REQUEUE_AFTER = timedelta(minutes=1)
SWEEP_EVERY_SECONDS = 30
# Parallel jobs in one worker process. Keep it well under the limit of EVREN (32 parallel requests
# for each account, on the EVREN page; not yet in the gateway design),
# because the questions of the API use the same account (NFR-09). More worker instances: WBS-9.1.
CONCURRENCY = int(os.environ.get("WORKER_CONCURRENCY", "5"))

# Turkish messages for the client (contract `Job.error_message`, FR-25).
MESSAGES = {
    "timeout": "İşlem 2 dakika içinde bitmedi. Lütfen tekrar dene.",
    "internal_error": "Beklenmeyen bir hata oldu. Lütfen tekrar dene.",
}

log = logging.getLogger(__name__)


class JobError(Exception):
    """A handler raises this for a known failure, for example `pdf_compile_failed`."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(code)
        self.code = code
        self.message = message


# A handler gets the job and its deadline (None when the job has no time limit). The gateway
# needs the deadline (gateway design, section 4.2).
Handler = Callable[[Job, datetime | None], Awaitable[None]]
HANDLERS: dict[str, Handler] = {}


async def _claim(job_id: uuid.UUID) -> Job | None:
    """Set the job to `running` if it is `waiting`. Two workers never run the same job."""
    async with session_factory()() as session:
        # `updated_at` of a waiting job is the time it was added or retried.
        waiting_since = await session.scalar(
            select(Job.updated_at).where(Job.id == job_id, Job.status == "waiting")
        )
        job = await session.scalar(
            update(Job)
            .where(Job.id == job_id, Job.status == "waiting")
            .values(status="running", started_at=func.now(), attempts=Job.attempts + 1)
            .returning(Job)
        )
        await session.commit()
    if job and waiting_since:
        # The wait time in the queue, for the performance tests (WBS-10.3).
        wait = (job.started_at - waiting_since).total_seconds()
        log.info("Job %s (%s) started after %.1f s in the queue.", job.id, job.type, wait)
    return job


def _fail_sources(job_ids, error: JobError):
    """The source of a failed processing job also fails.

    The client shows `sources.status` (architecture note, section 2.1). A handler that was
    cancelled, or a stopped worker, cannot set it.
    """
    return (
        update(Source)
        .where(Source.job_id.in_(job_ids), Source.status == "processing")
        .values(status="failed", failure_code=error.code, failure_message=error.message)
    )


async def _finish(job_id: uuid.UUID, error: JobError | None) -> None:
    async with session_factory()() as session:
        if error:
            await session.execute(_fail_sources([job_id], error))
        await session.execute(
            update(Job)
            .where(Job.id == job_id, Job.status == "running")
            .values(
                status="failed" if error else "done",
                error_code=error.code if error else None,
                error_message=error.message if error else None,
                finished_at=func.now(),
            )
        )
        await session.commit()


async def run_job(job_id: uuid.UUID, *, time_limit: timedelta = TIME_LIMIT) -> None:
    job = await _claim(job_id)
    if job is None:
        return  # Not waiting: already taken, done, failed or deleted.
    limited = job.type not in NO_TIME_LIMIT
    deadline = job.started_at + time_limit if limited else None
    error = None
    try:
        work = HANDLERS[job.type](job, deadline)
        if limited:
            await asyncio.wait_for(work, time_limit.total_seconds())
        else:
            await work
    except JobError as job_error:
        error = job_error
    except TimeoutError:
        error = JobError("timeout", MESSAGES["timeout"])
    except Exception:
        log.exception("Job %s (%s) failed.", job.id, job.type)
        error = JobError("internal_error", MESSAGES["internal_error"])
    await _finish(job.id, error)


async def sweep(redis: Redis, *, time_limit: timedelta = TIME_LIMIT) -> None:
    timeout = JobError("timeout", MESSAGES["timeout"])
    async with session_factory()() as session:
        stopped = await session.scalars(
            update(Job)
            .where(
                Job.status == "running",
                Job.type.not_in(NO_TIME_LIMIT),
                Job.started_at < func.now() - (time_limit + SWEEP_GRACE),
            )
            .values(
                status="failed",
                error_code=timeout.code,
                error_message=timeout.message,
                finished_at=func.now(),
            )
            .returning(Job.id)
        )
        await session.execute(_fail_sources(list(stopped), timeout))
        lost = await session.scalars(
            select(Job.id).where(
                Job.status == "waiting", Job.updated_at < func.now() - REQUEUE_AFTER
            )
        )
        lost = list(lost)
        await session.commit()
    for job_id in lost:
        await enqueue(redis, job_id)


async def work(redis: Redis, stop: asyncio.Event, *, time_limit: timedelta = TIME_LIMIT) -> None:
    """Run jobs from the queue until `stop` is set. Then wait for the running jobs."""
    loop = asyncio.get_running_loop()
    slots = asyncio.Semaphore(CONCURRENCY)
    running: set[asyncio.Task] = set()
    last_sweep = float("-inf")

    def done(task: asyncio.Task) -> None:
        running.discard(task)
        slots.release()
        if not task.cancelled() and task.exception():
            log.error("Worker task failed.", exc_info=task.exception())

    while not stop.is_set():
        if loop.time() - last_sweep >= SWEEP_EVERY_SECONDS:
            last_sweep = loop.time()
            try:
                await sweep(redis, time_limit=time_limit)
            except Exception:
                log.exception("Sweep failed.")
        await slots.acquire()
        try:
            item = await redis.brpop([QUEUE_KEY], timeout=1)
            job_id = uuid.UUID(item[1]) if item else None
            if job_id:
                log.info("Queue length: %d.", await redis.llen(QUEUE_KEY))
        except (RedisError, ValueError):
            log.exception("Could not take a job from the queue.")
            job_id = None
            await asyncio.sleep(1)
        if job_id is None:
            slots.release()
            continue
        task = asyncio.create_task(run_job(job_id, time_limit=time_limit))
        running.add(task)
        task.add_done_callback(done)
    await asyncio.gather(*running, return_exceptions=True)

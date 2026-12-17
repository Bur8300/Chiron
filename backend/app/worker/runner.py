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
from sqlalchemy import and_, func, or_, select, update

from app.db.models import Job, Source
from app.db.session import session_factory
from app.worker.queue import QUEUE_KEY, enqueue

# NFR-18 and contract `JobStatus`: only these types have the 2-minute limit. The limit starts
# when the worker starts the job.
TIME_LIMIT = timedelta(minutes=2)
TIME_LIMITED = ("source_processing", "summary", "quiz")
# A running job older than the limit plus this grace belongs to a stopped worker.
SWEEP_GRACE = timedelta(seconds=30)
# The same for the types without a time limit (portal_import, weekly_planning). Open point:
# no document gives this value. The limit of weekly_planning is decided in WBS-6.1.
LOST_WORKER_LIMIT = timedelta(minutes=int(os.environ.get("LOST_WORKER_MINUTES", "30")))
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


async def _finish(job: Job, error: JobError | None) -> None:
    """Save the result, only if this attempt still owns the job.

    The sweeper can fail a slow attempt, and the student can start a new attempt. The old
    attempt must not overwrite the new one.
    """
    async with session_factory()() as session:
        finished = await session.scalars(
            update(Job)
            .where(Job.id == job.id, Job.status == "running", Job.attempts == job.attempts)
            .values(
                status="failed" if error else "done",
                error_code=error.code if error else None,
                error_message=error.message if error else None,
                finished_at=func.now(),
            )
            .returning(Job.id)
        )
        finished = list(finished)
        if error and finished:
            await session.execute(_fail_sources(finished, error))
        await session.commit()


async def run_job(job_id: uuid.UUID, *, time_limit: timedelta = TIME_LIMIT) -> None:
    job = await _claim(job_id)
    if job is None:
        return  # Not waiting: already taken, done, failed or deleted.
    limited = job.type in TIME_LIMITED
    deadline = job.started_at + time_limit if limited else None
    limit = asyncio.timeout(time_limit.total_seconds() if limited else None)
    error = None
    try:
        async with limit:
            await HANDLERS[job.type](job, deadline)
    except JobError as job_error:
        error = job_error
    except Exception:
        if limit.expired():  # Only the limit of the job, not a time-out inside the handler.
            error = JobError("timeout", MESSAGES["timeout"])
        else:
            log.exception("Job %s (%s) failed.", job.id, job.type)
            error = JobError("internal_error", MESSAGES["internal_error"])
    await _finish(job, error)


async def sweep(redis: Redis, *, time_limit: timedelta = TIME_LIMIT) -> None:
    # The worker of the job stopped, or it could not save the result. The result is not known,
    # so the code is `internal_error`, not `timeout`.
    lost = JobError("internal_error", MESSAGES["internal_error"])
    async with session_factory()() as session:
        # Lock the jobs in the order of the IDs, like the account deletion (deletion.py).
        # Otherwise the two can wait for each other.
        stopped = list(
            await session.scalars(
                select(Job.id)
                .where(
                    Job.status == "running",
                    or_(
                        and_(
                            Job.type.in_(TIME_LIMITED),
                            Job.started_at < func.now() - (time_limit + SWEEP_GRACE),
                        ),
                        and_(
                            Job.type.not_in(TIME_LIMITED),
                            Job.started_at < func.now() - LOST_WORKER_LIMIT,
                        ),
                    ),
                )
                .order_by(Job.id)
                .with_for_update()
            )
        )
        await session.execute(
            update(Job)
            .where(Job.id.in_(stopped))
            .values(
                status="failed",
                error_code=lost.code,
                error_message=lost.message,
                finished_at=func.now(),
            )
        )
        await session.execute(_fail_sources(stopped, lost))
        waiting = await session.scalars(
            select(Job.id).where(
                Job.status == "waiting", Job.updated_at < func.now() - REQUEUE_AFTER
            )
        )
        waiting = list(waiting)
        await session.commit()
    for job_id in waiting:
        await enqueue(redis, job_id)


async def _sweep_forever(redis: Redis, time_limit: timedelta) -> None:
    """Its own task, so it also runs when all slots of the worker are busy."""
    while True:
        try:
            await sweep(redis, time_limit=time_limit)
        except Exception:
            log.exception("Sweep failed.")
        await asyncio.sleep(SWEEP_EVERY_SECONDS)


async def work(redis: Redis, stop: asyncio.Event, *, time_limit: timedelta = TIME_LIMIT) -> None:
    """Run jobs from the queue until `stop` is set. Then wait for the running jobs."""
    slots = asyncio.Semaphore(CONCURRENCY)
    running: set[asyncio.Task] = set()
    sweeper = asyncio.create_task(_sweep_forever(redis, time_limit))

    def done(task: asyncio.Task) -> None:
        running.discard(task)
        slots.release()
        if not task.cancelled() and task.exception():
            log.error("Worker task failed.", exc_info=task.exception())

    while not stop.is_set():
        await slots.acquire()
        if stop.is_set():  # The stop came while all slots were busy.
            slots.release()
            break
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
    sweeper.cancel()
    await asyncio.gather(sweeper, *running, return_exceptions=True)

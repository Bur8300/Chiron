"""The job queue between the API process and the worker process (WBS-1.7).

PostgreSQL (`jobs`) is the source of truth. Redis only carries the ids of the jobs to run.
A lost id is not a lost job: the sweeper of the worker adds old `waiting` jobs again.
The URL comes from the REDIS_URL environment variable.
"""

import logging
import os
import uuid

from redis.asyncio import Redis
from redis.exceptions import RedisError

QUEUE_KEY = "chiron:jobs"

log = logging.getLogger(__name__)


def connect() -> Redis:
    """A Redis client. Use it with `async with`."""
    return Redis.from_url(os.environ["REDIS_URL"], decode_responses=True)


async def enqueue(redis: Redis, job_id: uuid.UUID) -> bool:
    """Add a job id to the queue, if it is not there already.

    Call it after the job row is committed. It does not raise when Redis is down,
    because the job is already saved. Returns False in that case.
    """
    try:
        # ponytail: LPOS reads the whole list. Use a set next to the list if the queue grows long.
        if await redis.lpos(QUEUE_KEY, str(job_id)) is None:
            await redis.lpush(QUEUE_KEY, str(job_id))
        return True
    except RedisError:
        log.exception("Could not add job %s to the queue. The sweeper adds it later.", job_id)
        return False

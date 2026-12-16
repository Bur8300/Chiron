"""Start the worker process: `python -m app.worker` (WBS-1.7).

It needs DATABASE_URL and REDIS_URL. Import the module of each job handler here.
"""

import asyncio
import logging

import app.services.sources.processing  # noqa: F401  (registers the source_processing handler)
from app.services.storage import get_storage
from app.worker import cleanup, queue, runner


async def main() -> None:
    # ponytail: no signal handler. A job stopped by a shutdown stays `running` until the
    # sweeper fails it with `internal_error`. Add a graceful stop in WBS-9.2 if Cloud Run needs it.
    async with queue.connect() as redis:
        cleaner = asyncio.create_task(cleanup.cleanup_forever(get_storage()))
        try:
            await runner.work(redis, asyncio.Event())
        finally:
            cleaner.cancel()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())

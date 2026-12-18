"""Start the worker process: `python -m app.worker` (WBS-1.7).

It needs DATABASE_URL and REDIS_URL. Import the module of each job handler here.
"""

import asyncio
import logging
import signal

import app.ai.quiz  # noqa: F401  (registers the quiz handler)
import app.ai.summary  # noqa: F401  (registers the summary handler)
import app.services.sources.processing  # noqa: F401  (registers the source_processing handler)
from app.services.storage import get_storage
from app.worker import cleanup, queue, runner


def stop_on_sigterm(stop: asyncio.Event) -> None:
    """Cloud Run sends SIGTERM 10 seconds before SIGKILL (deployment design, section 5).

    The worker then takes no new job and waits for the running jobs. A job that does not end
    in 10 seconds stays `running`, and the sweeper fails it with `internal_error`.
    """
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, stop.set)


async def main() -> None:
    stop = asyncio.Event()
    try:
        stop_on_sigterm(stop)
    except NotImplementedError:  # Windows has no signal handlers in asyncio (local runs only).
        pass
    async with queue.connect() as redis:
        cleaner = asyncio.create_task(cleanup.cleanup_forever(get_storage()))
        try:
            await runner.work(redis, stop)
        finally:
            cleaner.cancel()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())

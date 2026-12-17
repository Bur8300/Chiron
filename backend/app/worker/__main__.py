"""Start the worker process: `python -m app.worker` (WBS-1.7).

It needs DATABASE_URL and REDIS_URL. Import the module of each job handler here.
"""

import asyncio
import logging
import signal

from app.services.portal import setup  # noqa: F401  The portal_import handler.
from app.worker import queue, runner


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
        await runner.work(redis, stop)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())

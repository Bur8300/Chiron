"""Database engine and sessions. The URL comes from the DATABASE_URL environment variable."""

import asyncio
import os
import weakref
from collections.abc import AsyncIterator
from functools import cache

from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

# The engines that opened connections in each event loop. A connection belongs to one loop.
_engines: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, set[AsyncEngine]] = (
    weakref.WeakKeyDictionary()
)


@cache
def session_factory() -> async_sessionmaker[AsyncSession]:
    engine = create_async_engine(
        os.environ["DATABASE_URL"],
        pool_pre_ping=True,
        # At most 6 connections for each process, no overflow (deployment design, section 4).
        # Cloud SQL db-g1-small has 50 connections, and a deployment runs up to 6 processes.
        pool_size=int(os.environ.get("DB_POOL_SIZE", "6")),
        max_overflow=0,
        # Errors go to the log. They must not show portal IDs, hashes or questions.
        hide_parameters=True,
    )

    @event.listens_for(engine.sync_engine, "connect")
    def remember(_connection, _record) -> None:
        _engines.setdefault(asyncio.get_running_loop(), set()).add(engine)

    return async_sessionmaker(engine, expire_on_commit=False)


async def close_engine() -> None:
    """Close all connections that the current event loop opened. Call it before the loop stops.

    An open connection keeps a read pending in its event loop. On Windows, that loop cannot
    close until the read ends (#222). An engine that left the cache still has its connections.
    """
    engines = _engines.pop(asyncio.get_running_loop(), set())
    for engine in engines:
        await engine.dispose()
    if session_factory.cache_info().currsize and session_factory().kw["bind"] in engines:
        session_factory.cache_clear()


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency that gives one session for each request."""
    async with session_factory()() as session:
        yield session

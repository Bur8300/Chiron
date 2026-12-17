"""Database engine and sessions. The URL comes from the DATABASE_URL environment variable."""

import os
from collections.abc import AsyncIterator
from functools import cache

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine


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
    return async_sessionmaker(engine, expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency that gives one session for each request."""
    async with session_factory()() as session:
        yield session

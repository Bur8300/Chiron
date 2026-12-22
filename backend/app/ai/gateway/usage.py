"""Token usage records and the time windows of the limits (gateway design, section 5)."""

import uuid
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from decimal import Decimal
from typing import Protocol
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import TokenUsage


@dataclass(frozen=True)
class UsageRecord:
    """One row of `token_usage` (FR-35)."""

    student_id: uuid.UUID
    purpose: str
    job_id: uuid.UUID | None
    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: Decimal
    created_at: datetime
    # The course of the request (#189). None for a study plan, which covers all subjects.
    course_id: uuid.UUID | None = None


class UsageStore(Protocol):
    async def student_tokens_since(self, student_id: uuid.UUID, since: datetime) -> int: ...

    async def provider_tokens_since(self, provider: str, since: datetime) -> int: ...

    async def record(self, row: UsageRecord) -> None: ...


_TOKENS = func.coalesce(func.sum(TokenUsage.prompt_tokens + TokenUsage.completion_tokens), 0)


class SqlUsageStore:
    """The store on the Chiron database. Each call uses its own short session."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def student_tokens_since(self, student_id: uuid.UUID, since: datetime) -> int:
        query = select(_TOKENS).where(
            TokenUsage.student_id == student_id, TokenUsage.created_at >= since
        )
        async with self._sessions() as session:
            return int(await session.scalar(query))

    async def provider_tokens_since(self, provider: str, since: datetime) -> int:
        query = select(_TOKENS).where(
            TokenUsage.provider == provider, TokenUsage.created_at >= since
        )
        async with self._sessions() as session:
            return int(await session.scalar(query))

    async def record(self, row: UsageRecord) -> None:
        async with self._sessions() as session:
            session.add(
                TokenUsage(
                    student_id=row.student_id,
                    course_id=row.course_id,
                    job_id=row.job_id,
                    purpose=row.purpose,
                    provider=row.provider,
                    model=row.model,
                    prompt_tokens=row.prompt_tokens,
                    completion_tokens=row.completion_tokens,
                    cost_usd=row.cost_usd,
                    created_at=row.created_at,
                )
            )
            await session.commit()


# ---------------------------------------------------------------- time windows


def day_window(now: datetime, tz: ZoneInfo, reset: time = time(0)) -> tuple[datetime, datetime]:
    """The current day: from the last reset time to the next one, in the time zone `tz`."""
    local = now.astimezone(tz)
    start = datetime.combine(local.date(), reset, tzinfo=tz)
    if start > local:
        start -= timedelta(days=1)
    end = datetime.combine(start.date() + timedelta(days=1), reset, tzinfo=tz)
    return start, end


def month_window(now: datetime, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """The current calendar month in the time zone `tz`. The end is the 1st of the next month."""
    local = now.astimezone(tz)
    start = datetime(local.year, local.month, 1, tzinfo=tz)
    if local.month == 12:
        end = datetime(local.year + 1, 1, 1, tzinfo=tz)
    else:
        end = datetime(local.year, local.month + 1, 1, tzinfo=tz)
    return start, end

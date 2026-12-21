"""LLM gateway (WBS-8.3, gateway design docs/design/gateway.md).

All AI requests of Chiron go through this module. No other code calls a provider directly.

    async for part in stream(student_id, "question", messages, deadline): ...
    answer = await complete(student_id, "summary", messages, deadline, job_id)
"""

import uuid
from collections.abc import AsyncIterator
from datetime import datetime
from functools import cache

from app.ai.gateway.config import ConfigError, GatewaySettings, load_settings
from app.ai.gateway.core import Answer, Gateway
from app.ai.gateway.errors import (
    AiUnavailable,
    GatewayError,
    ProviderBadRequest,
    StreamInterrupted,
    TokenLimitReached,
)

__all__ = [
    "AiUnavailable",
    "Answer",
    "ConfigError",
    "Gateway",
    "GatewayError",
    "GatewaySettings",
    "ProviderBadRequest",
    "StreamInterrupted",
    "TokenLimitReached",
    "complete",
    "get_gateway",
    "load_settings",
    "stream",
]


@cache
def get_gateway() -> Gateway:
    """The gateway of the process, with the real providers and the Chiron database."""
    from app.ai.gateway.client import RouterClient
    from app.ai.gateway.usage import SqlUsageStore
    from app.db.session import session_factory

    settings = load_settings()
    return Gateway(settings, RouterClient(settings), SqlUsageStore(session_factory()))


def stream(
    student_id: uuid.UUID,
    purpose: str,
    messages: list[dict],
    deadline: datetime,
    course_id: uuid.UUID | None = None,
) -> AsyncIterator[str]:
    return get_gateway().stream(student_id, purpose, messages, deadline, course_id)


async def complete(
    student_id: uuid.UUID,
    purpose: str,
    messages: list[dict],
    deadline: datetime,
    job_id: uuid.UUID | None,
    course_id: uuid.UUID | None = None,
) -> Answer:
    return await get_gateway().complete(student_id, purpose, messages, deadline, job_id, course_id)

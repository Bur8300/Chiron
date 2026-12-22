"""Fakes for the LLM gateway tests (WBS-8.3).

The tests use mocked providers only. They send no real request (gateway design, section 3.3).
Time is virtual: the retry wait and the time-outs run at once.
"""

import asyncio
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

import httpx
import litellm
import pytest

from app.ai.gateway import Gateway
from app.ai.gateway.client import Completion, Part, Usage
from app.ai.gateway.config import GatewaySettings, ModelConfig
from app.ai.gateway.usage import UsageRecord

ISTANBUL = ZoneInfo("Europe/Istanbul")
STUDENT = uuid.UUID("00000000-0000-0000-0000-000000000001")
MESSAGES = [{"role": "user", "content": "Mol nedir?"}]


def run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------- time


class VirtualTime:
    """A clock, a sleep function and a time-out context that do not really wait."""

    def __init__(self, start: datetime) -> None:
        self.current = start
        self.sleeps: list[float] = []
        self.timeouts: list[float] = []
        self._limits: list[datetime] = []

    def now(self) -> datetime:
        return self.current

    async def sleep(self, seconds: float) -> None:
        """The sleep function of the gateway (the retry wait)."""
        self.sleeps.append(seconds)
        self.advance(seconds)

    def advance(self, seconds: float) -> None:
        """Move the clock. Raise TimeoutError if an active time-out ends first."""
        target = self.current + timedelta(seconds=seconds)
        if self._limits and target > min(self._limits):
            self.current = min(self._limits)
            raise TimeoutError
        self.current = target

    @asynccontextmanager
    async def timeout(self, seconds: float):
        self.timeouts.append(seconds)
        limit = self.current + timedelta(seconds=seconds)
        self._limits.append(limit)
        try:
            yield
        finally:
            self._limits.remove(limit)


# ---------------------------------------------------------------- providers


@dataclass
class Answer:
    """A provider answer. `delay` is the time until the first part (or the full answer)."""

    text: str = "Mol, madde miktarı birimidir."
    prompt_tokens: int = 100
    completion_tokens: int = 20
    delay: float = 0.0
    with_usage: bool = True
    break_after: int | None = None  # stream: raise after this number of parts

    def parts(self) -> list[str]:
        words = self.text.split(" ")
        return [w if i == 0 else " " + w for i, w in enumerate(words)]


@dataclass
class Fail:
    error: BaseException
    delay: float = 0.0


@dataclass
class Call:
    model: str
    kind: str
    messages: list[dict]
    timeout: float
    response_format: dict | None = None


@dataclass
class FakeClient:
    """A mocked provider client. Each model has a list of scripted results, one for each call."""

    time: VirtualTime
    script: dict[str, list] = field(default_factory=dict)
    calls: list[Call] = field(default_factory=list)

    def _next(self, model: ModelConfig):
        results = self.script.get(model.name, [])
        if not results:
            return Answer()
        return results.pop(0) if len(results) > 1 else results[0]

    async def complete(
        self, model: ModelConfig, messages, timeout: float, response_format: dict | None = None
    ) -> Completion:
        self.calls.append(Call(model.name, "complete", messages, timeout, response_format))
        result = self._next(model)
        self.time.advance(result.delay)
        if isinstance(result, Fail):
            raise result.error
        usage = Usage(result.prompt_tokens, result.completion_tokens) if result.with_usage else None
        return Completion(text=result.text, usage=usage)

    async def stream(self, model: ModelConfig, messages, timeout: float) -> AsyncIterator[Part]:
        self.calls.append(Call(model.name, "stream", messages, timeout))
        result = self._next(model)
        self.time.advance(result.delay)
        if isinstance(result, Fail):
            raise result.error
        for index, text in enumerate(result.parts()):
            if result.break_after is not None and index >= result.break_after:
                raise litellm.APIConnectionError("connection reset", "openai", model.model)
            yield Part(text=text)
        if result.with_usage:
            yield Part(text="", usage=Usage(result.prompt_tokens, result.completion_tokens))

    def called(self) -> list[str]:
        return [call.model for call in self.calls]


def rate_limit(retry_after: str | None = None, message: str = "rate limit") -> Fail:
    headers = {"retry-after": retry_after} if retry_after else {}
    response = httpx.Response(429, headers=headers, request=httpx.Request("POST", "http://mock"))
    return Fail(litellm.RateLimitError(message, "openai", "mock", response=response))


def server_error() -> Fail:
    return Fail(litellm.InternalServerError("server error", "openai", "mock"))


def bad_request() -> Fail:
    return Fail(litellm.ContextWindowExceededError("prompt is too long", "mock", "openai"))


def wrong_key() -> Fail:
    return Fail(litellm.AuthenticationError("invalid api key", "openai", "mock"))


def hang() -> Fail:
    """A provider that does not answer (the time-out of the gateway stops it)."""
    return Fail(RuntimeError("the gateway time-out must stop this call first"), delay=10_000)


# ---------------------------------------------------------------- usage store


@dataclass
class InMemoryUsageStore:
    rows: list[UsageRecord] = field(default_factory=list)

    async def student_tokens_since(self, student_id: uuid.UUID, since: datetime) -> int:
        return sum(
            r.prompt_tokens + r.completion_tokens
            for r in self.rows
            if r.student_id == student_id and r.created_at >= since
        )

    async def provider_tokens_since(self, provider: str, since: datetime) -> int:
        return sum(
            r.prompt_tokens + r.completion_tokens
            for r in self.rows
            if r.provider == provider and r.created_at >= since
        )

    async def record(self, row: UsageRecord) -> None:
        self.rows.append(row)

    def add(self, tokens: int, at: datetime, student_id=STUDENT, provider="evren") -> None:
        self.rows.append(
            UsageRecord(
                student_id=student_id,
                purpose="question",
                job_id=None,
                provider=provider,
                model="mock",
                prompt_tokens=tokens,
                completion_tokens=0,
                cost_usd=0,
                created_at=at,
            )
        )


# ---------------------------------------------------------------- settings and gateway


PRIMARY = ModelConfig(
    role="primary",
    provider="evren",
    model="openai/deepseek-v4.1-flash",
    family="deepseek",
    tier="free",
    api_base="https://evren.mock/v1",
    api_key_env="EVREN_API_KEY",
    data_terms="TODO",
)
SECONDARY = replace(PRIMARY, role="secondary", model="openai/qwen3.8-flash-next", family="qwen")
EXTERNAL = replace(
    PRIMARY,
    role="external",
    provider="external",
    model="openai/external-model",
    family="external",
    api_base="https://external.mock/v1",
    api_key_env="EXTERNAL_API_KEY",
)


def make_settings(*models: ModelConfig, **changes) -> GatewaySettings:
    settings = GatewaySettings(
        models=list(models or (PRIMARY, SECONDARY)),
        timezone=ISTANBUL,
        monthly_token_limit=3_000_000,
        daily_token_limit=400_000,
        evren_daily_quota=15_000_000,
        evren_quota_reset=time(0, 0),
    )
    return replace(settings, **changes)


@dataclass
class Harness:
    gateway: Gateway
    client: FakeClient
    store: InMemoryUsageStore
    time: VirtualTime

    def later(self, seconds: float) -> datetime:
        return self.time.now() + timedelta(seconds=seconds)


# 15.11.2026 12:00 in Istanbul (UTC+3).
START = datetime(2026, 11, 15, 9, 0, tzinfo=UTC)


@pytest.fixture
def make_harness():
    def build(settings: GatewaySettings | None = None, start: datetime = START) -> Harness:
        vt = VirtualTime(start)
        client = FakeClient(vt)
        store = InMemoryUsageStore()
        gateway = Gateway(
            settings or make_settings(),
            client,
            store,
            clock=vt.now,
            sleep=vt.sleep,
            timeout=vt.timeout,
            count_tokens=lambda text: len(text.split()),
        )
        return Harness(gateway, client, store, vt)

    return build


@pytest.fixture
def harness(make_harness) -> Harness:
    return make_harness()


async def collect(iterator: AsyncIterator[str]) -> str:
    return "".join([part async for part in iterator])

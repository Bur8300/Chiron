"""The LLM gateway: limit check, provider chain, retries, time-outs and usage records.

Gateway design (docs/design/gateway.md): sections 2 (steps of a call), 4 (retry and
time-out rules), 5 (token usage and limits) and 6 (privacy).
The clock, the sleep function and the time-out context are injected, so that the tests
run the time-outs at once.
"""

import asyncio
import email.utils
import enum
import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import litellm

from app.ai.gateway.client import Completion, ProviderClient
from app.ai.gateway.config import GatewaySettings, ModelConfig
from app.ai.gateway.errors import (
    AiUnavailable,
    ProviderBadRequest,
    StreamInterrupted,
    TokenLimitReached,
)
from app.ai.gateway.usage import UsageRecord, UsageStore, day_window, month_window

# Section 6: the logs have the provider, the model, the purpose, the token counts, the time
# and the error codes. They never have the prompts, the answers or the student.
log = logging.getLogger("chiron.ai.gateway")

PURPOSES = ("question", "summary", "quiz", "study_plan", "teacher_quiz", "teacher_summary")
# A teacher request is recorded under the teacher. It has the student limits (#215, decision 3).
EVREN = "evren"

# Section 4.1 and 4.2.
RETRY_WAIT = 1.0  # seconds before the one retry of the same provider
MAX_RETRY_AFTER = 2.0  # a longer Retry-After goes to the next provider at once
FIRST_PART_TIMEOUT = 8.0  # question: the first part of the answer (NFR-09)
QUESTION_TOTAL = 30.0  # question: no provider started the answer after this time
JOB_REQUEST_TIMEOUT = 90.0  # job: one request (section 8.5)
JOB_MIN_LEFT = 10.0  # job: no new attempt with less time left (NFR-18)
# Section 4.5: a job asks the busy models again while it has time.
BUSY_PURPOSES = frozenset({"summary", "quiz", "teacher_quiz", "teacher_summary"})
BUSY_WAIT = 5.0  # seconds before a new round, or the shortest Retry-After if it is longer
BUSY_MIN_LEFT = 35.0  # no new round with less time left (like the corrective request)
QUOTA_WARNING = 0.8  # section 5.5


@dataclass(frozen=True)
class Answer:
    """The result of `complete`."""

    text: str
    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int


@dataclass(frozen=True)
class MonthlyUsage:
    """The tokens of a student in the current month, and the monthly limit (FR-37)."""

    used_tokens: int
    limit_tokens: int
    resets_at: datetime


class _Failure(enum.Enum):
    TRANSIENT = "transient"  # 429, 5xx, connection error, invalid answer: one retry
    TIMEOUT = "timeout"  # next provider at once
    AUTH = "auth"  # 401, 403: next provider at once, error log
    BAD_REQUEST = "bad_request"  # 400: stop
    QUOTA = "quota"  # EVREN daily quota used up


class _InvalidAnswer(Exception):
    """The provider answered with no text (section 4.1: like a 5xx error)."""


def _classify(error: BaseException, model: ModelConfig) -> _Failure:
    if isinstance(error, (TimeoutError, litellm.Timeout)):
        return _Failure.TIMEOUT
    if isinstance(error, litellm.BadRequestError):
        return _Failure.BAD_REQUEST
    if isinstance(error, (litellm.AuthenticationError, litellm.PermissionDeniedError)):
        return _Failure.AUTH
    # Assumption (WBS-8.3): EVREN reports a used-up daily quota as a 429 that mentions "quota".
    # The main check is the local daily sum (section 5.5).
    if (
        isinstance(error, litellm.RateLimitError)
        and model.provider == EVREN
        and "quota" in str(error).lower()
    ):
        return _Failure.QUOTA
    return _Failure.TRANSIENT


def _retry_after(error: BaseException) -> float | None:
    """The Retry-After header in seconds, or None."""
    response = getattr(error, "response", None)
    headers = getattr(response, "headers", None) or getattr(error, "headers", None) or {}
    value = headers.get("retry-after") if hasattr(headers, "get") else None
    if value is None:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        when = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, (when - datetime.now(UTC)).total_seconds())


def _count_tokens(text: str) -> int:
    return litellm.token_counter(text=text) if text else 0


def _price(model: ModelConfig, prompt_tokens: int, completion_tokens: int) -> Decimal:
    prompt_cost, completion_cost = litellm.cost_per_token(
        model=model.model, prompt_tokens=prompt_tokens, completion_tokens=completion_tokens
    )
    return Decimal(str(prompt_cost + completion_cost)).quantize(Decimal("0.000001"))


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _prompt_text(messages: list[dict]) -> str:
    return "\n".join(str(m.get("content") or "") for m in messages)


class Gateway:
    def __init__(
        self,
        settings: GatewaySettings,
        client: ProviderClient,
        store: UsageStore,
        *,
        clock: Callable[[], datetime] = _utcnow,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        timeout: Callable[[float], AbstractAsyncContextManager] = asyncio.timeout,
        count_tokens: Callable[[str], int] = _count_tokens,
        price: Callable[[ModelConfig, int, int], Decimal] = _price,
    ) -> None:
        self.settings = settings
        self._client = client
        self._store = store
        self._clock = clock
        self._sleep = sleep
        self._timeout = timeout
        self._count = count_tokens
        self._price = price
        # Set when EVREN reports a used-up quota. The local daily sum is the main check.
        self._evren_blocked_until: datetime | None = None

    # ------------------------------------------------------------ entry points

    async def stream(
        self,
        student_id: uuid.UUID,
        purpose: str,
        messages: list[dict],
        deadline: datetime,
        course_id: uuid.UUID | None = None,
    ) -> AsyncIterator[str]:
        """Answer a question in parts (section 2). `deadline` is the sent time + 20 seconds."""
        _check_purpose(purpose)
        await self._check_limits(student_id)
        start = self._clock()
        total_end = start + timedelta(seconds=QUESTION_TOTAL)

        def budget(first_provider: bool) -> float | None:
            now = self._clock()
            # The first provider has the question deadline. A fallback has the 30 seconds.
            end = deadline if first_provider else total_end
            left = (min(end, total_end) - now).total_seconds()
            return min(FIRST_PART_TIMEOUT, left) if left > 0 else None

        async def attempt(model: ModelConfig, seconds: float):
            parts = self._client.stream(model, messages, seconds).__aiter__()
            try:
                async with self._timeout(seconds):
                    async for part in parts:
                        if part.text:
                            return parts, part
            except BaseException:
                await _close(parts)
                raise
            raise _InvalidAnswer

        model, (parts, first) = await self._run_chain(purpose, budget, attempt)

        received: list[str] = [first.text]
        usage = first.usage
        completed = False
        try:
            yield first.text
            try:
                async for part in parts:
                    if part.usage:
                        usage = part.usage
                    if part.text:
                        received.append(part.text)
                        yield part.text
            except Exception as error:
                # Section 4.3: no fallback after the first part reached the student.
                log.warning(
                    "stream stopped: role=%s model=%s purpose=%s error=%s",
                    model.role,
                    model.model,
                    purpose,
                    type(error).__name__,
                )
                raise StreamInterrupted() from error
            completed = True
        finally:
            await _close(parts)
            # Section 5.1: a stopped stream records the tokens up to that point.
            if completed and usage:
                prompt, completion = usage.prompt_tokens, usage.completion_tokens
            else:
                prompt = self._count(_prompt_text(messages))
                completion = self._count("".join(received))
            await self._record(student_id, purpose, None, model, prompt, completion, course_id)

    async def complete(
        self,
        student_id: uuid.UUID,
        purpose: str,
        messages: list[dict],
        deadline: datetime,
        job_id: uuid.UUID | None,
        course_id: uuid.UUID | None = None,
        *,
        response_format: dict | None = None,
    ) -> Answer:
        """Give the full answer for a job (section 2). `deadline` is the end of the job."""
        _check_purpose(purpose)
        await self._check_limits(student_id)

        def budget(first_provider: bool) -> float | None:
            left = (deadline - self._clock()).total_seconds()
            return min(JOB_REQUEST_TIMEOUT, left) if left >= JOB_MIN_LEFT else None

        # Section 8.2 (#181): JSON mode for the configured purposes, for example quiz and summary.
        json_mode = {"type": "json_object"} if purpose in self.settings.json_purposes else None
        effective_format = response_format if response_format is not None else json_mode

        async def attempt(model: ModelConfig, seconds: float) -> Completion:
            async with self._timeout(seconds):
                completion = await self._client.complete(
                    model, messages, seconds, response_format=effective_format
                )
            if not completion.text.strip():
                if completion.usage:
                    await self._record(
                        student_id,
                        purpose,
                        job_id,
                        model,
                        completion.usage.prompt_tokens,
                        completion.usage.completion_tokens,
                        course_id,
                    )
                raise _InvalidAnswer
            return completion

        # Section 8.2 (#181): jobs can use another order of the models than questions.
        models = (
            self.settings.models if self.settings.job_models is None else self.settings.job_models
        )
        model, completion = await self._run_chain(
            purpose, budget, attempt, models, deadline if purpose in BUSY_PURPOSES else None
        )
        if completion.usage:
            prompt = completion.usage.prompt_tokens
            output = completion.usage.completion_tokens
        else:
            prompt = self._count(_prompt_text(messages))
            output = self._count(completion.text)
        await self._record(student_id, purpose, job_id, model, prompt, output, course_id)
        return Answer(completion.text, model.provider, model.model, prompt, output)

    # ------------------------------------------------------------ provider chain

    async def _run_chain(
        self, purpose: str, budget, attempt, models=None, busy_deadline: datetime | None = None
    ):
        """Try the models in order with the rules of section 4.1. Default: the chain order.

        With `busy_deadline`, the models that answered 429 are asked again (section 4.5).
        """
        models = self.settings.models if models is None else models
        while True:
            busy: list[tuple[ModelConfig, float]] = []
            result = await self._run_round(purpose, budget, attempt, models, busy)
            if result is not None:
                return result
            # A used-up daily quota does not end during the job (section 5.5).
            busy = [b for b in busy if b[0].provider != EVREN or self._evren_unblocked()]
            if busy_deadline is None or not busy:
                break
            wait = max(BUSY_WAIT, min(retry_after for _, retry_after in busy))
            left = (busy_deadline - self._clock()).total_seconds()
            if left - wait < BUSY_MIN_LEFT:
                break
            log.warning("models busy, new round in %.0f s: purpose=%s", wait, purpose)
            await self._sleep(wait)
            models = [model for model, _ in busy]
        log.error("all providers failed: purpose=%s", purpose)
        raise AiUnavailable()

    async def _run_round(self, purpose: str, budget, attempt, models, busy: list):
        """Ask each model in order. Return None if all failed, and add the busy ones to `busy`."""
        evren_ok = await self._evren_available()
        first_provider = True
        for model in models:
            if model.provider == EVREN and not (evren_ok and self._evren_unblocked()):
                continue
            retried = False
            while True:
                seconds = budget(first_provider)
                if seconds is None:
                    log.warning("no time left for an attempt: purpose=%s", purpose)
                    raise AiUnavailable()
                try:
                    return model, await attempt(model, seconds)
                except Exception as error:
                    failure = _classify(error, model)
                    self._log_failure(model, purpose, failure, error)
                    if failure is _Failure.BAD_REQUEST:
                        raise ProviderBadRequest(str(error)) from error
                    if failure is _Failure.QUOTA:
                        self._block_evren()
                        break
                    if failure is not _Failure.TRANSIENT:
                        break
                    retry_after = _retry_after(error)
                    if retried or (retry_after is not None and retry_after > MAX_RETRY_AFTER):
                        if isinstance(error, litellm.RateLimitError):
                            busy.append((model, retry_after or 0.0))
                        break
                    retried = True
                    await self._sleep(max(RETRY_WAIT, retry_after or 0.0))
            first_provider = False
        return None

    def _log_failure(self, model, purpose, failure: _Failure, error: BaseException) -> None:
        level = logging.ERROR if failure is _Failure.AUTH else logging.WARNING
        log.log(
            level,
            "provider failed: role=%s model=%s purpose=%s failure=%s error=%s",
            model.role,
            model.model,
            purpose,
            failure.value,
            type(error).__name__,
        )

    # ------------------------------------------------------------ limits and quota

    async def check_limits(self, student_id: uuid.UUID) -> None:
        """Raise `TokenLimitReached` if the student is at a limit. No request is sent.

        The API calls it before the answer stream starts (contract `askQuestion`, FR-37).
        `stream` and `complete` check the limits again.
        """
        await self._check_limits(student_id)

    async def monthly_usage(self, student_id: uuid.UUID) -> MonthlyUsage:
        """The same month and the same limit as `check_limits` (contract `getMyTokenUsage`)."""
        start, end = month_window(self._clock(), self.settings.timezone)
        return MonthlyUsage(
            used_tokens=await self._store.student_tokens_since(student_id, start),
            limit_tokens=self.settings.monthly_token_limit,
            resets_at=end,
        )

    async def _check_limits(self, student_id: uuid.UUID) -> None:
        """Section 5.2: the monthly and the daily limit of the student, before the request."""
        now = self._clock()
        tz = self.settings.timezone
        reached: list[datetime] = []
        month_start, month_end = month_window(now, tz)
        if await self._store.student_tokens_since(student_id, month_start) >= (
            self.settings.monthly_token_limit
        ):
            reached.append(month_end)
        # The day of the student starts at the reset time of EVREN, so that the daily limits of
        # all students fit in one quota day (section 5.3, rule 1).
        day_start, day_end = day_window(now, tz, self.settings.evren_quota_reset)
        if await self._store.student_tokens_since(student_id, day_start) >= (
            self.settings.daily_token_limit
        ):
            reached.append(day_end)
        if reached:
            raise TokenLimitReached(resets_at=max(reached))

    def _quota_window(self) -> tuple[datetime, datetime]:
        return day_window(self._clock(), self.settings.timezone, self.settings.evren_quota_reset)

    def _evren_unblocked(self) -> bool:
        return self._evren_blocked_until is None or self._clock() >= self._evren_blocked_until

    def _block_evren(self) -> None:
        self._evren_blocked_until = self._quota_window()[1]
        log.warning("EVREN daily quota used up until %s", self._evren_blocked_until.isoformat())

    async def _evren_available(self) -> bool:
        if not any(m.provider == EVREN for m in self.settings.models):
            return False
        if not self._evren_unblocked():
            return False
        start, _ = self._quota_window()
        if await self._store.provider_tokens_since(EVREN, start) >= self.settings.evren_daily_quota:
            self._block_evren()
            return False
        return True

    # ------------------------------------------------------------ records

    async def _record(
        self, student_id, purpose, job_id, model, prompt: int, completion: int, course_id=None
    ):
        if prompt + completion <= 0:
            return
        cost = Decimal(0) if model.tier == "free" else self._price(model, prompt, completion)
        await self._store.record(
            UsageRecord(
                student_id=student_id,
                purpose=purpose,
                job_id=job_id,
                provider=model.provider,
                model=model.model,
                prompt_tokens=prompt,
                completion_tokens=completion,
                cost_usd=cost,
                created_at=self._clock(),
                course_id=course_id,
            )
        )
        log.info(
            "usage: provider=%s model=%s purpose=%s prompt_tokens=%d completion_tokens=%d",
            model.provider,
            model.model,
            purpose,
            prompt,
            completion,
        )
        if model.provider == EVREN:
            await self._warn_on_quota(prompt + completion)

    async def _warn_on_quota(self, tokens: int) -> None:
        """Section 5.5: one warning log when the EVREN daily sum reaches 80% of the quota."""
        start, _ = self._quota_window()
        used = await self._store.provider_tokens_since(EVREN, start)
        threshold = QUOTA_WARNING * self.settings.evren_daily_quota
        if used - tokens < threshold <= used:
            log.warning(
                "EVREN daily quota at 80%%: used=%d quota=%d", used, self.settings.evren_daily_quota
            )


async def _close(parts) -> None:
    """Close the provider stream, so that its connection is free again."""
    aclose = getattr(parts, "aclose", None)
    if aclose is not None:
        await aclose()


def _check_purpose(purpose: str) -> None:
    if purpose not in PURPOSES:
        raise ValueError(f"unknown purpose {purpose!r}")

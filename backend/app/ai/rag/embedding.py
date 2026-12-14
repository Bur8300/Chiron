"""Embeddings of the passages on EVREN (rag.md section 6, sources.md section 6.3).

The calls do not go through the LLM gateway and write no `token_usage` rows (rag.md section 6).
One semaphore in the worker process limits the parallel requests of all jobs together: the
EVREN account allows 8 requests at the same time, and the questions of the API use it too.
"""

import asyncio
import logging
import os
import weakref
from datetime import UTC, datetime

import httpx

from app.ai.rag.errors import AI_UNAVAILABLE, DeadlinePassed, SourceError

MODEL = "qwen3-embedding-8b"
DIMENSIONS = 1024
DEFAULT_BASE_URL = "https://evren-llmapi.ssyz.org.tr/v1"
ATTEMPTS = 3
REQUEST_TIMEOUT_SECONDS = 30.0
RETRY_PAUSE_SECONDS = 0.5
# Statuses that a new attempt cannot fix.
NO_RETRY = {400, 401, 403, 404, 422}

log = logging.getLogger(__name__)

# One semaphore for each event loop (each test runs its own loop).
_semaphores: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = (
    weakref.WeakKeyDictionary()
)


class _Retry(Exception):
    def __init__(self, reason: str, wait: float = RETRY_PAUSE_SECONDS) -> None:
        super().__init__(reason)
        self.wait = wait


def _semaphore() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    if loop not in _semaphores:
        _semaphores[loop] = asyncio.Semaphore(int(os.environ.get("EMBEDDING_CONCURRENCY", "4")))
    return _semaphores[loop]


def _seconds_left(deadline: datetime | None) -> float | None:
    if deadline is None:
        return None
    return (deadline - datetime.now(UTC)).total_seconds()


def _retry_after(response: httpx.Response) -> float:
    """Seconds of `Retry-After`. HTTP also allows a date: then wait the normal pause."""
    try:
        return max(0.0, float(response.headers.get("retry-after", RETRY_PAUSE_SECONDS)))
    except ValueError:
        return RETRY_PAUSE_SECONDS


def _vectors(response: httpx.Response, count: int) -> list[list[float]]:
    try:
        items = sorted(response.json()["data"], key=lambda item: item["index"])
        vectors = [item["embedding"] for item in items]
    except (ValueError, KeyError, TypeError) as error:
        raise _Retry(f"invalid answer: {error}") from error
    if [item["index"] for item in items] != list(range(count)):
        raise _Retry(f"{len(items)} vectors for {count} texts")
    if any(not isinstance(v, list) or len(v) != DIMENSIONS for v in vectors):
        raise _Retry("a vector does not have 1024 values")
    return vectors


async def _request(
    client: httpx.AsyncClient, texts: list[str], deadline: datetime | None
) -> list[list[float]]:
    left = _seconds_left(deadline)
    if left is not None and left <= 0:
        raise DeadlinePassed
    timeout = REQUEST_TIMEOUT_SECONDS if left is None else min(REQUEST_TIMEOUT_SECONDS, left)
    try:
        response = await client.post(
            "/embeddings",
            json={"model": MODEL, "input": texts, "dimensions": DIMENSIONS},
            timeout=timeout,
        )
    except httpx.TimeoutException as error:
        if timeout < REQUEST_TIMEOUT_SECONDS:
            raise DeadlinePassed from error  # The time-out was the end of the job limit.
        raise _Retry(f"request failed: {error!r}") from error
    except httpx.HTTPError as error:
        raise _Retry(f"request failed: {error!r}") from error
    if response.status_code == 429:
        raise _Retry("429", _retry_after(response))
    if response.status_code in NO_RETRY:
        log.error("EVREN refused the embeddings: %d %s", response.status_code, response.text)
        raise SourceError(AI_UNAVAILABLE)
    if response.status_code != 200:
        raise _Retry(f"status {response.status_code}")
    return _vectors(response, len(texts))


async def _batch(
    client: httpx.AsyncClient, texts: list[str], deadline: datetime | None
) -> list[list[float]]:
    async with _semaphore():
        for attempt in range(1, ATTEMPTS + 1):
            try:
                return await _request(client, texts, deadline)
            except _Retry as retry:
                log.warning("Embedding attempt %d failed: %s", attempt, retry)
                left = _seconds_left(deadline)
                if left is not None and left <= 0:
                    raise DeadlinePassed from retry  # The job limit ended: `timeout`.
                if attempt == ATTEMPTS or (left is not None and retry.wait >= left):
                    break
                await asyncio.sleep(retry.wait)
    raise SourceError(AI_UNAVAILABLE)


async def embed_texts(texts: list[str], deadline: datetime | None) -> list[list[float]]:
    """One vector of 1024 values for each text, in the same order."""
    if not texts:
        return []
    key = os.environ.get("EVREN_API_KEY")
    if not key:
        log.error("EVREN_API_KEY is not set. No embeddings are possible.")
        raise SourceError(AI_UNAVAILABLE)
    base_url = os.environ.get("EVREN_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    size = int(os.environ.get("EMBEDDING_BATCH_SIZE", "32"))
    batches = [texts[i : i + size] for i in range(0, len(texts), size)]
    headers = {"Authorization": f"Bearer {key}"}
    async with httpx.AsyncClient(base_url=base_url, headers=headers) as client:
        results = await asyncio.gather(*(_batch(client, batch, deadline) for batch in batches))
    return [vector for result in results for vector in result]

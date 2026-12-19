"""The reranker on EVREN: one score for each passage against the question (rag.md 7.1).

The call does not go through the LLM gateway and writes no `token_usage` row (rag.md section 6,
gateway design section 2). It is not an "AI request" of FR-35.

EVREN answer (checked on 14.12.2026): `POST /v1/rerank` with `model`, `query` and `documents`
gives `{"results": [{"index": 0, "relevance_score": 0.74}, ...]}`, ordered by the score.
"""

import asyncio
import logging
import os
from datetime import UTC, datetime

import httpx

from app.ai.gateway import AiUnavailable

MODEL = "qwen3-reranker-8b"
DEFAULT_BASE_URL = "https://evren-llmapi.ssyz.org.tr/v1"  # The same as the embeddings.
ATTEMPTS = 2  # One retry, as in the gateway (gateway design 4.1).
RETRY_PAUSE_SECONDS = 0.5
# Statuses that a new attempt cannot fix.
NO_RETRY = {400, 401, 403, 404, 422}

log = logging.getLogger(__name__)


class _Retry(Exception):
    pass


def _scores(response: httpx.Response, count: int) -> list[float]:
    try:
        results = response.json()["results"]
        scores = {int(item["index"]): float(item["relevance_score"]) for item in results}
    except (ValueError, KeyError, TypeError) as error:
        raise _Retry(f"invalid answer: {type(error).__name__}") from error
    if sorted(scores) != list(range(count)):
        raise _Retry(f"{len(scores)} scores for {count} passages")
    return [scores[index] for index in range(count)]


async def _request(client: httpx.AsyncClient, body: dict, count: int, seconds: float):
    try:
        response = await client.post("/rerank", json=body, timeout=seconds)
    except httpx.HTTPError as error:
        raise _Retry(f"request failed: {type(error).__name__}") from error
    if response.status_code in NO_RETRY:
        # The log has the status only. The body can repeat the question.
        log.error("EVREN refused the rerank request: status=%d", response.status_code)
        raise AiUnavailable()
    if response.status_code != 200:
        raise _Retry(f"status {response.status_code}")
    return _scores(response, count)


async def rerank(
    query: str,
    documents: list[str],
    deadline: datetime,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[float]:
    """One score for each document, in the order of `documents`. Higher is a better fit."""
    if not documents:
        return []
    key = os.environ.get("EVREN_API_KEY")
    if not key:
        log.error("EVREN_API_KEY is not set. No rerank is possible.")
        raise AiUnavailable()
    base_url = os.environ.get("EVREN_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    body = {"model": MODEL, "query": query, "documents": documents}
    async with httpx.AsyncClient(
        base_url=base_url, headers={"Authorization": f"Bearer {key}"}, transport=transport
    ) as client:
        for attempt in range(1, ATTEMPTS + 1):
            seconds = (deadline - datetime.now(UTC)).total_seconds()
            if seconds <= 0:
                break
            try:
                return await _request(client, body, len(documents), seconds)
            except _Retry as retry:
                log.warning("Rerank attempt %d failed: %s", attempt, retry)
                if attempt < ATTEMPTS:
                    await asyncio.sleep(RETRY_PAUSE_SECONDS)
    raise AiUnavailable()

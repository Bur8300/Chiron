"""EVREN embedding client (WBS-4.3, sources.md section 6.3). The fake provider acts as EVREN."""

import asyncio
import time
from datetime import UTC, datetime, timedelta

import pytest

from app.ai.rag.embedding import DIMENSIONS, MODEL, embed_texts
from app.ai.rag.errors import DeadlinePassed, SourceError
from fake_llm import (
    Failure,
    bad_request,
    fake_embedding,
    invalid_api_key,
    rate_limited,
    server_error,
)


@pytest.fixture
def evren(fake_llm, monkeypatch):
    monkeypatch.setenv("EVREN_BASE_URL", fake_llm.base_url)
    monkeypatch.setenv("EVREN_API_KEY", "test-key")
    return fake_llm


def body(vectors: list[list[float]], indexes: list[int] | None = None) -> dict:
    indexes = indexes if indexes is not None else list(range(len(vectors)))
    pairs = zip(indexes, vectors, strict=True)
    data = [{"object": "embedding", "index": i, "embedding": v} for i, v in pairs]
    return {"object": "list", "data": data, "usage": {"prompt_tokens": 1, "total_tokens": 1}}


def unit(dimension: int) -> list[float]:
    vector = [0.0] * DIMENSIONS
    vector[dimension] = 1.0
    return vector


def embed(texts: list[str], deadline: datetime | None = None) -> list[list[float]]:
    return asyncio.run(embed_texts(texts, deadline))


def test_batches_of_32(evren):
    texts = [f"metin {i}" for i in range(70)]
    vectors = embed(texts)
    requests = evren.embedding_requests()
    # The batches run at the same time, so they can arrive in any order.
    assert sorted(len(r.body["input"]) for r in requests) == [6, 32, 32]
    # The result keeps the order of the texts.
    assert vectors == [fake_embedding(text) for text in texts]
    assert all(r.body["model"] == MODEL and r.body["dimensions"] == 1024 for r in requests)
    headers = {name.lower(): value for name, value in requests[0].headers.items()}
    assert headers["authorization"] == "Bearer test-key"
    assert len(vectors) == 70 and all(len(v) == 1024 for v in vectors)


def test_vectors_follow_the_index_order(evren):
    evren.reply(MODEL, Failure(200, body=body([unit(1), unit(0)], indexes=[1, 0])))
    assert embed(["sÄ±fÄ±r", "bir"]) == [unit(0), unit(1)]


def test_at_most_4_requests_at_the_same_time(evren):
    batch = body([unit(0)] * 32)
    evren.reply(MODEL, *[Failure(200, body=batch, delay=0.4) for _ in range(8)])
    start = time.monotonic()
    embed(["metin"] * (8 * 32))
    # 8 slow requests, 4 at the same time: two rounds of 0.4 s. Without a limit: one round.
    assert time.monotonic() - start >= 0.75


def test_wrong_vector_size_fails_after_3_attempts(evren):
    wrong = body([[0.1] * 512])
    evren.reply(MODEL, *[Failure(200, body=wrong) for _ in range(3)])
    with pytest.raises(SourceError) as error:
        embed(["metin"])
    assert error.value.code == "ai_unavailable"
    assert len(evren.embedding_requests()) == 3


def test_wrong_number_of_vectors_is_a_failure(evren):
    evren.reply(MODEL, *[Failure(200, body=body([unit(0)])) for _ in range(3)])
    with pytest.raises(SourceError):
        embed(["bir", "iki"])


def test_429_waits_retry_after_then_succeeds(evren):
    evren.reply(MODEL, rate_limited(retry_after=1))
    start = time.monotonic()
    assert len(embed(["metin"])) == 1
    assert time.monotonic() - start >= 1
    assert len(evren.embedding_requests()) == 2


def test_retry_after_as_a_date_is_still_a_new_attempt(evren):
    # HTTP also allows a date in Retry-After. It must not break the job.
    evren.reply(
        MODEL, Failure(429, "Rate limit reached.", retry_after="Wed, 21 Oct 2026 07:28:00 GMT")
    )
    assert len(embed(["metin"])) == 1
    assert len(evren.embedding_requests()) == 2


def test_server_error_then_success(evren):
    evren.reply(MODEL, server_error(503))
    assert len(embed(["metin"])) == 1
    assert len(evren.embedding_requests()) == 2


@pytest.mark.parametrize("failure", [bad_request(), invalid_api_key()])
def test_400_and_401_get_no_new_attempt(evren, failure):
    evren.reply(MODEL, failure)
    with pytest.raises(SourceError) as error:
        embed(["metin"])
    assert error.value.code == "ai_unavailable"
    assert len(evren.embedding_requests()) == 1


def test_retry_after_past_the_deadline_fails_at_once(evren):
    evren.reply(MODEL, rate_limited(retry_after=30))
    start = time.monotonic()
    with pytest.raises(SourceError):
        embed(["metin"], datetime.now(UTC) + timedelta(seconds=2))
    assert time.monotonic() - start < 3


def test_slow_answer_at_the_deadline_is_a_timeout(evren):
    evren.reply(MODEL, Failure(200, body=body([unit(0)]), delay=3))
    with pytest.raises(DeadlinePassed):
        embed(["metin"], datetime.now(UTC) + timedelta(seconds=0.5))


def test_no_key_is_a_failure(evren, monkeypatch):
    monkeypatch.delenv("EVREN_API_KEY")
    with pytest.raises(SourceError) as error:
        embed(["metin"])
    assert error.value.code == "ai_unavailable"
    assert evren.embedding_requests() == []


def test_no_texts_sends_no_request(evren):
    assert embed([]) == []
    assert evren.embedding_requests() == []

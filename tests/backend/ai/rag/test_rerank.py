"""Tests of the reranker client on EVREN (WBS-4.4, RAG design docs/design/rag.md, 7.1).

The reranker scores each passage against the question. The "passage fits" check uses the
score. The call does not go through the LLM gateway (rag.md section 6).

The answer format was checked on EVREN on 14.12.2026: `POST /v1/rerank` with `model`, `query`
and `documents` gives `results` with `index` and `relevance_score`, ordered by the score.
The tests replace EVREN with an `httpx.MockTransport`.
"""

import asyncio
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.ai.gateway import AiUnavailable
from app.ai.rag import rerank

QUESTION = "Tenasüp sanatı nedir?"
DOCUMENTS = ["Tenasüp, ilgili kelimelerin bir arada kullanılmasıdır.", "Fotosentez."]


@pytest.fixture(autouse=True)
def evren_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EVREN_API_KEY", "test-key")


def deadline(seconds: float = 10) -> datetime:
    return datetime.now(UTC) + timedelta(seconds=seconds)


def ok(*scores: float) -> httpx.Response:
    """The EVREN answer: the results are ordered by the score, not by the document."""
    results = sorted(
        ({"index": i, "relevance_score": s} for i, s in enumerate(scores)),
        key=lambda r: -r["relevance_score"],
    )
    return httpx.Response(200, json={"results": results})


class Evren:
    """Gives the queued responses in order and records the requests."""

    def __init__(self, *responses: httpx.Response | Exception) -> None:
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)


def run(evren: Evren, documents=DOCUMENTS, seconds: float = 10) -> list[float]:
    return asyncio.run(
        rerank.rerank(QUESTION, documents, deadline(seconds), transport=evren.transport)
    )


def test_scores_are_in_the_order_of_the_documents():
    evren = Evren(ok(0.74, 0.001))

    assert run(evren) == [0.74, 0.001]


def test_request_has_the_model_the_question_and_the_passages():
    evren = Evren(ok(0.5, 0.5))

    run(evren)

    [request] = evren.requests
    assert request.url.path.endswith("/v1/rerank")
    assert request.headers["authorization"] == "Bearer test-key"
    assert json.loads(request.content) == {
        "model": "qwen3-reranker-8b",
        "query": QUESTION,
        "documents": DOCUMENTS,
    }


def test_base_url_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("EVREN_BASE_URL", "http://evren.test/v1/")
    evren = Evren(ok(0.5, 0.5))

    run(evren)

    assert str(evren.requests[0].url) == "http://evren.test/v1/rerank"


def test_no_documents_sends_no_request():
    evren = Evren()

    assert run(evren, documents=[]) == []
    assert evren.requests == []


def test_no_key_gives_ai_unavailable(monkeypatch):
    monkeypatch.delenv("EVREN_API_KEY")
    evren = Evren()

    with pytest.raises(AiUnavailable):
        run(evren)
    assert evren.requests == []


@pytest.mark.parametrize(
    "failure",
    [httpx.Response(500), httpx.Response(429), httpx.ConnectError("no connection")],
    ids=["500", "429", "connection error"],
)
def test_one_retry_after_a_temporary_failure(failure):
    evren = Evren(failure, ok(0.9, 0.1))

    assert run(evren) == [0.9, 0.1]
    assert len(evren.requests) == 2


def test_second_failure_gives_ai_unavailable():
    evren = Evren(httpx.Response(503), httpx.Response(503))

    with pytest.raises(AiUnavailable):
        run(evren)
    assert len(evren.requests) == 2


@pytest.mark.parametrize("status", [400, 401, 403])
def test_refused_request_is_not_repeated(status):
    evren = Evren(httpx.Response(status))

    with pytest.raises(AiUnavailable):
        run(evren)
    assert len(evren.requests) == 1


@pytest.mark.parametrize(
    "body",
    [
        {"results": [{"index": 0, "relevance_score": 0.5}]},
        {"results": [{"index": 0}, {"index": 1}]},
        {"data": []},
    ],
    ids=["one score for two passages", "no score", "no results"],
)
def test_invalid_answer_gives_ai_unavailable(body):
    evren = Evren(httpx.Response(200, json=body), httpx.Response(200, json=body))

    with pytest.raises(AiUnavailable):
        run(evren)


def test_passed_deadline_sends_no_request():
    evren = Evren()

    with pytest.raises(AiUnavailable):
        run(evren, seconds=-1)
    assert evren.requests == []

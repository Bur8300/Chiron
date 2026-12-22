"""Tests of the fake LLM provider (WBS-1.5).

The gateway (WBS-8.3) uses LiteLLM with EVREN as an OpenAI-compatible provider
(gateway design, sections 2 and 3.1). These tests show that the fake answers the requests of
LiteLLM in the same format, so the gateway and RAG tests can use it.
"""

import asyncio
import base64
import json
import math
import os
import struct
from collections.abc import Iterator

import httpx
import litellm
import pytest

from fake_llm import (
    DEFAULT_OCR_TEXT,
    EMBEDDING_DIMENSIONS,
    UNREACHABLE_API_BASE,
    FakeLLMProvider,
    Reply,
    default_reply_text,
    rate_limited,
)

CHAT_MODEL = "glm-5.3"
OTHER_CHAT_MODEL = "deepseek-v4.1-flash"
EMBEDDING_MODEL = "qwen3-embedding-8b"
API_KEY = "test-key"


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def post(fake_llm: FakeLLMProvider, path: str, body: dict) -> httpx.Response:
    return httpx.post(
        f"{fake_llm.base_url}{path}",
        json=body,
        headers={"Authorization": f"Bearer {API_KEY}"},
    )


def read_stream(response: httpx.Response) -> list[dict]:
    events = []
    for line in response.text.splitlines():
        if line.startswith("data: ") and line != "data: [DONE]":
            events.append(json.loads(line.removeprefix("data: ")))
    return events


# Chat completions over plain HTTP


def test_chat_returns_queued_replies_in_order(fake_llm: FakeLLMProvider) -> None:
    fake_llm.reply(CHAT_MODEL, "First answer.", "Second answer.")
    messages = [{"role": "user", "content": "Soru"}]

    texts = [
        post(fake_llm, "/chat/completions", {"model": CHAT_MODEL, "messages": messages}).json()[
            "choices"
        ][0]["message"]["content"]
        for _ in range(3)
    ]

    assert texts == ["First answer.", "Second answer.", default_reply_text(CHAT_MODEL)]


def test_chat_queues_are_separate_for_each_model(fake_llm: FakeLLMProvider) -> None:
    fake_llm.reply(OTHER_CHAT_MODEL, "From the other model.")
    messages = [{"role": "user", "content": "Soru"}]

    first = post(fake_llm, "/chat/completions", {"model": CHAT_MODEL, "messages": messages})
    other = post(fake_llm, "/chat/completions", {"model": OTHER_CHAT_MODEL, "messages": messages})

    assert first.json()["choices"][0]["message"]["content"] == default_reply_text(CHAT_MODEL)
    assert other.json()["choices"][0]["message"]["content"] == "From the other model."


def test_chat_usage_counts_words_by_default(fake_llm: FakeLLMProvider) -> None:
    fake_llm.reply(CHAT_MODEL, "Üç kelimelik cevap.")
    messages = [
        {"role": "system", "content": "Kaynakları kullan."},
        {"role": "user", "content": "Fotosentez nedir?"},
    ]

    usage = post(fake_llm, "/chat/completions", {"model": CHAT_MODEL, "messages": messages}).json()[
        "usage"
    ]

    assert usage == {"prompt_tokens": 4, "completion_tokens": 3, "total_tokens": 7}


def test_chat_usage_can_be_set_by_the_test(fake_llm: FakeLLMProvider) -> None:
    fake_llm.reply(CHAT_MODEL, Reply("Answer.", prompt_tokens=4000, completion_tokens=1000))

    usage = post(
        fake_llm,
        "/chat/completions",
        {"model": CHAT_MODEL, "messages": [{"role": "user", "content": "Soru"}]},
    ).json()["usage"]

    assert usage == {"prompt_tokens": 4000, "completion_tokens": 1000, "total_tokens": 5000}


def test_stream_sends_the_answer_in_parts(fake_llm: FakeLLMProvider) -> None:
    fake_llm.reply(CHAT_MODEL, "Bir iki üç.")

    response = post(
        fake_llm,
        "/chat/completions",
        {
            "model": CHAT_MODEL,
            "messages": [{"role": "user", "content": "Say"}],
            "stream": True,
        },
    )
    events = read_stream(response)

    assert response.headers["content-type"] == "text/event-stream"
    assert response.text.rstrip().endswith("data: [DONE]")
    parts = [e["choices"][0]["delta"].get("content", "") for e in events if e["choices"]]
    assert len([p for p in parts if p]) == 3
    assert "".join(parts) == "Bir iki üç."
    assert events[-1]["choices"][0]["finish_reason"] == "stop"
    assert all("usage" not in e for e in events)


def test_stream_sends_usage_at_the_end_when_asked(fake_llm: FakeLLMProvider) -> None:
    fake_llm.reply(CHAT_MODEL, "Bir iki üç.")

    events = read_stream(
        post(
            fake_llm,
            "/chat/completions",
            {
                "model": CHAT_MODEL,
                "messages": [{"role": "user", "content": "Say"}],
                "stream": True,
                "stream_options": {"include_usage": True},
            },
        )
    )

    assert events[-1]["choices"] == []
    assert events[-1]["usage"] == {"prompt_tokens": 1, "completion_tokens": 3, "total_tokens": 4}


def test_requests_are_recorded(fake_llm: FakeLLMProvider) -> None:
    body = {"model": CHAT_MODEL, "messages": [{"role": "user", "content": "Soru"}]}

    post(fake_llm, "/chat/completions", body)

    [request] = fake_llm.chat_requests()
    assert request.model == CHAT_MODEL
    assert request.body == body
    assert request.headers["authorization"] == f"Bearer {API_KEY}"
    assert fake_llm.chat_requests(OTHER_CHAT_MODEL) == []
    assert fake_llm.embedding_requests() == []


def test_unknown_path_returns_404(fake_llm: FakeLLMProvider) -> None:
    assert post(fake_llm, "/unknown", {}).status_code == 404


# Embeddings over plain HTTP


def test_embeddings_are_unit_vectors_of_1024_dimensions(fake_llm: FakeLLMProvider) -> None:
    data = post(
        fake_llm,
        "/embeddings",
        {"model": EMBEDDING_MODEL, "input": ["Hücre zarı", "Cell membrane", ""]},
    ).json()["data"]

    assert [d["index"] for d in data] == [0, 1, 2]
    for item in data:
        assert len(item["embedding"]) == EMBEDDING_DIMENSIONS
        assert math.isclose(math.sqrt(cosine(item["embedding"], item["embedding"])), 1.0)


def test_embeddings_are_deterministic_and_share_words(fake_llm: FakeLLMProvider) -> None:
    question = "Fotosentez hangi organelde olur?"
    passages = [
        "Fotosentez kloroplast adlı organelde olur.",
        "Osmanlı Devleti 1299 yılında kuruldu.",
    ]

    def embed(texts: list[str]) -> list[list[float]]:
        data = post(fake_llm, "/embeddings", {"model": EMBEDDING_MODEL, "input": texts}).json()
        return [d["embedding"] for d in data["data"]]

    [q], [q_again] = embed([question]), embed([question])
    related, unrelated = embed(passages)

    assert q == q_again
    assert cosine(q, related) > cosine(q, unrelated)


def test_embeddings_accept_one_string_and_dimensions(fake_llm: FakeLLMProvider) -> None:
    data = post(
        fake_llm,
        "/embeddings",
        {"model": EMBEDDING_MODEL, "input": "Tek metin", "dimensions": 8},
    ).json()["data"]

    assert len(data) == 1
    assert len(data[0]["embedding"]) == 8


def test_embeddings_in_base64(fake_llm: FakeLLMProvider) -> None:
    body = {"model": EMBEDDING_MODEL, "input": ["Hücre"]}
    as_floats = post(fake_llm, "/embeddings", body).json()["data"][0]["embedding"]

    encoded = post(fake_llm, "/embeddings", {**body, "encoding_format": "base64"}).json()["data"][
        0
    ]["embedding"]
    decoded = struct.unpack(f"<{EMBEDDING_DIMENSIONS}f", base64.b64decode(encoded))

    assert all(math.isclose(a, b, abs_tol=1e-6) for a, b in zip(as_floats, decoded, strict=True))


def test_set_embedding_overrides_the_vector(fake_llm: FakeLLMProvider) -> None:
    vector = [1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 1)
    fake_llm.set_embedding("Hücre", vector)

    data = post(fake_llm, "/embeddings", {"model": EMBEDDING_MODEL, "input": ["Hücre"]}).json()

    assert data["data"][0]["embedding"] == vector


# The same requests through LiteLLM, the library of the gateway


def test_litellm_completion(fake_llm: FakeLLMProvider) -> None:
    fake_llm.reply(CHAT_MODEL, Reply("Kloroplastta.", prompt_tokens=50, completion_tokens=2))

    async def run() -> litellm.ModelResponse:
        return await litellm.acompletion(
            model=f"openai/{CHAT_MODEL}",
            api_base=fake_llm.base_url,
            api_key=API_KEY,
            messages=[{"role": "user", "content": "Fotosentez nerede olur?"}],
        )

    response = asyncio.run(run())

    assert response.choices[0].message.content == "Kloroplastta."
    assert response.usage.prompt_tokens == 50
    assert response.usage.completion_tokens == 2
    [request] = fake_llm.chat_requests(CHAT_MODEL)
    assert request.body["messages"] == [{"role": "user", "content": "Fotosentez nerede olur?"}]


def test_litellm_stream_with_usage(fake_llm: FakeLLMProvider) -> None:
    fake_llm.reply(CHAT_MODEL, Reply("Bir iki üç.", prompt_tokens=10, completion_tokens=3))

    async def run() -> tuple[str, litellm.Usage | None]:
        stream = await litellm.acompletion(
            model=f"openai/{CHAT_MODEL}",
            api_base=fake_llm.base_url,
            api_key=API_KEY,
            messages=[{"role": "user", "content": "Say"}],
            stream=True,
            stream_options={"include_usage": True},
        )
        text, usage = "", None
        async for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                text += chunk.choices[0].delta.content
            usage = getattr(chunk, "usage", None) or usage
        return text, usage

    text, usage = asyncio.run(run())

    assert text == "Bir iki üç."
    assert usage is not None
    assert (usage.prompt_tokens, usage.completion_tokens) == (10, 3)


def test_litellm_embedding(fake_llm: FakeLLMProvider) -> None:
    async def run() -> litellm.EmbeddingResponse:
        return await litellm.aembedding(
            model=f"openai/{EMBEDDING_MODEL}",
            api_base=fake_llm.base_url,
            api_key=API_KEY,
            input=["Hücre zarı", "Mitokondri"],
            dimensions=EMBEDDING_DIMENSIONS,
            # LiteLLM refuses `dimensions` for an "openai/" model that is not
            # text-embedding-3. This allows it for qwen3-embedding-8b on EVREN.
            allowed_openai_params=["dimensions"],
        )

    response = asyncio.run(run())

    assert [len(item["embedding"]) for item in response.data] == [EMBEDDING_DIMENSIONS] * 2
    [request] = fake_llm.embedding_requests()
    assert request.body["dimensions"] == EMBEDDING_DIMENSIONS


# Safety rules of the fixtures


REAL_KEYS = {
    "EVREN_API_KEY": "real-evren-key",
    "OPENAI_API_KEY": "real-openai-key",
    "CHIRON_TEST_OTHER_API_KEY": "real-other-key",
}


@pytest.fixture(scope="module")
def _real_keys_on_the_machine() -> Iterator[None]:
    """Set provider keys as a member's machine can have them.

    A module fixture runs before the function fixtures of conftest.py, so the autouse
    fixture `_no_real_providers` must remove these keys before each test.
    """
    with pytest.MonkeyPatch.context() as patch:
        for name, value in REAL_KEYS.items():
            patch.setenv(name, value)
        yield


@pytest.mark.usefixtures("_real_keys_on_the_machine")
def test_no_provider_key_is_visible_in_tests() -> None:
    assert [name for name in os.environ if name.upper().endswith("_API_KEY")] == []


def test_default_api_base_is_unreachable() -> None:
    assert os.environ["OPENAI_API_BASE"] == UNREACHABLE_API_BASE
    assert os.environ["OPENAI_BASE_URL"] == UNREACHABLE_API_BASE


def test_request_without_api_base_fails(fake_llm: FakeLLMProvider) -> None:
    # A test that forgets api_base must not reach api.openai.com, also with a key.
    async def run() -> litellm.ModelResponse:
        return await litellm.acompletion(
            model=f"openai/{CHAT_MODEL}",
            api_key=API_KEY,
            messages=[{"role": "user", "content": "Soru"}],
            max_retries=0,
        )

    with pytest.raises(litellm.InternalServerError, match="Connection error"):
        asyncio.run(run())

    assert fake_llm.requests == []


def test_litellm_uses_the_local_price_list() -> None:
    assert os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] == "True"


@pytest.mark.parametrize("round_number", [1, 2])
def test_fake_is_empty_at_the_start_of_each_test(
    fake_llm: FakeLLMProvider, round_number: int
) -> None:
    assert fake_llm.requests == []
    fake_llm.reply(CHAT_MODEL, "Left over.")
    post(fake_llm, "/chat/completions", {"model": CHAT_MODEL, "messages": []})


# ---------------------------------------------------------------- OCR (#188, ocr.md section 5.4)


def post_ocr(fake_llm: FakeLLMProvider, pdf: bytes = b"%PDF-1.7 page") -> httpx.Response:
    return httpx.post(
        f"{fake_llm.base_url}/ocr",
        data={"model": "dots-ocr"},
        files={"file": ("p.pdf", pdf, "application/pdf")},
    )


def test_ocr_answers_the_queued_text(fake_llm):
    fake_llm.reply("dots-ocr", "$x^{2}$ ve metin")

    response = post_ocr(fake_llm)

    assert response.status_code == 200
    assert response.json()["text"] == "$x^{2}$ ve metin"
    [request] = fake_llm.ocr_requests()
    assert request.body == {"model": "dots-ocr", "file": b"%PDF-1.7 page"}


def test_ocr_without_a_queued_answer_gives_the_default_text(fake_llm):
    response = post_ocr(fake_llm)

    assert response.status_code == 200
    assert response.json()["text"] == DEFAULT_OCR_TEXT


def test_ocr_gives_a_queued_failure(fake_llm):
    fake_llm.reply("dots-ocr", rate_limited())

    assert post_ocr(fake_llm).status_code == 429

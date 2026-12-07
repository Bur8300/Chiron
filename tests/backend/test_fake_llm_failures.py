"""Tests of the failures of the fake LLM provider (WBS-1.5).

The fake must give each failure of the gateway design, section 4.1, so the gateway tests
(WBS-8.2) can use it: a connection error, 429 with and without `Retry-After`, 5xx, 401, 403,
400, an invalid answer, a slow answer and a broken stream. The tests check each failure over
plain HTTP and through LiteLLM, the library of the gateway (WBS-8.3).

When the gateway exists, the gateway tests call the gateway instead of LiteLLM and use the
same `fake_llm.reply(...)` setup.
"""

import asyncio
import threading
import time

import httpx
import litellm
import pytest
from litellm.exceptions import MidStreamFallbackError

from fake_llm import (
    EMBEDDING_DIMENSIONS,
    Disconnect,
    Failure,
    FakeLLMProvider,
    Reply,
    bad_request,
    default_reply_text,
    forbidden,
    invalid_api_key,
    rate_limited,
    server_error,
)

PRIMARY = "glm-5.3"
SECONDARY = "qwen3.8-flash-next"
EXTERNAL = "external-model"
EMBEDDING_MODEL = "qwen3-embedding-8b"
API_KEY = "test-key"
MESSAGES = [{"role": "user", "content": "Fotosentez nedir?"}]

# Short time values, so that the tests stay fast.
SLOW = 1.0
TIMEOUT = 0.3


def chat(fake: FakeLLMProvider, model: str = PRIMARY, **body) -> httpx.Response:
    return httpx.post(
        f"{fake.base_url}/chat/completions",
        json={"model": model, "messages": MESSAGES, **body},
        headers={"Authorization": f"Bearer {API_KEY}"},
        timeout=10,
    )


async def litellm_chat(fake: FakeLLMProvider, model: str = PRIMARY, **kwargs) -> str:
    """Send one chat request through LiteLLM and return the text. No retry by LiteLLM."""
    kwargs.setdefault("max_retries", 0)
    response = await litellm.acompletion(
        model=f"openai/{model}",
        api_base=fake.base_url,
        api_key=API_KEY,
        messages=MESSAGES,
        **kwargs,
    )
    if not kwargs.get("stream"):
        return response.choices[0].message.content
    text = ""
    async for chunk in response:
        if chunk.choices and chunk.choices[0].delta.content:
            text += chunk.choices[0].delta.content
    return text


# HTTP errors over plain HTTP

ERRORS = [
    pytest.param(rate_limited(), 429, "rate_limit_error", id="429"),
    pytest.param(server_error(500), 500, "server_error", id="500"),
    pytest.param(server_error(503), 503, "server_error", id="503"),
    pytest.param(invalid_api_key(), 401, "invalid_request_error", id="401"),
    pytest.param(forbidden(), 403, "invalid_request_error", id="403"),
    pytest.param(bad_request(), 400, "invalid_request_error", id="400"),
]


@pytest.mark.parametrize(("failure", "status", "error_type"), ERRORS)
def test_failure_returns_an_openai_error(
    fake_llm: FakeLLMProvider, failure: Failure, status: int, error_type: str
) -> None:
    fake_llm.reply(PRIMARY, failure)

    response = chat(fake_llm)

    assert response.status_code == status
    error = response.json()["error"]
    assert error["type"] == error_type
    assert error["message"] == failure.message


@pytest.mark.parametrize("stream", [False, True])
def test_failure_also_answers_a_stream_request(fake_llm: FakeLLMProvider, stream: bool) -> None:
    fake_llm.reply(PRIMARY, server_error(503))

    assert chat(fake_llm, stream=stream).status_code == 503


def test_rate_limit_sends_retry_after(fake_llm: FakeLLMProvider) -> None:
    fake_llm.reply(PRIMARY, rate_limited(retry_after=3), rate_limited())

    assert chat(fake_llm).headers["retry-after"] == "3"
    assert "retry-after" not in chat(fake_llm).headers


def test_retry_gets_the_next_response_of_the_queue(fake_llm: FakeLLMProvider) -> None:
    # Gateway design, section 4.1: 429 one time, then the same provider answers.
    fake_llm.reply(PRIMARY, rate_limited(), "Answer after the retry.")

    first, second = chat(fake_llm), chat(fake_llm)

    assert first.status_code == 429
    assert second.json()["choices"][0]["message"]["content"] == "Answer after the retry."
    assert len(fake_llm.chat_requests(PRIMARY)) == 2


def test_failure_can_send_a_provider_specific_body(fake_llm: FakeLLMProvider) -> None:
    # For example the EVREN quota error, when WBS-8.3 finds its format.
    body = {"error": {"message": "Daily quota used up.", "code": "quota_exceeded"}}
    fake_llm.reply(PRIMARY, Failure(429, body=body))

    response = chat(fake_llm)

    assert response.status_code == 429
    assert response.json() == body


def test_invalid_answer_has_status_200(fake_llm: FakeLLMProvider) -> None:
    # Gateway design, section 4.1: an invalid answer is treated like a 5xx error.
    fake_llm.reply(PRIMARY, Failure(200, body={"id": "x", "object": "chat.completion"}))

    response = chat(fake_llm)

    assert response.status_code == 200
    assert "choices" not in response.json()


def test_failures_are_recorded_as_requests(fake_llm: FakeLLMProvider) -> None:
    fake_llm.reply(PRIMARY, server_error())

    chat(fake_llm)

    assert len(fake_llm.chat_requests(PRIMARY)) == 1


@pytest.mark.parametrize("stream", [False, True])
def test_disconnect_closes_the_connection_with_no_response(
    fake_llm: FakeLLMProvider, stream: bool
) -> None:
    # Gateway design, section 4.1, first row: a connection error.
    fake_llm.reply(PRIMARY, Disconnect(), "Answer after the retry.")

    with pytest.raises(httpx.RemoteProtocolError, match="without sending a response"):
        chat(fake_llm, stream=stream)

    assert chat(fake_llm).json()["choices"][0]["message"]["content"] == "Answer after the retry."
    assert len(fake_llm.chat_requests(PRIMARY)) == 2


def test_embedding_disconnect(fake_llm: FakeLLMProvider) -> None:
    fake_llm.reply(EMBEDDING_MODEL, Disconnect())

    with pytest.raises(httpx.RemoteProtocolError):
        httpx.post(
            f"{fake_llm.base_url}/embeddings", json={"model": EMBEDDING_MODEL, "input": ["x"]}
        )


def test_embedding_failure_then_success(fake_llm: FakeLLMProvider) -> None:
    fake_llm.reply(EMBEDDING_MODEL, server_error(503))
    body = {"model": EMBEDDING_MODEL, "input": ["Hücre"]}

    failed = httpx.post(f"{fake_llm.base_url}/embeddings", json=body)
    answered = httpx.post(f"{fake_llm.base_url}/embeddings", json=body)

    assert failed.status_code == 503
    assert len(answered.json()["data"][0]["embedding"]) == EMBEDDING_DIMENSIONS


def test_embedding_rejects_a_queued_reply(fake_llm: FakeLLMProvider) -> None:
    fake_llm.reply(EMBEDDING_MODEL, "A chat answer.")

    response = httpx.post(
        f"{fake_llm.base_url}/embeddings", json={"model": EMBEDDING_MODEL, "input": ["x"]}
    )

    assert response.status_code == 500
    assert "Test setup error" in response.json()["error"]["message"]


# Slow answers and broken streams over plain HTTP


def test_slow_answer_waits_before_the_response(fake_llm: FakeLLMProvider) -> None:
    fake_llm.reply(PRIMARY, Reply("Late.", delay=SLOW))

    start = time.monotonic()
    response = chat(fake_llm)

    assert time.monotonic() - start >= SLOW
    assert response.json()["choices"][0]["message"]["content"] == "Late."


def test_slow_stream_starts_at_once_but_the_first_part_is_late(
    fake_llm: FakeLLMProvider,
) -> None:
    # Gateway design, section 4.2: the time-out is for the first part of the answer.
    fake_llm.reply(PRIMARY, Reply("Late answer.", delay=SLOW))

    start = time.monotonic()
    with httpx.stream(
        "POST",
        f"{fake_llm.base_url}/chat/completions",
        json={"model": PRIMARY, "messages": MESSAGES, "stream": True},
        timeout=10,
    ) as response:
        headers_time = time.monotonic() - start
        first_text_time = None
        for line in response.iter_lines():
            if '"content": "Late' in line:
                first_text_time = time.monotonic() - start
                break

    assert headers_time < SLOW
    assert first_text_time is not None
    assert first_text_time >= SLOW


def test_failure_can_be_slow(fake_llm: FakeLLMProvider) -> None:
    fake_llm.reply(PRIMARY, Failure(503, delay=SLOW))

    start = time.monotonic()
    response = chat(fake_llm)

    assert time.monotonic() - start >= SLOW
    assert response.status_code == 503


def test_broken_stream_stops_after_the_given_parts(fake_llm: FakeLLMProvider) -> None:
    fake_llm.reply(PRIMARY, Reply("Bir iki üç dört.", break_after_parts=2))

    lines: list[str] = []
    with pytest.raises(httpx.RemoteProtocolError):
        with httpx.stream(
            "POST",
            f"{fake_llm.base_url}/chat/completions",
            json={"model": PRIMARY, "messages": MESSAGES, "stream": True},
            timeout=10,
        ) as response:
            lines.extend(response.iter_lines())

    text = "".join(line for line in lines if '"content"' in line)
    assert '"Bir "' in text
    assert '"iki "' in text
    assert "üç" not in text and "\\u00fc\\u00e7" not in text
    assert "[DONE]" not in "".join(lines)


def test_reset_stops_a_slow_response(fake_llm: FakeLLMProvider) -> None:
    # A slow response must not keep running after its test.
    fake_llm.reply(PRIMARY, Reply("Never sent.", delay=30))
    errors: list[Exception] = []

    def send() -> None:
        try:
            chat(fake_llm)
        except httpx.HTTPError as error:
            errors.append(error)

    thread = threading.Thread(target=send)
    start = time.monotonic()
    thread.start()
    deadline = time.monotonic() + 5
    while not fake_llm.chat_requests():
        if time.monotonic() > deadline:
            fake_llm.reset()
            pytest.fail("The fake got no request in 5 seconds.")
        time.sleep(0.01)
    fake_llm.reset()
    thread.join(timeout=5)

    assert not thread.is_alive()
    assert time.monotonic() - start < 5
    assert len(errors) == 1


# The same failures through LiteLLM

LITELLM_ERRORS = [
    pytest.param(rate_limited(), litellm.RateLimitError, id="429"),
    pytest.param(server_error(500), litellm.InternalServerError, id="500"),
    pytest.param(server_error(503), litellm.ServiceUnavailableError, id="503"),
    pytest.param(invalid_api_key(), litellm.AuthenticationError, id="401"),
    pytest.param(forbidden(), litellm.PermissionDeniedError, id="403"),
    pytest.param(bad_request(), litellm.BadRequestError, id="400"),
    pytest.param(
        Failure(200, body={"id": "x", "object": "chat.completion"}),
        litellm.InternalServerError,
        id="invalid-answer",
    ),
    pytest.param(Failure(200, body="not json"), litellm.InternalServerError, id="not-json"),
]


@pytest.mark.parametrize(("failure", "error_class"), LITELLM_ERRORS)
def test_litellm_raises_the_error_of_the_failure(
    fake_llm: FakeLLMProvider, failure: Failure, error_class: type[Exception]
) -> None:
    fake_llm.reply(PRIMARY, failure)

    with pytest.raises(error_class):
        asyncio.run(litellm_chat(fake_llm))

    assert len(fake_llm.chat_requests(PRIMARY)) == 1


@pytest.mark.parametrize("stream", [False, True])
def test_litellm_raises_a_connection_error_on_disconnect(
    fake_llm: FakeLLMProvider, stream: bool
) -> None:
    # LiteLLM gives a connection error as InternalServerError("Connection error."), not as
    # APIConnectionError. Gateway design, section 4.1 handles both like a 5xx error.
    fake_llm.reply(PRIMARY, Disconnect())

    with pytest.raises(litellm.InternalServerError, match="Connection error"):
        asyncio.run(litellm_chat(fake_llm, stream=stream))

    assert len(fake_llm.chat_requests(PRIMARY)) == 1


def test_litellm_error_has_the_retry_after_header(fake_llm: FakeLLMProvider) -> None:
    fake_llm.reply(PRIMARY, rate_limited(retry_after=3))

    with pytest.raises(litellm.RateLimitError) as error:
        asyncio.run(litellm_chat(fake_llm))

    assert error.value.response.headers["retry-after"] == "3"


def test_litellm_retries_two_times_by_default(fake_llm: FakeLLMProvider) -> None:
    # The gateway design (section 4.1) retries one time. WBS-8.3 must set max_retries,
    # because LiteLLM (through the OpenAI SDK) retries two times when nothing is set.
    fake_llm.reply(PRIMARY, server_error(), server_error(), "Third try.")

    text = asyncio.run(litellm_chat(fake_llm, max_retries=None))

    assert text == "Third try."
    assert len(fake_llm.chat_requests(PRIMARY)) == 3


def test_litellm_retry_gets_the_answer(fake_llm: FakeLLMProvider) -> None:
    fake_llm.reply(PRIMARY, rate_limited(), "Answer after the retry.")

    text = asyncio.run(litellm_chat(fake_llm, max_retries=1))

    assert text == "Answer after the retry."
    assert len(fake_llm.chat_requests(PRIMARY)) == 2


def test_litellm_times_out_on_a_slow_answer(fake_llm: FakeLLMProvider) -> None:
    fake_llm.reply(PRIMARY, Reply("Late.", delay=SLOW))

    with pytest.raises(litellm.Timeout):
        asyncio.run(litellm_chat(fake_llm, timeout=TIMEOUT))


def test_litellm_times_out_on_a_slow_first_part(fake_llm: FakeLLMProvider) -> None:
    fake_llm.reply(PRIMARY, Reply("Late answer.", delay=SLOW))

    with pytest.raises(litellm.Timeout):
        asyncio.run(litellm_chat(fake_llm, stream=True, timeout=TIMEOUT))


def test_litellm_raises_on_a_broken_stream(fake_llm: FakeLLMProvider) -> None:
    # LiteLLM names the error MidStreamFallbackError. The gateway design (section 4.3) does
    # not fall back after the first part, so WBS-8.3 must handle this error.
    fake_llm.reply(PRIMARY, Reply("Bir iki üç dört.", break_after_parts=2))
    received: list[str] = []

    async def run() -> None:
        stream = await litellm.acompletion(
            model=f"openai/{PRIMARY}",
            api_base=fake_llm.base_url,
            api_key=API_KEY,
            messages=MESSAGES,
            stream=True,
            max_retries=0,
        )
        async for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                received.append(chunk.choices[0].delta.content)

    with pytest.raises(MidStreamFallbackError):
        asyncio.run(run())

    assert "".join(received) == "Bir iki "


# Provider chains with the LiteLLM Router (gateway design, sections 2 and 3.2)


def deployment(name: str, model: str, fake: FakeLLMProvider) -> dict:
    return {
        "model_name": name,
        "litellm_params": {
            "model": f"openai/{model}",
            "api_base": fake.base_url,
            "api_key": API_KEY,
        },
    }


def test_router_falls_back_to_the_secondary(fake_llm: FakeLLMProvider) -> None:
    fake_llm.reply(PRIMARY, server_error(503))
    router = litellm.Router(
        model_list=[
            deployment("primary", PRIMARY, fake_llm),
            deployment("secondary", SECONDARY, fake_llm),
        ],
        fallbacks=[{"primary": ["secondary"]}],
        num_retries=0,
    )

    response = asyncio.run(router.acompletion(model="primary", messages=MESSAGES))

    assert response.choices[0].message.content == default_reply_text(SECONDARY)
    assert [r.model for r in fake_llm.chat_requests()] == [PRIMARY, SECONDARY]


def test_router_falls_back_on_a_connection_error(fake_llm: FakeLLMProvider) -> None:
    fake_llm.reply(PRIMARY, Disconnect())
    router = litellm.Router(
        model_list=[
            deployment("primary", PRIMARY, fake_llm),
            deployment("secondary", SECONDARY, fake_llm),
        ],
        fallbacks=[{"primary": ["secondary"]}],
        num_retries=0,
    )

    response = asyncio.run(router.acompletion(model="primary", messages=MESSAGES))

    assert response.choices[0].message.content == default_reply_text(SECONDARY)
    assert [r.model for r in fake_llm.chat_requests()] == [PRIMARY, SECONDARY]


def test_router_falls_back_to_the_external_provider(
    fake_llm: FakeLLMProvider, fake_external_llm: FakeLLMProvider
) -> None:
    # Both EVREN models fail, for example when the daily quota is used up (section 5.5).
    fake_llm.reply(PRIMARY, rate_limited())
    fake_llm.reply(SECONDARY, rate_limited())
    router = litellm.Router(
        model_list=[
            deployment("primary", PRIMARY, fake_llm),
            deployment("secondary", SECONDARY, fake_llm),
            deployment("external", EXTERNAL, fake_external_llm),
        ],
        fallbacks=[{"primary": ["secondary", "external"]}],
        num_retries=0,
    )

    response = asyncio.run(router.acompletion(model="primary", messages=MESSAGES))

    assert fake_external_llm.base_url != fake_llm.base_url
    assert response.choices[0].message.content == default_reply_text(EXTERNAL)
    assert [r.model for r in fake_llm.chat_requests()] == [PRIMARY, SECONDARY]
    assert [r.model for r in fake_external_llm.chat_requests()] == [EXTERNAL]


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(bad_request(), id="context-length"),
        pytest.param(Failure(400, "Invalid value.", "invalid_request_error"), id="other"),
    ],
)
def test_router_falls_back_also_on_a_bad_request(
    fake_llm: FakeLLMProvider, failure: Failure
) -> None:
    # The gateway design (section 4.1) stops on a 400 and calls no other provider.
    # The LiteLLM Router falls back on a 400 when `fallbacks` is set. WBS-8.3 must stop
    # this in the gateway. This test fails when LiteLLM changes this behaviour.
    fake_llm.reply(PRIMARY, failure)
    router = litellm.Router(
        model_list=[
            deployment("primary", PRIMARY, fake_llm),
            deployment("secondary", SECONDARY, fake_llm),
        ],
        fallbacks=[{"primary": ["secondary"]}],
        num_retries=0,
    )

    response = asyncio.run(router.acompletion(model="primary", messages=MESSAGES))

    assert response.choices[0].message.content == default_reply_text(SECONDARY)
    assert [r.model for r in fake_llm.chat_requests()] == [PRIMARY, SECONDARY]


def test_router_does_not_fall_back_after_the_stream_started(fake_llm: FakeLLMProvider) -> None:
    # Gateway design, section 4.3: no fallback after the first part reached the student.
    fake_llm.reply(PRIMARY, Reply("Bir iki üç dört.", break_after_parts=2))
    router = litellm.Router(
        model_list=[
            deployment("primary", PRIMARY, fake_llm),
            deployment("secondary", SECONDARY, fake_llm),
        ],
        fallbacks=[{"primary": ["secondary"]}],
        num_retries=0,
    )
    received: list[str] = []

    async def run() -> None:
        stream = await router.acompletion(model="primary", messages=MESSAGES, stream=True)
        async for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                received.append(chunk.choices[0].delta.content)

    with pytest.raises(litellm.APIConnectionError):
        asyncio.run(run())

    assert "".join(received) == "Bir iki "
    assert fake_llm.chat_requests(SECONDARY) == []

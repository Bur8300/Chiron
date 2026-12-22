"""Privacy rules of the LLM gateway (gateway design, section 6)."""

import logging
import uuid
from dataclasses import replace

import litellm
from gateway_fakes import MESSAGES, PRIMARY, SECONDARY, STUDENT, collect, make_settings, run

from app.ai.gateway.client import RouterClient

PERSONAL = ("Ayşe", "Yılmaz", "P-10042", str(STUDENT))


def test_no_name_portal_id_or_user_id_is_in_the_request_to_the_provider(monkeypatch):
    sent: list[dict] = []

    async def fake_acompletion(self, **kwargs):
        sent.append(kwargs)
        return litellm.ModelResponse(
            choices=[{"message": {"role": "assistant", "content": "Cevap"}}],
            usage={"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4},
        )

    monkeypatch.setattr(litellm.Router, "acompletion", fake_acompletion)
    client = RouterClient(make_settings(), env={"EVREN_API_KEY": "test"})

    completion = run(client.complete(PRIMARY, MESSAGES, timeout=45))

    assert completion.text == "Cevap"
    [request] = sent
    assert "user" not in request
    assert "metadata" not in request
    assert request["messages"] == MESSAGES
    for value in PERSONAL:
        assert value not in repr(request)


def test_the_reasoning_effort_of_the_model_is_in_the_request(monkeypatch):
    sent: list[dict] = []

    async def fake_acompletion(self, **kwargs):
        sent.append(kwargs)
        return litellm.ModelResponse(
            choices=[{"message": {"role": "assistant", "content": "Cevap"}}],
            usage={"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4},
        )

    monkeypatch.setattr(litellm.Router, "acompletion", fake_acompletion)
    model = replace(PRIMARY, reasoning_effort="none")
    client = RouterClient(make_settings(model, SECONDARY), env={"EVREN_API_KEY": "test"})

    run(client.complete(model, MESSAGES, timeout=45))
    run(client.complete(SECONDARY, MESSAGES, timeout=45))

    with_effort, without_effort = sent
    assert with_effort["reasoning_effort"] == "none"
    assert "reasoning_effort" not in without_effort


def test_enable_thinking_of_the_model_is_in_the_request(monkeypatch):
    sent: list[dict] = []

    async def fake_acompletion(self, **kwargs):
        sent.append(kwargs)
        return litellm.ModelResponse(
            choices=[{"message": {"role": "assistant", "content": "Cevap"}}],
            usage={"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4},
        )

    monkeypatch.setattr(litellm.Router, "acompletion", fake_acompletion)
    model = replace(SECONDARY, enable_thinking=False)
    client = RouterClient(make_settings(PRIMARY, model), env={"EVREN_API_KEY": "test"})

    run(client.complete(model, MESSAGES, timeout=45))
    run(client.complete(PRIMARY, MESSAGES, timeout=45))

    with_option, without_option = sent
    assert with_option["extra_body"] == {"chat_template_kwargs": {"enable_thinking": False}}
    assert "extra_body" not in without_option


def test_the_router_has_no_retries_and_no_fallbacks_of_its_own():
    client = RouterClient(make_settings(), env={"EVREN_API_KEY": "test"})

    assert client.router.num_retries == 0
    assert not client.router.settings().fallbacks


def test_the_router_stream_asks_for_the_token_usage(monkeypatch):
    sent: list[dict] = []

    async def chunks():
        yield litellm.ModelResponseStream(choices=[{"delta": {"content": "Mer"}}])
        yield litellm.ModelResponseStream(choices=[{"delta": {"content": "haba"}}])
        final = litellm.ModelResponseStream(choices=[{"delta": {}}])
        final.usage = litellm.Usage(prompt_tokens=3, completion_tokens=2, total_tokens=5)
        yield final

    async def fake_acompletion(self, **kwargs):
        sent.append(kwargs)
        return chunks()

    monkeypatch.setattr(litellm.Router, "acompletion", fake_acompletion)
    client = RouterClient(make_settings(), env={"EVREN_API_KEY": "test"})

    async def read():
        return [part async for part in client.stream(PRIMARY, MESSAGES, timeout=8)]

    parts = run(read())

    assert "".join(p.text for p in parts) == "Merhaba"
    assert parts[-1].usage.prompt_tokens == 3
    assert parts[-1].usage.completion_tokens == 2
    assert sent[0]["stream"] is True
    assert sent[0]["stream_options"] == {"include_usage": True}
    assert "user" not in sent[0]


def test_the_stream_request_has_the_reasoning_effort_of_the_model(monkeypatch):
    sent: list[dict] = []

    async def chunks():
        yield litellm.ModelResponseStream(choices=[{"delta": {"content": "Merhaba"}}])

    async def fake_acompletion(self, **kwargs):
        sent.append(kwargs)
        return chunks()

    monkeypatch.setattr(litellm.Router, "acompletion", fake_acompletion)
    model = replace(PRIMARY, reasoning_effort="none")
    client = RouterClient(make_settings(model, SECONDARY), env={"EVREN_API_KEY": "test"})

    async def read():
        return [part async for part in client.stream(model, MESSAGES, timeout=8)]

    run(read())

    assert sent[0]["reasoning_effort"] == "none"


def test_the_stream_request_has_enable_thinking_of_the_model(monkeypatch):
    sent: list[dict] = []

    async def chunks():
        yield litellm.ModelResponseStream(choices=[{"delta": {"content": "Merhaba"}}])

    async def fake_acompletion(self, **kwargs):
        sent.append(kwargs)
        return chunks()

    monkeypatch.setattr(litellm.Router, "acompletion", fake_acompletion)
    model = replace(SECONDARY, enable_thinking=False)
    client = RouterClient(make_settings(PRIMARY, model), env={"EVREN_API_KEY": "test"})

    async def read():
        return [part async for part in client.stream(model, MESSAGES, timeout=8)]

    run(read())

    assert sent[0]["extra_body"] == {"chat_template_kwargs": {"enable_thinking": False}}


def test_the_logs_have_no_prompts_and_no_answers(harness, caplog):
    secret = [{"role": "user", "content": "Ayşe Yılmaz P-10042 gizli soru"}]

    with caplog.at_level(logging.DEBUG):
        run(collect(harness.gateway.stream(STUDENT, "question", secret, harness.later(10))))
        run(harness.gateway.complete(STUDENT, "quiz", secret, harness.later(120), uuid.uuid4()))

    text = "\n".join(r.getMessage() + str(r.__dict__) for r in caplog.records)
    for value in ("gizli soru", "Ayşe", "madde miktarı"):
        assert value not in text


def test_the_response_format_is_in_the_request_only_when_it_is_given(monkeypatch):
    """Section 8.2: quiz and summary jobs ask for a JSON object (#181)."""
    sent: list[dict] = []

    async def fake_acompletion(self, **kwargs):
        sent.append(kwargs)
        return litellm.ModelResponse(choices=[{"message": {"content": "{}"}}])

    monkeypatch.setattr(litellm.Router, "acompletion", fake_acompletion)
    client = RouterClient(make_settings(), env={"EVREN_API_KEY": "test"})

    run(client.complete(PRIMARY, MESSAGES, timeout=60, response_format={"type": "json_object"}))
    run(client.complete(PRIMARY, MESSAGES, timeout=60))

    with_format, without_format = sent
    assert with_format["response_format"] == {"type": "json_object"}
    assert "response_format" not in without_format

"""Shared fixtures of the backend tests (WBS-1.5)."""

import os
from collections.abc import Iterator

import pytest

from fake_llm import FakeLLMProvider

# LiteLLM downloads its model price list at import time. Use the copy in the package,
# so that the tests send no request to the internet. Set it before LiteLLM is imported.
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

# The tests must never use a real provider key. A member has a personal EVREN key in
# development (RAG design, section 6), and a real request costs money.
REAL_PROVIDER_KEYS = ("EVREN_API_KEY",)


@pytest.fixture(autouse=True)
def _no_real_provider_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in REAL_PROVIDER_KEYS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(scope="session")
def _fake_llm_server() -> Iterator[FakeLLMProvider]:
    provider = FakeLLMProvider().start()
    yield provider
    provider.stop()


@pytest.fixture(scope="session")
def _fake_external_llm_server() -> Iterator[FakeLLMProvider]:
    provider = FakeLLMProvider().start()
    yield provider
    provider.stop()


@pytest.fixture
def fake_llm(_fake_llm_server: FakeLLMProvider) -> Iterator[FakeLLMProvider]:
    """A fake OpenAI-compatible provider (EVREN) on localhost, empty for each test.

    Point the code under test at `fake_llm.base_url`. Queue responses with
    `fake_llm.reply(model, ...)`. Check the requests with `fake_llm.chat_requests()`.
    """
    _fake_llm_server.reset()
    yield _fake_llm_server
    # Stop the waits of slow responses of this test.
    _fake_llm_server.reset()


@pytest.fixture
def fake_external_llm(_fake_external_llm_server: FakeLLMProvider) -> Iterator[FakeLLMProvider]:
    """A second fake provider with another base URL: the external fallback.

    The gateway design (section 3.2) has a provider outside EVREN as the third role.
    """
    _fake_external_llm_server.reset()
    yield _fake_external_llm_server
    _fake_external_llm_server.reset()

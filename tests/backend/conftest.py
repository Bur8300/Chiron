"""Shared fixtures of the backend tests (WBS-1.5)."""

import os
from collections.abc import Iterator

import pytest

from fake_llm import UNREACHABLE_API_BASE, FakeLLMProvider

# LiteLLM downloads its model price list at import time. Use the copy in the package,
# so that the tests send no request to the internet. Set it before LiteLLM is imported.
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

# The API does not start without this key (WBS-2.3). Only for the tests.
os.environ["JWT_SECRET"] = "only-for-the-tests-" + "x" * 32

# Environment variables of the OpenAI client and of LiteLLM for the default API base.
DEFAULT_API_BASE_VARIABLES = ("OPENAI_API_BASE", "OPENAI_BASE_URL")


@pytest.fixture(autouse=True)
def _no_real_providers(monkeypatch: pytest.MonkeyPatch) -> None:
    """The tests must never send a request to a real provider.

    A member has a personal EVREN key in development (RAG design, section 6), and a real
    request costs money. So remove every key of a provider (`EVREN_API_KEY`,
    `OPENAI_API_KEY` and all others that end with `_API_KEY`). A request without
    `api_base` goes to a closed port and fails, also when the test gives a key.
    """
    for name in list(os.environ):
        if name.upper().endswith("_API_KEY"):
            monkeypatch.delenv(name)
    for name in DEFAULT_API_BASE_VARIABLES:
        monkeypatch.setenv(name, UNREACHABLE_API_BASE)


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

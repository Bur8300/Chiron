"""The provider client: one request to one model of the chain, through the LiteLLM Router.

The Router has no retries and no fallbacks of its own. The gateway applies the rules of
section 4 (`core.py`). LiteLLM runs only as a Python library: no proxy server, no
dashboard, no LiteLLM database (gateway design, section 6).
"""

import os

# Use the price data in the LiteLLM package. Do not download it at import time.
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

from collections.abc import AsyncIterator, Mapping  # noqa: E402
from dataclasses import dataclass  # noqa: E402
from typing import Protocol  # noqa: E402

import litellm  # noqa: E402

from app.ai.gateway.config import GatewaySettings, ModelConfig  # noqa: E402

# Section 6: LiteLLM must not log the prompts or the answers.
litellm.turn_off_message_logging = True
litellm.suppress_debug_info = True
litellm.telemetry = False


@dataclass(frozen=True)
class Usage:
    prompt_tokens: int
    completion_tokens: int


@dataclass(frozen=True)
class Completion:
    text: str
    usage: Usage | None


@dataclass(frozen=True)
class Part:
    """A part of a streamed answer. The last part can carry only the usage (text is empty)."""

    text: str
    usage: Usage | None = None


class ProviderClient(Protocol):
    async def complete(
        self,
        model: ModelConfig,
        messages: list[dict],
        timeout: float,
        response_format: dict | None = None,
    ) -> Completion: ...

    def stream(
        self, model: ModelConfig, messages: list[dict], timeout: float
    ) -> AsyncIterator[Part]: ...


def _usage(response) -> Usage | None:
    usage = getattr(response, "usage", None)
    if not usage or usage.prompt_tokens is None or usage.completion_tokens is None:
        return None
    return Usage(int(usage.prompt_tokens), int(usage.completion_tokens))


def _options(model: ModelConfig) -> dict:
    """The request options of the model from the configuration (section 3.3)."""
    options: dict = {}
    if model.reasoning_effort is not None:
        options["reasoning_effort"] = model.reasoning_effort
    if model.enable_thinking is not None:
        options["extra_body"] = {"chat_template_kwargs": {"enable_thinking": model.enable_thinking}}
    return options


class RouterClient:
    """The real client. It sends only the model, the messages, the time-out and the model options.

    The model options come from the configuration and have no personal data (section 6).
    """

    def __init__(self, settings: GatewaySettings, env: Mapping[str, str] | None = None) -> None:
        env = os.environ if env is None else env
        model_list = []
        for model in settings.models:
            params = {"model": model.model, "api_key": env.get(model.api_key_env)}
            if model.api_base:
                params["api_base"] = model.api_base
            model_list.append({"model_name": model.name, "litellm_params": params})
        self.router = litellm.Router(
            model_list=model_list,
            num_retries=0,
            max_fallbacks=0,
            disable_cooldowns=True,
        )

    async def complete(
        self,
        model: ModelConfig,
        messages: list[dict],
        timeout: float,
        response_format: dict | None = None,
    ) -> Completion:
        options = _options(model)
        if response_format is not None:  # Section 8.2: quiz and summary jobs ask for JSON.
            options["response_format"] = response_format
        response = await self.router.acompletion(
            model=model.name, messages=messages, timeout=timeout, **options
        )
        text = response.choices[0].message.content if response.choices else None
        return Completion(text=text or "", usage=_usage(response))

    async def stream(
        self, model: ModelConfig, messages: list[dict], timeout: float
    ) -> AsyncIterator[Part]:
        response = await self.router.acompletion(
            model=model.name,
            messages=messages,
            timeout=timeout,
            stream=True,
            stream_options={"include_usage": True},
            **_options(model),
        )
        async for chunk in response:
            text = chunk.choices[0].delta.content if chunk.choices else None
            usage = _usage(chunk)
            if text or usage:
                yield Part(text=text or "", usage=usage)

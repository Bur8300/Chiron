"""Configuration of the provider chain and the limits (gateway design, sections 3.3 and 5).

The chain is in `backend/gateway.toml`, not in the code. The API keys are environment
variables. A role with no API key is skipped (section 3.3).
"""

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import time
from pathlib import Path
from zoneinfo import ZoneInfo

DEFAULT_CONFIG = Path(__file__).resolve().parents[3] / "gateway.toml"
ROLES = ("primary", "secondary", "external")
TIERS = ("free", "paid")
# Values of the reasoning_effort parameter of LiteLLM. "none" turns off the thinking step.
REASONING_EFFORTS = ("none", "minimal", "low", "medium", "high")


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class ModelConfig:
    role: str
    provider: str  # "evren" for the EVREN models. Written to token_usage.provider.
    model: str  # LiteLLM model name, for example "openai/deepseek-v4.1-flash"
    family: str
    tier: str  # "free" gives cost_usd = 0 (section 5.1)
    api_key_env: str
    data_terms: str
    api_base: str | None = None
    # Sent with each request of this model. None: not sent, the provider uses its default.
    reasoning_effort: str | None = None
    # For models that do not accept reasoning_effort. False turns off the thinking step.
    # Sent as chat_template_kwargs of the model server. None: not sent.
    enable_thinking: bool | None = None

    @property
    def name(self) -> str:
        """The name of the deployment in the LiteLLM Router."""
        return self.role


@dataclass(frozen=True)
class GatewaySettings:
    models: list[ModelConfig]  # the active chain, in order
    timezone: ZoneInfo
    monthly_token_limit: int
    daily_token_limit: int
    evren_daily_quota: int
    evren_quota_reset: time


def _int(env: Mapping[str, str], name: str, default: int) -> int:
    value = env.get(name)
    if value is None or value == "":
        return int(default)
    try:
        return int(value)
    except ValueError as error:
        raise ConfigError(f"{name} must be an integer") from error


def _model(entry: dict) -> ModelConfig:
    try:
        model = ModelConfig(
            role=entry["role"],
            provider=entry["provider"],
            model=entry["model"],
            family=entry["family"],
            tier=entry["tier"],
            api_key_env=entry["api_key_env"],
            data_terms=entry["data_terms"],
            api_base=entry.get("api_base"),
            reasoning_effort=entry.get("reasoning_effort"),
            enable_thinking=entry.get("enable_thinking"),
        )
    except KeyError as error:
        raise ConfigError(f"model entry has no {error.args[0]!r}") from error
    if model.role not in ROLES:
        raise ConfigError(f"unknown role {model.role!r}")
    if model.tier not in TIERS:
        raise ConfigError(f"tier of {model.role} must be free or paid")
    if model.reasoning_effort is not None and model.reasoning_effort not in REASONING_EFFORTS:
        raise ConfigError(f"reasoning_effort of {model.role} must be one of {REASONING_EFFORTS}")
    if model.enable_thinking is not None and not isinstance(model.enable_thinking, bool):
        raise ConfigError(f"enable_thinking of {model.role} must be true or false")
    return model


def load_settings(
    path: Path = DEFAULT_CONFIG, env: Mapping[str, str] | None = None
) -> GatewaySettings:
    """Load and check the configuration. Call it at startup, so that a wrong chain fails early."""
    env = os.environ if env is None else env
    data = tomllib.loads(Path(path).read_text())

    models = [_model(entry) for entry in data.get("models", [])]
    by_role = {}
    for model in models:
        if model.role in by_role:
            raise ConfigError(f"role {model.role} is in the chain two times")
        by_role[model.role] = model
    for role in ("primary", "secondary"):
        if role not in by_role:
            raise ConfigError(f"the chain has no {role} model")
    # Section 3.2: one problem of a model family must not stop both EVREN models.
    if by_role["primary"].family.lower() == by_role["secondary"].family.lower():
        raise ConfigError("the primary and the secondary are of the same model family")

    limits = data.get("limits", {})
    evren = data.get("evren", {})
    try:
        reset = time.fromisoformat(evren.get("quota_reset", "00:00"))
    except ValueError as error:
        raise ConfigError("evren.quota_reset must be HH:MM") from error

    return GatewaySettings(
        models=[by_role[r] for r in ROLES if r in by_role and env.get(by_role[r].api_key_env)],
        timezone=ZoneInfo(data.get("timezone", "Europe/Istanbul")),
        monthly_token_limit=_int(
            env, "CHIRON_MONTHLY_TOKEN_LIMIT", limits.get("monthly_tokens", 3_000_000)
        ),
        daily_token_limit=_int(
            env, "CHIRON_DAILY_TOKEN_LIMIT", limits.get("daily_tokens", 400_000)
        ),
        evren_daily_quota=_int(
            env, "EVREN_DAILY_TOKEN_QUOTA", evren.get("daily_quota_tokens", 15_000_000)
        ),
        evren_quota_reset=reset,
    )

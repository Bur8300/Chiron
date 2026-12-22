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
# The purposes of jobs (`complete`) that can ask for a JSON object (section 8.2).
JSON_PURPOSES = ("summary", "quiz", "study_plan")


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
    # Section 8.2 (#181): the order of the models for jobs (`complete`). None: the chain order.
    job_models: list[ModelConfig] | None = None
    # Section 8.2 (#181): the job purposes that ask the provider for a JSON object.
    json_purposes: tuple[str, ...] = ()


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


def _job_order(data: dict) -> tuple[str, ...]:
    """The roles in the order of the jobs. Without `job_order`, the order of the chain."""
    order = data.get("job_order", list(ROLES))
    if not isinstance(order, list) or not all(isinstance(role, str) for role in order):
        raise ConfigError("job_order must be a list of roles")
    if len(set(order)) != len(order):
        raise ConfigError("job_order has a role two times")
    if unknown := [role for role in order if role not in ROLES]:
        raise ConfigError(f"job_order has an unknown role {unknown[0]!r}")
    if not {"primary", "secondary"} <= set(order):
        raise ConfigError("job_order must have the primary and the secondary")
    return tuple(order)


def _json_purposes(data: dict) -> tuple[str, ...]:
    purposes = data.get("json_purposes", [])
    if not isinstance(purposes, list) or any(p not in JSON_PURPOSES for p in purposes):
        raise ConfigError(f"json_purposes must be a list of {JSON_PURPOSES}")
    if len(set(purposes)) != len(purposes):
        raise ConfigError("json_purposes has a purpose two times")
    return tuple(purposes)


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
        reset = time.fromisoformat(evren.get("quota_reset", "03:00"))
    except ValueError as error:
        raise ConfigError("evren.quota_reset must be HH:MM") from error

    def active(roles) -> list[ModelConfig]:
        return [by_role[r] for r in roles if r in by_role and env.get(by_role[r].api_key_env)]

    return GatewaySettings(
        models=active(ROLES),
        job_models=active(_job_order(data)),
        json_purposes=_json_purposes(data),
        timezone=ZoneInfo(data.get("timezone", "Europe/Istanbul")),
        monthly_token_limit=_int(
            env, "CHIRON_MONTHLY_TOKEN_LIMIT", limits.get("monthly_tokens", 5_000_000)
        ),
        daily_token_limit=_int(
            env, "CHIRON_DAILY_TOKEN_LIMIT", limits.get("daily_tokens", 700_000)
        ),
        evren_daily_quota=_int(
            env, "EVREN_DAILY_TOKEN_QUOTA", evren.get("daily_quota_tokens", 25_000_000)
        ),
        evren_quota_reset=reset,
    )

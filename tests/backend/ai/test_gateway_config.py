"""Configuration of the provider chain (gateway design, section 3.2 and 3.3)."""

from datetime import time
from pathlib import Path

import pytest

from app.ai.gateway.config import DEFAULT_CONFIG, ConfigError, load_settings

CHAIN = """
timezone = "Europe/Istanbul"

[limits]
monthly_tokens = 3_000_000
daily_tokens = 400_000

[evren]
daily_quota_tokens = 15_000_000
quota_reset = "00:00"

[[models]]
role = "primary"
provider = "evren"
model = "openai/deepseek-v4.1-flash"
family = "{primary_family}"
tier = "free"
api_base = "https://evren.mock/v1"
api_key_env = "EVREN_API_KEY"
data_terms = "TODO"

[[models]]
role = "secondary"
provider = "evren"
model = "openai/qwen3.8-flash-next"
family = "qwen"
tier = "free"
api_base = "https://evren.mock/v1"
api_key_env = "EVREN_API_KEY"
data_terms = "TODO"

[[models]]
role = "external"
provider = "external"
model = "openai/external-model"
family = "external"
tier = "paid"
api_key_env = "EXTERNAL_API_KEY"
data_terms = "TODO"
"""

KEYS = {"EVREN_API_KEY": "test"}


def write(tmp_path: Path, primary_family: str = "deepseek") -> Path:
    path = tmp_path / "gateway.toml"
    path.write_text(CHAIN.replace("{primary_family}", primary_family))
    return path


def test_primary_and_secondary_of_the_same_family_the_configuration_check_fails(tmp_path):
    with pytest.raises(ConfigError, match="family"):
        load_settings(write(tmp_path, primary_family="Qwen"), env=KEYS)


def test_the_chain_order_is_primary_secondary_external(tmp_path):
    env = {**KEYS, "EXTERNAL_API_KEY": "test"}

    settings = load_settings(write(tmp_path), env=env)

    assert [m.role for m in settings.models] == ["primary", "secondary", "external"]


def test_a_role_with_no_api_key_is_skipped(tmp_path):
    settings = load_settings(write(tmp_path), env=KEYS)

    assert [m.role for m in settings.models] == ["primary", "secondary"]


def test_the_family_check_also_runs_with_no_api_keys(tmp_path):
    with pytest.raises(ConfigError):
        load_settings(write(tmp_path, primary_family="qwen"), env={})


def test_limits_and_quota_come_from_the_file(tmp_path):
    settings = load_settings(write(tmp_path), env=KEYS)

    assert settings.monthly_token_limit == 3_000_000
    assert settings.daily_token_limit == 400_000
    assert settings.evren_daily_quota == 15_000_000
    assert settings.evren_quota_reset == time(0, 0)
    assert settings.timezone.key == "Europe/Istanbul"


def test_environment_variables_override_the_limits(tmp_path):
    env = {
        **KEYS,
        "CHIRON_MONTHLY_TOKEN_LIMIT": "100",
        "CHIRON_DAILY_TOKEN_LIMIT": "10",
        "EVREN_DAILY_TOKEN_QUOTA": "1000",
    }

    settings = load_settings(write(tmp_path), env=env)

    assert (settings.monthly_token_limit, settings.daily_token_limit) == (100, 10)
    assert settings.evren_daily_quota == 1000


def test_the_repository_configuration_is_valid():
    settings = load_settings(DEFAULT_CONFIG, env=KEYS)

    primary, secondary = settings.models
    assert primary.provider == secondary.provider == "evren"
    assert primary.family != secondary.family
    assert primary.tier == secondary.tier == "free"
    # Each model has a link to its data terms, or a TODO for the reviewer (section 3.2).
    assert all(m.data_terms for m in settings.models)


def test_the_api_key_is_not_in_the_configuration_file():
    assert "sk-" not in DEFAULT_CONFIG.read_text()

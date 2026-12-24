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
{primary_extra}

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


def write(tmp_path: Path, primary_family: str = "deepseek", primary_extra: str = "") -> Path:
    path = tmp_path / "gateway.toml"
    text = CHAIN.replace("{primary_family}", primary_family)
    path.write_text(text.replace("{primary_extra}", primary_extra))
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


def test_the_reasoning_effort_of_a_model_comes_from_the_file(tmp_path):
    settings = load_settings(write(tmp_path, primary_extra='reasoning_effort = "none"'), env=KEYS)

    primary, secondary = settings.models
    assert primary.reasoning_effort == "none"
    # No value: the gateway sends no reasoning_effort, and the provider uses its default.
    assert secondary.reasoning_effort is None


def test_enable_thinking_of_a_model_comes_from_the_file(tmp_path):
    settings = load_settings(write(tmp_path, primary_extra="enable_thinking = false"), env=KEYS)

    primary, secondary = settings.models
    assert primary.enable_thinking is False
    # No value: the gateway sends no enable_thinking, and the provider uses its default.
    assert secondary.enable_thinking is None


def test_enable_thinking_that_is_not_true_or_false_the_configuration_check_fails(tmp_path):
    with pytest.raises(ConfigError, match="enable_thinking"):
        load_settings(write(tmp_path, primary_extra='enable_thinking = "no"'), env=KEYS)


def test_an_unknown_reasoning_effort_the_configuration_check_fails(tmp_path):
    with pytest.raises(ConfigError, match="reasoning_effort"):
        load_settings(write(tmp_path, primary_extra='reasoning_effort = "off"'), env=KEYS)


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
    # The thinking step of the primary makes the first part too late for NFR-09 (8 seconds).
    assert primary.reasoning_effort == "none"
    # gemma-4-31b does not accept reasoning_effort. Its thinking step is turned off like this.
    assert secondary.enable_thinking is False
    # The values of the EVREN page (section 5.5, read on 14.12.2026).
    assert settings.evren_daily_quota == 25_000_000
    assert settings.evren_quota_reset == time(3, 0)
    # Section 5.3 (team decision, 19.12.2026).
    assert settings.monthly_token_limit == 5_000_000
    assert settings.daily_token_limit == 700_000
    # Section 5.3, rule 1. The day of the student starts at the reset time of EVREN, so the
    # daily limits of the 30 students of the mock portal fit in one quota day.
    assert 30 * settings.daily_token_limit <= settings.evren_daily_quota
    # Each model has a link to its data terms, or a TODO for the reviewer (section 3.2).
    assert all(m.data_terms for m in settings.models)


def test_the_api_key_is_not_in_the_configuration_file():
    assert "sk-" not in DEFAULT_CONFIG.read_text()


# ---------------------------------------------------------------- jobs (section 8.2, #181)


def write_with(tmp_path: Path, extra: str) -> Path:
    """The chain of CHAIN with top-level keys before the first table."""
    path = write(tmp_path)
    path.write_text(extra + "\n" + path.read_text())
    return path


def test_without_job_order_jobs_use_the_chain_order(tmp_path):
    settings = load_settings(write(tmp_path), env=KEYS)

    assert [m.role for m in settings.job_models] == ["primary", "secondary"]
    assert settings.json_purposes == ()


def test_the_job_order_comes_from_the_file(tmp_path):
    env = {**KEYS, "EXTERNAL_API_KEY": "test"}
    path = write_with(tmp_path, 'job_order = ["secondary", "primary", "external"]')

    settings = load_settings(path, env=env)

    assert [m.role for m in settings.job_models] == ["secondary", "primary", "external"]
    assert [m.role for m in settings.models] == ["primary", "secondary", "external"]


def test_the_job_order_skips_a_role_with_no_api_key(tmp_path):
    path = write_with(tmp_path, 'job_order = ["secondary", "primary", "external"]')

    settings = load_settings(path, env=KEYS)

    assert [m.role for m in settings.job_models] == ["secondary", "primary"]


@pytest.mark.parametrize(
    "order",
    ['["secondary", "secondary", "primary"]', '["secondary", "unknown"]', '["secondary"]'],
)
def test_a_wrong_job_order_the_configuration_check_fails(tmp_path, order):
    with pytest.raises(ConfigError, match="job_order"):
        load_settings(write_with(tmp_path, f"job_order = {order}"), env=KEYS)


def test_the_json_purposes_come_from_the_file(tmp_path):
    path = write_with(tmp_path, 'json_purposes = ["summary", "quiz"]')

    settings = load_settings(path, env=KEYS)

    assert settings.json_purposes == ("summary", "quiz")


@pytest.mark.parametrize("purposes", ['["chat"]', '["quiz", "quiz"]'], ids=["unknown", "twice"])
def test_a_wrong_list_of_json_purposes_the_configuration_check_fails(tmp_path, purposes):
    with pytest.raises(ConfigError, match="json_purposes"):
        load_settings(write_with(tmp_path, f"json_purposes = {purposes}"), env=KEYS)


def test_the_repository_runs_jobs_on_gemma_first_with_json():
    """Decisions of 21.12.2026 after the spike of #181 (gateway.md, section 8.2)."""
    settings = load_settings(DEFAULT_CONFIG, env=KEYS)

    assert [m.model for m in settings.models] == [
        "openai/deepseek-v4.1-flash",
        "openai/gemma-4-31b",
    ]
    assert [m.model for m in settings.job_models] == [
        "openai/gemma-4-31b",
        "openai/deepseek-v4.1-flash",
    ]
    assert settings.json_purposes == ("summary", "quiz", "study_plan")

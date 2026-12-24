"""Token usage records, student limits and the EVREN daily quota (gateway design, section 5)."""

import logging
import uuid
from datetime import datetime, time, timedelta
from decimal import Decimal

import pytest
from gateway_fakes import (
    EXTERNAL,
    ISTANBUL,
    MESSAGES,
    PRIMARY,
    SECONDARY,
    START,
    STUDENT,
    Answer,
    collect,
    make_settings,
    rate_limit,
    run,
)

from app.ai.gateway import AiUnavailable, TokenLimitReached

JOB = uuid.UUID("00000000-0000-0000-0000-0000000000aa")
COURSE = uuid.UUID("00000000-0000-0000-0000-0000000000cc")
TEACHER = uuid.UUID("00000000-0000-0000-0000-0000000000dd")
MONTH_START = datetime(2026, 11, 1, tzinfo=ISTANBUL)
NEXT_MONTH = datetime(2026, 12, 1, tzinfo=ISTANBUL)
NEXT_DAY = datetime(2026, 11, 16, tzinfo=ISTANBUL)
TODAY = datetime(2026, 11, 15, tzinfo=ISTANBUL)


def ask(h):
    return run(collect(h.gateway.stream(STUDENT, "question", MESSAGES, h.later(10))))


def job(h, purpose="summary"):
    return run(h.gateway.complete(STUDENT, purpose, MESSAGES, h.later(120), JOB))


# ---------------------------------------------------------------- records (section 5.1)


def test_each_request_makes_one_token_usage_row(harness):
    job(harness, purpose="quiz")

    [row] = harness.store.rows
    assert row.student_id == STUDENT
    assert row.purpose == "quiz"
    assert row.job_id == JOB
    assert row.provider == "evren"
    assert row.model == PRIMARY.model
    assert (row.prompt_tokens, row.completion_tokens) == (100, 20)
    assert row.created_at == START


def test_a_stream_records_the_usage_of_the_provider_with_no_job(harness):
    ask(harness)

    [row] = harness.store.rows
    assert row.purpose == "question"
    assert row.job_id is None
    assert (row.prompt_tokens, row.completion_tokens) == (100, 20)


def test_without_usage_in_the_response_the_token_counter_is_used(harness):
    harness.client.script["primary"] = [Answer(text="bir iki üç", with_usage=False)]

    ask(harness)

    [row] = harness.store.rows
    assert (row.prompt_tokens, row.completion_tokens) == (2, 3)


def test_a_failed_request_before_the_answer_writes_no_row(harness):
    harness.client.script["primary"] = [rate_limit(retry_after="5")]

    job(harness)

    assert [row.model for row in harness.store.rows] == [SECONDARY.model]


def test_an_evren_model_with_a_litellm_price_has_cost_0(make_harness):
    # LiteLLM has a price for "deepseek/deepseek-chat". The free tier ignores it.
    from dataclasses import replace

    priced = replace(PRIMARY, model="deepseek/deepseek-chat")
    h = make_harness(make_settings(priced, SECONDARY))

    job(h)

    assert h.store.rows[0].cost_usd == Decimal(0)


def test_a_paid_model_has_the_cost_of_the_litellm_price_data(make_harness):
    from dataclasses import replace

    paid = replace(EXTERNAL, model="deepseek/deepseek-chat", tier="paid")
    h = make_harness(make_settings(PRIMARY, SECONDARY, paid))
    h.client.script["primary"] = [rate_limit(retry_after="5")]
    h.client.script["secondary"] = [rate_limit(retry_after="5")]

    job(h)

    row = h.store.rows[0]
    assert row.provider == "external"
    assert row.cost_usd > 0


def test_an_unknown_purpose_is_refused(harness):
    with pytest.raises(ValueError):
        run(harness.gateway.complete(STUDENT, "chat", MESSAGES, harness.later(120), JOB))


# ---------------------------------------------------------------- course and teacher (#189)


def test_a_job_records_the_course_of_the_request(harness):
    run(harness.gateway.complete(STUDENT, "quiz", MESSAGES, harness.later(120), JOB, COURSE))

    assert harness.store.rows[0].course_id == COURSE


def test_a_stream_records_the_course_of_the_request(harness):
    run(collect(harness.gateway.stream(STUDENT, "question", MESSAGES, harness.later(10), COURSE)))

    assert harness.store.rows[0].course_id == COURSE


def test_a_request_without_a_course_records_no_course(harness):
    """A study plan covers all subjects, so it has no course (#189)."""
    job(harness, purpose="study_plan")

    assert harness.store.rows[0].course_id is None


@pytest.mark.parametrize("purpose", ["teacher_quiz", "teacher_summary"])
def test_a_teacher_request_is_recorded_under_the_teacher(harness, purpose):
    run(harness.gateway.complete(TEACHER, purpose, MESSAGES, harness.later(120), JOB, COURSE))

    [row] = harness.store.rows
    assert (row.student_id, row.purpose, row.course_id) == (TEACHER, purpose, COURSE)


@pytest.mark.parametrize("purpose", ["teacher_quiz", "teacher_summary"])
def test_a_teacher_at_the_monthly_limit_gets_token_limit_reached(harness, purpose):
    """#215, decision 3: a teacher has the same limits as a student."""
    harness.store.add(3_000_000, at=MONTH_START + timedelta(days=2), student_id=TEACHER)

    with pytest.raises(TokenLimitReached) as error:
        run(harness.gateway.complete(TEACHER, purpose, MESSAGES, harness.later(120), JOB))

    assert error.value.resets_at == NEXT_MONTH
    assert harness.client.calls == []


def test_an_empty_answer_records_the_course_of_the_request(harness):
    """The tokens of an empty answer belong to the course too (review of #209)."""
    harness.client.script["primary"] = [Answer(text="")]

    run(harness.gateway.complete(STUDENT, "quiz", MESSAGES, harness.later(120), JOB, COURSE))

    assert len(harness.store.rows) > 1  # The empty answer has its own row.
    assert {row.course_id for row in harness.store.rows} == {COURSE}


def test_teacher_usage_does_not_count_for_a_student(harness):
    harness.store.add(3_000_000, at=MONTH_START + timedelta(days=2), student_id=TEACHER)

    job(harness)

    assert harness.client.called() == ["primary"]


# ---------------------------------------------------------------- monthly limit (FR-37)


def test_student_at_the_monthly_limit_no_request_and_token_limit_reached(harness):
    harness.store.add(3_000_000, at=MONTH_START + timedelta(days=2))

    with pytest.raises(TokenLimitReached) as error:
        job(harness)

    assert error.value.code == "token_limit_reached"
    assert error.value.resets_at == NEXT_MONTH
    assert harness.client.calls == []


def test_student_one_token_under_the_monthly_limit_the_request_is_sent(harness):
    harness.store.add(2_999_999, at=MONTH_START + timedelta(days=2))

    job(harness)

    assert harness.client.called() == ["primary"]


def test_usage_of_the_last_month_does_not_count_in_the_new_month(harness):
    harness.store.add(3_000_000, at=MONTH_START - timedelta(seconds=1))

    job(harness)

    assert harness.client.called() == ["primary"]


def test_monthly_limit_reached_while_the_daily_limit_is_free(harness):
    # Usage on earlier days of this month only. Today the student used nothing.
    for day in range(1, 11):
        harness.store.add(300_000, at=MONTH_START + timedelta(days=day))

    with pytest.raises(TokenLimitReached) as error:
        ask(harness)

    assert error.value.resets_at == NEXT_MONTH
    assert harness.client.calls == []


# ---------------------------------------------------------------- daily limit


def test_student_at_the_daily_limit_no_request_and_resets_at_the_next_day(harness):
    harness.store.add(400_000, at=TODAY + timedelta(hours=1))

    with pytest.raises(TokenLimitReached) as error:
        ask(harness)

    assert error.value.resets_at == NEXT_DAY
    assert harness.client.calls == []


def test_student_one_token_under_the_daily_limit_the_request_is_sent(harness):
    harness.store.add(399_999, at=TODAY + timedelta(hours=1))

    ask(harness)

    assert harness.client.called() == ["primary"]


def test_usage_of_yesterday_does_not_count_today(harness):
    harness.store.add(400_000, at=TODAY - timedelta(seconds=1))

    ask(harness)

    assert harness.client.called() == ["primary"]


def test_the_day_of_the_student_starts_at_the_reset_time_of_evren(make_harness):
    # Section 5.3: the day of the student and the day of EVREN are the same (03:00 Istanbul).
    # START is 12:00 in Istanbul. Usage at 02:00 today belongs to yesterday.
    settings = make_settings(evren_quota_reset=time(3, 0))
    h = make_harness(settings)
    h.store.add(400_000, at=TODAY + timedelta(hours=2))

    ask(h)

    assert h.client.called() == ["primary"]


def test_daily_limit_after_the_reset_time_resets_at_the_next_reset_time(make_harness):
    settings = make_settings(evren_quota_reset=time(3, 0))
    h = make_harness(settings)
    h.store.add(400_000, at=TODAY + timedelta(hours=3))

    with pytest.raises(TokenLimitReached) as error:
        ask(h)

    assert error.value.resets_at == NEXT_DAY + timedelta(hours=3)
    assert h.client.calls == []


def test_both_limits_reached_resets_at_is_the_later_time(harness):
    harness.store.add(2_700_000, at=MONTH_START + timedelta(days=1))
    harness.store.add(400_000, at=TODAY + timedelta(hours=1))

    with pytest.raises(TokenLimitReached) as error:
        ask(harness)

    assert error.value.resets_at == NEXT_MONTH


def test_other_students_do_not_count(harness):
    harness.store.add(3_000_000, at=TODAY, student_id=uuid.uuid4())

    ask(harness)

    assert harness.client.called() == ["primary"]


# ---------------------------------------------------------------- EVREN daily quota (5.5)


def test_evren_quota_used_up_without_external_fallback_no_request_and_ai_unavailable(harness):
    harness.store.add(15_000_000, at=TODAY + timedelta(hours=1), student_id=uuid.uuid4())

    with pytest.raises(AiUnavailable):
        ask(harness)

    assert harness.client.calls == []


def test_evren_quota_used_up_with_external_fallback_the_fallback_answers(make_harness):
    h = make_harness(make_settings(PRIMARY, SECONDARY, EXTERNAL))
    h.store.add(15_000_000, at=TODAY + timedelta(hours=1), student_id=uuid.uuid4())

    result = job(h)

    assert h.client.called() == ["external"]
    assert result.provider == "external"


def test_evren_quota_of_yesterday_does_not_count_today(harness):
    harness.store.add(15_000_000, at=TODAY - timedelta(seconds=1), student_id=uuid.uuid4())

    ask(harness)

    assert harness.client.called() == ["primary"]


def test_evren_quota_error_stops_the_evren_models_until_the_reset(make_harness):
    h = make_harness(make_settings(PRIMARY, SECONDARY, EXTERNAL))
    h.client.script["primary"] = [rate_limit(message="daily token quota exceeded")]

    job(h)
    job(h)

    # The secondary is also an EVREN model, so it is not called. No retry of the primary.
    assert h.client.called() == ["primary", "external", "external"]


def test_evren_quota_error_without_external_fallback_is_ai_unavailable(harness):
    harness.client.script["primary"] = [rate_limit(message="daily token quota exceeded")]

    with pytest.raises(AiUnavailable):
        job(harness)

    assert harness.client.called() == ["primary"]


def test_evren_usage_reaches_80_percent_of_the_quota_a_warning_log_is_written(harness, caplog):
    harness.store.add(11_999_900, at=TODAY + timedelta(hours=1), student_id=uuid.uuid4())

    with caplog.at_level(logging.WARNING, logger="chiron.ai.gateway"):
        job(harness)  # 120 tokens: the sum goes from under 12M to over 12M
        job(harness)

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING and "80%" in r.message]
    assert len(warnings) == 1


def test_evren_usage_under_80_percent_writes_no_warning(harness, caplog):
    with caplog.at_level(logging.WARNING, logger="chiron.ai.gateway"):
        job(harness)

    assert not [r for r in caplog.records if r.levelno == logging.WARNING]


# ------------------------------------------------- usage for the student (section 5.2, FR-37)


def test_the_monthly_usage_has_the_tokens_the_limit_and_the_reset_time(harness):
    harness.store.add(900, at=MONTH_START - timedelta(seconds=1))
    harness.store.add(100, at=MONTH_START)
    harness.store.add(20, at=START)
    harness.store.add(500, at=START, student_id=TEACHER)

    usage = run(harness.gateway.monthly_usage(STUDENT))

    assert usage.used_tokens == 120
    assert usage.limit_tokens == harness.gateway.settings.monthly_token_limit
    assert usage.resets_at == NEXT_MONTH
    assert harness.client.called() == []

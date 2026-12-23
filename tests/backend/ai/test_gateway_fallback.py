"""Retry, time-out and fallback rules of the LLM gateway (gateway design, section 4)."""

import logging
import uuid
from datetime import timedelta

import litellm
import pytest
from gateway_fakes import (
    EXTERNAL,
    MESSAGES,
    PRIMARY,
    SECONDARY,
    START,
    STUDENT,
    Answer,
    Fail,
    bad_request,
    collect,
    hang,
    make_settings,
    rate_limit,
    run,
    server_error,
    wrong_key,
)

from app.ai.gateway import AiUnavailable, ProviderBadRequest, StreamInterrupted

JOB = uuid.UUID("00000000-0000-0000-0000-0000000000aa")


def ask(h, seconds_left: float = 20):
    """Stream a question with the deadline of NFR-09 (sent time + 20 seconds)."""
    return run(collect(h.gateway.stream(STUDENT, "question", MESSAGES, h.later(seconds_left))))


def job(h, seconds_left: float = 120):
    return run(h.gateway.complete(STUDENT, "summary", MESSAGES, h.later(seconds_left), JOB))


# ---------------------------------------------------------------- 5xx, 429, 400, 401


def test_primary_5xx_two_times_the_secondary_answers(harness):
    harness.client.script["primary"] = [server_error(), server_error()]

    answer = ask(harness)

    assert answer == "Mol, madde miktarı birimidir."
    assert harness.client.called() == ["primary", "primary", "secondary"]
    assert harness.time.sleeps == [1.0]


def test_primary_429_one_time_then_answers_after_one_retry(harness):
    harness.client.script["primary"] = [rate_limit(), Answer()]

    result = job(harness)

    assert result.model == PRIMARY.model
    assert harness.client.called() == ["primary", "primary"]
    assert harness.time.sleeps == [1.0]


def test_retry_after_longer_than_2_seconds_goes_to_the_secondary_at_once(harness):
    harness.client.script["primary"] = [rate_limit(retry_after="5")]

    result = job(harness)

    assert result.model == SECONDARY.model
    assert harness.client.called() == ["primary", "secondary"]
    assert harness.time.sleeps == []


def test_connection_error_is_retried_like_5xx(harness):
    harness.client.script["primary"] = [
        Fail(litellm.APIConnectionError("refused", "openai", "mock")),
        Answer(),
    ]

    assert job(harness).model == PRIMARY.model
    assert harness.client.called() == ["primary", "primary"]


def test_invalid_answer_is_treated_like_5xx(harness):
    harness.client.script["primary"] = [Answer(text=""), Answer(text="")]

    assert job(harness).model == SECONDARY.model
    assert harness.client.called() == ["primary", "primary", "secondary"]


def test_primary_400_stops_without_retry_and_without_other_providers(harness):
    harness.client.script["primary"] = [bad_request()]

    with pytest.raises(ProviderBadRequest):
        job(harness)

    assert harness.client.called() == ["primary"]
    assert harness.store.rows == []


def test_bad_request_maps_to_ai_unavailable_for_the_api():
    assert ProviderBadRequest("x").code == "ai_unavailable"
    assert AiUnavailable().code == "ai_unavailable"


def test_wrong_api_key_the_secondary_answers_and_an_error_log_is_written(harness, caplog):
    harness.client.script["primary"] = [wrong_key()]

    with caplog.at_level(logging.ERROR, logger="chiron.ai.gateway"):
        answer = ask(harness)

    assert answer
    assert harness.client.called() == ["primary", "secondary"]
    assert any(r.levelno == logging.ERROR and "primary" in r.getMessage() for r in caplog.records)


def test_all_providers_fail_the_result_is_ai_unavailable(harness):
    harness.client.script["primary"] = [server_error()]
    harness.client.script["secondary"] = [server_error()]

    with pytest.raises(AiUnavailable):
        ask(harness)

    assert harness.client.called() == ["primary", "primary", "secondary", "secondary"]


# ---------------------------------------------------------------- time-outs (section 4.2)


def test_primary_does_not_start_the_stream_in_8_seconds_the_secondary_answers(harness):
    harness.client.script["primary"] = [hang()]

    answer = ask(harness)

    assert answer
    assert harness.client.called() == ["primary", "secondary"]
    assert harness.time.timeouts[0] == 8


def test_retrieval_took_4_seconds_the_first_part_time_out_is_6_seconds(harness):
    harness.client.script["primary"] = [hang()]

    ask(harness, seconds_left=6)

    assert harness.time.timeouts[0] == 6
    assert harness.client.calls[0].timeout == 6


def test_no_provider_started_the_answer_after_30_seconds_the_result_is_an_error(make_harness):
    h = make_harness(make_settings(PRIMARY, SECONDARY, EXTERNAL))
    slow_5xx = server_error()
    slow_5xx.delay = 7
    h.client.script["primary"] = [hang()]  # time-out at 8 s
    h.client.script["secondary"] = [slow_5xx]  # fails at 15 s, wait 1 s, fails at 23 s
    h.client.script["external"] = [hang()]

    with pytest.raises(AiUnavailable):
        ask(h)

    # The external fallback gets only the 7 seconds that are left of the 30 seconds.
    assert h.time.timeouts == [8, 8, 8, 7]
    assert h.time.now() == START + timedelta(seconds=30)
    assert h.client.called() == ["primary", "secondary", "secondary", "external"]


def test_fallback_after_the_question_deadline_uses_the_30_second_limit(harness):
    harness.client.script["primary"] = [hang()]  # 8 s of the 10 s are used

    ask(harness, seconds_left=10)

    # The secondary is not limited to the 2 seconds left of the question deadline.
    assert harness.time.timeouts == [8, 8]


def test_job_request_does_not_answer_in_90_seconds_the_next_provider_is_called(harness):
    harness.client.script["primary"] = [hang()]

    result = job(harness)

    assert result.model == SECONDARY.model
    # gateway.md 8.5: a long summary took about 80 seconds. The next provider gets the rest.
    assert harness.time.timeouts == [90, 30]
    assert harness.client.called() == ["primary", "secondary"]


def test_job_with_30_seconds_left_the_time_out_is_30_seconds(harness):
    job(harness, seconds_left=30)

    assert harness.time.timeouts == [30]
    assert harness.client.calls[0].timeout == 30


def test_job_with_less_than_10_seconds_left_starts_no_new_attempt(harness):
    harness.client.script["primary"] = [hang()]

    with pytest.raises(AiUnavailable):
        job(harness, seconds_left=97)  # 90 s time-out of the primary leaves 7 s

    assert harness.client.called() == ["primary"]


def test_job_with_less_than_10_seconds_at_the_start_sends_no_request(harness):
    with pytest.raises(AiUnavailable):
        job(harness, seconds_left=9)

    assert harness.client.calls == []


# ---------------------------------------------------------------- all models busy (section 4.5)


def make(h, purpose: str, seconds_left: float = 120):
    return run(h.gateway.complete(STUDENT, purpose, MESSAGES, h.later(seconds_left), JOB))


def busy(delay: float = 5.0, retry_after: str | None = None):
    """A 429 of EVREN. It came only after about 5 seconds (gateway.md, section 8.3)."""
    result = rate_limit(retry_after=retry_after)
    result.delay = delay
    return result


@pytest.mark.parametrize("purpose", ["summary", "quiz", "teacher_summary", "teacher_quiz"])
def test_a_job_asks_again_when_all_models_were_busy(harness, purpose):
    harness.client.script["primary"] = [busy(), busy(), Answer()]
    harness.client.script["secondary"] = [busy()]

    result = make(harness, purpose)

    assert result.model == PRIMARY.model
    assert harness.client.called() == ["primary", "primary", "secondary", "secondary", "primary"]
    assert harness.time.sleeps == [1.0, 1.0, 5.0]


def test_a_job_stops_when_the_models_stay_busy_and_35_seconds_are_not_left(harness):
    # EVREN sent `Retry-After: 15` on 23.12.2026 (gateway.md, section 4.5).
    harness.client.script["primary"] = [busy(retry_after="15")]
    harness.client.script["secondary"] = [busy(retry_after="15")]

    with pytest.raises(AiUnavailable):
        make(harness, "summary")

    # A round has 10 s of requests and 15 s of waiting. After round 4 (85 s), 35 s are left, but
    # the wait would leave only 20 s.
    assert harness.client.called() == ["primary", "secondary"] * 4
    assert harness.time.sleeps == [15.0] * 3
    assert harness.time.now() == START + timedelta(seconds=85)


def test_a_new_round_starts_with_exactly_35_seconds_left(harness):
    harness.client.script["primary"] = [busy(retry_after="3"), Answer()]
    harness.client.script["secondary"] = [busy(retry_after="3")]

    assert make(harness, "summary", seconds_left=50).model == PRIMARY.model
    assert harness.time.timeouts[-1] == 35


def test_a_new_round_does_not_start_with_less_than_35_seconds_left(harness):
    harness.client.script["primary"] = [busy(retry_after="3"), Answer()]
    harness.client.script["secondary"] = [busy(retry_after="3")]

    with pytest.raises(AiUnavailable):
        make(harness, "summary", seconds_left=49)

    assert harness.client.called() == ["primary", "secondary"]
    assert harness.time.sleeps == []


def test_the_wait_follows_the_shortest_retry_after(harness):
    harness.client.script["primary"] = [busy(retry_after="40"), Answer()]
    harness.client.script["secondary"] = [busy(retry_after="20")]

    make(harness, "summary")

    assert harness.time.sleeps == [20.0]


def test_a_retry_after_that_does_not_fit_in_the_job_stops_at_once(harness):
    harness.client.script["primary"] = [busy(retry_after="100")]
    harness.client.script["secondary"] = [busy(retry_after="100")]

    with pytest.raises(AiUnavailable):
        make(harness, "summary")

    assert harness.client.called() == ["primary", "secondary"]
    assert harness.time.sleeps == []


def test_only_the_busy_model_is_asked_again(harness):
    harness.client.script["primary"] = [server_error()]
    harness.client.script["secondary"] = [busy(retry_after="3"), Answer()]

    assert make(harness, "summary").model == SECONDARY.model
    assert harness.client.called() == ["primary", "primary", "secondary", "secondary"]


def test_a_job_does_not_ask_again_after_server_errors(harness):
    harness.client.script["primary"] = [server_error()]
    harness.client.script["secondary"] = [server_error()]

    with pytest.raises(AiUnavailable):
        make(harness, "summary")

    assert harness.client.called() == ["primary", "primary", "secondary", "secondary"]


def test_a_used_up_daily_quota_does_not_start_a_new_round(harness):
    harness.client.script["primary"] = [busy(retry_after="3")]
    harness.client.script["secondary"] = [rate_limit(message="daily quota exceeded")]

    with pytest.raises(AiUnavailable):
        make(harness, "summary")

    assert harness.client.called() == ["primary", "secondary"]
    assert harness.time.sleeps == []


def test_a_busy_external_provider_is_asked_again_when_the_evren_quota_is_used_up(make_harness):
    h = make_harness(make_settings(PRIMARY, SECONDARY, EXTERNAL))
    h.client.script["primary"] = [rate_limit(message="daily quota exceeded")]
    h.client.script["external"] = [busy(retry_after="15"), Answer()]

    assert make(h, "summary").model == EXTERNAL.model
    assert h.client.called() == ["primary", "external", "external"]
    assert h.time.sleeps == [15.0]


def test_a_study_plan_does_not_wait_for_busy_models(harness):
    harness.client.script["primary"] = [busy(retry_after="3")]
    harness.client.script["secondary"] = [busy(retry_after="3")]

    with pytest.raises(AiUnavailable):
        make(harness, "study_plan")

    assert harness.client.called() == ["primary", "secondary"]


def test_a_question_does_not_wait_for_busy_models(harness):
    harness.client.script["primary"] = [busy(delay=1, retry_after="3")]
    harness.client.script["secondary"] = [busy(delay=1, retry_after="3")]

    with pytest.raises(AiUnavailable):
        ask(harness)

    assert harness.client.called() == ["primary", "secondary"]


# ---------------------------------------------------------------- after the answer started (4.3)


def test_stream_stops_after_the_first_part_no_fallback_and_tokens_are_recorded(harness):
    harness.client.script["primary"] = [Answer(text="bir iki üç dört", break_after=1)]
    received: list[str] = []

    async def consume():
        async for part in harness.gateway.stream(STUDENT, "question", MESSAGES, harness.later(10)):
            received.append(part)

    with pytest.raises(StreamInterrupted) as error:
        run(consume())

    assert error.value.code == "ai_unavailable"
    assert received == ["bir"]
    assert harness.client.called() == ["primary"]
    [row] = harness.store.rows
    assert row.completion_tokens == 1  # "bir", counted with the token counter
    assert row.prompt_tokens == 2  # "Mol nedir?"


def test_the_student_stops_reading_the_tokens_up_to_that_point_are_recorded(harness):
    harness.client.script["primary"] = [Answer(text="bir iki üç dört")]

    async def read_two():
        parts = harness.gateway.stream(STUDENT, "question", MESSAGES, harness.later(10))
        received = [await anext(parts), await anext(parts)]
        await parts.aclose()
        return received

    assert run(read_two()) == ["bir", " iki"]
    [row] = harness.store.rows
    assert (row.prompt_tokens, row.completion_tokens) == (2, 2)


# ---------------------------------------------------------------- job order (section 8.2, #181)


def test_a_job_uses_the_job_order_and_a_question_the_chain_order(make_harness):
    h = make_harness(make_settings(job_models=[SECONDARY, PRIMARY]))

    job(h)
    ask(h)

    assert [(call.model, call.kind) for call in h.client.calls] == [
        ("secondary", "complete"),
        ("primary", "stream"),
    ]


def test_a_job_falls_back_to_the_primary_when_the_first_job_model_fails(make_harness):
    h = make_harness(make_settings(job_models=[SECONDARY, PRIMARY]))
    h.client.script["secondary"] = [hang()]

    result = job(h)

    assert result.model == PRIMARY.model
    assert h.client.called() == ["secondary", "primary"]
    assert h.time.timeouts == [90, 30]


def test_a_json_purpose_asks_for_a_json_object(make_harness):
    h = make_harness(make_settings(json_purposes=("summary", "quiz")))

    run(h.gateway.complete(STUDENT, "quiz", MESSAGES, h.later(120), JOB))
    run(h.gateway.complete(STUDENT, "study_plan", MESSAGES, h.later(120), JOB))
    ask(h)

    assert [call.response_format for call in h.client.calls] == [
        {"type": "json_object"},
        None,
        None,
    ]

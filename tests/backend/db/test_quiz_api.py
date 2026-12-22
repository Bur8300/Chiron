"""Additional DB, API and worker edge-case tests for quizzes (WBS-5.4).

`test_quiz_generation.py` covers QUZ-01 to QUZ-06 from summary-quiz.md section 6.
This file covers listing, source selection validation, corrective retry, worker error codes,
job retry with deleted sources, submission validation edge cases, and reopening after source
deletion (FR-17).
"""

import asyncio
import uuid
from datetime import timedelta
from pathlib import Path

import jsonschema
import pytest
import yaml
from fastapi.testclient import TestClient
from redis.asyncio import Redis

from app.main import app
from app.worker import queue
from fake_llm import server_error
from generation_fakes import (
    COURSE,
    MONTHLY_LIMIT,
    OTHER_STUDENT,
    PASSAGES,
    PRIMARY_MODEL,
    SOURCE_A,
    SOURCE_B,
    STUDENT,
    as_json,
    chat_text,
    headers,
    run_job,
    seed,
    use_fake_gateway,
)

PASSAGE_COUNT = sum(len(texts) for texts in PASSAGES.values())


def sample_questions(count: int = 6, passage_count: int = PASSAGE_COUNT) -> dict:
    return {
        "questions": [
            {
                "text": f"Soru {n}: Kimya temel kavramı nedir?",
                "topic_ref": f"T{(n % 2) + 1}",
                "passage_ref": f"P{(n % passage_count) + 1}",
                "difficulty": ("easy", "medium", "hard")[n % 3],
                "options": [
                    {"text": f"Doğru {n}", "is_correct": True},
                    {"text": f"Yanlış {n}a", "is_correct": False},
                    {"text": f"Yanlış {n}b", "is_correct": False},
                    {"text": f"Yanlış {n}c", "is_correct": False},
                ],
            }
            for n in range(1, count + 1)
        ]
    }


@pytest.fixture
def db(app_database, redis_url, sql):
    seed(sql)
    return sql


@pytest.fixture
def client(db, fake_llm, monkeypatch):
    use_fake_gateway(monkeypatch, fake_llm)
    with TestClient(app) as client:
        yield client


def start(client: TestClient, source_ids=(SOURCE_A, SOURCE_B), student: str = STUDENT):
    return client.post(
        f"/api/v1/courses/{COURSE}/quizzes",
        json={"source_ids": [str(s) for s in source_ids]},
        headers=headers(student),
    )


def job_of(client: TestClient, quiz: dict) -> dict:
    return client.get(f"/api/v1/jobs/{quiz['job']['id']}", headers=headers()).json()


def queued(url: str) -> list[str]:
    async def go():
        async with Redis.from_url(url, decode_responses=True) as redis:
            return await redis.lrange(queue.QUEUE_KEY, 0, -1)

    return asyncio.run(go())


# ---------------------------------------------------------------- create & list


def test_create_and_list_quizzes_enqueue_job_and_order_newest_first(client, db, redis_url):
    assert client.get(f"/api/v1/courses/{COURSE}/quizzes", headers=headers()).json() == []

    first = start(client, source_ids=[SOURCE_A])
    assert first.status_code == 202
    first_body = first.json()
    assert first_body["source_ids"] == [SOURCE_A]
    assert first_body["course_id"] == COURSE
    assert (first_body["job"]["type"], first_body["job"]["status"]) == ("quiz", "waiting")
    assert (first_body["submitted"], first_body["score"]) == (False, None)
    assert db(f"SELECT source_count FROM quizzes WHERE id = '{first_body['id']}'")[0][0] == 1

    second = start(client, source_ids=[SOURCE_A, SOURCE_B])
    assert second.status_code == 202
    second_body = second.json()
    assert sorted(second_body["source_ids"]) == sorted([SOURCE_A, SOURCE_B])
    # LPUSH + BRPOP FIFO queue: newest enqueue is at index 0.
    assert queued(redis_url) == [second_body["job"]["id"], first_body["job"]["id"]]

    listed = client.get(f"/api/v1/courses/{COURSE}/quizzes", headers=headers()).json()
    assert [q["id"] for q in listed] == [second_body["id"], first_body["id"]]
    # Other student has no quizzes in this course.
    assert (
        client.get(f"/api/v1/courses/{COURSE}/quizzes", headers=headers(OTHER_STUDENT)).json() == []
    )


def test_create_quiz_validates_selection_and_source_readiness(client, db):
    assert start(client, source_ids=[str(uuid.uuid4())]).status_code == 404
    assert start(client, source_ids=[SOURCE_A, SOURCE_A]).status_code == 422
    assert start(client, source_ids=[]).status_code == 422

    db(f"UPDATE sources SET status = 'processing' WHERE id = '{SOURCE_B}'")
    unready = start(client, source_ids=[SOURCE_A, SOURCE_B])
    assert unready.status_code == 409
    assert unready.json()["code"] == "source_not_ready"


# ---------------------------------------------------------------- worker & retry


def test_worker_recovers_on_single_corrective_retry_and_sends_prompt_blocks(client, db, fake_llm):
    fake_llm.reply(PRIMARY_MODEL, "not json", as_json(sample_questions(6)))
    quiz = start(client).json()

    run_job(quiz["job"]["id"])

    assert job_of(client, quiz)["status"] == "done"
    assert len(fake_llm.requests) == 2
    first_prompt = chat_text(fake_llm.requests[0])
    assert "<course_topics>" in first_prompt
    assert "<source_passages>" in first_prompt
    assert "Atomun Yapısı" in first_prompt
    assert "Kimyasal Bağlar" in first_prompt
    body = client.get(f"/api/v1/quizzes/{quiz['id']}", headers=headers()).json()
    assert len(body["questions"]) == 6
    assert "result" not in body


def test_worker_skips_corrective_retry_when_less_than_35s_left(client, db, fake_llm, monkeypatch):
    import app.ai.quiz as quiz_module

    # Only 20s left -> no second LLM call should be attempted after invalid output.
    monkeypatch.setattr(quiz_module, "_seconds_left", lambda _deadline: 20.0)
    fake_llm.reply(PRIMARY_MODEL, "bad json", as_json(sample_questions(6)))
    quiz = start(client).json()

    run_job(quiz["job"]["id"])

    job = job_of(client, quiz)
    assert (job["status"], job["error_code"]) == ("failed", "invalid_ai_output")
    assert len(fake_llm.requests) == 1


def test_worker_maps_ai_unavailable_token_limit_and_source_deleted_errors(client, db, fake_llm):
    # 1. All providers fail -> ai_unavailable
    fake_llm.reply(PRIMARY_MODEL, server_error(), server_error())
    fake_llm.reply("gemma-4-31b", server_error(), server_error())
    quiz_ai = start(client).json()
    run_job(quiz_ai["job"]["id"])
    assert (job_of(client, quiz_ai)["status"], job_of(client, quiz_ai)["error_code"]) == (
        "failed",
        "ai_unavailable",
    )

    # 2. One of two sources deleted before worker starts -> source_not_ready
    quiz_deleted = start(client, source_ids=[SOURCE_A, SOURCE_B]).json()
    db(f"DELETE FROM sources WHERE id = '{SOURCE_B}'")
    run_job(quiz_deleted["job"]["id"])
    assert (
        job_of(client, quiz_deleted)["status"],
        job_of(client, quiz_deleted)["error_code"],
    ) == ("failed", "source_not_ready")

    # Retrying that failed quiz with 1 of 2 sources deleted is rejected (FR-17 / summary-quiz §1.2).
    retry_resp = client.post(f"/api/v1/jobs/{quiz_deleted['job']['id']}/retry", headers=headers())
    assert retry_resp.status_code == 409
    assert retry_resp.json()["code"] == "source_not_ready"

    # 3. Monthly token limit exceeded between createQuiz and worker execution -> token_limit_reached
    quiz_limit = start(client, source_ids=[SOURCE_A]).json()
    db(
        "INSERT INTO token_usage (student_id, purpose, provider, model, prompt_tokens, "
        f"completion_tokens) VALUES ('{STUDENT}', 'question', 'evren', 'test', {MONTHLY_LIMIT}, 0)"
    )
    run_job(quiz_limit["job"]["id"])
    assert (job_of(client, quiz_limit)["status"], job_of(client, quiz_limit)["error_code"]) == (
        "failed",
        "token_limit_reached",
    )


def test_worker_retry_of_failed_quiz_succeeds_when_sources_are_ready(client, db, fake_llm):
    fake_llm.reply(PRIMARY_MODEL, "bad", "still bad", "third bad", as_json(sample_questions(5, 4)))
    quiz = start(client, source_ids=[SOURCE_A]).json()

    run_job(quiz["job"]["id"])
    assert job_of(client, quiz)["status"] == "failed"

    retry = client.post(f"/api/v1/jobs/{quiz['job']['id']}/retry", headers=headers())
    assert retry.status_code == 202
    assert retry.json()["status"] == "waiting"

    run_job(quiz["job"]["id"])
    assert job_of(client, quiz)["status"] == "done"
    body = client.get(f"/api/v1/quizzes/{quiz['id']}", headers=headers()).json()
    assert len(body["questions"]) == 5


def test_worker_recovers_on_second_corrective_retry_and_records_course_usage(client, db, fake_llm):
    fake_llm.reply(PRIMARY_MODEL, "not json", '{"questions": []}', as_json(sample_questions(6)))
    quiz = start(client).json()

    run_job(quiz["job"]["id"])

    assert job_of(client, quiz)["status"] == "done"
    assert len(fake_llm.requests) == 3
    assert all(
        req.body.get("response_format") == {"type": "json_object"} for req in fake_llm.requests
    )
    usage_rows = db(
        f"SELECT purpose, course_id::text FROM token_usage WHERE job_id = '{quiz['job']['id']}'"
    )
    assert len(usage_rows) == 3
    assert all((row["purpose"], row["course_id"]) == ("quiz", COURSE) for row in usage_rows)
    body = client.get(f"/api/v1/quizzes/{quiz['id']}", headers=headers()).json()
    assert body["difficulty_profile"] == "balanced"
    assert body["assignment_id"] is None
    assert {q["difficulty"] for q in body["questions"]} == {"easy", "medium", "hard"}


def test_worker_marks_timeout_when_deadline_too_short_for_gateway(client, db, fake_llm):
    quiz = start(client, source_ids=[SOURCE_A]).json()

    run_job(quiz["job"]["id"], time_limit=timedelta(seconds=2))

    job = job_of(client, quiz)
    assert (job["status"], job["error_code"]) == ("failed", "timeout")


# ---------------------------------------------------------------- submission & FR-17


def test_submission_rejects_duplicate_and_foreign_question_ids(client, db, fake_llm):
    fake_llm.reply(PRIMARY_MODEL, as_json(sample_questions(5, 4)))
    quiz = start(client, source_ids=[SOURCE_A]).json()
    run_job(quiz["job"]["id"])

    body = client.get(f"/api/v1/quizzes/{quiz['id']}", headers=headers()).json()
    q0 = body["questions"][0]
    opt0 = q0["options"][0]["id"]

    dup = client.post(
        f"/api/v1/quizzes/{quiz['id']}/submission",
        json={"answers": [{"question_id": q0["id"], "option_id": opt0}] * 2},
        headers=headers(),
    )
    assert dup.status_code == 422

    foreign = client.post(
        f"/api/v1/quizzes/{quiz['id']}/submission",
        json={"answers": [{"question_id": str(uuid.uuid4()), "option_id": opt0}]},
        headers=headers(),
    )
    assert foreign.status_code == 422
    assert db(f"SELECT submitted_at FROM quizzes WHERE id = '{quiz['id']}'")[0][0] is None


def test_reopening_submitted_quiz_after_source_deletion_handles_null_passage(client, db, fake_llm):
    """FR-17 / summary-quiz.md Q3: deleting a source sets quiz_questions.passage_id to NULL;
    reopening a submitted quiz must still succeed cleanly."""
    fake_llm.reply(PRIMARY_MODEL, as_json(sample_questions(5, 4)))
    quiz = start(client, source_ids=[SOURCE_A]).json()
    run_job(quiz["job"]["id"])

    submit_resp = client.post(
        f"/api/v1/quizzes/{quiz['id']}/submission",
        json={"answers": []},
        headers=headers(),
    )
    assert submit_resp.status_code == 200
    first_result = submit_resp.json()
    # PDF location emits only `page`, not null `slide`/`heading`.
    assert set(first_result["questions"][0]["citation"]["location"]) == {"page"}

    # Delete the source (ON DELETE SET NULL on quiz_questions.passage_id).
    db(f"DELETE FROM sources WHERE id = '{SOURCE_A}'")

    reopened = client.get(f"/api/v1/quizzes/{quiz['id']}", headers=headers())
    assert reopened.status_code == 200, reopened.text
    reopened_body = reopened.json()
    assert reopened_body["submitted"] is True
    assert reopened_body["score"] == first_result["score"]
    assert all(q["citation"] is None for q in reopened_body["result"]["questions"])

    # Validate both the initial QuizResult and the reopened Quiz (with null citations)
    # directly against the OpenAPI 3.1 contract schema.
    contract = yaml.safe_load(
        (Path(__file__).resolve().parents[3] / "contracts" / "openapi.yaml").read_text(
            encoding="utf-8"
        )
    )
    schemas = contract["components"]["schemas"]
    quiz_result_schema = {**schemas["QuizResult"], "components": {"schemas": schemas}}
    quiz_schema = {**schemas["Quiz"], "components": {"schemas": schemas}}
    jsonschema.Draft202012Validator(quiz_result_schema).validate(first_result)
    jsonschema.Draft202012Validator(quiz_schema).validate(reopened_body)

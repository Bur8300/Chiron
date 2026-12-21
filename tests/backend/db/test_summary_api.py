"""More tests of the summary endpoints and the summary job (WBS-5.3).

test_summary_generation.py has SUM-01 to SUM-04 of summary-quiz.md section 6. These tests check
the other rules of the contract and of sections 1 to 3. A fake `tectonic` writes the PDF, so
most tests do not need the real one.
"""

import asyncio
import json
import os
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from redis.asyncio import Redis

from app.main import app
from app.worker import queue
from fake_llm import server_error
from generation_fakes import (
    COURSE,
    MONTHLY_LIMIT,
    OTHER_STUDENT,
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

SUMMARY = {
    "title": "Atom ve Bağlar",
    "overview": "Atom ve bağlar.",
    "sections": [{"heading": "Atom", "points": ["Atom çekirdekten oluşur [P1]."]}],
    "review_questions": [],
}
PDF = b"%PDF-1.4 fake"


@pytest.fixture(autouse=True)
def storage(monkeypatch, tmp_path) -> Path:
    folder = tmp_path / "storage"
    monkeypatch.setenv("STORAGE_DIR", str(folder))
    return folder


@pytest.fixture
def pdf_tectonic(tmp_path, monkeypatch):
    """A fake `tectonic` that writes a small PDF next to its input, like the real one."""
    folder = tmp_path / "bin"
    folder.mkdir()
    script = folder / "tectonic"
    script.write_text(
        '#!/bin/sh\nfor last; do :; done\nprintf "%s" "%PDF-1.4 fake" > "${last%.tex}.pdf"\n',
        encoding="utf-8",
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ['PATH']}")


@pytest.fixture
def db(app_database, redis_url, sql):
    seed(sql)
    return sql


@pytest.fixture
def client(db, fake_llm, monkeypatch, pdf_tectonic):
    use_fake_gateway(monkeypatch, fake_llm)
    with TestClient(app) as client:
        yield client


def start(client, source_ids=(SOURCE_A, SOURCE_B), student=STUDENT):
    return client.post(
        f"/api/v1/courses/{COURSE}/summaries",
        json={"source_ids": [str(s) for s in source_ids]},
        headers=headers(student),
    )


def job_of(client, summary) -> dict:
    return client.get(f"/api/v1/jobs/{summary['job']['id']}", headers=headers()).json()


def queued(url: str) -> list[str]:
    async def go():
        async with Redis.from_url(url, decode_responses=True) as redis:
            return await redis.lrange(queue.QUEUE_KEY, 0, -1)

    return asyncio.run(go())


# ---------------------------------------------------------------- createSummary


def test_create_saves_the_selection_and_adds_the_job_to_the_queue(client, db, redis_url):
    response = start(client)

    assert response.status_code == 202
    body = response.json()
    assert sorted(body["source_ids"]) == sorted([SOURCE_A, SOURCE_B])
    assert body["course_id"] == COURSE
    assert (body["job"]["type"], body["job"]["status"]) == ("summary", "waiting")
    assert db(f"SELECT source_count FROM summaries WHERE id = '{body['id']}'")[0][0] == 2
    assert queued(redis_url) == [body["job"]["id"]]


@pytest.mark.parametrize(
    "source_ids",
    [[str(uuid.uuid4())], [SOURCE_A, str(uuid.uuid4())]],
    ids=["unknown", "one-unknown"],
)
def test_an_unknown_source_is_not_found(client, db, source_ids):
    """Contract `SourceSelection`: 404 `source_not_found`. Nothing is saved."""
    response = start(client, source_ids)

    assert (response.status_code, response.json()["code"]) == (404, "source_not_found")
    assert db("SELECT count(*) FROM jobs")[0][0] == 0


def test_a_source_of_another_student_is_not_found(client, db):
    db(f"UPDATE sources SET student_id = '{OTHER_STUDENT}' WHERE id = '{SOURCE_B}'")

    assert start(client).json()["code"] == "source_not_found"


def test_a_source_that_is_not_ready_gives_409(client, db):
    """FR-16."""
    db(f"UPDATE sources SET status = 'processing' WHERE id = '{SOURCE_B}'")

    response = start(client)

    assert (response.status_code, response.json()["code"]) == (409, "source_not_ready")


@pytest.mark.parametrize("source_ids", [[], [SOURCE_A, SOURCE_A]], ids=["empty", "twice"])
def test_a_bad_selection_is_a_validation_error(client, db, source_ids):
    """Contract `SourceSelection`: minItems 1, uniqueItems."""
    assert start(client, source_ids).status_code == 422


def test_the_token_limit_gives_429_with_the_reset_time(client, db):
    """FR-37, contract `TokenLimitReached`."""
    db(
        "INSERT INTO token_usage (student_id, purpose, provider, model, prompt_tokens, "
        f"completion_tokens) VALUES ('{STUDENT}', 'question', 'evren', 'test', "
        f"{MONTHLY_LIMIT}, 0)"
    )

    response = start(client)

    assert (response.status_code, response.json()["code"]) == (429, "token_limit_reached")
    assert response.json()["resets_at"]
    # The same text as the question (#126). The limit can be the daily or the monthly one.
    assert response.json()["detail"] == "Yapay zekâ kullanım sınırına ulaştın."


def test_a_course_of_another_class_is_not_found(client, db):
    db("DELETE FROM teaching_assignments")

    assert start(client).status_code == 404


# ---------------------------------------------------------------- listSummaries, getSummary


def test_list_gives_the_own_summaries_of_the_course_newest_first(client, db):
    first = start(client, [SOURCE_A]).json()
    second = start(client).json()

    response = client.get(f"/api/v1/courses/{COURSE}/summaries", headers=headers())

    assert response.status_code == 200
    assert [s["id"] for s in response.json()] == [second["id"], first["id"]]
    other = client.get(f"/api/v1/courses/{COURSE}/summaries", headers=headers(OTHER_STUDENT))
    assert other.json() == []


def test_get_gives_the_summary_with_its_job(client, fake_llm):
    fake_llm.reply(PRIMARY_MODEL, as_json(SUMMARY))
    summary = start(client).json()
    run_job(summary["job"]["id"])

    body = client.get(f"/api/v1/summaries/{summary['id']}", headers=headers()).json()

    assert body["job"]["status"] == "done"
    assert body["id"] == summary["id"]


def test_a_deleted_source_leaves_the_summary_in_the_list(client, db, fake_llm):
    """FR-17: the source goes, the PDF stays. `source_ids` shows the sources that are left."""
    fake_llm.reply(PRIMARY_MODEL, as_json(SUMMARY))
    summary = start(client).json()
    run_job(summary["job"]["id"])
    db(f"DELETE FROM sources WHERE id = '{SOURCE_A}'")

    body = client.get(f"/api/v1/summaries/{summary['id']}", headers=headers()).json()

    assert body["source_ids"] == [SOURCE_B]
    assert client.get(f"/api/v1/summaries/{summary['id']}/pdf", headers=headers()).content == PDF


# ---------------------------------------------------------------- the job


def test_the_pdf_is_stored_under_a_new_key_without_names(client, db, fake_llm, storage):
    fake_llm.reply(PRIMARY_MODEL, as_json(SUMMARY))
    summary = start(client).json()

    run_job(summary["job"]["id"])

    key = db(f"SELECT pdf_storage_key FROM summaries WHERE id = '{summary['id']}'")[0][0]
    assert key.startswith("summaries/") and key.endswith(".pdf")
    assert "OGR" not in key and "kaynak" not in key
    assert (storage / key).read_bytes() == PDF
    assert db("SELECT count(*) FROM storage_deletions")[0][0] == 0
    response = client.get(f"/api/v1/summaries/{summary['id']}/pdf", headers=headers())
    assert response.headers["content-type"] == "application/pdf"


def test_the_prompt_has_only_the_selected_passages_in_the_data_block(client, fake_llm):
    """Section 2 and section 5: the passages are data inside <source_passages>."""
    fake_llm.reply(PRIMARY_MODEL, as_json(SUMMARY))
    summary = start(client, [SOURCE_B]).json()

    run_job(summary["job"]["id"])

    prompt = chat_text(fake_llm.chat_requests()[0])
    block = prompt[prompt.index("<source_passages>") : prompt.index("</source_passages>")]
    assert "[P1] (kaynak-2.pdf, s. 1)" in block
    assert "İyonik bağ" in block and "Atom, çekirdek" not in block
    assert "Turkish" in prompt  # NFR-11.


def test_an_invalid_answer_gets_one_corrective_request(client, fake_llm):
    """Section 3.2: one more request after malformed JSON, then the PDF."""
    fake_llm.reply(PRIMARY_MODEL, "Bu bir JSON değil.", as_json(SUMMARY))
    summary = start(client).json()

    run_job(summary["job"]["id"])

    assert job_of(client, summary)["status"] == "done"
    requests = fake_llm.chat_requests()
    assert len(requests) == 2
    assert "not valid" in chat_text(requests[1])


@pytest.mark.parametrize(
    "reply",
    ["Bu bir JSON değil.", as_json(dict(SUMMARY, overview="Uydurma [P99]."))],
    ids=["not-json", "unknown-passage"],
)
def test_two_invalid_answers_fail_the_job(client, db, fake_llm, reply):
    """Section 1.2: `invalid_ai_output`. No PDF is saved."""
    fake_llm.reply(PRIMARY_MODEL, reply, reply)
    summary = start(client).json()

    run_job(summary["job"]["id"])

    job = job_of(client, summary)
    assert (job["status"], job["error_code"]) == ("failed", "invalid_ai_output")
    assert job["error_message"] == "Üretilen içerik doğrulanamadı. Lütfen tekrar deneyin."
    assert db(f"SELECT pdf_storage_key FROM summaries WHERE id = '{summary['id']}'")[0][0] is None


def test_no_ai_provider_gives_ai_unavailable(client, fake_llm):
    """Section 1.2: all providers of the gateway fail."""
    fake_llm.reply(PRIMARY_MODEL, *[server_error()] * 2)
    fake_llm.reply("gemma-4-31b", *[server_error()] * 2)
    summary = start(client).json()

    run_job(summary["job"]["id"])

    job = job_of(client, summary)
    assert (job["status"], job["error_code"]) == ("failed", "ai_unavailable")


def test_a_source_deleted_while_the_job_waits_fails_the_job(client, db, fake_llm):
    """Section 1.2, rule 2: the job does not summarize the sources that are left."""
    summary = start(client).json()
    db(f"DELETE FROM sources WHERE id = '{SOURCE_A}'")

    run_job(summary["job"]["id"])

    job = job_of(client, summary)
    assert (job["status"], job["error_code"]) == ("failed", "source_not_ready")
    assert fake_llm.chat_requests() == []


def test_a_retried_summary_replaces_the_old_pdf(client, db, fake_llm):
    """The old file goes to storage_deletions, so the cleanup deletes it."""
    fake_llm.reply(PRIMARY_MODEL, as_json(SUMMARY), as_json(SUMMARY))
    summary = start(client).json()
    run_job(summary["job"]["id"])
    old = db(f"SELECT pdf_storage_key FROM summaries WHERE id = '{summary['id']}'")[0][0]
    db(f"UPDATE jobs SET status = 'waiting' WHERE id = '{summary['job']['id']}'")

    run_job(summary["job"]["id"])

    new = db(f"SELECT pdf_storage_key FROM summaries WHERE id = '{summary['id']}'")[0][0]
    assert new != old
    assert [r[0] for r in db("SELECT storage_key FROM storage_deletions")] == [old]


def test_a_summary_job_of_a_deleted_attempt_does_not_save(client, db, fake_llm, monkeypatch):
    """runner._finish: an old attempt must not overwrite a newer one. The file is left to the
    cleanup."""
    import app.ai.summary as summary_job

    fake_llm.reply(PRIMARY_MODEL, as_json(SUMMARY))
    summary = start(client).json()
    write = summary_job.get_storage

    def storage_that_loses_the_job():
        storage = write()
        original = storage.write

        async def lose_job(key, data):
            await original(key, data)
            # A retry took the job: the attempt number changed (runner._finish).
            job_id = summary["job"]["id"]
            await asyncio.to_thread(
                db, f"UPDATE jobs SET attempts = attempts + 1 WHERE id = '{job_id}'"
            )

        storage.write = lose_job
        return storage

    monkeypatch.setattr(summary_job, "get_storage", storage_that_loses_the_job)

    run_job(summary["job"]["id"])

    assert db(f"SELECT pdf_storage_key FROM summaries WHERE id = '{summary['id']}'")[0][0] is None
    assert db("SELECT count(*) FROM storage_deletions")[0][0] == 1


def test_the_job_uses_the_turkish_date_and_course_in_the_header(client, fake_llm, monkeypatch):
    import app.ai.summary as summary_job

    seen = {}
    real = summary_job.render_summary

    def spy(*args, **kwargs):
        seen.update(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(summary_job, "render_summary", spy)
    fake_llm.reply(PRIMARY_MODEL, json.dumps(SUMMARY))
    run_job(start(client).json()["job"]["id"])

    assert seen["course"] == "Kimya 10"
    assert [name for _, name in seen["sources"]] == ["kaynak-1.pdf", "kaynak-2.pdf"]


# ---------------------------------------------------------------- connections and locks


def test_the_limit_check_runs_when_the_request_holds_no_connection(client, monkeypatch):
    """The limit check opens its own connection. If the request still holds one, parallel
    requests wait for each other and the small pool runs out (deployment.md, section 4)."""
    from app.ai.gateway import Gateway
    from app.db.session import session_factory

    held: list[int] = []
    original = Gateway.check_limits

    async def check_limits(self, student_id):
        held.append(session_factory().kw["bind"].pool.checkedout())
        return await original(self, student_id)

    monkeypatch.setattr(Gateway, "check_limits", check_limits)

    assert start(client).status_code == 202
    assert held == [0]


def _asyncpg_url(url: str) -> str:
    return url.replace("postgresql+asyncpg", "postgresql")


def test_create_locks_the_user_before_the_sources(client, db, app_database):
    """The account deletion locks the user and then the sources (deletion.py). The create
    takes the same order, so the two cannot wait for each other (a deadlock)."""
    import threading
    import time

    import asyncpg

    url = _asyncpg_url(app_database)
    result: dict = {}

    async def scenario() -> None:
        holder = await asyncpg.connect(url)
        probe = await asyncpg.connect(url)
        try:
            async with holder.transaction():
                await holder.execute(f"SELECT id FROM users WHERE id = '{STUDENT}' FOR UPDATE")
                thread = threading.Thread(target=lambda: result.update(response=start(client)))
                thread.start()
                for _ in range(100):  # Wait until the create waits for the user lock.
                    waiting = await probe.fetchval(
                        "SELECT count(*) FROM pg_stat_activity "
                        "WHERE wait_event_type = 'Lock' AND datname = current_database()"
                    )
                    if waiting:
                        break
                    time.sleep(0.05)
                result["waiting"] = waiting
                # The create waits for the user, so it must not hold a lock on a source yet.
                await probe.execute(
                    f"SELECT id FROM sources WHERE id = '{SOURCE_A}' FOR UPDATE NOWAIT"
                )
            thread.join(10)
        finally:
            await holder.close()
            await probe.close()

    asyncio.run(scenario())

    assert result["waiting"] == 1
    assert result["response"].status_code == 202


def test_parallel_creates_of_one_student_do_not_wait_for_each_other(client, db, app_database):
    """The create locks the user only against a deletion (FOR KEY SHARE). Another create of the
    same student holds the same lock, so the two do not wait for each other."""
    import threading

    import asyncpg

    url = _asyncpg_url(app_database)
    result: dict = {}

    async def scenario() -> None:
        other = await asyncpg.connect(url)
        try:
            async with other.transaction():
                # The lock of another create of the same student at this moment.
                await other.execute(
                    f"SELECT id FROM users WHERE id = '{STUDENT}' FOR NO KEY UPDATE"
                )
                thread = threading.Thread(target=lambda: result.update(response=start(client)))
                thread.start()
                thread.join(5)
                result["done"] = not thread.is_alive()
            thread.join(10)
        finally:
            await other.close()

    asyncio.run(scenario())

    assert result["done"]
    assert result["response"].status_code == 202

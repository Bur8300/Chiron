"""Students use the sources that their teacher shared (#187, FR-42, FR-07; sources.md 5.6).

The people come from test_dashboard_api.py. Murat teaches Kimya to Elif (10-A) and Irmak (10-B).
Can is also in 10-A, but his Kimya teacher is Nurcan. So a share with 10-A must not reach Can.
"""

import json
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from test_admin_api import open_transaction
from test_dashboard_api import (
    CAN,
    CLASS_10A,
    CLASS_10B,
    ELIF,
    IRMAK,
    KIM10,
    MAT10,
    MURAT,
    NURCAN,
    SEED,
    bearer,
    uid,
)

from app.ai.rag.answer import RetrievedPassage
from app.ai.rag.retrieval import RetrievalSettings, Retriever, _embed_question
from app.api.questions import get_retriever
from app.db.models import Source
from app.db.session import session_factory
from app.main import app
from generation_fakes import PRIMARY_MODEL, run_job, use_fake_gateway
from pdf_factory import make_pdf

SHARED, PASSAGE = uid(801), uid(802)
MURAT_REF = {"id": MURAT, "full_name": "Murat Ercan"}
SHARING_SEED = f"""
INSERT INTO teaching_assignments (course_id, class_id) VALUES
    ('{KIM10}', '{CLASS_10A}'), ('{KIM10}', '{CLASS_10B}'),
    ('{MAT10}', '{CLASS_10A}'), ('{MAT10}', '{CLASS_10B}');
INSERT INTO sources (id, student_id, course_id, file_name, format, size_bytes, storage_key, status)
VALUES ('{SHARED}', '{MURAT}', '{KIM10}', 'murat-notlari.pdf', 'pdf', 1, 'murat-key', 'ready');
INSERT INTO passages (id, source_id, position, text, page)
VALUES ('{PASSAGE}', '{SHARED}', 1, 'Mol bir miktar birimidir.', 1);
"""


@pytest.fixture
def db(app_database, redis_url, sql, tmp_path, monkeypatch):
    monkeypatch.delenv("GCS_BUCKET", raising=False)
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path))
    sql(SEED)
    sql(SHARING_SEED)
    return sql


class NoPassages:
    """No passage fits, so the question gets an answer stream and no LLM request."""

    async def find(self, *_):
        return []


@pytest.fixture
def client(db, fake_llm, monkeypatch):
    use_fake_gateway(monkeypatch, fake_llm)
    monkeypatch.setitem(app.dependency_overrides, get_retriever, NoPassages)
    with TestClient(app) as client:
        yield client


def share(sql, source: str = SHARED, *, class_id=None, student_id=None, by: str = MURAT) -> None:
    target = f"'{class_id}', NULL" if class_id else f"NULL, '{student_id}'"
    sql(
        "INSERT INTO source_shares (source_id, course_id, shared_by, class_id, student_id) "
        f"VALUES ('{source}', '{KIM10}', '{by}', {target})"
    )


def own_source(sql, student: str, number: int) -> str:
    source = uid(number)
    sql(
        "INSERT INTO sources (id, student_id, course_id, file_name, format, size_bytes, "
        f"storage_key, status) VALUES ('{source}', '{student}', '{KIM10}', 'notlarim.pdf', "
        f"'pdf', 1, 'key-{number}', 'ready')"
    )
    return source


def move_to_nurcan(sql, student: str = ELIF) -> None:
    sql(
        f"UPDATE student_teachers SET teacher_id = '{NURCAN}' "
        f"WHERE student_id = '{student}' AND course_id = '{KIM10}'"
    )


def listed(client, student: str) -> list[dict]:
    response = client.get(f"/api/v1/courses/{KIM10}/sources", headers=bearer(student, "student"))
    assert response.status_code == 200, response.text
    return response.json()


def select(client, student: str, kind: str, source: str = SHARED):
    body = {"source_ids": [source]}
    if kind == "questions":
        body["question"] = "Mol nedir?"
    path = f"/api/v1/courses/{KIM10}/{kind}"
    return client.post(path, json=body, headers=bearer(student, "student"))


# ---------------------------------------------------------------- who sees the source


def test_a_class_share_reaches_only_the_assigned_students_of_the_class(client, db):
    share(db, class_id=CLASS_10A)

    [source] = listed(client, ELIF)
    assert (source["id"], source["shared_by"]) == (SHARED, MURAT_REF)
    assert listed(client, CAN) == []  # In 10-A, but a student of Nurcan (FR-07).
    assert listed(client, IRMAK) == []  # A student of Murat, but in 10-B.


def test_a_student_share_reaches_only_this_student(client, db):
    share(db, student_id=IRMAK)

    assert [source["id"] for source in listed(client, IRMAK)] == [SHARED]
    assert listed(client, ELIF) == []


def test_two_shares_give_the_source_one_time(client, db):
    share(db, class_id=CLASS_10A)
    share(db, student_id=ELIF)

    assert [source["id"] for source in listed(client, ELIF)] == [SHARED]


def test_an_own_source_has_no_shared_by(client, db):
    own = own_source(db, ELIF, 810)

    [source] = listed(client, ELIF)
    assert (source["id"], source["shared_by"]) == (own, None)


@pytest.mark.parametrize("status", ["processing", "failed"])
def test_a_shared_source_that_is_not_ready_is_hidden(client, db, status):
    share(db, class_id=CLASS_10A)
    path = f"/api/v1/sources/{SHARED}"
    assert client.get(path, headers=bearer(ELIF, "student")).status_code == 200

    db(f"UPDATE sources SET status = '{status}' WHERE id = '{SHARED}'")

    assert listed(client, ELIF) == []
    assert client.get(path, headers=bearer(ELIF, "student")).status_code == 404


def test_a_student_who_moves_to_another_teacher_loses_the_source(client, db):
    share(db, class_id=CLASS_10A)
    share(db, student_id=ELIF)
    assert len(listed(client, ELIF)) == 1

    move_to_nurcan(db)

    assert listed(client, ELIF) == []
    assert select(client, ELIF, "questions").status_code == 404


def test_a_class_share_follows_the_class_of_the_student_now(client, db):
    share(db, class_id=CLASS_10A)
    db(f"UPDATE users SET class_id = '{CLASS_10B}' WHERE id = '{ELIF}'")
    db(f"UPDATE users SET class_id = '{CLASS_10A}' WHERE id = '{IRMAK}'")

    assert listed(client, ELIF) == []
    assert [source["id"] for source in listed(client, IRMAK)] == [SHARED]


def test_a_saved_answer_stays_but_its_citation_does_not_open(client, db):
    share(db, class_id=CLASS_10A)
    question, headers = uid(850), bearer(ELIF, "student")
    db(
        "INSERT INTO questions (id, student_id, course_id, question, answer, has_answer) "
        f"VALUES ('{question}', '{ELIF}', '{KIM10}', 'Mol nedir?', 'Bir birimdir [1].', true)",
        "INSERT INTO question_citations (question_id, marker, passage_id) "
        f"VALUES ('{question}', 1, '{PASSAGE}')",
    )
    assert client.get(f"/api/v1/passages/{PASSAGE}", headers=headers).status_code == 200

    move_to_nurcan(db)

    history = client.get(f"/api/v1/courses/{KIM10}/questions", headers=headers)
    assert "Bir birimdir [1]." in history.text
    assert client.get(f"/api/v1/passages/{PASSAGE}", headers=headers).status_code == 404


# ---------------------------------------------------------------- what the student can do


def test_a_student_cannot_delete_or_download_a_shared_source(client, db):
    share(db, class_id=CLASS_10A)
    headers = bearer(ELIF, "student")
    assert client.get(f"/api/v1/sources/{SHARED}", headers=headers).status_code == 200

    assert client.delete(f"/api/v1/sources/{SHARED}", headers=headers).status_code == 404
    assert client.get(f"/api/v1/sources/{SHARED}/file", headers=headers).status_code == 404
    assert len(db(f"SELECT id FROM sources WHERE id = '{SHARED}'")) == 1


def test_a_student_opens_a_passage_of_a_shared_source(client, db):
    share(db, class_id=CLASS_10A)
    path = f"/api/v1/passages/{PASSAGE}"

    response = client.get(path, headers=bearer(ELIF, "student"))

    assert response.status_code == 200, response.text
    assert response.json()["text"] == "Mol bir miktar birimidir."
    assert client.get(path, headers=bearer(CAN, "student")).status_code == 404


@pytest.mark.parametrize(
    ("kind", "status"), [("questions", 200), ("summaries", 202), ("quizzes", 202)]
)
def test_a_shared_source_can_be_selected(client, db, kind, status):
    share(db, class_id=CLASS_10A)

    assert select(client, ELIF, kind).status_code == status
    refused = select(client, CAN, kind)
    assert (refused.status_code, refused.json()["code"]) == (404, "source_not_found")


def test_shared_sources_do_not_count_in_the_limit_of_the_student(client, db):
    for number in range(820, 839):  # 19 own sources.
        own_source(db, ELIF, number)
    share(db, class_id=CLASS_10A)
    assert len(listed(client, ELIF)) == 20

    response = client.post(
        f"/api/v1/courses/{KIM10}/sources",
        files={"file": ("ders.pdf", b"%PDF-1.7 test")},
        headers=bearer(ELIF, "student"),
    )

    assert response.status_code == 202, response.text


def test_a_retry_needs_access_to_the_shared_source(client, db):
    share(db, class_id=CLASS_10A)
    job = select(client, ELIF, "summaries").json()["job"]["id"]
    retry = f"/api/v1/jobs/{job}/retry"
    db(f"UPDATE jobs SET status = 'failed' WHERE id = '{job}'")
    assert client.post(retry, headers=bearer(ELIF, "student")).status_code == 202
    db(f"UPDATE jobs SET status = 'failed' WHERE id = '{job}'")

    move_to_nurcan(db)
    response = client.post(retry, headers=bearer(ELIF, "student"))

    assert (response.status_code, response.json()["code"]) == (409, "source_not_ready")


@pytest.mark.parametrize("kind", ["summaries", "quizzes"])
def test_a_waiting_job_does_not_use_a_source_after_the_access_is_lost(client, db, fake_llm, kind):
    share(db, class_id=CLASS_10A)
    job = select(client, ELIF, kind).json()["job"]["id"]

    move_to_nurcan(db)
    run_job(job)

    [row] = db(f"SELECT status, error_code FROM jobs WHERE id = '{job}'")
    assert tuple(row) == ("failed", "source_not_ready")
    assert fake_llm.chat_requests() == []


def test_a_selection_locks_the_sources_in_the_order_of_the_ids(client, db, app_database):
    """The deletion of a teacher locks the sources by ID. Another order can block both."""
    low, high = uid(700), SHARED  # `high` is first in the table.
    db(
        "INSERT INTO sources (id, student_id, course_id, file_name, format, size_bytes, "
        f"storage_key, status) VALUES ('{low}', '{MURAT}', '{KIM10}', 'b.pdf', 'pdf', 1, "
        "'low-key', 'ready')"
    )
    share(db, low, class_id=CLASS_10A)
    share(db, high, class_id=CLASS_10A)

    def lock(source: str) -> str:
        return f"SELECT 1 FROM sources WHERE id = '{source}' FOR UPDATE"

    with open_transaction(app_database, lock(low), lock(high)):
        response = client.post(
            f"/api/v1/courses/{KIM10}/summaries",
            json={"source_ids": [low, high]},
            headers=bearer(ELIF, "student"),
        )

    assert response.status_code == 202, response.text


# ---------------------------------------------------------------- the whole flow


def events_of(response) -> list[tuple[str, dict]]:
    assert response.status_code == 200, response.text
    events = []
    for block in response.text.split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        if "event" in fields:
            events.append((fields["event"], json.loads(fields["data"])))
    return events


async def rerank_all(query, documents, deadline):
    return [1.0 for _ in documents]


def test_teacher_upload_to_cited_answer(client, db, fake_llm, monkeypatch):
    """FR-42: Murat uploads for 10-A, the worker processes the file, and Elif gets a citation."""
    monkeypatch.setenv("EVREN_BASE_URL", fake_llm.base_url)
    monkeypatch.setenv("EVREN_API_KEY", "test-key")
    search = Retriever(
        embed=_embed_question,
        rerank=rerank_all,
        settings=RetrievalSettings(top_k=3, rerank_threshold=0.5),
    )
    monkeypatch.setitem(app.dependency_overrides, get_retriever, lambda: search)
    page = "Mol, tanecik sayısını gösteren bir miktar birimidir. " * 3

    uploaded = client.post(
        f"/api/v1/teacher/courses/{KIM10}/sources",
        files={"file": ("mol-notlari.pdf", make_pdf([page]))},
        data={"class_id": CLASS_10A},
        headers=bearer(MURAT, "teacher"),
    ).json()
    assert listed(client, ELIF) == []  # Not ready.
    run_job(uploaded["job_id"])

    [source] = listed(client, ELIF)
    assert (source["id"], source["status"]) == (uploaded["id"], "ready")
    fake_llm.reply(PRIMARY_MODEL, "Mol bir miktar birimidir [1].")
    events = events_of(select(client, ELIF, "questions", uploaded["id"]))

    name, answer = events[-1]
    assert name == "answer.done", events
    [citation] = answer["citations"]
    assert citation["source_file_name"] == "mol-notlari.pdf"
    passage = client.get(
        f"/api/v1/passages/{citation['passage_id']}", headers=bearer(ELIF, "student")
    )
    assert passage.json()["source_id"] == uploaded["id"]
    # One copy of the passages for all students, and the tokens count for the student who asks.
    assert len(db(f"SELECT 1 FROM passages WHERE source_id = '{uploaded['id']}'")) == 1
    new_usage = db(
        "SELECT student_id FROM token_usage WHERE created_at > now() - interval '1 hour'"
    )
    assert {str(row["student_id"]) for row in new_usage} == {ELIF}


def test_a_shared_source_deleted_during_the_answer_gives_the_error_event(
    client, db, fake_llm, monkeypatch
):
    share(db, class_id=CLASS_10A)

    class DeletedSource:
        """The teacher deletes the source after the search."""

        async def find(self, student_id, source_ids, question):
            async with session_factory()() as session:
                await session.execute(delete(Source).where(Source.id == uuid.UUID(SHARED)))
                await session.commit()
            return [
                RetrievedPassage(
                    passage_id=uuid.UUID(PASSAGE),
                    source_id=uuid.UUID(SHARED),
                    source_file_name="murat-notlari.pdf",
                    text="Mol bir miktar birimidir.",
                    page=1,
                )
            ]

    monkeypatch.setitem(app.dependency_overrides, get_retriever, DeletedSource)
    fake_llm.reply(PRIMARY_MODEL, "Mol bir miktar birimidir [1].")

    name, problem = events_of(select(client, ELIF, "questions"))[-1]

    assert (name, problem["code"]) == ("error", "source_not_found")
    assert db("SELECT 1 FROM questions") == []

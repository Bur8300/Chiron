"""Tests of the conversation endpoints (WBS-4.4, docs/design/conversations.md, section 6).

The operations: listConversations, renameConversation, deleteConversation and
listConversationQuestions. The questions in a conversation (askQuestion) are in
test_question_api.py.
"""

import uuid

import pytest
from fastapi.testclient import TestClient

from app.db.models import User
from app.main import app
from app.services.auth.sessions import create_access_token

SUBJECT = "00000000-0000-0000-0000-000000000001"
CLASS = "00000000-0000-0000-0000-000000000002"
COURSE = "00000000-0000-0000-0000-000000000003"
OTHER_COURSE = "00000000-0000-0000-0000-000000000004"
STUDENT = "00000000-0000-0000-0000-000000000010"
OTHER_STUDENT = "00000000-0000-0000-0000-000000000011"
SOURCE = "00000000-0000-0000-0000-0000000000a1"
PASSAGE = "00000000-0000-0000-0000-0000000000b1"
OLD = "00000000-0000-0000-0000-0000000000d1"
NEW = "00000000-0000-0000-0000-0000000000d2"
OTHER = "00000000-0000-0000-0000-0000000000d3"


@pytest.fixture
def db(app_database, sql):
    sql(
        f"INSERT INTO subjects (id, name) VALUES ('{SUBJECT}', 'Kimya')",
        "INSERT INTO classes (id, portal_class_id, name, grade_level, section) "
        f"VALUES ('{CLASS}', '10-A', '10-A', 10, 'A')",
        "INSERT INTO courses (id, portal_course_id, name, subject_id, grade_level) "
        f"VALUES ('{COURSE}', 'KIM10', 'Kimya 10', '{SUBJECT}', 10), "
        f"('{OTHER_COURSE}', 'KIM10B', 'Diğer ders', '{SUBJECT}', 10)",
        "INSERT INTO teaching_assignments (course_id, class_id) "
        f"VALUES ('{COURSE}', '{CLASS}'), ('{OTHER_COURSE}', '{CLASS}')",
        "INSERT INTO users (id, portal_id, role, first_name, last_name, class_id) "
        f"VALUES ('{STUDENT}', 'OGR-1001', 'student', 'Elif', 'Aksoy', '{CLASS}'), "
        f"('{OTHER_STUDENT}', 'OGR-1002', 'student', 'Can', 'Yılmaz', '{CLASS}')",
        "INSERT INTO conversations (id, student_id, course_id, title, updated_at) VALUES "
        f"('{OLD}', '{STUDENT}', '{COURSE}', 'Eski', '2026-12-01T10:00:00Z'), "
        f"('{NEW}', '{STUDENT}', '{COURSE}', 'Yeni', '2026-12-02T10:00:00Z'), "
        f"('{OTHER}', '{OTHER_STUDENT}', '{COURSE}', 'Başka', '2026-12-03T10:00:00Z')",
    )
    return sql


@pytest.fixture
def client(db):
    token = create_access_token(User(id=uuid.UUID(STUDENT), role="student"))
    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as client:
        yield client


def add_question(db, conversation: str, question: str, created_at: str) -> str:
    question_id = str(uuid.uuid4())
    db(
        "INSERT INTO questions (id, student_id, course_id, conversation_id, question, answer, "
        f"has_answer, created_at) VALUES ('{question_id}', '{STUDENT}', '{COURSE}', "
        f"'{conversation}', '{question}', 'Cevap [1].', true, '{created_at}')"
    )
    return question_id


def list_conversations(client: TestClient, course: str = COURSE) -> list[dict]:
    response = client.get(f"/api/v1/courses/{course}/conversations")
    assert response.status_code == 200, response.text
    return response.json()


def rename(client: TestClient, title: str, conversation: str = OLD):
    return client.patch(f"/api/v1/conversations/{conversation}", json={"title": title})


# ---------------------------------------------------------------- listConversations


def test_list_has_the_last_updated_conversation_first(client):
    conversations = list_conversations(client)

    assert [c["id"] for c in conversations] == [NEW, OLD]
    assert set(conversations[0]) == {"id", "course_id", "title", "created_at", "updated_at"}
    assert conversations[0]["title"] == "Yeni"
    assert conversations[0]["course_id"] == COURSE


def test_list_has_only_the_conversations_of_the_student_and_the_course(client):
    assert OTHER not in [c["id"] for c in list_conversations(client)]
    assert list_conversations(client, OTHER_COURSE) == []


# ---------------------------------------------------------------- renameConversation


def test_rename_changes_the_title_and_moves_the_conversation_to_the_top(client):
    response = rename(client, "  Mol kavramı  ")

    assert response.status_code == 200, response.text
    assert response.json()["title"] == "Mol kavramı"
    assert list_conversations(client)[0] == response.json()


@pytest.mark.parametrize(
    "title",
    ["", "   ", "a" * 121, "a\x00b", "a\nb"],
    ids=["empty", "only spaces", "121", "NUL", "two lines"],
)
def test_rename_with_an_invalid_title_gives_422(client, title):
    response = rename(client, title)

    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"


def test_rename_accepts_a_title_of_120_characters(client):
    assert rename(client, "ş" * 120).status_code == 200


# ---------------------------------------------------------------- deleteConversation


def test_delete_removes_the_conversation_its_questions_and_citations(client, db):
    deleted = add_question(db, OLD, "Silinen?", "2026-12-01T10:00:00Z")
    kept = add_question(db, NEW, "Kalan?", "2026-12-02T10:00:00Z")
    db(
        "INSERT INTO sources (id, student_id, course_id, file_name, format, size_bytes, "
        f"storage_key, status) VALUES ('{SOURCE}', '{STUDENT}', '{COURSE}', 'kimya.pdf', 'pdf', "
        "1000, 'key', 'ready')",
        "INSERT INTO passages (id, source_id, position, text, page) "
        f"VALUES ('{PASSAGE}', '{SOURCE}', 1, 'Mol', 1)",
        "INSERT INTO question_citations (question_id, marker, passage_id) "
        f"VALUES ('{deleted}', 1, '{PASSAGE}'), ('{kept}', 1, '{PASSAGE}')",
    )

    response = client.delete(f"/api/v1/conversations/{OLD}")

    assert response.status_code == 204
    assert [c["id"] for c in list_conversations(client)] == [NEW]
    assert [str(r["id"]) for r in db("SELECT id FROM questions")] == [kept]
    cited = db("SELECT question_id FROM question_citations")
    assert [str(r["question_id"]) for r in cited] == [kept]


# ---------------------------------------------------------------- listConversationQuestions


def test_thread_has_the_oldest_question_first_in_pages(client, db):
    ids = [add_question(db, OLD, f"Soru {n}?", f"2026-12-01T10:0{n}:00Z") for n in range(5)]
    add_question(db, NEW, "Başka sohbet?", "2026-12-01T10:00:00Z")
    url = f"/api/v1/conversations/{OLD}/questions"

    pages, cursor = [], None
    for _ in range(3):
        params = {"limit": 2} | ({"cursor": cursor} if cursor else {})
        response = client.get(url, params=params)
        assert response.status_code == 200, response.text
        pages.append(response.json())
        cursor = pages[-1]["next_cursor"]

    assert [item["id"] for page in pages for item in page["items"]] == ids
    assert cursor is None
    assert pages[0]["items"][0]["conversation_id"] == OLD
    assert pages[0]["items"][0]["answer"] == "Cevap [1]."


def test_thread_pages_keep_questions_of_the_same_time(client, db):
    ids = {add_question(db, OLD, f"Soru {n}?", "2026-12-01T10:00:00Z") for n in range(3)}
    url = f"/api/v1/conversations/{OLD}/questions"

    first = client.get(url, params={"limit": 2}).json()
    second = client.get(url, params={"limit": 2, "cursor": first["next_cursor"]}).json()

    found = [item["id"] for item in first["items"] + second["items"]]
    assert len(found) == 3
    assert set(found) == ids


def test_thread_with_an_invalid_cursor_gives_422(client):
    response = client.get(
        f"/api/v1/conversations/{OLD}/questions", params={"cursor": "not-a-cursor"}
    )

    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"


# ---------------------------------------------------------------- FR-07


@pytest.mark.parametrize(
    ("method", "path"),
    [("PATCH", ""), ("DELETE", ""), ("GET", "/questions")],
    ids=["rename", "delete", "thread"],
)
def test_conversation_of_another_student_is_not_found(client, db, method, path):
    body = {"json": {"title": "Ele geçirildi"}} if method == "PATCH" else {}

    response = client.request(method, f"/api/v1/conversations/{OTHER}{path}", **body)

    assert response.status_code == 404
    assert response.json()["code"] == "not_found"
    assert response.json()["detail"] == "Sohbet bulunamadı."
    [row] = db(f"SELECT title FROM conversations WHERE id = '{OTHER}'")
    assert row["title"] == "Başka"

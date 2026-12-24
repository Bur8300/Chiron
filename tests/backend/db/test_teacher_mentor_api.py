"""End-to-end DB, worker, API, and OpenAPI contract tests for #185 (WBS-5.4).

Covers:
- Teacher quiz draft creation (Bloom difficulty profiles, custom question count, teacher token
  billing under purpose="teacher_quiz" with course_id).
- Teacher draft preview (`TeacherQuizDraft` with `is_correct` & `citation`, including null
  citation after source deletion).
- Teacher draft question removal (renumbering, 5-question floor, locked after publish).
- Teacher quiz publishing to a class or selected assigned students (`QuizAssignmentSummary`),
  student quiz completion, teacher results (`QuizAssignmentResults`) strictly excluding
  student self-study quizzes and never mutating portal `grades`.
- Teacher summary creation (`purpose="teacher_summary"`), sharing with a class or selected
  students, teacher PDF download (including 409/503), and student visibility/download
  (`is_shared=True`) plus student selection of teacher-shared sources.
- Strict FR-07 & role isolation across teachers, subjects, unassigned students, students,
  and administrators.
"""

import os
import uuid
from datetime import UTC, datetime
from pathlib import Path

import jsonschema
import pytest
import yaml
from fastapi.testclient import TestClient

from app.ai.prompts.summary import STYLES
from app.ai.rag.retrieval import QUERY_INSTRUCTION
from app.db.models import User
from app.main import app
from app.services.auth.sessions import create_access_token
from app.services.storage import StorageError
from generation_fakes import (
    CLASS,
    COURSE,
    MONTHLY_LIMIT,
    OTHER_STUDENT,
    PRIMARY_MODEL,
    SOURCE_A,
    STUDENT,
    SUBJECT,
    TOPICS,
    as_json,
    chat_text,
    headers,
    run_job,
    seed,
    use_fake_gateway,
)

TEACHER = "00000000-0000-0000-0000-000000000020"
OTHER_TEACHER = "00000000-0000-0000-0000-000000000021"
ADMIN = "00000000-0000-0000-0000-000000000030"
UNASSIGNED_STUDENT = "00000000-0000-0000-0000-000000000012"
OTHER_CLASS = "00000000-0000-0000-0000-000000000009"
OTHER_SUBJECT = "00000000-0000-0000-0000-000000000091"
OTHER_COURSE = "00000000-0000-0000-0000-000000000092"
TEACHER_SOURCE = "00000000-0000-0000-0000-0000000000b1"
TEACHER_SOURCE_2 = "00000000-0000-0000-0000-0000000000b2"

PDF = b"%PDF-1.4 teacher-summary"
CONTRACT_PATH = Path(__file__).resolve().parents[3] / "contracts" / "openapi.yaml"


def _contract_validator(schema_name: str) -> jsonschema.Draft202012Validator:
    contract = yaml.safe_load(CONTRACT_PATH.read_text(encoding="utf-8"))
    schemas = contract["components"]["schemas"]
    schema = {**schemas[schema_name], "components": {"schemas": schemas}}
    return jsonschema.Draft202012Validator(schema)


def _auth(user_id: str, role: str) -> dict[str, str]:
    token = create_access_token(User(id=uuid.UUID(user_id), role=role))
    return {"Authorization": f"Bearer {token}"}


def _hard_questions(count: int = 6) -> dict:
    tiers = ["medium", "medium"] + ["hard"] * (count - 2)
    return {
        "questions": [
            {
                "text": f"Zor Soru {idx}: Kimyasal bağ enerjisi nasıl değişir?",
                "topic_ref": f"T{(idx % 2) + 1}",
                "passage_ref": f"P{(idx % 4) + 1}",
                "difficulty": tiers[idx - 1],
                "options": [
                    {"text": f"Doğru seçenek {idx}", "is_correct": True},
                    {"text": f"Çeldirici {idx}a", "is_correct": False},
                    {"text": f"Çeldirici {idx}b", "is_correct": False},
                    {"text": f"Çeldirici {idx}c", "is_correct": False},
                ],
            }
            for idx in range(1, count + 1)
        ]
    }


def _balanced_questions(count: int = 6) -> dict:
    tiers = ["easy", "easy", "medium", "medium", "hard", "hard"]
    return {
        "questions": [
            {
                "text": f"Dengeli Soru {idx}: Hangisi doğrudur?",
                "topic_ref": f"T{(idx % 2) + 1}",
                "passage_ref": f"P{(idx % 4) + 1}",
                "difficulty": tiers[(idx - 1) % len(tiers)],
                "options": [
                    {"text": f"Doğru {idx}", "is_correct": True},
                    {"text": f"Yanlış {idx}a", "is_correct": False},
                    {"text": f"Yanlış {idx}b", "is_correct": False},
                    {"text": f"Yanlış {idx}c", "is_correct": False},
                ],
            }
            for idx in range(1, count + 1)
        ]
    }


SUMMARY_REPLY = {
    "title": "Kimya Öğretmen Özeti",
    "overview": "Bu özet öğretmen tarafından paylaşılmıştır.",
    "sections": [
        {
            "heading": "Atomun Yapısı",
            "points": ["Proton sayısı atom numarasını belirler [P1]."],
            "key_terms": [{"term": "Atom numarası", "definition": "Çekirdekteki proton sayısı."}],
        }
    ],
    "review_questions": ["Proton ve nötron farkı nedir?"],
}


def seed_teacher_world(sql) -> None:
    seed(sql)
    sql(
        f"INSERT INTO subjects (id, name) VALUES ('{OTHER_SUBJECT}', 'Fizik')",
        "INSERT INTO classes (id, portal_class_id, name, grade_level, section) "
        f"VALUES ('{OTHER_CLASS}', '10-B', '10-B', 10, 'B')",
        "INSERT INTO courses (id, portal_course_id, name, subject_id, grade_level) "
        f"VALUES ('{OTHER_COURSE}', 'FIZ10', 'Fizik 10', '{OTHER_SUBJECT}', 10)",
        "INSERT INTO users (id, portal_id, role, first_name, last_name, subject_id) VALUES "
        f"('{TEACHER}', 'OGRT-1', 'teacher', 'Merve', 'Kaya', '{SUBJECT}'), "
        f"('{OTHER_TEACHER}', 'OGRT-2', 'teacher', 'Kerem', 'Yılmaz', '{OTHER_SUBJECT}')",
        "INSERT INTO users (id, portal_id, role, first_name, last_name) VALUES "
        f"('{ADMIN}', 'YON-1', 'administrator', 'Selin', 'Arslan')",
        "INSERT INTO users (id, portal_id, role, first_name, last_name, class_id) VALUES "
        f"('{UNASSIGNED_STUDENT}', 'OGR-1003', 'student', 'Deniz', 'Öztürk', '{OTHER_CLASS}')",
        f"UPDATE teaching_assignments SET teacher_id = '{TEACHER}' "
        f"WHERE course_id = '{COURSE}' AND class_id = '{CLASS}'",
        "INSERT INTO student_teachers (student_id, course_id, teacher_id) VALUES "
        f"('{STUDENT}', '{COURSE}', '{TEACHER}'), "
        f"('{OTHER_STUDENT}', '{COURSE}', '{TEACHER}')",
        "INSERT INTO sources (id, student_id, course_id, file_name, format, size_bytes, "
        f"storage_key, status) VALUES "
        f"('{TEACHER_SOURCE}', '{TEACHER}', '{COURSE}', 'ogretmen-not.pdf', 'pdf', 2000, "
        f"'key-{TEACHER_SOURCE}', 'ready'), "
        f"('{TEACHER_SOURCE_2}', '{TEACHER}', '{COURSE}', 'ogretmen-ek.pdf', 'pdf', 1500, "
        f"'key-{TEACHER_SOURCE_2}', 'ready')",
    )
    for pos, text in enumerate(
        [
            "Proton sayısı elementin kimliğini ve atom numarasını belirler.",
            "İyonik bağ elektron alışverişi ile güçlü elektrostatik çekim oluşturur.",
            "Kovalent bağ elektron ortaklaşması ile ametal atomları arasında kurulur.",
            "İzotop atomların kimyasal özellikleri benzer, fiziksel özellikleri farklıdır.",
        ],
        start=1,
    ):
        sql(
            "INSERT INTO passages (source_id, position, text, page) "
            f"VALUES ('{TEACHER_SOURCE}', {pos}, '{text}', {pos})"
        )


@pytest.fixture(autouse=True)
def storage(monkeypatch, tmp_path) -> Path:
    folder = tmp_path / "storage"
    monkeypatch.setenv("STORAGE_DIR", str(folder))
    return folder


@pytest.fixture
def pdf_tectonic(tmp_path, monkeypatch):
    folder = tmp_path / "bin"
    folder.mkdir()
    script = folder / "tectonic"
    script.write_text(
        "#!/bin/sh\nfor last; do :; done\n"
        'printf "%s" "%PDF-1.4 teacher-summary" > "${last%.tex}.pdf"\n',
        encoding="utf-8",
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ['PATH']}")


def _unit(index: int) -> list[float]:
    return [1.0 if i == index else 0.0 for i in range(1024)]


@pytest.fixture
def db(app_database, redis_url, sql, fake_llm):
    seed_teacher_world(sql)
    sql(f"UPDATE passages SET embedding = '{_unit(0)}' WHERE source_id = '{TEACHER_SOURCE}'")
    fake_llm.set_embedding(QUERY_INSTRUCTION + "Atomun Yapısı", _unit(0))
    return sql


@pytest.fixture
def client(db, fake_llm, monkeypatch, pdf_tectonic):
    use_fake_gateway(monkeypatch, fake_llm)
    monkeypatch.setenv("EVREN_API_KEY", "test")
    monkeypatch.setenv("EVREN_BASE_URL", fake_llm.base_url)
    with TestClient(app) as client:
        yield client


# ---------------------------------------------------------------- teacher quiz lifecycle


def test_teacher_quiz_draft_review_remove_publish_and_results_flow(client, db, fake_llm):
    teacher_headers = _auth(TEACHER, "teacher")
    fake_llm.reply(PRIMARY_MODEL, as_json(_hard_questions(6)))

    create_resp = client.post(
        f"/api/v1/teacher/courses/{COURSE}/quizzes",
        json={
            "source_ids": [TEACHER_SOURCE],
            "difficulty_profile": "hard",
            "question_count": 6,
        },
        headers=teacher_headers,
    )
    assert create_resp.status_code == 202, create_resp.text
    draft_summary = create_resp.json()
    _contract_validator("QuizSummary").validate(draft_summary)
    assert draft_summary["difficulty_profile"] == "hard"
    assert draft_summary["assignment_id"] is None

    # Preview before worker completes has empty questions.
    pending_preview = client.get(
        f"/api/v1/teacher/quizzes/{draft_summary['id']}", headers=teacher_headers
    )
    assert pending_preview.status_code == 200
    assert pending_preview.json()["questions"] == []
    # Publishing before ready returns 409 quiz_not_ready.
    premature = client.post(
        f"/api/v1/teacher/quizzes/{draft_summary['id']}/publish",
        json={"class_id": CLASS},
        headers=teacher_headers,
    )
    assert (premature.status_code, premature.json()["code"]) == (409, "quiz_not_ready")

    # Run worker job.
    run_job(draft_summary["job"]["id"])

    # Verify prompt & response_format & billing to teacher (NOT student).
    assert len(fake_llm.chat_requests()) == 1
    req = fake_llm.chat_requests()[0]
    assert req.body.get("response_format") == {"type": "json_object"}
    prompt = chat_text(req)
    assert "Target question count: 6" in prompt
    assert "Difficulty profile: hard" in prompt
    usage = db(
        f"SELECT student_id::text, purpose, course_id::text FROM token_usage "
        f"WHERE job_id = '{draft_summary['job']['id']}'"
    )
    assert len(usage) == 1
    assert (usage[0]["student_id"], usage[0]["purpose"], usage[0]["course_id"]) == (
        TEACHER,
        "teacher_quiz",
        COURSE,
    )

    # Preview ready draft: includes is_correct, difficulty, and citation.
    preview_resp = client.get(
        f"/api/v1/teacher/quizzes/{draft_summary['id']}", headers=teacher_headers
    )
    assert preview_resp.status_code == 200, preview_resp.text
    preview = preview_resp.json()
    _contract_validator("TeacherQuizDraft").validate(preview)
    assert len(preview["questions"]) == 6
    assert all(
        sum(1 for opt in q["options"] if opt["is_correct"]) == 1 for q in preview["questions"]
    )
    assert all(q["citation"] is not None for q in preview["questions"])
    assert set(preview["questions"][0]["citation"]["location"]) == {"page"}

    # Remove 1 unwanted question (6 -> 5).
    removed_id = preview["questions"][1]["id"]
    del_resp = client.delete(
        f"/api/v1/teacher/quizzes/{draft_summary['id']}/questions/{removed_id}",
        headers=teacher_headers,
    )
    assert del_resp.status_code == 204
    positions = [
        row[0]
        for row in db(
            f"SELECT position FROM quiz_questions WHERE quiz_id = '{draft_summary['id']}' "
            "ORDER BY position"
        )
    ]
    assert positions == [1, 2, 3, 4, 5]

    # Removing another question at the 5-question floor returns 409 quiz_not_editable.
    keep_id = preview["questions"][0]["id"]
    floor_resp = client.delete(
        f"/api/v1/teacher/quizzes/{draft_summary['id']}/questions/{keep_id}",
        headers=teacher_headers,
    )
    assert (floor_resp.status_code, floor_resp.json()["code"]) == (
        409,
        "quiz_not_editable",
    )

    # Publish to class 10-A.
    pub_resp = client.post(
        f"/api/v1/teacher/quizzes/{draft_summary['id']}/publish",
        json={
            "title": "Bağlar Değerlendirme",
            "class_id": CLASS,
            "due_at": "2030-01-15T20:00:00Z",
        },
        headers=teacher_headers,
    )
    assert pub_resp.status_code == 201, pub_resp.text
    assignment = pub_resp.json()
    _contract_validator("QuizAssignmentSummary").validate(assignment)
    assert assignment["quiz_id"] == draft_summary["id"]
    assert assignment["class_id"] == CLASS
    assert sorted(assignment["student_ids"]) == sorted([STUDENT, OTHER_STUDENT])
    assert assignment["title"] == "Bağlar Değerlendirme"

    # Second publish fails with 409 quiz_not_ready; removing a question fails with 409.
    dup_pub = client.post(
        f"/api/v1/teacher/quizzes/{draft_summary['id']}/publish",
        json={"class_id": CLASS},
        headers=teacher_headers,
    )
    assert (dup_pub.status_code, dup_pub.json()["code"]) == (409, "quiz_not_ready")
    post_pub_del = client.delete(
        f"/api/v1/teacher/quizzes/{draft_summary['id']}/questions/{keep_id}",
        headers=teacher_headers,
    )
    assert (post_pub_del.status_code, post_pub_del.json()["code"]) == (
        409,
        "quiz_not_editable",
    )

    # Teacher lists assignments.
    listed_resp = client.get("/api/v1/teacher/quiz-assignments", headers=teacher_headers)
    assert listed_resp.status_code == 200
    assert [item["id"] for item in listed_resp.json()] == [assignment["id"]]

    # Student 1 also creates a private self-study quiz in the same course -> must remain isolated.
    fake_llm.reply(PRIMARY_MODEL, as_json(_balanced_questions(6)))
    self_study = client.post(
        f"/api/v1/courses/{COURSE}/quizzes",
        json={"source_ids": [SOURCE_A]},
        headers=headers(STUDENT),
    ).json()
    run_job(self_study["job"]["id"])
    assert (
        client.post(
            f"/api/v1/quizzes/{self_study['id']}/submission",
            json={"answers": []},
            headers=headers(STUDENT),
        ).status_code
        == 200
    )
    # Teacher cannot preview the student's self-study quiz.
    assert (
        client.get(
            f"/api/v1/teacher/quizzes/{self_study['id']}", headers=teacher_headers
        ).status_code
        == 404
    )

    # Student 1 finds the assigned quiz in their course quiz list with assignment_id set.
    student_quizzes = client.get(
        f"/api/v1/courses/{COURSE}/quizzes", headers=headers(STUDENT)
    ).json()
    assigned_copy = next(q for q in student_quizzes if q["assignment_id"] == assignment["id"])
    assert assigned_copy["job"]["status"] == "done"
    assert assigned_copy["difficulty_profile"] == "hard"
    # The student sees the due date of the teacher. A self-study quiz has none.
    _contract_validator("QuizSummary").validate(assigned_copy)
    assert datetime.fromisoformat(assigned_copy["due_at"]) == datetime(2030, 1, 15, 20, tzinfo=UTC)
    own_copy = next(q for q in student_quizzes if q["id"] == self_study["id"])
    assert own_copy["due_at"] is None

    # Before submission, student sees 5 questions and NO is_correct field.
    s_quiz = client.get(f"/api/v1/quizzes/{assigned_copy['id']}", headers=headers(STUDENT)).json()
    assert len(s_quiz["questions"]) == 5
    assert all("is_correct" not in opt for q in s_quiz["questions"] for opt in q["options"])

    # Student 1 answers all 5 questions correctly -> 100.0 score.
    correct_rows = db(
        "SELECT q.id::text, o.id::text FROM quiz_questions q "
        "JOIN quiz_options o ON o.question_id = q.id "
        f"WHERE q.quiz_id = '{assigned_copy['id']}' AND o.is_correct"
    )
    submit_resp = client.post(
        f"/api/v1/quizzes/{assigned_copy['id']}/submission",
        json={"answers": [{"question_id": qid, "option_id": oid} for qid, oid in correct_rows]},
        headers=headers(STUDENT),
    )
    assert submit_resp.status_code == 200
    assert submit_resp.json()["score"] == 100

    # Assigned quiz submission does NOT touch portal `grades` table.
    assert db("SELECT count(*) FROM grades")[0][0] == 0

    # Teacher inspects assignment results: STUDENT submitted=True score=100, OTHER_STUDENT pending.
    results_resp = client.get(
        f"/api/v1/teacher/quiz-assignments/{assignment['id']}/results",
        headers=teacher_headers,
    )
    assert results_resp.status_code == 200, results_resp.text
    results = results_resp.json()
    _contract_validator("QuizAssignmentResults").validate(results)
    by_student = {entry["student"]["id"]: entry for entry in results["attempts"]}
    assert set(by_student) == {STUDENT, OTHER_STUDENT}
    assert by_student[STUDENT]["submitted"] is True
    assert by_student[STUDENT]["score"] == 100
    assert by_student[STUDENT]["submitted_at"] is not None
    assert by_student[OTHER_STUDENT]["submitted"] is False
    assert by_student[OTHER_STUDENT]["score"] is None
    assert by_student[OTHER_STUDENT]["submitted_at"] is None
    # FR-44 per-question and per-topic breakdowns reflect submitted assigned attempts.
    assert len(results["question_results"]) == 5
    assert [q["position"] for q in results["question_results"]] == [1, 2, 3, 4, 5]
    assert all(
        (q["correct"], q["total"], q["accuracy"]) == (1, 1, 100.0)
        for q in results["question_results"]
    )
    assert sum(t["total"] for t in results["topic_results"]) == 5
    assert sum(t["correct"] for t in results["topic_results"]) == 5
    assert all(t["accuracy"] == 100.0 for t in results["topic_results"])


def test_teacher_quiz_publish_to_selected_students_and_deleted_source_citation_null(
    client, db, fake_llm
):
    teacher_headers = _auth(TEACHER, "teacher")
    fake_llm.reply(PRIMARY_MODEL, as_json(_balanced_questions(5)))

    draft = client.post(
        f"/api/v1/teacher/courses/{COURSE}/quizzes",
        json={"source_ids": [TEACHER_SOURCE], "question_count": 5},
        headers=teacher_headers,
    ).json()
    run_job(draft["job"]["id"])

    # Publish ONLY to STUDENT (not OTHER_STUDENT).
    pub = client.post(
        f"/api/v1/teacher/quizzes/{draft['id']}/publish",
        json={"student_ids": [STUDENT]},
        headers=teacher_headers,
    )
    assert pub.status_code == 201, pub.text
    assert pub.json()["class_id"] is None
    assert pub.json()["student_ids"] == [STUDENT]
    assert (
        client.get(f"/api/v1/courses/{COURSE}/quizzes", headers=headers(OTHER_STUDENT)).json() == []
    )

    # Deleting the teacher source sets passage_id=NULL; draft preview keeps citation=null.
    db(f"DELETE FROM sources WHERE id = '{TEACHER_SOURCE}'")
    preview = client.get(f"/api/v1/teacher/quizzes/{draft['id']}", headers=teacher_headers)
    assert preview.status_code == 200
    body = preview.json()
    _contract_validator("TeacherQuizDraft").validate(body)
    assert all(q["citation"] is None for q in body["questions"])


# ---------------------------------------------------------------- teacher summaries & sharing


def test_teacher_summary_creation_sharing_pdf_and_student_access(client, db, fake_llm, monkeypatch):
    teacher_headers = _auth(TEACHER, "teacher")
    fake_llm.reply(PRIMARY_MODEL, as_json(SUMMARY_REPLY))

    create_resp = client.post(
        f"/api/v1/teacher/courses/{COURSE}/summaries",
        json={
            "source_ids": [TEACHER_SOURCE],
            "topic_ids": [TOPICS["atom"]],
            "style": "exam_prep",
            "custom_prompt": "Sadece temel tanımları vurgula.",
            "student_ids": [STUDENT],
        },
        headers=teacher_headers,
    )
    assert create_resp.status_code == 202, create_resp.text
    summary = create_resp.json()
    _contract_validator("Summary").validate(summary)
    assert summary["style"] == "exam_prep"
    assert summary["topic_ids"] == [TOPICS["atom"]]
    assert summary["custom_prompt"] == "Sadece temel tanımları vurgula."
    assert summary["is_shared"] is False

    # Teacher PDF before job done returns 409 summary_not_ready.
    not_ready = client.get(
        f"/api/v1/teacher/summaries/{summary['id']}/pdf", headers=teacher_headers
    )
    assert (not_ready.status_code, not_ready.json()["code"]) == (
        409,
        "summary_not_ready",
    )

    # Run summary job.
    run_job(summary["job"]["id"])

    # Verify teacher billing under purpose="teacher_summary" + course_id.
    usage = db(
        f"SELECT student_id::text, purpose, course_id::text FROM token_usage "
        f"WHERE job_id = '{summary['job']['id']}'"
    )
    assert len(usage) == 1
    assert (usage[0]["student_id"], usage[0]["purpose"], usage[0]["course_id"]) == (
        TEACHER,
        "teacher_summary",
        COURSE,
    )
    prompt = chat_text(fake_llm.chat_requests()[0])
    assert STYLES["exam_prep"] in prompt
    assert "Atomun Yapısı" in prompt
    assert "Sadece temel tanımları vurgula." in prompt

    # Teacher lists and downloads PDF.
    listed = client.get(f"/api/v1/teacher/courses/{COURSE}/summaries", headers=teacher_headers)
    assert listed.status_code == 200
    assert [s["id"] for s in listed.json()] == [summary["id"]]
    _contract_validator("Summary").validate(listed.json()[0])

    pdf_resp = client.get(f"/api/v1/teacher/summaries/{summary['id']}/pdf", headers=teacher_headers)
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content == PDF

    # Target student sees shared summary (is_shared=True) and can read & download PDF.
    student_list = client.get(
        f"/api/v1/courses/{COURSE}/summaries", headers=headers(STUDENT)
    ).json()
    assert len(student_list) == 1
    assert student_list[0]["id"] == summary["id"]
    assert student_list[0]["is_shared"] is True
    _contract_validator("Summary").validate(student_list[0])

    student_get = client.get(f"/api/v1/summaries/{summary['id']}", headers=headers(STUDENT))
    assert student_get.status_code == 200
    assert student_get.json()["is_shared"] is True

    student_pdf = client.get(f"/api/v1/summaries/{summary['id']}/pdf", headers=headers(STUDENT))
    assert student_pdf.status_code == 200
    assert student_pdf.content == PDF

    # Unshared student does NOT see or access it.
    assert (
        client.get(f"/api/v1/courses/{COURSE}/summaries", headers=headers(OTHER_STUDENT)).json()
        == []
    )
    assert (
        client.get(f"/api/v1/summaries/{summary['id']}", headers=headers(OTHER_STUDENT)).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/summaries/{summary['id']}/pdf", headers=headers(OTHER_STUDENT)
        ).status_code
        == 404
    )

    # Storage failure on teacher PDF returns 503 storage_unavailable.
    import app.api.teacher_mentor as teacher_mentor_module

    class BrokenStorage:
        async def read(self, _key: str) -> bytes:
            raise StorageError("disk error")

    monkeypatch.setattr(teacher_mentor_module, "get_storage", lambda: BrokenStorage())
    err_resp = client.get(f"/api/v1/teacher/summaries/{summary['id']}/pdf", headers=teacher_headers)
    assert (err_resp.status_code, err_resp.json()["code"]) == (
        503,
        "storage_unavailable",
    )


def test_student_can_create_quiz_from_teacher_shared_source(client, db, fake_llm):
    db(
        "INSERT INTO source_shares (source_id, course_id, shared_by, class_id) "
        f"VALUES ('{TEACHER_SOURCE}', '{COURSE}', '{TEACHER}', '{CLASS}')"
    )
    fake_llm.reply(PRIMARY_MODEL, as_json(_balanced_questions(5)))

    resp = client.post(
        f"/api/v1/courses/{COURSE}/quizzes",
        json={"source_ids": [TEACHER_SOURCE]},
        headers=headers(STUDENT),
    )
    assert resp.status_code == 202, resp.text
    run_job(resp.json()["job"]["id"])
    quiz = client.get(f"/api/v1/quizzes/{resp.json()['id']}", headers=headers(STUDENT)).json()
    assert len(quiz["questions"]) == 5


# ---------------------------------------------------------------- FR-07, role & validation checks


def test_teacher_mentor_enforces_roles_fr07_isolation_limits_and_validation(client, db, fake_llm):
    teacher_headers = _auth(TEACHER, "teacher")
    other_teacher_headers = _auth(OTHER_TEACHER, "teacher")
    admin_headers = _auth(ADMIN, "administrator")
    student_headers = headers(STUDENT)

    # 1. Non-teachers get 403 on teacher mentor endpoints.
    for hdrs in (student_headers, admin_headers):
        assert (
            client.post(
                f"/api/v1/teacher/courses/{COURSE}/quizzes",
                json={"source_ids": [TEACHER_SOURCE]},
                headers=hdrs,
            ).status_code
            == 403
        )
        assert client.get("/api/v1/teacher/quiz-assignments", headers=hdrs).status_code == 403
        assert (
            client.get(f"/api/v1/teacher/courses/{COURSE}/summaries", headers=hdrs).status_code
            == 403
        )

    # 2. Teacher cannot access a course outside their subject (403).
    assert (
        client.post(
            f"/api/v1/teacher/courses/{OTHER_COURSE}/quizzes",
            json={"source_ids": [TEACHER_SOURCE]},
            headers=teacher_headers,
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/teacher/courses/{OTHER_COURSE}/summaries", headers=teacher_headers
        ).status_code
        == 403
    )

    # 3. Teacher cannot use a student's private source (404 source_not_found).
    private_src = client.post(
        f"/api/v1/teacher/courses/{COURSE}/quizzes",
        json={"source_ids": [SOURCE_A]},
        headers=teacher_headers,
    )
    assert (private_src.status_code, private_src.json()["code"]) == (
        404,
        "source_not_found",
    )

    # 4. Target XOR validation (both or neither class_id/student_ids -> 422).
    for bad_body in (
        {"source_ids": [TEACHER_SOURCE]},
        {"source_ids": [TEACHER_SOURCE], "class_id": CLASS, "student_ids": [STUDENT]},
    ):
        assert (
            client.post(
                f"/api/v1/teacher/courses/{COURSE}/summaries",
                json=bad_body,
                headers=teacher_headers,
            ).status_code
            == 422
        )

    # 5. Unassigned student or unassigned class -> 403 forbidden.
    assert (
        client.post(
            f"/api/v1/teacher/courses/{COURSE}/summaries",
            json={"source_ids": [TEACHER_SOURCE], "student_ids": [UNASSIGNED_STUDENT]},
            headers=teacher_headers,
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/teacher/courses/{COURSE}/summaries",
            json={"source_ids": [TEACHER_SOURCE], "class_id": OTHER_CLASS},
            headers=teacher_headers,
        ).status_code
        == 403
    )

    # 6. Create & publish a teacher quiz, then check cross-teacher isolation (404).
    fake_llm.reply(PRIMARY_MODEL, as_json(_balanced_questions(5)))
    draft = client.post(
        f"/api/v1/teacher/courses/{COURSE}/quizzes",
        json={"source_ids": [TEACHER_SOURCE], "question_count": 5},
        headers=teacher_headers,
    ).json()
    run_job(draft["job"]["id"])

    assert (
        client.get(
            f"/api/v1/teacher/quizzes/{draft['id']}", headers=other_teacher_headers
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/teacher/quizzes/{draft['id']}/publish",
            json={"class_id": CLASS},
            headers=other_teacher_headers,
        ).status_code
        == 404
    )
    assignment_id = client.post(
        f"/api/v1/teacher/quizzes/{draft['id']}/publish",
        json={"class_id": CLASS},
        headers=teacher_headers,
    ).json()["id"]
    assert (
        client.get(
            f"/api/v1/teacher/quiz-assignments/{assignment_id}/results",
            headers=other_teacher_headers,
        ).status_code
        == 404
    )

    # 7. Teacher over monthly token limit receives 429 token_limit_reached.
    db(
        "INSERT INTO token_usage (student_id, purpose, provider, model, prompt_tokens, "
        f"completion_tokens) VALUES ('{TEACHER}', 'teacher_quiz', 'evren', 'test', "
        f"{MONTHLY_LIMIT}, 0)"
    )
    limit_resp = client.post(
        f"/api/v1/teacher/courses/{COURSE}/quizzes",
        json={"source_ids": [TEACHER_SOURCE]},
        headers=teacher_headers,
    )
    assert (limit_resp.status_code, limit_resp.json()["code"]) == (
        429,
        "token_limit_reached",
    )


def test_reassigned_student_loses_shared_summary_and_old_teacher_loses_quiz_results(
    client, db, fake_llm
):
    """FR-07 / access-privacy.md 6.2: moving a student to another teacher revokes both sides."""
    teacher_headers = _auth(TEACHER, "teacher")
    fake_llm.reply(PRIMARY_MODEL, as_json(SUMMARY_REPLY))
    summary = client.post(
        f"/api/v1/teacher/courses/{COURSE}/summaries",
        json={"source_ids": [TEACHER_SOURCE], "student_ids": [STUDENT]},
        headers=teacher_headers,
    ).json()
    run_job(summary["job"]["id"])

    fake_llm.reply(PRIMARY_MODEL, as_json(_balanced_questions(5)))
    draft = client.post(
        f"/api/v1/teacher/courses/{COURSE}/quizzes",
        json={"source_ids": [TEACHER_SOURCE], "question_count": 5},
        headers=teacher_headers,
    ).json()
    run_job(draft["job"]["id"])
    assignment_id = client.post(
        f"/api/v1/teacher/quizzes/{draft['id']}/publish",
        json={"student_ids": [STUDENT, OTHER_STUDENT]},
        headers=teacher_headers,
    ).json()["id"]

    # Before reassignment: STUDENT sees shared summary and TEACHER sees STUDENT in results.
    assert (
        client.get(f"/api/v1/summaries/{summary['id']}", headers=headers(STUDENT)).status_code
        == 200
    )
    before_results = client.get(
        f"/api/v1/teacher/quiz-assignments/{assignment_id}/results",
        headers=teacher_headers,
    ).json()
    assert {a["student"]["id"] for a in before_results["attempts"]} == {
        STUDENT,
        OTHER_STUDENT,
    }

    # Reassign STUDENT in this course to another teacher.
    db(
        f"UPDATE student_teachers SET teacher_id = '{OTHER_TEACHER}' "
        f"WHERE student_id = '{STUDENT}' AND course_id = '{COURSE}'"
    )

    # 1. Reassigned student loses list/get/PDF access to old teacher's shared summary.
    assert client.get(f"/api/v1/courses/{COURSE}/summaries", headers=headers(STUDENT)).json() == []
    assert (
        client.get(f"/api/v1/summaries/{summary['id']}", headers=headers(STUDENT)).status_code
        == 404
    )
    assert (
        client.get(f"/api/v1/summaries/{summary['id']}/pdf", headers=headers(STUDENT)).status_code
        == 404
    )

    # 2. Old teacher no longer sees the moved student in assignment list or results.
    after_list = client.get("/api/v1/teacher/quiz-assignments", headers=teacher_headers).json()
    assert after_list[0]["student_ids"] == [OTHER_STUDENT]
    after_results = client.get(
        f"/api/v1/teacher/quiz-assignments/{assignment_id}/results",
        headers=teacher_headers,
    ).json()
    assert [a["student"]["id"] for a in after_results["attempts"]] == [OTHER_STUDENT]
    assert after_results["assignment"]["student_ids"] == [OTHER_STUDENT]

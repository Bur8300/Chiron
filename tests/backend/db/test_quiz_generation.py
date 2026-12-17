"""Tests of the quiz job and the quiz endpoints (WBS-5.2, summary-quiz.md section 6: QUZ-01 to
QUZ-06).

These tests come before the code (test-first). WBS-5.4 builds the quiz job and the endpoints.
The tests use only the contract endpoints, the worker and the fake LLM provider (see
generation_fakes.py). The fake model answers with the JSON of summary-quiz.md, section 4.2.
The prompt gives the passages as `[P1]`, `[P2]`, ... and the topics as `[T1]`, `[T2]`, ...
(section 2, step 5 and section 4.2, step 1). The tests use the first indexes, so they do not
depend on the order of the prompt.

The strict `xfail` keeps CI green until WBS-5.4. Then remove `pytestmark`.
"""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from generation_fakes import (
    COURSE,
    MONTHLY_LIMIT,
    OTHER_STUDENT,
    PASSAGES,
    PRIMARY_MODEL,
    SOURCE_A,
    SOURCE_B,
    STUDENT,
    TOPICS,
    as_json,
    headers,
    run_job,
    seed,
    use_fake_gateway,
)

pytestmark = pytest.mark.xfail(strict=True, reason="WBS-5.4 builds the quiz job and endpoints")

PASSAGE_COUNT = sum(len(texts) for texts in PASSAGES.values())


def questions(count: int = 8, passage_ref: str | None = None, topic_ref: str | None = None):
    """`count` questions of the LLM. The first option is correct (the worker shuffles them)."""
    return {
        "questions": [
            {
                "text": f"Soru {n}: Atom ve bağlar hakkında hangisi doğrudur?",
                "topic_ref": topic_ref or f"T{n % 2 + 1}",
                "passage_ref": passage_ref or f"P{n % PASSAGE_COUNT + 1}",
                "options": [
                    {"text": f"Doğru cevap {n}", "is_correct": True},
                    {"text": f"Yanlış cevap {n}a", "is_correct": False},
                    {"text": f"Yanlış cevap {n}b", "is_correct": False},
                    {"text": f"Yanlış cevap {n}c", "is_correct": False},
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


def start_quiz(client, source_ids=(SOURCE_A, SOURCE_B)) -> dict:
    response = client.post(
        f"/api/v1/courses/{COURSE}/quizzes",
        json={"source_ids": list(source_ids)},
        headers=headers(),
    )
    assert response.status_code == 202, response.text
    body = response.json()
    assert (body["job"]["status"], body["submitted"]) == ("waiting", False)
    return body


def make_quiz(client, fake_llm, reply: dict | None = None) -> dict:
    """Start a quiz, and run its job with the reply of the fake model."""
    fake_llm.reply(PRIMARY_MODEL, as_json(reply or questions()))
    quiz = start_quiz(client)
    run_job(quiz["job"]["id"])
    return quiz


def get_quiz(client, quiz_id: str, student: str = STUDENT):
    return client.get(f"/api/v1/quizzes/{quiz_id}", headers=headers(student))


def correct_options(db, quiz_id: str) -> dict[str, str]:
    """Question ID -> ID of its correct option, from the database."""
    rows = db(
        "SELECT q.id::text, o.id::text FROM quiz_questions q "
        "JOIN quiz_options o ON o.question_id = q.id "
        f"WHERE q.quiz_id = '{quiz_id}' AND o.is_correct"
    )
    return dict(rows)


def wrong_option(db, question_id: str) -> str:
    return db(
        "SELECT id::text FROM quiz_options "
        f"WHERE question_id = '{question_id}' AND NOT is_correct LIMIT 1"
    )[0][0]


def submit(client, quiz_id: str, answers: dict[str, str]):
    body = {"answers": [{"question_id": q, "option_id": o} for q, o in answers.items()]}
    return client.post(f"/api/v1/quizzes/{quiz_id}/submission", json=body, headers=headers())


# ---------------------------------------------------------------- QUZ-01


def test_a_valid_quiz_is_saved(client, db, fake_llm):
    """QUZ-01 (FR-22): 8 questions, each with 4 options and 1 correct option, a topic of the
    course and a passage of the selected sources."""
    quiz = make_quiz(client, fake_llm)

    assert client.get(f"/api/v1/jobs/{quiz['job']['id']}", headers=headers()).json()["status"] == (
        "done"
    )
    rows = db(
        "SELECT q.id, count(o.id) AS options, count(o.id) FILTER (WHERE o.is_correct) AS correct, "
        "q.topic_id::text AS topic, p.source_id::text AS source FROM quiz_questions q "
        "JOIN quiz_options o ON o.question_id = q.id JOIN passages p ON p.id = q.passage_id "
        f"WHERE q.quiz_id = '{quiz['id']}' GROUP BY q.id, p.source_id"
    )
    assert len(rows) == 8
    for row in rows:
        assert (row["options"], row["correct"]) == (4, 1)
        assert row["topic"] in TOPICS.values()
        assert row["source"] in (SOURCE_A, SOURCE_B)
    body = get_quiz(client, quiz["id"]).json()
    assert len(body["questions"]) == 8
    assert all(len(q["options"]) == 4 for q in body["questions"])


# ---------------------------------------------------------------- QUZ-02


@pytest.mark.parametrize(
    "reply",
    [
        questions(count=3),
        questions(passage_ref="P99"),
        questions(topic_ref="T99"),
        {"questions": "not a list"},
    ],
    ids=["3-questions", "unknown-passage", "unknown-topic", "bad-json"],
)
def test_an_invalid_quiz_fails_the_job(client, db, fake_llm, reply):
    """QUZ-02 (FR-22, FR-25): fewer than 5 valid grounded questions. Nothing is saved."""
    fake_llm.reply(PRIMARY_MODEL, as_json(reply), as_json(reply))  # Also for a second try.
    quiz = start_quiz(client)

    run_job(quiz["job"]["id"])

    job = client.get(f"/api/v1/jobs/{quiz['job']['id']}", headers=headers()).json()
    assert (job["status"], job["error_code"]) == ("failed", "invalid_ai_output")
    assert job["error_message"]
    assert db(f"SELECT count(*) FROM quiz_questions WHERE quiz_id = '{quiz['id']}'")[0][0] == 0


# ---------------------------------------------------------------- QUZ-03


def test_the_answers_are_hidden_before_the_submission(client, fake_llm):
    """QUZ-03 (FR-23)."""
    quiz = make_quiz(client, fake_llm)

    body = get_quiz(client, quiz["id"]).json()

    # `score` and `result` are not required in the contract: absent or null.
    assert (body["submitted"], body.get("score"), body.get("result")) == (False, None, None)
    for question in body["questions"]:
        assert {"id", "text", "topic", "options"} <= question.keys()
        assert all(set(option) == {"id", "text"} for option in question["options"])


def test_questions_are_empty_until_the_job_is_done(client):
    """Contract `Quiz.questions`: empty until the job is `done`."""
    quiz = start_quiz(client)

    body = get_quiz(client, quiz["id"]).json()

    assert body["questions"] == []
    assert submit(client, quiz["id"], {}).json()["code"] == "quiz_not_ready"


# ---------------------------------------------------------------- QUZ-04


def test_submission_gives_the_score_the_correct_options_and_citations(client, db, fake_llm):
    """QUZ-04 (FR-23, FR-24): 6 of 8 correct is 75 percent."""
    quiz = make_quiz(client, fake_llm)
    correct = correct_options(db, quiz["id"])
    ids = sorted(correct)
    answers = {q: correct[q] for q in ids[:6]} | {q: wrong_option(db, q) for q in ids[6:]}

    response = submit(client, quiz["id"], answers)

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["score"] == 75
    by_id = {q["question_id"]: q for q in result["questions"]}
    assert set(by_id) == set(ids)
    for question_id, question in by_id.items():
        assert question["selected_option_id"] == answers[question_id]
        assert question["correct_option_id"] == correct[question_id]
        assert question["is_correct"] == (answers[question_id] == correct[question_id])
        assert question["citation"]["source_id"] in (SOURCE_A, SOURCE_B)
    scores = result["topic_scores"]
    assert sum(s["total"] for s in scores) == 8
    assert sum(s["correct"] for s in scores) == 6
    assert {s["topic"]["id"] for s in scores} <= set(TOPICS.values())


def test_an_unanswered_question_counts_as_wrong(client, db, fake_llm):
    """QUZ-04 (FR-23): 2 of 8 answered, both correct, is 25 percent."""
    quiz = make_quiz(client, fake_llm)
    correct = correct_options(db, quiz["id"])
    ids = sorted(correct)

    result = submit(client, quiz["id"], {q: correct[q] for q in ids[:2]}).json()

    assert result["score"] == 25
    unanswered = [q for q in result["questions"] if q["question_id"] in ids[2:]]
    assert len(unanswered) == 6
    for question in unanswered:
        assert (question["selected_option_id"], question["is_correct"]) == (None, False)
        assert question["correct_option_id"] == correct[question["question_id"]]
        assert question["citation"]


def test_a_quiz_is_submitted_only_one_time(client, db, fake_llm):
    """QUZ-04 (contract `submitQuiz`): the second submission gives 409."""
    quiz = make_quiz(client, fake_llm)
    assert submit(client, quiz["id"], {}).status_code == 200

    response = submit(client, quiz["id"], {})

    assert response.status_code == 409
    assert response.json()["code"] == "quiz_already_submitted"


def test_an_option_of_another_question_is_a_validation_error(client, db, fake_llm):
    """Contract `QuizSubmission`: an option that is not an option of the question gives 422."""
    quiz = make_quiz(client, fake_llm)
    first, second = sorted(correct_options(db, quiz["id"]))[:2]

    response = submit(client, quiz["id"], {first: wrong_option(db, second)})

    assert response.status_code == 422
    assert db(f"SELECT submitted_at FROM quizzes WHERE id = '{quiz['id']}'")[0][0] is None


# ---------------------------------------------------------------- QUZ-05


def test_a_submitted_quiz_shows_the_saved_result(client, db, fake_llm):
    """QUZ-05 (FR-24): reopening the quiz gives the same result."""
    quiz = make_quiz(client, fake_llm)
    correct = correct_options(db, quiz["id"])
    result = submit(client, quiz["id"], dict(list(correct.items())[:4])).json()

    body = get_quiz(client, quiz["id"]).json()

    assert (body["submitted"], body["score"]) == (True, result["score"])
    assert body["result"] == result


# ---------------------------------------------------------------- QUZ-06


def test_a_student_over_the_token_limit_cannot_start_a_quiz(client, db):
    """QUZ-06 (FR-37): the monthly limit is reached, so no job starts."""
    db(
        "INSERT INTO token_usage (student_id, purpose, provider, model, prompt_tokens, "
        f"completion_tokens) VALUES ('{STUDENT}', 'question', 'evren', 'test', {MONTHLY_LIMIT}, 0)"
    )

    response = client.post(
        f"/api/v1/courses/{COURSE}/quizzes", json={"source_ids": [SOURCE_A]}, headers=headers()
    )

    assert response.status_code == 429
    assert response.json()["code"] == "token_limit_reached"
    assert db("SELECT count(*) FROM jobs")[0][0] == 0


def test_a_quiz_of_another_student_is_not_found(client, fake_llm):
    """QUZ-06 (NFR-03), x-access `own`: the API does not tell which IDs exist (as getJob,
    access design 6.1). summary-quiz.md says 403; the contract and getJob use 404."""
    quiz = make_quiz(client, fake_llm)

    assert get_quiz(client, quiz["id"], OTHER_STUDENT).status_code == 404
    response = client.post(
        f"/api/v1/quizzes/{quiz['id']}/submission",
        json={"answers": []},
        headers=headers(OTHER_STUDENT),
    )
    assert response.status_code == 404

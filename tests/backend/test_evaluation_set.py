"""Checks of the evaluation set of WBS-10.2 (tests/evaluation/questions.yaml).

The evaluation itself calls EVREN and does not run in CI. These checks keep the file valid.
"""

import asyncio
import json
import sys
from pathlib import Path

import httpx
import pytest
import yaml

EVALUATION = Path(__file__).resolve().parents[1] / "evaluation"
sys.path.insert(0, str(EVALUATION))

from run_evaluation import (  # noqa: E402
    Evaluation,
    cited_pages,
    files_of,
    is_correct,
    summary_plan,
    totals,
)

SET = yaml.safe_load((EVALUATION / "questions.yaml").read_text(encoding="utf-8"))
SOURCES = {source["id"]: source for source in SET["sources"]}


def test_ids_are_unique() -> None:
    ids = [q["id"] for q in SET["questions"] + SET["off_topic"]]
    assert len(ids) == len(set(ids))


def test_the_set_has_about_50_questions_in_turkish_and_english() -> None:
    # Project Plan WBS-10.2: "about 50 Turkish/English questions with expected sources".
    languages = [q["lang"] for q in SET["questions"]]
    assert len(languages) >= 50
    assert set(languages) == {"tr", "en"}


def test_each_question_has_a_known_source_and_pages_in_the_file() -> None:
    for question in SET["questions"]:
        source = SOURCES[question["source"]]
        assert question["pages"], question["id"]
        assert all(1 <= page <= source["pages"] for page in question["pages"]), question["id"]
        assert question["question"].strip() and question["answer"].strip(), question["id"]


def test_the_parts_of_a_split_source_cover_every_page_once() -> None:
    for source in SOURCES.values():
        parts = source.get("parts", [[1, source["pages"]]])
        pages = [page for first, last in parts for page in range(first, last + 1)]
        assert pages == list(range(1, source["pages"] + 1)), source["id"]


def test_off_topic_questions_have_no_source() -> None:
    assert len(SET["off_topic"]) >= 5
    for question in SET["off_topic"]:
        assert "source" not in question and "pages" not in question, question["id"]


# ---------------------------------------------------------------- the scores of run_evaluation.py


def cite(file_name: str, page: int) -> dict:
    return {"source_file_name": file_name, "location": {"type": "page", "page": page}}


def test_a_citation_in_a_part_has_the_page_of_the_whole_book() -> None:
    # The second part of Tarih 9 starts at page 66, so its page 23 is page 88 of the book.
    assert files_of(SOURCES["tarih9"])[1] == ("tarih9-2.pdf", 66, 161)
    assert cited_pages([cite("tarih9-2.pdf", 23)], SET["sources"]) == {("tarih9", 88)}


def test_an_answer_is_correct_when_one_citation_is_on_an_expected_page() -> None:
    question = {"source": "tarih9", "pages": [88]}
    right, wrong = cite("tarih9-2.pdf", 23), cite("tarih9-1.pdf", 23)
    assert is_correct(question, [wrong, right], SET["sources"])
    assert not is_correct(question, [wrong], SET["sources"])
    # The same page number of another book is not correct.
    assert not is_correct(question, [cite("tde9.pdf", 88)], SET["sources"])
    assert not is_correct(question, [], SET["sources"])


def test_the_report_counts_questions_without_an_answer_as_not_correct() -> None:
    questions = [
        {"id": "A", "status": "answered", "correct": True, "first_text": 20.0},
        {"id": "B", "status": "answered", "correct": False, "first_text": 20.1},
        {"id": "C", "status": "no_answer", "correct": False},
        {"id": "D", "status": "error", "correct": False, "retried": True},
    ]
    off_topic = [{"id": "X", "status": "no_answer"}, {"id": "Y", "status": "answered"}]
    summaries = [{"id": "S1", "status": "done"}, {"id": "S2", "status": "failed"}]
    assert totals(questions, off_topic, summaries) == {
        "correct_of_all": (1, 4),
        "correct_of_answers": (1, 2),
        "first_text_in_20_seconds": (1, 2),
        "off_topic_refused": (1, 2),
        "summaries_compiled": (1, 2),
        "ai_unavailable_retries": (1, 6),
    }


# ---------------------------------------------------------------- the run


UNAVAILABLE = [("error", {"status": 503, "code": "ai_unavailable"})]
INTERNAL = [("error", {"status": 500, "code": "internal_error"})]
CITED = [
    ("answer.delta", {"text": "Herodot [1]."}),
    (
        "answer.done",
        {"has_answer": True, "answer": "Herodot [1].", "citations": [cite("tarih9-2.pdf", 23)]},
    ),
]


class FakeRun(Evaluation):
    """The real question and retry code. The sources are ready and there are no summaries."""

    async def upload(self) -> dict[str, str]:
        return {}


def run(results: Path, replies: list, count: int = 1) -> tuple[Evaluation, list[str]]:
    """Run `count` questions. The replies come in order. Gives the questions that were sent."""
    asked: list[str] = []

    def reply(request: httpx.Request) -> httpx.Response:
        asked.append(json.loads(request.content)["question"])
        answer = replies.pop(0)
        if isinstance(answer, int):
            return httpx.Response(answer, json={"code": "token_limit_reached"})
        events = "".join(f"event: {n}\ndata: {json.dumps(b)}\n\n" for n, b in answer)
        return httpx.Response(200, text=events)

    questions = [
        {"id": f"Q{n}", "question": f"Soru {n}", "source": "tarih9", "pages": [88]}
        for n in range(count)
    ]
    data = {"sources": SET["sources"], "questions": questions, "off_topic": []}

    async def start() -> Evaluation:
        transport = httpx.MockTransport(reply)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            evaluation = FakeRun(client, "course", data, results)
            await evaluation.run(None)
            return evaluation

    return asyncio.run(start()), asked


def test_a_cited_answer_is_saved_with_the_time_of_its_first_text(tmp_path) -> None:
    evaluation, _ = run(tmp_path, [CITED])
    row = evaluation.saved["questions"]["Q0"]
    assert (row["status"], row["correct"], row["retried"]) == ("answered", True, False)
    assert 0 <= row["first_text"] <= row["seconds"] + 0.1


def test_ai_unavailable_gets_one_more_try_after_the_other_questions(tmp_path) -> None:
    evaluation, asked = run(tmp_path, [UNAVAILABLE, CITED, UNAVAILABLE], count=2)
    assert asked == ["Soru 0", "Soru 1", "Soru 0"]
    row = evaluation.saved["questions"]["Q0"]
    assert (row["status"], row["retried"]) == ("error", True)
    # A new start does not try a third time: more tries would give a better score.
    assert run(tmp_path, [], count=2)[1] == []


def test_another_error_is_a_result_and_is_not_repeated(tmp_path) -> None:
    assert run(tmp_path, [INTERNAL])[1] == ["Soru 0"]
    assert run(tmp_path, [])[1] == []


def test_a_refused_request_stops_the_run_and_is_not_a_wrong_answer(tmp_path) -> None:
    with pytest.raises(RuntimeError, match="429.*token_limit_reached"):
        run(tmp_path, [429])
    assert run(tmp_path, [CITED])[1] == ["Soru 0"]


def test_each_file_has_two_summaries_in_each_style() -> None:
    # With 15 summaries, one failure is 93.3% and fails NFR-21. With 30, one failure is 96.7%.
    names = [name for source in SET["sources"] for name, *_ in files_of(source)]
    plan = summary_plan({name: f"id-{name}" for name in names})
    assert len(plan) == 30
    assert plan["tde9-detailed"] == plan["tde9-detailed-2"] == ("id-tde9.pdf", "detailed")

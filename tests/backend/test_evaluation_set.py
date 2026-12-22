"""Checks of the evaluation set of WBS-10.2 (tests/evaluation/questions.yaml).

The evaluation itself calls EVREN and does not run in CI. These checks keep the file valid.
"""

import sys
from pathlib import Path

import yaml

EVALUATION = Path(__file__).resolve().parents[1] / "evaluation"
sys.path.insert(0, str(EVALUATION))

from run_evaluation import cited_pages, files_of, is_correct, totals  # noqa: E402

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
        {"id": "A", "status": "answered", "correct": True},
        {"id": "B", "status": "answered", "correct": False},
        {"id": "C", "status": "no_answer", "correct": False},
        {"id": "D", "status": "error", "correct": False},
    ]
    off_topic = [{"id": "X", "status": "no_answer"}, {"id": "Y", "status": "answered"}]
    summaries = [{"id": "S1", "status": "done"}, {"id": "S2", "status": "failed"}]
    assert totals(questions, off_topic, summaries) == {
        "correct_of_all": (1, 4),
        "correct_of_answers": (1, 2),
        "off_topic_refused": (1, 2),
        "summaries_compiled": (1, 2),
    }

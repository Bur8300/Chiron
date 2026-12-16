"""Checks of the evaluation set of WBS-10.2 (tests/evaluation/questions.yaml).

The evaluation itself calls EVREN and does not run in CI. These checks keep the file valid.
"""

from pathlib import Path

import yaml

SET = yaml.safe_load(
    (Path(__file__).resolve().parents[1] / "evaluation" / "questions.yaml").read_text(
        encoding="utf-8"
    )
)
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

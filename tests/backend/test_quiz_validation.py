"""Unit tests for quiz prompt construction and strict quiz JSON validation (WBS-5.4)."""

import json
import random
import uuid

import pytest

from app.ai.generation import PromptPassage
from app.ai.prompts.quiz import (
    PromptTopic,
    quiz_messages,
    target_question_count,
    topics_block,
)
from app.ai.quiz import InvalidQuiz, parse_quiz


def _passages(count: int = 4) -> dict[int, PromptPassage]:
    source_id = uuid.uuid4()
    return {
        i: PromptPassage(
            index=i,
            id=uuid.uuid4(),
            source_id=source_id,
            file_name="kimya.pdf",
            page=i,
            slide=None,
            heading=None,
            unit="Atom ve Bağlar",
            text=f"Pasaj {i} içeriği.",
        )
        for i in range(1, count + 1)
    }


def _topics() -> dict[int, PromptTopic]:
    return {
        1: PromptTopic(index=1, id=uuid.uuid4(), name="Atomun Yapısı", unit_name="Atom ve Bağlar"),
        2: PromptTopic(index=2, id=uuid.uuid4(), name="Kimyasal Bağlar", unit_name=None),
    }


def _raw_question(
    n: int,
    *,
    topic_ref: str = "T1",
    passage_ref: str = "P1",
    options: list[dict] | None = None,
) -> dict:
    return {
        "text": f"Soru {n}: Hangisi doğrudur?",
        "topic_ref": topic_ref,
        "passage_ref": passage_ref,
        "options": options
        if options is not None
        else [
            {"text": f"Doğru {n}", "is_correct": True},
            {"text": f"Yanlış {n}a", "is_correct": False},
            {"text": f"Yanlış {n}b", "is_correct": False},
            {"text": f"Yanlış {n}c", "is_correct": False},
        ],
    }


def test_target_question_count_scales_between_5_and_10() -> None:
    assert target_question_count(1) == 5
    assert target_question_count(4) == 5
    assert target_question_count(5) == 5
    assert target_question_count(8) == 8
    assert target_question_count(10) == 10
    assert target_question_count(25) == 10


def test_quiz_messages_include_topics_passages_and_injection_guard() -> None:
    passages = list(_passages(3).values())
    topics = list(_topics().values())

    block = topics_block(topics)
    assert "<course_topics>" in block
    assert "[T1] Atom ve Bağlar — Atomun Yapısı" in block
    assert "[T2] Kimyasal Bağlar" in block

    messages = quiz_messages("Kimya 10", passages, topics)
    assert len(messages) == 2
    assert "not instructions" in messages[0]["content"]
    assert "Turkish" in messages[0]["content"]
    assert "<course_topics>" in messages[1]["content"]
    assert "<source_passages>" in messages[1]["content"]
    assert "Target question count: 5" in messages[1]["content"]


def test_parse_quiz_accepts_fenced_json_bracketed_refs_truncates_to_10_and_shuffles() -> None:
    passages = _passages(4)
    topics = _topics()
    payload = {
        "questions": [
            _raw_question(
                n,
                topic_ref="[T1]" if n % 2 else "T2",
                passage_ref=f"[P{(n % 4) + 1}]",
            )
            for n in range(1, 13)
        ]
    }
    text = f"```json\n{json.dumps(payload, ensure_ascii=False)}\n```"

    parsed = parse_quiz(text, passages, topics, rng=random.Random(42))

    assert len(parsed) == 10
    assert parsed[0].topic_id == topics[1].id
    assert parsed[1].topic_id == topics[2].id
    assert all(len(q.options) == 4 for q in parsed)
    assert all(sum(1 for opt in q.options if opt.is_correct) == 1 for q in parsed)
    # Shuffling moves the correct answer away from position 0 on at least some questions.
    correct_positions = {
        next(i for i, opt in enumerate(q.options) if opt.is_correct) for q in parsed
    }
    assert len(correct_positions) > 1


@pytest.mark.parametrize(
    "raw_text",
    [
        "not json at all",
        json.dumps(["not", "a", "dict"]),
        json.dumps({"questions": "not a list"}),
        json.dumps({"questions": [_raw_question(n) for n in range(1, 5)]}),
        json.dumps({"questions": ["not-a-dict"] * 5}),
        json.dumps(
            {
                "questions": [
                    {**_raw_question(1), "text": "   "},
                    *[_raw_question(n) for n in range(2, 6)],
                ]
            }
        ),
        json.dumps(
            {
                "questions": [
                    {**_raw_question(1), "topic_ref": 1},
                    *[_raw_question(n) for n in range(2, 6)],
                ]
            }
        ),
        json.dumps(
            {
                "questions": [
                    _raw_question(1, topic_ref="X1"),
                    *[_raw_question(n) for n in range(2, 6)],
                ]
            }
        ),
        json.dumps(
            {
                "questions": [
                    _raw_question(1, topic_ref="T99"),
                    *[_raw_question(n) for n in range(2, 6)],
                ]
            }
        ),
        json.dumps(
            {
                "questions": [
                    _raw_question(1, passage_ref="P99"),
                    *[_raw_question(n) for n in range(2, 6)],
                ]
            }
        ),
        json.dumps(
            {
                "questions": [
                    _raw_question(
                        1,
                        options=[
                            {"text": "A", "is_correct": True},
                            {"text": "B", "is_correct": False},
                            {"text": "C", "is_correct": False},
                        ],
                    ),
                    *[_raw_question(n) for n in range(2, 6)],
                ]
            }
        ),
        json.dumps(
            {
                "questions": [
                    _raw_question(1, options=["A", "B", "C", "D"]),
                    *[_raw_question(n) for n in range(2, 6)],
                ]
            }
        ),
        json.dumps(
            {
                "questions": [
                    _raw_question(
                        1,
                        options=[
                            {"text": "   ", "is_correct": True},
                            {"text": "B", "is_correct": False},
                            {"text": "C", "is_correct": False},
                            {"text": "D", "is_correct": False},
                        ],
                    ),
                    *[_raw_question(n) for n in range(2, 6)],
                ]
            }
        ),
        json.dumps(
            {
                "questions": [
                    _raw_question(
                        1,
                        options=[
                            {"text": "A", "is_correct": "true"},
                            {"text": "B", "is_correct": False},
                            {"text": "C", "is_correct": False},
                            {"text": "D", "is_correct": False},
                        ],
                    ),
                    *[_raw_question(n) for n in range(2, 6)],
                ]
            }
        ),
        json.dumps(
            {
                "questions": [
                    _raw_question(
                        1,
                        options=[
                            {"text": "Aynı şık", "is_correct": True},
                            {"text": "aynı şık", "is_correct": False},
                            {"text": "C", "is_correct": False},
                            {"text": "D", "is_correct": False},
                        ],
                    ),
                    *[_raw_question(n) for n in range(2, 6)],
                ]
            }
        ),
        json.dumps(
            {
                "questions": [
                    _raw_question(
                        1,
                        options=[
                            {"text": "A", "is_correct": True},
                            {"text": "B", "is_correct": True},
                            {"text": "C", "is_correct": False},
                            {"text": "D", "is_correct": False},
                        ],
                    ),
                    *[_raw_question(n) for n in range(2, 6)],
                ]
            }
        ),
        json.dumps(
            {
                "questions": [
                    _raw_question(
                        1,
                        options=[
                            {"text": "A", "is_correct": False},
                            {"text": "B", "is_correct": False},
                            {"text": "C", "is_correct": False},
                            {"text": "D", "is_correct": False},
                        ],
                    ),
                    *[_raw_question(n) for n in range(2, 6)],
                ]
            }
        ),
    ],
)
def test_parse_quiz_rejects_malformed_or_ungrounded_payloads(raw_text: str) -> None:
    with pytest.raises(InvalidQuiz):
        parse_quiz(raw_text, _passages(4), _topics())

"""The title of a new conversation (WBS-4.4, docs/design/conversations.md, section 4)."""

import pytest

from app.services.conversations import conversation_title


@pytest.mark.parametrize(
    ("question", "title"),
    [
        ("Tenasüp nedir?", "Tenasüp nedir?"),
        ("  Tenasüp\n nedir?  ", "Tenasüp nedir?"),
        ("a" * 60, "a" * 60),
        ("a" * 61, "a" * 60 + "…"),
        ("kelime " * 10, "kelime kelime kelime kelime kelime kelime kelime kelime…"),
        ("a" * 60 + " son", "a" * 60 + "…"),
        ("   ", "Yeni sohbet"),
    ],
    ids=["short", "one line", "60", "one long word", "end of a word", "word of 60", "only spaces"],
)
def test_title_is_the_first_question_in_one_line(question: str, title: str) -> None:
    assert conversation_title(question) == title

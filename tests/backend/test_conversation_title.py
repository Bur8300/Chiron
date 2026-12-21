"""The title of a new conversation (WBS-4.4, docs/design/conversations.md, section 4)."""

import pytest

from app.services.conversations import conversation_title


@pytest.mark.parametrize(
    ("question", "title"),
    [
        ("Tenasüp nedir?", "Tenasüp nedir?"),
        ("  Tenasüp\n nedir?  ", "Tenasüp nedir?"),
        ("a" * 120, "a" * 120),
        ("a" * 121, "a" * 119 + "…"),
        ("kelime " * 20, " ".join(["kelime"] * 17) + "…"),
        ("a" * 119 + " son", "a" * 119 + "…"),
        ("   ", "Yeni sohbet"),
    ],
    ids=["short", "one line", "120", "one long word", "word end", "word of 119", "only spaces"],
)
def test_title_is_the_first_question_in_one_line(question: str, title: str) -> None:
    assert conversation_title(question) == title
    assert len(title) <= 120  # The limit of a renamed title, so the student can save it again.

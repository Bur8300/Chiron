"""Text cleaning, paragraphs and passages (WBS-4.3, docs/design/sources.md section 3)."""

import pytest

from app.ai.rag.passages import (
    MAX_TOKENS,
    PassageDraft,
    clean_text,
    count_tokens,
    make_passages,
    split_paragraphs,
)

LONG_LINE = "x" * 80


def test_clean_text_turkish_letters():
    assert clean_text("İ̇stanbul ka­lem") == "İstanbul kalem"


def test_clean_text_uses_nfc():
    assert clean_text("ş") == "ş"


def test_clean_text_joins_word_split_at_line_end():
    assert clean_text("bil-\ngi") == "bilgi"


def test_clean_text_keeps_hyphen_before_uppercase():
    assert clean_text("Türk-\nİslam") == "Türk-\nİslam"


def test_clean_text_removes_nul_and_control_characters():
    assert clean_text("a\x00b\x07c\nd") == "abc\nd"


def test_clean_text_collapses_spaces_and_keeps_line_ends():
    assert clean_text("a  \t b\n c") == "a b\nc"


def test_split_paragraphs_at_empty_line():
    assert split_paragraphs("Bir.\n\nİki") == ["Bir.", "İki"]


def test_split_paragraphs_at_short_line_with_sentence_end():
    text = f"{LONG_LINE}\n{LONG_LINE}\nKısa son.\n{LONG_LINE}\n{LONG_LINE}"
    assert split_paragraphs(text) == [
        f"{LONG_LINE} {LONG_LINE} Kısa son.",
        f"{LONG_LINE} {LONG_LINE}",
    ]


def test_full_line_with_period_does_not_end_paragraph():
    full = "y" * 79 + "."
    text = f"{LONG_LINE}\n{full}\n{LONG_LINE}"
    assert split_paragraphs(text) == [f"{LONG_LINE} {full} {LONG_LINE}"]


@pytest.mark.parametrize("end", [".", "!", "?", "…", ":"])
def test_each_sentence_end_closes_a_short_line(end):
    text = f"{LONG_LINE}\nSon{end}\n{LONG_LINE}"
    assert split_paragraphs(text) == [f"{LONG_LINE} Son{end}", LONG_LINE]


def test_count_tokens_divides_characters_by_2_7():
    assert count_tokens("a" * 27) == pytest.approx(10.0)


def test_long_paragraph_split_at_sentence_end():
    sentence = "Bu bir cümledir " + "kelime " * 83 + "son."  # about 600 characters
    paragraph = " ".join([sentence] * 3)
    passages = make_passages([(1, paragraph)])
    assert len(passages) > 1
    assert all(count_tokens(p.text) <= MAX_TOKENS for p in passages)
    assert all(p.text.endswith(".") for p in passages)
    assert " ".join(p.text for p in passages) == paragraph


def test_sentence_over_limit_split_at_space():
    sentence = " ".join(["kelime"] * 500)  # 3,499 characters, no sentence end
    passages = make_passages([(1, sentence)])
    assert len(passages) > 1
    assert all(count_tokens(p.text) <= MAX_TOKENS for p in passages)
    assert " ".join(p.text for p in passages) == sentence


def test_word_over_limit_is_cut():
    word = "a" * 3000  # for example a long URL or a broken text layer
    passages = make_passages([(1, word)])
    assert all(count_tokens(p.text) <= MAX_TOKENS for p in passages)
    assert "".join(p.text for p in passages) == word


def test_text_without_a_letter_is_dropped():
    passages = make_passages([(1, "2.\n\n45\n\nGerçek metin.")])
    assert [p.text for p in passages] == ["Gerçek metin."]


def test_is_short_under_20_tokens():
    short = "a" * 53  # 19.6 tokens
    exact = "b" * 54  # 20.0 tokens
    passages = make_passages([(1, f"{short}\n\n{exact}")])
    assert [(p.text, p.is_short) for p in passages] == [(short, True), (exact, False)]


def test_passages_keep_page_and_order():
    passages = make_passages([(1, "Birinci sayfa."), (2, "İkinci sayfa.")])
    assert passages == [
        PassageDraft(text="Birinci sayfa.", page=1, is_short=True),
        PassageDraft(text="İkinci sayfa.", page=2, is_short=True),
    ]


def test_no_passage_mixes_two_pages():
    # The first page ends in the middle of a sentence. The passage still stops there.
    passages = make_passages([(1, "Cümle burada"), (2, "devam eder.")])
    assert [(p.page, p.text) for p in passages] == [(1, "Cümle burada"), (2, "devam eder.")]

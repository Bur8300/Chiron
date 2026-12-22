"""Selection of the pages for OCR and the merge of the OCR text (#188, ocr.md sections 5.1, 5.2)."""

import pytest

from app.ai.rag.ocr import merge_pages, select_pages

TEXT = "Kuvvet, bir cismin hareket durumunu değiştiren etkidir. Birimi newtondur. " * 3


def test_a_page_with_2_percent_math_symbols_is_selected():
    formula = TEXT + "F = m × a , a = v ÷ t , x + y = z , p < q > r"  # 8 Sm characters, > 2%

    assert select_pages([(1, TEXT), (2, formula)], []) == [2]


def test_a_page_of_normal_text_is_not_selected():
    assert select_pages([(1, TEXT)], []) == []


@pytest.mark.parametrize(
    "junk",
    ["mA mB 180+=+= c__ _ _ii i iW WWX", "AB DC 66@@", "mBAC jjjj%%%%", "c____"],
)
def test_a_symbol_font_run_is_selected(junk):
    assert select_pages([(1, TEXT + junk)], []) == [1]


@pytest.mark.parametrize(
    "line",
    [
        "1. Kuvvet ........................ 12",
        "------------",
        "============",
        "10 000 2000 1000",
        "Sanay/i.loclTRKs/i.loclTRK",
    ],
)
def test_toc_dots_table_lines_numbers_and_glyph_names_are_not_selected(line):
    # A page of a book has more text than TEXT. On a short page, 12 "=" are over 2% alone.
    page = TEXT * 4 + "\n" + line

    assert select_pages([(1, page)], []) == []


def test_a_skipped_page_is_selected_in_page_order():
    formula = TEXT + "x = y + z = w × 2 , p < q > r ÷ s"

    assert select_pages([(1, TEXT), (3, formula)], [2]) == [2, 3]


def test_merge_replaces_and_inserts_in_page_order():
    merged = merge_pages([(1, "a"), (3, "c")], {2: "B", 3: "C"})

    assert merged == [(1, "a"), (2, "B"), (3, "C")]

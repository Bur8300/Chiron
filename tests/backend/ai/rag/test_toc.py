"""Table of contents of a long PDF (WBS-4.3, rag.md section 4)."""

from app.ai.rag.pdf import parse_pdf
from app.ai.rag.toc import TocEntry, find_toc, page_range
from pdf_factory import make_pdf

FILLER = "Bu sayfada ders metni vardır ve öğrenci bunu okur. " * 2


def book(pages: int, special: dict[int, str] | None = None, outline=None) -> bytes:
    texts = [FILLER] * pages
    for number, text in (special or {}).items():
        texts[number - 1] = f"{text}\n{FILLER}"
    return make_pdf(texts, outline=outline)


def toc_of(data: bytes) -> list[TocEntry]:
    return find_toc(parse_pdf(data, None))


def test_pdf_with_50_pages_has_no_toc():
    outline = [("Ünite 1", 1, 3), ("Ünite 2", 1, 30)]
    assert toc_of(book(50, outline=outline)) == []


def test_outline_with_levels():
    outline = [("Ünite 1", 1, 3), ("Bölüm 1.1", 2, 5), ("Ünite 2", 1, 30)]
    assert toc_of(book(60, outline=outline)) == [
        TocEntry(level=1, title="Ünite 1", page=3),
        TocEntry(level=2, title="Bölüm 1.1", page=5),
        TocEntry(level=1, title="Ünite 2", page=30),
    ]


def test_contents_page_with_offset_of_printed_numbers():
    contents = "İçindekiler\n1. Ünite Kuvvet ..... 5\n1.1 Hareket ..... 7\n2. Ünite Enerji ..... 20"
    data = book(
        60,
        {2: contents, 9: "1. ÜNİTE KUVVET", 11: "1.1 HAREKET", 24: "2. ÜNİTE ENERJİ"},
    )
    assert toc_of(data) == [
        TocEntry(level=1, title="1. Ünite Kuvvet", page=9),
        TocEntry(level=2, title="1.1 Hareket", page=11),
        TocEntry(level=1, title="2. Ünite Enerji", page=24),
    ]


def test_titles_lose_their_dot_leaders():
    # Real MEB books: leaders that pypdf reads as dots with a space or as unknown glyphs.
    contents = (
        "İçindekiler\nKitabın Tanıtımı . . . . . . . . 9\n"
        "Ölçme ve Değerlendirme ���� 30\nKuvvet (Giriş) ..... 40"
    )
    parsed = parse_pdf(book(60), None)
    parsed.pages[1] = (2, contents)  # The test PDF font cannot write U+FFFD.
    assert [entry.title for entry in find_toc(parsed)] == [
        "Kitabın Tanıtımı",
        "Ölçme ve Değerlendirme",
        "Kuvvet (Giriş)",
    ]


def test_contents_page_after_page_20_is_not_used():
    contents = "İçindekiler\n1. Ünite Kuvvet ..... 25"
    assert toc_of(book(60, {21: contents, 25: "1. ÜNİTE KUVVET"})) == []


def test_outline_with_one_entry_uses_the_contents_page():
    contents = "Contents\nUnit One ..... 10\nUnit Two ..... 30"
    data = book(60, {3: contents, 10: "UNIT ONE", 30: "UNIT TWO"}, outline=[("Kapak", 1, 1)])
    assert [entry.page for entry in toc_of(data)] == [10, 30]


def test_entry_after_the_last_page_is_dropped():
    contents = "İçindekiler\n1. Ünite Kuvvet ..... 5\n2. Ünite Enerji ..... 900"
    data = book(60, {2: contents, 5: "1. ÜNİTE KUVVET"})
    assert [entry.title for entry in toc_of(data)] == ["1. Ünite Kuvvet"]


def test_no_toc_found():
    assert toc_of(book(60)) == []


ENTRIES = [
    TocEntry(level=1, title="Ünite 1", page=3),
    TocEntry(level=2, title="Bölüm 1.1", page=5),
    TocEntry(level=2, title="Bölüm 1.2", page=5),
    TocEntry(level=1, title="Ünite 2", page=30),
]


def test_page_range_ends_before_next_entry_of_same_or_higher_level():
    assert page_range(ENTRIES, 0, 60) == (3, 29)
    assert page_range(ENTRIES, 2, 60) == (5, 29)


def test_page_range_next_entry_on_same_page_gives_one_page():
    assert page_range(ENTRIES, 1, 60) == (5, 5)


def test_page_range_last_entry_ends_at_last_page():
    assert page_range(ENTRIES, 3, 60) == (30, 60)

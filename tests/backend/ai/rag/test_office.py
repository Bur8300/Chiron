"""DOCX and PPTX sources (FR-14; rag.md sections 3.2, 3.3 and 5; issue #168)."""

from datetime import UTC, datetime, timedelta

import pytest

from app.ai.rag.errors import NO_READABLE_TEXT, UNREADABLE_FILE, DeadlinePassed, SourceError
from app.ai.rag.office import MAX_UNPACKED_BYTES, detect_format, parse_docx, parse_pptx
from app.ai.rag.passages import make_passages
from office_factory import (
    make_docx,
    make_pptx,
    make_zip,
    unpacked_size,
    with_main_type,
    with_padding,
    without_style_name,
)

TEXT = "Atom, çekirdek ve çevresindeki elektronlardan oluşur. Proton sayısı atom numarasıdır."
OTHER = "İyonik bağ, elektron alışverişi ile oluşur. Kovalent bağda elektronlar ortaktır."

# ---------------------------------------------------------------- format (rag.md section 3)


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (b"%PDF-1.7 test", "pdf"),
        (make_docx([("p", TEXT)]), "docx"),
        (make_pptx([{"title": TEXT}]), "pptx"),
        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1 old .doc, .ppt or an encrypted file", None),
        (make_zip(["notes.txt"]), None),  # A ZIP file that is not a DOCX or a PPTX
        # Macro-enabled files: python-docx and python-pptx cannot open them.
        (
            with_main_type(
                make_docx([("p", TEXT)]),
                b"wordprocessingml.document.main",
                b"ms-word.document.macroEnabled.main",
            ),
            None,
        ),
        (
            with_main_type(
                make_pptx([{"title": TEXT}]),
                b"presentationml.presentation.main",
                b"ms-powerpoint.presentation.macroEnabled.main",
            ),
            None,
        ),
        (b"PK\x03\x04 docx", None),  # Not a valid ZIP file
        (b"hello", None),
        (b"", None),
    ],
    ids=["pdf", "docx", "pptx", "ole", "zip", "docm", "pptm", "broken-zip", "text", "empty"],
)
def test_format_comes_from_the_content(data, expected):
    assert detect_format(data) == expected


# ---------------------------------------------------------------- DOCX (section 3.2)


def test_docx_text_gets_the_nearest_heading_above_it():
    data = make_docx(
        [("h1", "Atomun Yapısı"), ("p", TEXT), ("h2", "Kimyasal Bağlar"), ("p", OTHER)]
    )

    sections = parse_docx(data, "kimya.docx", None)

    assert [heading for heading, _ in sections] == ["Atomun Yapısı", "Kimyasal Bağlar"]
    assert TEXT in sections[0][1] and OTHER not in sections[0][1]
    assert OTHER in sections[1][1]


def test_docx_text_before_the_first_heading_gets_the_title_or_the_file_name():
    blocks = [("p", TEXT), ("h1", "Kimyasal Bağlar"), ("p", OTHER)]

    titled = parse_docx(make_docx(blocks, title="Kimya Notları"), "kimya.docx", None)
    untitled = parse_docx(make_docx(blocks), "kimya.docx", None)

    assert titled[0][0] == "Kimya Notları"
    assert untitled[0][0] == "kimya.docx"


def test_docx_tables_are_read_row_by_row_in_body_order():
    data = make_docx(
        [
            ("h1", "Tablo"),
            ("p", TEXT),
            ("table", [["Element", "Sembol"], ["Hidrojen", "H"]]),
            ("p", OTHER),
        ]
    )

    [(_, text)] = parse_docx(data, "kimya.docx", None)

    assert text.index(TEXT) < text.index("Hidrojen") < text.index(OTHER)
    assert "Element | Sembol" in text and "Hidrojen | H" in text


def test_docx_paragraph_with_an_outline_level_is_a_heading():
    data = make_docx([("outline", "Mol Kavramı"), ("p", TEXT)])

    assert parse_docx(data, "kimya.docx", None)[0][0] == "Mol Kavramı"


def test_docx_style_without_a_name_is_body_text():
    """A style without a name must not make the whole file unreadable."""
    data = without_style_name(make_docx([("p", TEXT)], title="Notlar"))

    assert parse_docx(data, "kimya.docx", None) == [("Notlar", TEXT)]


def test_docx_without_text_is_no_readable_text():
    with pytest.raises(SourceError) as error:
        parse_docx(make_docx([("p", "")]), "bos.docx", None)
    assert error.value.code == NO_READABLE_TEXT


def test_broken_docx_is_unreadable():
    with pytest.raises(SourceError) as error:
        parse_docx(make_zip(["word/document.xml", "[Content_Types].xml"]), "bozuk.docx", None)
    assert error.value.code == UNREADABLE_FILE


# ---------------------------------------------------------------- PPTX (section 3.3)


def test_pptx_text_gets_its_slide_number():
    data = make_pptx([{"title": "Atom", "boxes": [(2, 1, TEXT)]}, {}, {"boxes": [(2, 1, OTHER)]}])

    sections = parse_pptx(data, None)

    # The empty slide 2 has no section, but slide 3 keeps its number.
    assert [slide for slide, _ in sections] == [1, 3]
    assert TEXT in sections[0][1] and OTHER in sections[1][1]


def test_pptx_reads_the_title_first_then_top_to_bottom_and_left_to_right():
    boxes = [(4, 1, "alt"), (2, 5, "sağ üst"), (6, 1, TEXT), (2, 1, "sol üst")]
    data = make_pptx([{"title": "Başlık", "boxes": boxes, "table": [["Sol", "Sağ"]]}])

    [(_, text)] = parse_pptx(data, None)

    order = ["Başlık", "sol üst", "sağ üst", "alt", "Sol | Sağ", TEXT]
    assert [text.index(part) for part in order] == sorted(text.index(part) for part in order)


def test_pptx_reads_the_text_in_a_group():
    data = make_pptx([{"boxes": [(1, 1, TEXT)], "group": [(3, 1, OTHER)]}])

    [(_, text)] = parse_pptx(data, None)

    assert text.index(TEXT) < text.index(OTHER)


def test_a_passed_deadline_stops_the_parsing():
    """The job limit (NFR-18) also stops a DOCX or a PPTX. It is not an unreadable file."""
    past = datetime.now(UTC) - timedelta(seconds=1)
    with pytest.raises(DeadlinePassed):
        parse_docx(make_docx([("p", TEXT)]), "x.docx", past)
    with pytest.raises(DeadlinePassed):
        parse_pptx(make_pptx([{"title": TEXT}]), past)


def test_pptx_without_text_is_no_readable_text():
    with pytest.raises(SourceError) as error:
        parse_pptx(make_pptx([{}, {}]), None)
    assert error.value.code == NO_READABLE_TEXT


def test_broken_pptx_is_unreadable():
    with pytest.raises(SourceError) as error:
        parse_pptx(make_zip(["ppt/presentation.xml", "[Content_Types].xml"]), None)
    assert error.value.code == UNREADABLE_FILE


# ---------------------------------------------------------------- passages (section 5)


def test_a_passage_never_crosses_a_heading_or_a_slide():
    docx = make_passages(
        parse_docx(make_docx([("h1", "A"), ("p", TEXT), ("h1", "B"), ("p", OTHER)]), "x", None),
        location="heading",
    )
    pptx = make_passages(
        parse_pptx(make_pptx([{"boxes": [(1, 1, TEXT)]}, {"boxes": [(1, 1, OTHER)]}]), None),
        location="slide",
    )

    for passages, first, second in ((docx, "A", "B"), (pptx, 1, 2)):
        key = "heading" if passages is docx else "slide"
        assert all(p.page is None for p in passages)
        assert all(TEXT not in p.text or getattr(p, key) == first for p in passages)
        assert all(OTHER not in p.text or getattr(p, key) == second for p in passages)
        assert all(not (TEXT in p.text and OTHER in p.text) for p in passages)


def test_a_file_larger_than_100_mb_unpacked_has_no_format():
    """Decision of Burak, 19.12.2026 (#170): at most 100,000,000 bytes unpacked, the sum of the
    sizes in the ZIP directory. A ZIP bomb must not fill the memory of the worker."""
    docx = make_docx([("p", TEXT)])
    at_limit = with_padding(docx, MAX_UNPACKED_BYTES - unpacked_size(docx))
    over = with_padding(docx, MAX_UNPACKED_BYTES - unpacked_size(docx) + 1)

    assert MAX_UNPACKED_BYTES == 100_000_000
    assert unpacked_size(at_limit) == MAX_UNPACKED_BYTES
    assert detect_format(at_limit) == "docx"
    assert detect_format(over) is None

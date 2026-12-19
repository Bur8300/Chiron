"""More PDF cases for the source processing (WBS-4.2, issue #26).

The PDF tests of WBS-4.3 are in test_pdf.py. This file adds the three cases that PR #138 lists
as missing: an English PDF, a PDF with only images (a scanned book), and a PDF cut in half.
"""

from io import BytesIO

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject

from app.ai.rag.errors import SourceError
from app.ai.rag.passages import make_passages
from app.ai.rag.pdf import parse_pdf
from pdf_factory import make_pdf

ENGLISH = (
    "Gradient tree boosting is a widely used machine learning method. Shrinkage scales the "
    "newly added weights by a factor after each step of tree boosting. Column subsampling "
    "also helps to prevent over-fitting and makes the parallel algorithm faster."
)
TURKISH = "Uzun bir sayfa metni burada yer alır ve okunur. " * 3


def failure_code(data: bytes) -> str:
    with pytest.raises(SourceError) as error:
        parse_pdf(data, None)
    return error.value.code


def image_only_pdf(pages: int) -> bytes:
    """A PDF like a scanned book: each page shows one image and has no text."""
    writer = PdfWriter()
    for _ in range(pages):
        image = DecodedStreamObject()
        image.update(
            {
                NameObject("/Type"): NameObject("/XObject"),
                NameObject("/Subtype"): NameObject("/Image"),
                NameObject("/Width"): NumberObject(2),
                NameObject("/Height"): NumberObject(2),
                NameObject("/ColorSpace"): NameObject("/DeviceGray"),
                NameObject("/BitsPerComponent"): NumberObject(8),
            }
        )
        image.set_data(b"\x00\xff\xff\x00")
        page = writer.add_blank_page(width=595, height=842)
        page[NameObject("/Resources")] = DictionaryObject(
            {
                NameObject("/XObject"): DictionaryObject(
                    {NameObject("/Im1"): writer._add_object(image)}
                )
            }
        )
        contents = DecodedStreamObject()
        contents.set_data(b"q 515 0 0 762 40 40 cm /Im1 Do Q")
        page[NameObject("/Contents")] = writer._add_object(contents)
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def test_english_pdf_is_read_and_split_into_passages():
    # FR-18: a student can ask about an English source. The text and the page stay correct.
    parsed = parse_pdf(make_pdf([ENGLISH, TURKISH]), None)
    assert parsed.pages[0] == (1, ENGLISH)
    passages = make_passages(parsed.pages)
    assert passages[0].page == 1
    assert "Shrinkage scales the newly added weights" in passages[0].text


def test_english_word_split_at_a_line_end_is_joined():
    parsed = parse_pdf(
        make_pdf(["The tree boosting system is intro-\nduced here. " + ENGLISH]), None
    )
    assert "introduced here" in parsed.pages[0][1]


def test_pdf_with_only_images_has_no_readable_text():
    # FR-15: a scanned PDF without text is refused with its own message.
    assert failure_code(image_only_pdf(3)) == "no_readable_text"


@pytest.mark.parametrize("fraction", [0.5, 0.9])
def test_pdf_cut_in_half_is_unreadable(fraction):
    # An upload that stopped in the middle: the end of the file (its page index) is missing.
    data = make_pdf([TURKISH] * 6)
    assert failure_code(data[: int(len(data) * fraction)]) == "unreadable_file"

"""The format of an upload, and the text of a DOCX or a PPTX (FR-14; rag.md sections 3.2, 3.3).

`parse_docx` and `parse_pptx` are not async. The job runs them in `asyncio.to_thread`, and they
check the deadline themselves, as `parse_pdf` does. They give sections for `make_passages`:
(heading, text) for a DOCX and (slide number, text) for a PPTX. The paragraphs of a section are
separated by an empty line, so a passage never contains text from two paragraphs.
"""

import logging
import zipfile
from datetime import datetime
from io import BytesIO

from docx import Document
from docx.table import Table
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from app.ai.rag.errors import NO_READABLE_TEXT, UNREADABLE_FILE, DeadlinePassed, SourceError
from app.ai.rag.passages import MIN_PAGE_CHARS, clean_text
from app.ai.rag.pdf import check_deadline

log = logging.getLogger(__name__)

PDF_SIGNATURE = b"%PDF-"
ZIP_SIGNATURE = b"PK\x03\x04"
# The type of the main part (word/document.xml, ppt/presentation.xml) in [Content_Types].xml
# (rag.md section 3). An old .doc or .ppt file and an encrypted DOCX or PPTX are not ZIP files.
# A macro-enabled file (.docm, .pptm) or a template has another type: python-docx and
# python-pptx cannot open them, so the upload refuses them.
MAIN_TYPES = {
    b"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml": "docx",
    b"application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml": "pptx",
}
CONTENT_TYPES_PART = "[Content_Types].xml"
# Decision of Burak, 19.12.2026 (#170): a DOCX or a PPTX has at most 100,000,000 bytes unpacked,
# the sum of the sizes in the ZIP directory. zipfile never gives more bytes than that size, and
# python-docx and python-pptx keep the XML in memory (2 GiB for 5 jobs). A ZIP bomb is refused.
MAX_UNPACKED_BYTES = 100_000_000
# The part is a few kilobytes. The API reads at most this much, so a ZIP bomb in this part
# cannot fill its memory.
MAX_CONTENT_TYPES_BYTES = 1_000_000
# A Word paragraph with an outline level from 0 to 8 is a heading. 9 is body text.
BODY_TEXT_LEVEL = 9


def detect_format(data: bytes) -> str | None:
    """ "pdf", "docx" or "pptx" from the content of the file. None for any other file."""
    if data.startswith(PDF_SIGNATURE):
        return "pdf"
    if not data.startswith(ZIP_SIGNATURE):
        return None
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            if sum(info.file_size for info in archive.infolist()) > MAX_UNPACKED_BYTES:
                return None
            with archive.open(CONTENT_TYPES_PART) as part:
                types = part.read(MAX_CONTENT_TYPES_BYTES)
    except Exception:  # Not a valid ZIP file, or no readable part list: not a DOCX or a PPTX.
        return None
    return next((fmt for main, fmt in MAIN_TYPES.items() if main in types), None)


def _sections(items: list[tuple[int | str, str]]) -> list[tuple[int | str, str]]:
    """Join the cleaned texts of each key, in order. Fail if the file has no readable text."""
    sections: list[tuple[int | str, list[str]]] = []
    for key, raw in items:
        text = clean_text(raw)
        if not text:
            continue
        if not sections or sections[-1][0] != key:
            sections.append((key, []))
        sections[-1][1].append(text)
    joined = [(key, "\n\n".join(texts)) for key, texts in sections]
    # ponytail: the whole file needs MIN_PAGE_CHARS, not each page as in a PDF. The minimum is an
    # open point of rag.md section 3.1. A slide often has less text than a page.
    if sum(len(text) for _, text in joined) < MIN_PAGE_CHARS:
        raise SourceError(NO_READABLE_TEXT)
    return joined


def _row_texts(rows) -> list[str]:
    """A table row by row. A merged cell appears once."""
    texts = []
    for row in rows:
        cells: list[str] = []
        for cell in row.cells:
            text = " ".join(cell.text.split())
            if text and (not cells or cells[-1] != text):
                cells.append(text)
        texts.append(" | ".join(cells))
    return texts


# ---------------------------------------------------------------- DOCX (section 3.2)


def _outline_level(element) -> int | None:
    values = element.xpath("./w:pPr/w:outlineLvl/@w:val")
    return int(values[0]) if values else None


def _is_heading(paragraph) -> bool:
    """A built-in heading style ("Heading 1" to "Heading 9") or an outline level on the
    paragraph or its style. Assumption: Turkish Word shows "Başlık 1", but the file keeps the
    English name of a built-in style. rag.md section 12 keeps the test on Turkish files open."""
    style = paragraph.style
    if style is not None and (style.name or "").startswith("Heading"):
        return True
    for element in (paragraph._p, style.element if style is not None else None):
        level = _outline_level(element) if element is not None else None
        if level is not None:
            return level < BODY_TEXT_LEVEL
    return False


def parse_docx(data: bytes, file_name: str, deadline: datetime | None) -> list[tuple[str, str]]:
    try:
        document = Document(BytesIO(data))
        heading = document.core_properties.title or file_name
        items: list[tuple[str, str]] = []
        for block in document.iter_inner_content():
            check_deadline(deadline)
            if isinstance(block, Table):
                items.append((heading, "\n".join(_row_texts(block.rows))))
            elif block.text.strip() and _is_heading(block):
                heading = " ".join(block.text.split())
                items.append((heading, block.text))
            else:
                items.append((heading, block.text))
    except (SourceError, DeadlinePassed):
        raise
    except Exception as error:
        log.info("python-docx cannot read the file: %s", type(error).__name__)
        raise SourceError(UNREADABLE_FILE) from error
    return _sections(items)


# ---------------------------------------------------------------- PPTX (section 3.3)


def _shape_texts(shapes) -> list[str]:
    """Text shapes, tables and groups from top to bottom, then from left to right."""
    texts: list[str] = []
    for shape in sorted(shapes, key=lambda s: (s.top or 0, s.left or 0)):
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            texts += _shape_texts(shape.shapes)
        elif shape.has_text_frame:
            texts.append(shape.text_frame.text)
        elif getattr(shape, "has_table", False):
            texts.append("\n".join(_row_texts(shape.table.rows)))
    return texts


def parse_pptx(data: bytes, deadline: datetime | None) -> list[tuple[int, str]]:
    try:
        presentation = Presentation(BytesIO(data))
        items: list[tuple[int, str]] = []
        for number, slide in enumerate(presentation.slides, start=1):
            check_deadline(deadline)
            title = slide.shapes.title
            if title is not None:
                items.append((number, title.text_frame.text))
            others = [s for s in slide.shapes if title is None or s.shape_id != title.shape_id]
            items += [(number, text) for text in _shape_texts(others)]
            # Speaker notes are not read (rag.md section 3.3, step 5).
    except (SourceError, DeadlinePassed):
        raise
    except Exception as error:
        log.info("python-pptx cannot read the file: %s", type(error).__name__)
        raise SourceError(UNREADABLE_FILE) from error
    return _sections(items)

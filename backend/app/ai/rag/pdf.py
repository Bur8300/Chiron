"""Read the text of a PDF with pypdf (rag.md section 3.1, sources.md section 6.2).

`parse_pdf` is not async. The job runs it in `asyncio.to_thread` (rules of the worker runner),
and it checks the deadline itself before each page, because the time limit cannot stop a thread.
"""

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from io import BytesIO

from pypdf import PdfReader

from app.ai.rag.errors import (
    ENCRYPTED_FILE,
    NO_READABLE_TEXT,
    UNREADABLE_FILE,
    DeadlinePassed,
    SourceError,
)
from app.ai.rag.passages import MIN_PAGE_CHARS, clean_text

log = logging.getLogger(__name__)


@dataclass
class ParsedPdf:
    """The cleaned text of each read page: (PDF page index from 1, text)."""

    reader: PdfReader
    page_count: int
    pages: list[tuple[int, str]] = field(default_factory=list)
    skipped_pages: list[int] = field(default_factory=list)


def check_deadline(deadline: datetime | None) -> None:
    if deadline is not None and datetime.now(UTC) >= deadline:
        raise DeadlinePassed


def _open(data: bytes) -> tuple[PdfReader, int]:
    try:
        reader = PdfReader(BytesIO(data))
        # A file with only an owner password opens with an empty user password.
        if reader.is_encrypted and not reader.decrypt(""):
            raise SourceError(ENCRYPTED_FILE)
        return reader, len(reader.pages)
    except SourceError:
        raise
    except Exception as error:
        log.info("pypdf cannot open the file: %s", error)
        raise SourceError(UNREADABLE_FILE) from error


def parse_pdf(data: bytes, deadline: datetime | None) -> ParsedPdf:
    reader, page_count = _open(data)
    parsed = ParsedPdf(reader=reader, page_count=page_count)
    readable = False
    for number in range(1, page_count + 1):
        check_deadline(deadline)
        try:
            text = clean_text(reader.pages[number - 1].extract_text() or "")
        except Exception as error:
            log.warning("Page %d cannot be read and is skipped: %s", number, error)
            parsed.skipped_pages.append(number)
            continue
        parsed.pages.append((number, text))
        readable = readable or len(text) >= MIN_PAGE_CHARS
    if not parsed.pages:
        raise SourceError(UNREADABLE_FILE)
    if not readable:
        raise SourceError(NO_READABLE_TEXT)
    return parsed

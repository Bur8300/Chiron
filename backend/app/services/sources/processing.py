"""The `source_processing` job (sources.md section 6, approach A).

Read the file, parse it, find the table of contents, send the formula pages of a PDF to OCR
(ocr.md), embed the passages, then write all rows and `ready` in one transaction. A failure
before that transaction leaves no passage. The runner (WBS-1.7) then sets the job and the
source to `failed` with the code of the `JobError`. An OCR failure is not a failure of the job.
"""

import asyncio
import logging
from datetime import datetime

from sqlalchemy import select

from app.ai.rag.embedding import embed_texts
from app.ai.rag.errors import (
    NO_READABLE_TEXT,
    STORAGE_UNAVAILABLE,
    DeadlinePassed,
    SourceError,
)
from app.ai.rag.ocr import merge_pages, read_pages, select_pages
from app.ai.rag.office import parse_docx, parse_pptx
from app.ai.rag.passages import PassageDraft, make_passages
from app.ai.rag.pdf import parse_pdf
from app.ai.rag.toc import TocEntry, find_toc
from app.db.models import Job, Passage, Source, SourceTocEntry
from app.db.session import session_factory
from app.services.storage import StorageError, get_storage
from app.worker.runner import HANDLERS, MESSAGES, JobError

log = logging.getLogger(__name__)


def _parse_office(source: Source, data: bytes, deadline: datetime | None) -> list[PassageDraft]:
    """CPU work. It runs in a thread and checks the deadline itself (runner rules).

    The headings of a DOCX and the slides of a PPTX are the locations of their passages
    (rag.md sections 3.2 and 3.3, FR-14). They have no table of contents rows.
    """
    if source.format == "docx":
        return make_passages(parse_docx(data, source.file_name, deadline), "heading")
    return make_passages(parse_pptx(data, deadline), "slide")


def _parse_pdf(
    data: bytes, deadline: datetime | None
) -> tuple[list[tuple[int, str]], list[TocEntry], list[int]]:
    """CPU work in a thread: the pypdf pages, the table of contents and the pages for OCR.

    The table of contents uses the pypdf text (ocr.md section 5.1, rag.md section 4).
    """
    parsed = parse_pdf(data, deadline)
    if parsed.skipped_pages:
        log.warning("Skipped unreadable pages: %s", parsed.skipped_pages)
    return parsed.pages, find_toc(parsed), select_pages(parsed.pages, parsed.skipped_pages)


async def _passages(
    source: Source, data: bytes, deadline: datetime | None
) -> tuple[list[PassageDraft], list[TocEntry]]:
    """Only a PDF has table of contents rows and OCR (rag.md section 4, ocr.md section 5)."""
    toc: list[TocEntry] = []
    if source.format in ("docx", "pptx"):
        passages = await asyncio.to_thread(_parse_office, source, data, deadline)
    else:
        pages, toc, selected = await asyncio.to_thread(_parse_pdf, data, deadline)
        ocr_text = await read_pages(data, selected, deadline)
        passages = await asyncio.to_thread(make_passages, merge_pages(pages, ocr_text))
    if not passages:
        raise SourceError(NO_READABLE_TEXT)
    return passages, toc


async def _save(
    source_id, passages: list[PassageDraft], vectors: list[list[float]], toc: list[TocEntry]
) -> None:
    async with session_factory()() as session:
        source = await session.scalar(
            select(Source).where(Source.id == source_id).with_for_update()
        )
        if source is None or source.status != "processing":
            log.info("Source %s was deleted during its processing. Nothing is saved.", source_id)
            return
        session.add_all(
            Passage(
                source_id=source_id,
                position=position,
                text=draft.text,
                page=draft.page,
                slide=draft.slide,
                heading=draft.heading,
                is_short=draft.is_short,
                embedding=vector,
            )
            for position, (draft, vector) in enumerate(zip(passages, vectors, strict=True))
        )
        session.add_all(
            SourceTocEntry(
                source_id=source_id,
                position=position,
                level=entry.level,
                title=entry.title,
                page=entry.page,
            )
            for position, entry in enumerate(toc)
        )
        source.status = "ready"
        await session.commit()


async def process_source(job: Job, deadline: datetime | None) -> None:
    async with session_factory()() as session:
        source = await session.scalar(select(Source).where(Source.job_id == job.id))
    if source is None or source.status != "processing":
        return  # The student deleted the source.
    try:
        data = await get_storage().read(source.storage_key)
    except StorageError as error:
        log.error("The file of source %s cannot be read: %s", source.id, error)
        raise JobError(STORAGE_UNAVAILABLE, SourceError(STORAGE_UNAVAILABLE).message) from error
    try:
        passages, toc = await _passages(source, data, deadline)
        vectors = await embed_texts([passage.text for passage in passages], deadline)
    except SourceError as error:
        raise JobError(error.code, error.message) from error
    except DeadlinePassed as error:
        raise JobError("timeout", MESSAGES["timeout"]) from error
    await _save(source.id, passages, vectors, toc)


HANDLERS["source_processing"] = process_source

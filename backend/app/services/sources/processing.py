"""The `source_processing` job (sources.md section 6, approach A).

Read the file, parse it, find the table of contents, embed the passages, then write all rows
and `ready` in one transaction. A failure before that transaction leaves no passage. The runner
(WBS-1.7) then sets the job and the source to `failed` with the code of the `JobError`.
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
from app.ai.rag.passages import PassageDraft, make_passages
from app.ai.rag.pdf import parse_pdf
from app.ai.rag.toc import TocEntry, find_toc
from app.db.models import Job, Passage, Source, SourceTocEntry
from app.db.session import session_factory
from app.services.storage import StorageError, get_storage
from app.worker.runner import HANDLERS, MESSAGES, JobError

log = logging.getLogger(__name__)


def _parse(data: bytes, deadline: datetime | None) -> tuple[list[PassageDraft], list[TocEntry]]:
    """CPU work. It runs in a thread and checks the deadline itself (runner rules)."""
    parsed = parse_pdf(data, deadline)
    if parsed.skipped_pages:
        log.warning("Skipped unreadable pages: %s", parsed.skipped_pages)
    passages = make_passages(parsed.pages)
    if not passages:
        raise SourceError(NO_READABLE_TEXT)
    return passages, find_toc(parsed)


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
        passages, toc = await asyncio.to_thread(_parse, data, deadline)
        vectors = await embed_texts([passage.text for passage in passages], deadline)
    except SourceError as error:
        raise JobError(error.code, error.message) from error
    except DeadlinePassed as error:
        raise JobError("timeout", MESSAGES["timeout"]) from error
    await _save(source.id, passages, vectors, toc)


HANDLERS["source_processing"] = process_source

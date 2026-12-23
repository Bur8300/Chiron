"""The passage of a citation: getPassage in the contract (WBS-4.4, FR-18, FR-23)."""

import uuid

from fastapi import APIRouter
from sqlalchemy import select

from app.ai.rag.answer import location
from app.api.deps import Session, Student
from app.api.problems import ProblemError
from app.db.models import Passage, Source
from app.services.sources.access import usable_by

router = APIRouter(prefix="/api/v1/passages", tags=["sources"])


@router.get("/{passage_id}")
async def get_passage(passage_id: uuid.UUID, user: Student, session: Session) -> dict:
    # A passage of a source that the student cannot use is "not found", so the API does not
    # tell which ids exist.
    passage = await session.scalar(
        select(Passage)
        .join(Source, Passage.source_id == Source.id)
        .where(Passage.id == passage_id, usable_by(user.id))
    )
    if passage is None:
        raise ProblemError(404, "not_found", "Parça bulunamadı.")
    return {
        "id": str(passage.id),
        "source_id": str(passage.source_id),
        "text": passage.text,
        "location": location(passage.page, passage.slide, passage.heading),
    }

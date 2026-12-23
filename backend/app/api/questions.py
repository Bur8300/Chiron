"""Questions with cited answers: askQuestion and listQuestions in the contract (WBS-4.4).

FR-18 (answer with citations), FR-19 (no answer from outside the sources), FR-20 (history),
FR-37 (token limit). RAG design docs/design/rag.md, sections 7 and 8. Follow-up questions:
docs/design/conversations.md.
"""

import base64
import binascii
import json
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import aclosing
from datetime import UTC, datetime, timedelta
from functools import cache
from typing import Annotated, Protocol

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import Select, func, select, tuple_, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.gateway import Gateway, GatewayError, TokenLimitReached, get_gateway
from app.ai.rag.answer import (
    MarkerFilter,
    RetrievedPassage,
    Turn,
    build_messages,
    citations,
    location,
    search_text,
)
from app.ai.rag.retrieval import default_retriever
from app.api.deps import OwnCourse, Session, Student
from app.api.problems import ProblemError, problem_body
from app.db.models import (
    Conversation,
    Passage,
    Question,
    QuestionCitation,
    QuestionSource,
    Source,
    User,
)
from app.db.session import session_factory
from app.services.conversations import conversation_title, own_conversation, recent_turns
from app.services.sources.access import usable_by

router = APIRouter(prefix="/api/v1/courses/{course_id}/questions", tags=["questions"])

# NFR-09: the answer starts in 20 seconds after the question is sent (gateway design 4.2, #158).
ANSWER_START_SECONDS = 20.0

AI_UNAVAILABLE_DETAIL = "Yapay zekâ şu anda cevap veremiyor. Lütfen tekrar dene."
TOKEN_LIMIT_DETAIL = "Yapay zekâ kullanım sınırına ulaştın."
SOURCE_NOT_FOUND_DETAIL = "Kaynak bulunamadı."
CONVERSATION_NOT_FOUND_DETAIL = "Sohbet bulunamadı."
INTERNAL_ERROR_DETAIL = "Beklenmeyen bir hata oluştu. Lütfen tekrar dene."

log = logging.getLogger(__name__)


class Retriever(Protocol):
    async def find(
        self, student_id: uuid.UUID, source_ids: list[uuid.UUID], question: str
    ) -> list[RetrievedPassage]: ...


@cache
def get_retriever() -> Retriever:
    """The retriever of the process. The tests replace it."""
    return default_retriever()


class QuestionRequest(BaseModel):
    """Contract schema `QuestionRequest`."""

    source_ids: list[uuid.UUID] = Field(min_length=1)
    question: str = Field(min_length=1, max_length=2000)
    conversation_id: uuid.UUID | None = None  # None: the API creates a conversation.

    @field_validator("source_ids")
    @classmethod
    def unique(cls, source_ids: list[uuid.UUID]) -> list[uuid.UUID]:
        if len(set(source_ids)) != len(source_ids):
            raise ValueError("source_ids must be unique")
        return source_ids


class QuestionAnswer(BaseModel):
    """Contract schema `QuestionAnswer`."""

    id: uuid.UUID
    conversation_id: uuid.UUID | None
    question: str
    has_answer: bool
    answer: str
    citations: list[dict]
    source_ids: list[uuid.UUID]
    created_at: datetime


# ---------------------------------------------------------------- askQuestion


async def _check_sources(
    session: AsyncSession, user: User, course_id: uuid.UUID, source_ids: list[uuid.UUID]
) -> None:
    """SourceSelection: the student can use all sources, and they are `ready` and of the course."""
    statuses = list(
        await session.scalars(
            select(Source.status).where(
                Source.id.in_(source_ids),
                usable_by(user.id),
                Source.course_id == course_id,
            )
        )
    )
    if len(statuses) != len(source_ids):
        raise ProblemError(404, "source_not_found", SOURCE_NOT_FOUND_DETAIL)
    if any(status != "ready" for status in statuses):
        raise ProblemError(409, "source_not_ready", "Seçtiğin kaynaklardan biri hazır değil.")


def conversation_not_found() -> ProblemError:
    # The same for a conversation of another student, so the API does not tell which IDs exist.
    return ProblemError(404, "not_found", CONVERSATION_NOT_FOUND_DETAIL)


async def _conversation_for_question(
    session: AsyncSession,
    user: User,
    course_id: uuid.UUID,
    conversation_id: uuid.UUID | None,
    question: str,
) -> uuid.UUID:
    """Create the conversation of a first question, or mark an existing one as updated."""
    if conversation_id is None:
        conversation = Conversation(
            student_id=user.id, course_id=course_id, title=conversation_title(question)
        )
        session.add(conversation)
        await session.flush()
        return conversation.id
    # The update locks the row, so the student cannot delete it before the commit.
    updated = await session.scalar(
        update(Conversation)
        .where(Conversation.id == conversation_id, Conversation.student_id == user.id)
        .values(updated_at=func.now())
        .returning(Conversation.id)
    )
    if updated is None:  # The student deleted the conversation during the answer.
        raise conversation_not_found()
    return updated


def _event(name: str, data: dict) -> str:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _error_event(error: GatewayError) -> str:
    if isinstance(error, TokenLimitReached):
        body = problem_body(
            429, error.code, TOKEN_LIMIT_DETAIL, resets_at=error.resets_at.isoformat()
        )
    else:
        body = problem_body(503, error.code, AI_UNAVAILABLE_DETAIL)
    return _event("error", body)


async def _save(
    user: User,
    course_id: uuid.UUID,
    conversation_id: uuid.UUID | None,
    question: str,
    answer: str,
    source_ids: list[uuid.UUID],
    cited: list[dict],
) -> dict:
    """Save the question in the history (FR-20, rag.md 8.3 step 5). Give `QuestionAnswer`."""
    async with session_factory()() as session:
        row = Question(
            student_id=user.id,
            course_id=course_id,
            conversation_id=await _conversation_for_question(
                session, user, course_id, conversation_id, question
            ),
            question=question,
            answer=answer,
            has_answer=bool(cited),
        )
        session.add(row)
        await session.flush()
        session.add_all(QuestionSource(question_id=row.id, source_id=s) for s in source_ids)
        session.add_all(
            QuestionCitation(
                question_id=row.id, marker=c["marker"], passage_id=uuid.UUID(c["passage_id"])
            )
            for c in cited
        )
        try:
            await session.commit()
        except IntegrityError as error:
            # The student deleted a selected source during the answer (a hard delete).
            raise ProblemError(404, "source_not_found", SOURCE_NOT_FOUND_DETAIL) from error
        await session.refresh(row)
    return QuestionAnswer(
        id=row.id,
        conversation_id=row.conversation_id,
        question=question,
        has_answer=row.has_answer,
        answer=answer,
        citations=cited,
        source_ids=sorted(source_ids, key=str),
        created_at=row.created_at,
    ).model_dump(mode="json")


async def _answer_events(
    user: User,
    course_id: uuid.UUID,
    request: QuestionRequest,
    history: list[Turn],
    retriever: Retriever,
    gateway: Gateway,
    deadline: datetime,
) -> AsyncIterator[str]:
    """The events of the contract. Sections 8.1 and 8.2 of rag.md."""
    try:
        searched = search_text(request.question, history)
        passages = await retriever.find(user.id, request.source_ids, searched)
        sent: list[str] = []
        cited: list[dict] = []
        if passages:  # Otherwise no passage fits: no LLM request (FR-19).
            marker_filter = MarkerFilter(range(1, len(passages) + 1))
            messages = build_messages(request.question, passages, history)
            parts = gateway.stream(user.id, "question", messages, deadline, course_id)
            async with aclosing(parts):
                async for part in parts:
                    if text := marker_filter.feed(part):
                        sent.append(text)
                        yield _event("answer.delta", {"text": text})
            if text := marker_filter.finish():
                sent.append(text)
                yield _event("answer.delta", {"text": text})
            if marker_filter.has_answer:
                cited = citations(marker_filter.cited, passages)
                yield _event("answer.citations", {"citations": cited})
        answer = "".join(sent) if cited else ""
        saved = await _save(
            user,
            course_id,
            request.conversation_id,
            request.question,
            answer,
            request.source_ids,
            cited,
        )
        yield _event("answer.done", saved)
    except GatewayError as error:
        yield _error_event(error)
    except ProblemError as error:
        yield _event("error", problem_body(error.status, error.code, error.detail))
    except Exception as error:
        # The stream has started, so a 500 response is not possible. The log has only the type,
        # because an error message can have the question or the answer (gateway design, section 6).
        log.error("The answer stream failed: %s", type(error).__name__)
        yield _event("error", problem_body(500, "internal_error", INTERNAL_ERROR_DETAIL))


@router.post("")
async def ask_question(
    request: QuestionRequest,
    course: OwnCourse,
    user: Student,
    session: Session,
    retriever: Annotated[Retriever, Depends(get_retriever)],
    gateway: Annotated[Gateway, Depends(get_gateway)],
) -> StreamingResponse:
    deadline = datetime.now(UTC) + timedelta(seconds=ANSWER_START_SECONDS)
    await _check_sources(session, user, course.id, request.source_ids)
    history: list[Turn] = []
    if request.conversation_id is not None:
        if not await own_conversation(session, user.id, request.conversation_id, course.id):
            raise conversation_not_found()
        history = await recent_turns(session, request.conversation_id)
    # Give the connection back to the pool before the limit check and the stream. Both use their
    # own short sessions. FastAPI closes `session` only after the stream, so without this commit
    # each question holds one connection and waits for a second one (deployment.md, section 4).
    # Do not use `session` below this line.
    await session.commit()
    try:
        await gateway.check_limits(user.id)
    except TokenLimitReached as error:
        raise ProblemError(
            429, error.code, TOKEN_LIMIT_DETAIL, resets_at=error.resets_at.isoformat()
        ) from error
    return StreamingResponse(
        _answer_events(user, course.id, request, history, retriever, gateway, deadline),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )


# ---------------------------------------------------------------- listQuestions


def _encode_cursor(row: Question) -> str:
    raw = json.dumps([row.created_at.isoformat(), str(row.id)]).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        created_at, question_id = json.loads(raw)
        return datetime.fromisoformat(created_at), uuid.UUID(question_id)
    except (binascii.Error, ValueError, TypeError) as error:
        raise ProblemError(
            422,
            "validation_error",
            "İstek geçerli değil.",
            errors=[{"field": "cursor", "message": "The cursor is not valid."}],
        ) from error


async def _citations_of(session: AsyncSession, question_ids: list[uuid.UUID]) -> dict:
    rows = await session.execute(
        select(QuestionCitation.question_id, QuestionCitation.marker, Passage, Source.file_name)
        .join(Passage, QuestionCitation.passage_id == Passage.id)
        .join(Source, Passage.source_id == Source.id)
        .where(QuestionCitation.question_id.in_(question_ids))
        .order_by(QuestionCitation.marker)
    )
    result: dict[uuid.UUID, list[dict]] = {}
    for question_id, marker, passage, file_name in rows:
        result.setdefault(question_id, []).append(
            {
                "marker": marker,
                "passage_id": str(passage.id),
                "source_id": str(passage.source_id),
                "source_file_name": file_name,
                "location": location(passage.page, passage.slide, passage.heading),
            }
        )
    return result


async def _sources_of(session: AsyncSession, question_ids: list[uuid.UUID]) -> dict:
    rows = await session.execute(
        select(QuestionSource.question_id, QuestionSource.source_id).where(
            QuestionSource.question_id.in_(question_ids)
        )
    )
    result: dict[uuid.UUID, list[uuid.UUID]] = {}
    for question_id, source_id in rows:
        result.setdefault(question_id, []).append(source_id)
    return result


async def question_page(session: AsyncSession, query: Select, limit: int) -> dict:
    """Contract schema `QuestionPage`. The query has the order and the cursor condition."""
    rows = list(await session.scalars(query.limit(limit + 1)))
    page, more = rows[:limit], len(rows) > limit
    ids = [row.id for row in page]
    cited = await _citations_of(session, ids)
    sources = await _sources_of(session, ids)
    items = [
        QuestionAnswer(
            id=row.id,
            conversation_id=row.conversation_id,
            question=row.question,
            has_answer=row.has_answer,
            answer=row.answer,
            citations=cited.get(row.id, []),
            source_ids=sorted(sources.get(row.id, []), key=str),
            created_at=row.created_at,
        ).model_dump(mode="json")
        for row in page
    ]
    return {"items": items, "next_cursor": _encode_cursor(page[-1]) if more else None}


@router.get("")
async def list_questions(
    course: OwnCourse,
    user: Student,
    session: Session,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
) -> dict:
    """Newest first (FR-20). The cursor is the time and the id of the last question."""
    query = (
        select(Question)
        .where(Question.student_id == user.id, Question.course_id == course.id)
        .order_by(Question.created_at.desc(), Question.id.desc())
    )
    if cursor is not None:
        query = query.where(tuple_(Question.created_at, Question.id) < decode_cursor(cursor))
    return await question_page(session, query, limit)

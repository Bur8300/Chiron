"""Conversations of a student: list, rename, delete and read (WBS-4.4, FR-20).

The operations listConversations, renameConversation, deleteConversation and
listConversationQuestions of the contract. Design: docs/design/conversations.md, section 6.
"""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import delete, select, tuple_

from app.api.deps import OwnCourse, Session, Student
from app.api.questions import conversation_not_found, decode_cursor, question_page
from app.db.models import Conversation, Question
from app.services.conversations import TITLE_LENGTH, own_conversation

router = APIRouter(prefix="/api/v1", tags=["questions"])


class ConversationSummary(BaseModel):
    """Contract schema `ConversationSummary`."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    course_id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime


class RenameConversationRequest(BaseModel):
    """Contract schema `RenameConversationRequest`."""

    # One line. PostgreSQL does not accept a NUL character in a text.
    title: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            min_length=1,
            max_length=TITLE_LENGTH,
            pattern=r"^[^\x00-\x1f\x7f]+$",
        ),
    ]


async def get_own_conversation(
    conversation_id: uuid.UUID, user: Student, session: Session
) -> Conversation:
    conversation = await own_conversation(session, user.id, conversation_id)
    if conversation is None:
        raise conversation_not_found()
    return conversation


OwnConversation = Annotated[Conversation, Depends(get_own_conversation)]


@router.get("/courses/{course_id}/conversations", response_model=list[ConversationSummary])
async def list_conversations(
    course: OwnCourse, user: Student, session: Session
) -> list[Conversation]:
    rows = await session.scalars(
        select(Conversation)
        .where(Conversation.student_id == user.id, Conversation.course_id == course.id)
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
    )
    return list(rows)


@router.patch("/conversations/{conversation_id}", response_model=ConversationSummary)
async def rename_conversation(
    request: RenameConversationRequest, conversation: OwnConversation, session: Session
) -> Conversation:
    conversation.title = request.title
    await session.commit()
    await session.refresh(conversation)  # The database sets `updated_at`.
    return conversation


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(conversation: OwnConversation, session: Session) -> None:
    """The database also deletes the questions and their citations (ON DELETE CASCADE)."""
    await session.execute(delete(Conversation).where(Conversation.id == conversation.id))
    await session.commit()


@router.get("/conversations/{conversation_id}/questions")
async def list_conversation_questions(
    conversation: OwnConversation,
    session: Session,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
) -> dict:
    """Oldest first, as the chat shows them."""
    query = (
        select(Question)
        .where(Question.conversation_id == conversation.id)
        .order_by(Question.created_at, Question.id)
    )
    if cursor is not None:
        query = query.where(tuple_(Question.created_at, Question.id) > decode_cursor(cursor))
    return await question_page(session, query, limit)

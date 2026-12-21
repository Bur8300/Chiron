"""Conversations: the threads of a student in a course (WBS-4.4, docs/design/conversations.md)."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.rag.answer import Turn
from app.db.models import Conversation, Question

HISTORY_TURNS = 3  # The earlier turns in the prompt of a follow-up (section 4).
TITLE_LENGTH = 120  # For a new title and a renamed one (contract `RenameConversationRequest`).
EMPTY_TITLE = "Yeni sohbet"  # For a question of only spaces.


def conversation_title(question: str) -> str:
    """The first question in one line. A long one is cut at the end of a word, with "…"."""
    title = " ".join(question.split())
    if len(title) <= TITLE_LENGTH:
        return title or EMPTY_TITLE
    cut = TITLE_LENGTH - 1  # The "…" counts too.
    # One more character shows if a word ends exactly at the cut. A long word has no space.
    return title[: cut + 1].rsplit(" ", 1)[0][:cut] + "…"


async def own_conversation(
    session: AsyncSession,
    student_id: uuid.UUID,
    conversation_id: uuid.UUID,
    course_id: uuid.UUID | None = None,
) -> Conversation | None:
    """The conversation, if it belongs to the student (FR-07) and to the course."""
    query = select(Conversation).where(
        Conversation.id == conversation_id, Conversation.student_id == student_id
    )
    if course_id is not None:
        query = query.where(Conversation.course_id == course_id)
    return await session.scalar(query)


async def recent_turns(session: AsyncSession, conversation_id: uuid.UUID) -> list[Turn]:
    """The last turns of the conversation, oldest first."""
    rows = await session.execute(
        select(Question.question, Question.answer)
        .where(Question.conversation_id == conversation_id)
        .order_by(Question.created_at.desc(), Question.id.desc())
        .limit(HISTORY_TURNS)
    )
    return [Turn(question, answer) for question, answer in rows][::-1]

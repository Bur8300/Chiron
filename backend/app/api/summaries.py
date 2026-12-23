"""Summary endpoints of the contract (WBS-5.3, FR-21, summary-quiz.md section 1).

createSummary starts a `summary` job. The worker makes the PDF (app/ai/summary.py).
Students also see teacher-shared summaries (`summary_shares`) with `is_shared=True`.
"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.gateway import Gateway, get_gateway
from app.api.deps import OwnCourse, Session, Student
from app.api.jobs import JobOut
from app.api.problems import ProblemError, check_token_limit
from app.db.models import (
    Job,
    Source,
    StudentTeacher,
    Summary,
    SummaryShare,
    SummarySource,
    SummaryTopic,
    Topic,
    Unit,
    User,
)
from app.services.sources.access import usable_by
from app.services.storage import get_storage
from app.worker import queue

router = APIRouter(prefix="/api/v1", tags=["summaries"])


class SourceSelection(BaseModel):
    """Contract schema `SourceSelection`."""

    source_ids: list[uuid.UUID] = Field(min_length=1)


Style = Literal["quick_review", "detailed", "exam_prep"]


class CreateSummaryRequest(SourceSelection):
    """Contract schema `CreateSummaryRequest` (#184, summary-quiz.md section 3.3)."""

    topic_ids: list[uuid.UUID] = []
    style: Style = "detailed"
    custom_prompt: str | None = Field(default=None, max_length=800)

    @field_validator("topic_ids")
    @classmethod
    def unique(cls, topic_ids: list[uuid.UUID]) -> list[uuid.UUID]:
        if len(set(topic_ids)) != len(topic_ids):
            raise ValueError("topic_ids must be unique")
        return topic_ids

    @field_validator("custom_prompt")
    @classmethod
    def plain_text(cls, value: str | None) -> str | None:
        """PostgreSQL stores no NUL character and no half of a surrogate pair."""
        if value is None:
            return None
        value.encode()  # UnicodeEncodeError is a ValueError, so the answer is 422.
        if "\x00" in value:
            raise ValueError("custom_prompt has a NUL character")
        return value.strip() or None


class SummaryOut(BaseModel):
    """Contract schema `Summary`."""

    id: uuid.UUID
    course_id: uuid.UUID
    source_ids: list[uuid.UUID]
    topic_ids: list[uuid.UUID] = []
    style: Style = "detailed"
    custom_prompt: str | None = None
    is_shared: bool = False
    job: JobOut
    created_at: datetime


async def lock_user(session: AsyncSession, user: User) -> None:
    """Wait for an account deletion of the user. Call it before `check_selection` locks the
    sources. The quiz endpoint (WBS-5.4) uses the same order."""
    # FOR KEY SHARE: only a deletion waits for it. Two creates of one student do not.
    await session.execute(
        select(User.id).where(User.id == user.id).with_for_update(read=True, key_share=True)
    )


async def check_selection(
    session: AsyncSession, user: User, course_id: uuid.UUID, source_ids: list[uuid.UUID]
) -> None:
    """`SourceSelection`: own or shared sources of the course (404), all `ready` (409, FR-16).

    The quiz endpoint (WBS-5.4) uses the same check.
    """
    if len(set(source_ids)) != len(source_ids):
        raise ProblemError(422, "validation_error", "Bir kaynağı iki kez seçtin.")
    ownership_filter = (
        usable_by(user.id) if user.role == "student" else Source.student_id == user.id
    )

    statuses = list(
        await session.scalars(
            select(Source.status)
            .where(
                Source.id.in_(source_ids),
                ownership_filter,
                Source.course_id == course_id,
            )
            # The source cannot be deleted before the job and its links are saved. The deletion
            # of a teacher locks shared sources in the same order (deletion.py).
            .order_by(Source.id)
            .with_for_update(read=True)
        )
    )
    if len(statuses) != len(source_ids):
        raise ProblemError(404, "source_not_found", "Kaynak bulunamadı.")
    if any(status != "ready" for status in statuses):
        raise ProblemError(409, "source_not_ready", "Seçtiğin kaynaklardan biri hazır değil.")


async def _check_topics(
    session: AsyncSession, course_id: uuid.UUID, topic_ids: list[uuid.UUID]
) -> None:
    """The topics are of this course. The same answer for an unknown ID."""
    if not topic_ids:
        return
    found = await session.scalars(
        select(Topic.id)
        .join(Unit, Unit.id == Topic.unit_id)
        .where(Topic.id.in_(topic_ids), Unit.course_id == course_id)
    )
    if len(set(found)) != len(topic_ids):
        raise ProblemError(404, "topic_not_found", "Konu bulunamadı.")


async def summaries_out(
    session: AsyncSession,
    summaries: list[Summary],
    *,
    shared_ids: set[uuid.UUID] | None = None,
) -> list[SummaryOut]:
    if not summaries:
        return []
    ids = [summary.id for summary in summaries]
    links = await session.execute(
        select(SummarySource.summary_id, SummarySource.source_id)
        .where(SummarySource.summary_id.in_(ids))
        .order_by(SummarySource.source_id)
    )
    sources: dict[uuid.UUID, list[uuid.UUID]] = {summary_id: [] for summary_id in ids}
    for summary_id, source_id in links:
        sources[summary_id].append(source_id)
    topics: dict[uuid.UUID, list[uuid.UUID]] = {summary_id: [] for summary_id in ids}
    for summary_id, topic_id in await session.execute(
        select(SummaryTopic.summary_id, SummaryTopic.topic_id)
        .where(SummaryTopic.summary_id.in_(ids))
        .order_by(SummaryTopic.topic_id)
    ):
        topics[summary_id].append(topic_id)
    jobs = {
        job.id: job
        for job in await session.scalars(
            select(Job).where(Job.id.in_([summary.job_id for summary in summaries]))
        )
    }
    shared = shared_ids or set()
    return [
        SummaryOut(
            id=summary.id,
            course_id=summary.course_id,
            source_ids=sources[summary.id],
            topic_ids=topics[summary.id],
            style=summary.style,  # type: ignore[arg-type]
            custom_prompt=summary.custom_prompt,
            is_shared=summary.id in shared,
            job=JobOut.model_validate(jobs[summary.job_id]),
            created_at=summary.created_at,
        )
        for summary in summaries
    ]


async def _accessible_summary(
    session: AsyncSession, summary_id: uuid.UUID, user: User
) -> tuple[Summary, bool]:
    """Own summary or a summary shared by a teacher still assigned to this student in the course."""
    own = await session.scalar(
        select(Summary).where(Summary.id == summary_id, Summary.student_id == user.id)
    )
    if own is not None:
        return own, False
    shared = await session.scalar(
        select(Summary)
        .join(SummaryShare, SummaryShare.summary_id == Summary.id)
        .join(
            StudentTeacher,
            (StudentTeacher.teacher_id == SummaryShare.shared_by)
            & (StudentTeacher.student_id == user.id)
            & (StudentTeacher.course_id == Summary.course_id),
        )
        .where(Summary.id == summary_id, SummaryShare.student_id == user.id)
    )
    if shared is not None:
        return shared, True
    raise ProblemError(404, "not_found", "Özet bulunamadı.")


@router.get("/courses/{course_id}/summaries", response_model=list[SummaryOut])
async def list_summaries(course: OwnCourse, user: Student, session: Session) -> list[SummaryOut]:
    active_share = (
        select(SummaryShare.summary_id)
        .join(
            StudentTeacher,
            (StudentTeacher.teacher_id == SummaryShare.shared_by)
            & (StudentTeacher.student_id == user.id)
            & (StudentTeacher.course_id == Summary.course_id),
        )
        .where(
            SummaryShare.summary_id == Summary.id,
            SummaryShare.student_id == user.id,
        )
        .correlate(Summary)
        .exists()
    )
    rows = list(
        await session.execute(
            select(Summary, active_share.label("is_shared"))
            .where(
                Summary.course_id == course.id,
                or_(Summary.student_id == user.id, active_share),
            )
            .order_by(Summary.created_at.desc(), Summary.id)
        )
    )
    summaries = [row[0] for row in rows]
    shared_ids = {row[0].id for row in rows if row[1] and row[0].student_id != user.id}
    return await summaries_out(session, summaries, shared_ids=shared_ids)


@router.post("/courses/{course_id}/summaries", response_model=SummaryOut, status_code=202)
async def create_summary(
    selection: CreateSummaryRequest,
    course: OwnCourse,
    user: Student,
    session: Session,
    gateway: Annotated[Gateway, Depends(get_gateway)],
) -> SummaryOut:
    # The limit check uses its own short session. Give the connection of this request back
    # first, so that parallel requests do not hold one connection each and wait for a second
    # one (deployment.md, section 4).
    await session.commit()
    await check_token_limit(gateway, user)
    # The account deletion locks the user, then the sources (deletion.py). Take the same order,
    # so the two never wait for each other.
    await lock_user(session, user)
    await check_selection(session, user, course.id, selection.source_ids)
    await _check_topics(session, course.id, selection.topic_ids)
    job = Job(user_id=user.id, type="summary", status="waiting")
    session.add(job)
    await session.flush()
    summary = Summary(
        student_id=user.id,
        course_id=course.id,
        job_id=job.id,
        source_count=len(selection.source_ids),
        style=selection.style,
        custom_prompt=selection.custom_prompt,
    )
    session.add(summary)
    await session.flush()
    session.add_all(
        SummarySource(summary_id=summary.id, source_id=source_id)
        for source_id in selection.source_ids
    )
    session.add_all(
        SummaryTopic(summary_id=summary.id, topic_id=topic_id) for topic_id in selection.topic_ids
    )
    await session.commit()
    async with queue.connect() as redis:
        await queue.enqueue(redis, job.id)
    await session.refresh(summary)
    return (await summaries_out(session, [summary]))[0]


@router.get("/summaries/{summary_id}", response_model=SummaryOut)
async def get_summary(summary_id: uuid.UUID, user: Student, session: Session) -> SummaryOut:
    summary, is_shared = await _accessible_summary(session, summary_id, user)
    shared_ids = {summary.id} if is_shared else set()
    return (await summaries_out(session, [summary], shared_ids=shared_ids))[0]


@router.get(
    "/summaries/{summary_id}/pdf",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
)
async def download_summary_pdf(summary_id: uuid.UUID, user: Student, session: Session) -> Response:
    summary, _ = await _accessible_summary(session, summary_id, user)
    status = await session.scalar(select(Job.status).where(Job.id == summary.job_id))
    if status != "done" or not summary.pdf_storage_key:
        raise ProblemError(409, "summary_not_ready", "Özet henüz hazır değil.")
    key = summary.pdf_storage_key
    await session.commit()  # A slow storage read must not keep a connection.
    # A storage error is a 500: the contract has no other answer for it.
    pdf = await get_storage().read(key)
    return Response(
        pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": 'inline; filename="ozet.pdf"'},
    )

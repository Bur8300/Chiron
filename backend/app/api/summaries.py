"""Summary endpoints of the contract (WBS-5.3, FR-21, summary-quiz.md section 1).

createSummary starts a `summary` job. The worker makes the PDF (app/ai/summary.py).
"""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.gateway import Gateway, get_gateway
from app.api.deps import OwnCourse, Session, Student
from app.api.jobs import JobOut
from app.api.problems import ProblemError, check_token_limit
from app.db.models import Job, Source, Summary, SummarySource, User
from app.services.storage import get_storage
from app.worker import queue

router = APIRouter(prefix="/api/v1", tags=["summaries"])


class SourceSelection(BaseModel):
    """Contract schema `SourceSelection`."""

    source_ids: list[uuid.UUID] = Field(min_length=1)


class SummaryOut(BaseModel):
    """Contract schema `Summary`."""

    id: uuid.UUID
    course_id: uuid.UUID
    source_ids: list[uuid.UUID]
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
    """`SourceSelection`: own sources of the course (404) that are all `ready` (409, FR-16).

    The quiz endpoint (WBS-5.4) uses the same check.
    """
    if len(set(source_ids)) != len(source_ids):
        raise ProblemError(422, "validation_error", "Bir kaynağı iki kez seçtin.")
    statuses = list(
        await session.scalars(
            select(Source.status)
            .where(
                Source.id.in_(source_ids),
                Source.student_id == user.id,
                Source.course_id == course_id,
            )
            # The source cannot be deleted before the job and its links are saved.
            .with_for_update(read=True)
        )
    )
    if len(statuses) != len(source_ids):
        raise ProblemError(404, "source_not_found", "Kaynak bulunamadı.")
    if any(status != "ready" for status in statuses):
        raise ProblemError(409, "source_not_ready", "Seçtiğin kaynaklardan biri hazır değil.")


async def _out(session: AsyncSession, summaries: list[Summary]) -> list[SummaryOut]:
    ids = [summary.id for summary in summaries]
    links = await session.execute(
        select(SummarySource.summary_id, SummarySource.source_id)
        .where(SummarySource.summary_id.in_(ids))
        .order_by(SummarySource.source_id)
    )
    sources: dict[uuid.UUID, list[uuid.UUID]] = {summary_id: [] for summary_id in ids}
    for summary_id, source_id in links:
        sources[summary_id].append(source_id)
    jobs = {
        job.id: job
        for job in await session.scalars(
            select(Job).where(Job.id.in_([summary.job_id for summary in summaries]))
        )
    }
    return [
        SummaryOut(
            id=summary.id,
            course_id=summary.course_id,
            source_ids=sources[summary.id],
            job=JobOut.model_validate(jobs[summary.job_id]),
            created_at=summary.created_at,
        )
        for summary in summaries
    ]


async def _own_summary(session: AsyncSession, summary_id: uuid.UUID, user: User) -> Summary:
    # The same answer for a summary of another student (access design 6.1, as getJob).
    summary = await session.scalar(
        select(Summary).where(Summary.id == summary_id, Summary.student_id == user.id)
    )
    if summary is None:
        raise ProblemError(404, "not_found", "Özet bulunamadı.")
    return summary


@router.get("/courses/{course_id}/summaries", response_model=list[SummaryOut])
async def list_summaries(course: OwnCourse, user: Student, session: Session) -> list[SummaryOut]:
    summaries = await session.scalars(
        select(Summary)
        .where(Summary.student_id == user.id, Summary.course_id == course.id)
        .order_by(Summary.created_at.desc(), Summary.id)
    )
    return await _out(session, list(summaries))


@router.post("/courses/{course_id}/summaries", response_model=SummaryOut, status_code=202)
async def create_summary(
    selection: SourceSelection,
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
    job = Job(user_id=user.id, type="summary", status="waiting")
    session.add(job)
    await session.flush()
    summary = Summary(
        student_id=user.id,
        course_id=course.id,
        job_id=job.id,
        source_count=len(selection.source_ids),
    )
    session.add(summary)
    await session.flush()
    session.add_all(
        SummarySource(summary_id=summary.id, source_id=source_id)
        for source_id in selection.source_ids
    )
    await session.commit()
    async with queue.connect() as redis:
        await queue.enqueue(redis, job.id)
    await session.refresh(summary)
    return (await _out(session, [summary]))[0]


@router.get("/summaries/{summary_id}", response_model=SummaryOut)
async def get_summary(summary_id: uuid.UUID, user: Student, session: Session) -> SummaryOut:
    return (await _out(session, [await _own_summary(session, summary_id, user)]))[0]


@router.get(
    "/summaries/{summary_id}/pdf",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
)
async def download_summary_pdf(summary_id: uuid.UUID, user: Student, session: Session) -> Response:
    summary = await _own_summary(session, summary_id, user)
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

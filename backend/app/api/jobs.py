"""Job status and retry: getJob and retryJob in the contract (WBS-1.7, FR-01, FR-25)."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.gateway import Gateway, get_gateway
from app.api.deps import Session, Student, require_role
from app.api.problems import ProblemError, check_token_limit
from app.db.models import Job, Quiz, QuizSource, Source, Summary, SummarySource, User
from app.services.sources.access import usable_by
from app.worker import queue

router = APIRouter(prefix="/api/v1/jobs", tags=["jobs"])

JobViewer = Annotated[User, Depends(require_role("student", "teacher", "administrator"))]


class JobOut(BaseModel):
    """Contract schema `Job`."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    type: Literal["source_processing", "summary", "quiz", "portal_import"]
    status: Literal["waiting", "running", "done", "failed"]
    error_code: str | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime


async def _own_job(session: AsyncSession, job_id: uuid.UUID, user: User) -> Job:
    # A job of another user, or a system job with no user, is "not found", so the API does not
    # tell which ids exist. This is a proposal of the access and privacy design (section 6.1).
    job = await session.scalar(select(Job).where(Job.id == job_id, Job.user_id == user.id))
    if job is None:
        raise ProblemError(404, "not_found", "İş bulunamadı.")
    return job


async def _sources_ready(session: AsyncSession, job: Job) -> bool:
    """The student can still use all selected sources of the job, and they are `ready`.

    The link of a deleted source is gone (ON DELETE CASCADE), so the count of the ready links
    must be the count of the selection (summary-quiz.md 1.2, rule 2).
    """
    if job.type == "summary":
        row, links = Summary, select(SummarySource.source_id).join(Summary)
    else:
        row, links = Quiz, select(QuizSource.source_id).join(Quiz)
    selected = await session.scalar(select(row.source_count).where(row.job_id == job.id))
    links = links.where(row.job_id == job.id)
    statuses = list(
        await session.scalars(
            select(Source.status).where(Source.id.in_(links), usable_by(job.user_id))
        )
    )
    ready = sum(status == "ready" for status in statuses)
    return selected is not None and ready == len(statuses) == selected


@router.get("/{job_id}", response_model=JobOut)
async def get_job(job_id: uuid.UUID, user: JobViewer, session: Session) -> Job:
    return await _own_job(session, job_id, user)


@router.post("/{job_id}/retry", response_model=JobOut, status_code=202)
async def retry_job(
    job_id: uuid.UUID,
    user: Student,
    session: Session,
    gateway: Annotated[Gateway, Depends(get_gateway)],
) -> Job:
    # The limit check uses its own short session. Give the connection of this request back
    # first (deployment.md, section 4). Rule 3 (FR-37).
    await session.commit()
    await check_token_limit(gateway, user)
    job = await _own_job(session, job_id, user)
    if job.status != "failed":
        raise ProblemError(409, "job_not_failed", "Bu iş başarısız olmadı.")
    if job.type not in ("summary", "quiz"):
        raise ProblemError(409, "job_not_retryable", "Bu iş tekrar çalıştırılamaz.")
    if not await _sources_ready(session, job):
        raise ProblemError(409, "source_not_ready", "Seçtiğin kaynaklardan biri hazır değil.")
    job.status = "waiting"
    job.error_code = job.error_message = job.started_at = job.finished_at = None
    await session.commit()
    await session.refresh(job)
    # ponytail: a new Redis pool for each retry. Retries are rare. Move to one client in the
    # app `lifespan` when #118 (gateway) adds it.
    async with queue.connect() as redis:
        await queue.enqueue(redis, job.id)
    return job

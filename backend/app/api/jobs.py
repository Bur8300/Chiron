"""Job status and retry: getJob and retryJob in the contract (WBS-1.7, FR-01, FR-25)."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.problems import ProblemError
from app.db.models import Job, Quiz, QuizSource, Source, Summary, SummarySource, User
from app.db.session import get_session
from app.worker import queue

router = APIRouter(prefix="/api/v1/jobs", tags=["jobs"])

CurrentUser = Annotated[User, Depends(get_current_user)]
Session = Annotated[AsyncSession, Depends(get_session)]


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


def _require_role(user: User, *roles: str) -> None:
    if user.role not in roles:
        raise ProblemError(403, "forbidden", "Bu işlem için yetkin yok.")


async def _sources_ready(session: AsyncSession, job: Job) -> bool:
    """All selected sources of a summary or quiz job are `ready`, and there is at least one."""
    if job.type == "summary":
        links = select(SummarySource.source_id).join(Summary).where(Summary.job_id == job.id)
    else:
        links = select(QuizSource.source_id).join(Quiz).where(Quiz.job_id == job.id)
    statuses = list(await session.scalars(select(Source.status).where(Source.id.in_(links))))
    return bool(statuses) and all(status == "ready" for status in statuses)


@router.get("/{job_id}", response_model=JobOut)
async def get_job(job_id: uuid.UUID, user: CurrentUser, session: Session) -> Job:
    _require_role(user, "student", "administrator")
    return await _own_job(session, job_id, user)


@router.post("/{job_id}/retry", response_model=JobOut, status_code=202)
async def retry_job(job_id: uuid.UUID, user: CurrentUser, session: Session) -> Job:
    _require_role(user, "student")
    job = await _own_job(session, job_id, user)
    if job.status != "failed":
        raise ProblemError(409, "job_not_failed", "Bu iş başarısız olmadı.")
    if job.type not in ("summary", "quiz"):
        raise ProblemError(409, "job_not_retryable", "Bu iş tekrar çalıştırılamaz.")
    if not await _sources_ready(session, job):
        raise ProblemError(409, "source_not_ready", "Seçtiğin kaynaklardan biri hazır değil.")
    # ponytail: no monthly token limit check (contract 429). It needs the gateway (WBS-8.3).
    job.status = "waiting"
    job.error_code = job.error_message = job.started_at = job.finished_at = None
    await session.commit()
    await session.refresh(job)
    # ponytail: a new Redis pool for each retry. Retries are rare. Move to one client in the
    # app `lifespan` when #118 (gateway) adds it.
    async with queue.connect() as redis:
        await queue.enqueue(redis, job.id)
    return job

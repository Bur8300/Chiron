"""Source endpoints of the contract (WBS-4.3, sources.md section 5; FR-13 to FR-17)."""

import asyncio
import logging
import re
import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Select, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.datastructures import FormData, UploadFile
from starlette.exceptions import HTTPException

from app.ai.rag.errors import MESSAGES, STORAGE_UNAVAILABLE
from app.ai.rag.office import detect_format
from app.api.deps import OwnCourse, Session, Student
from app.api.problems import ProblemError
from app.db.models import MAX_SOURCE_BYTES, Job, Source, SourceShare, StorageDeletion, User
from app.services.deletion import record_files
from app.services.sources.access import usable_by
from app.services.storage import StorageError, get_storage, new_source_key
from app.worker import queue

router = APIRouter(prefix="/api/v1", tags=["sources"])

MAX_SOURCES = 20  # For each owner (student or teacher) and course (FR-13).
# The multipart body is a little larger than its file: boundaries, headers and the file name.
MAX_BODY_BYTES = MAX_SOURCE_BYTES + 64 * 1024
MAX_FILE_NAME = 255  # sources.file_name

log = logging.getLogger(__name__)


class TeacherRef(BaseModel):
    """Contract schema `TeacherRef`."""

    id: uuid.UUID
    full_name: str


class SourceOut(BaseModel):
    """Contract schema `Source`."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    course_id: uuid.UUID
    file_name: str
    format: Literal["pdf", "docx", "pptx"]
    size_bytes: int
    status: Literal["processing", "ready", "failed"]
    failure_code: str | None
    failure_message: str | None
    job_id: uuid.UUID | None
    shared_by: TeacherRef | None = None
    created_at: datetime


def _not_found() -> ProblemError:
    # The same for a source of another student, so the API does not tell which IDs exist.
    return ProblemError(404, "not_found", "Kaynak bulunamadı.")


def _too_large() -> ProblemError:
    return ProblemError(
        413, "file_too_large", "Dosya 32 MB'tan büyük. Dosyayı parçalara böl ve tekrar yükle."
    )


def _unsupported() -> ProblemError:
    return ProblemError(
        415,
        "unsupported_format",
        "Bu dosya kabul edilmiyor. Kabul edilen biçimler: PDF, DOCX ve PPTX.",
    )


def _not_stored() -> ProblemError:
    return ProblemError(
        503, STORAGE_UNAVAILABLE, "Dosya şu anda kaydedilemiyor. Lütfen tekrar dene."
    )


async def get_own_source(source_id: uuid.UUID, user: Student, session: Session) -> Source:
    """`x-access: own` for a source."""
    source = await session.scalar(
        select(Source).where(Source.id == source_id, Source.student_id == user.id)
    )
    if source is None:
        raise _not_found()
    return source


OwnSource = Annotated[Source, Depends(get_own_source)]


def _visible(student_id: uuid.UUID) -> Select[tuple[Source, User]]:
    """The own sources in each state, and the shared sources that are `ready`. With the owner."""
    return (
        select(Source, User)
        .join(User, User.id == Source.student_id)
        .where(
            usable_by(student_id),
            or_(Source.student_id == student_id, Source.status == "ready"),
        )
    )


def _out(source: Source, owner: User, student_id: uuid.UUID) -> SourceOut:
    out = SourceOut.model_validate(source)
    if owner.id != student_id:
        out.shared_by = TeacherRef(id=owner.id, full_name=f"{owner.first_name} {owner.last_name}")
    return out


async def read_upload(request: Request) -> tuple[str, bytes, FormData]:
    """The name and the content of the part `file`, and the form with all parts. Stops reading
    after the size limit.

    The endpoint has no `UploadFile` parameter: FastAPI reads the whole body of such an endpoint
    before it checks the user, and it has no size limit.
    """
    read = 0

    async def receive():
        nonlocal read
        message = await request.receive()
        read += len(message.get("body", b""))
        if read > MAX_BODY_BYTES:
            raise _too_large()
        return message

    try:
        async with Request(request.scope, receive).form(max_files=1) as form:
            file = form.get("file")
            if not isinstance(file, UploadFile):
                raise _unsupported()
            if file.size > MAX_SOURCE_BYTES:
                raise _too_large()
            return file.filename or "", await file.read(), form
    except HTTPException as error:  # The body is not valid multipart data.
        raise _unsupported() from error


def _clean_name(name: str, file_format: str) -> str:
    """The base name without a path and control characters (PostgreSQL refuses NUL)."""
    name = "".join(char for char in re.split(r"[/\\]", name)[-1] if char.isprintable())
    if len(name) > MAX_FILE_NAME:
        extension = f".{file_format}"
        name = name[: MAX_FILE_NAME - len(extension)] + extension
    return name or f"kaynak.{file_format}"


@router.post("/courses/{course_id}/sources", response_model=SourceOut, status_code=202)
async def upload_source(
    course: OwnCourse, user: Student, session: Session, request: Request
) -> Source:
    # End the transaction of the access check. A slow upload must not keep a connection.
    await session.commit()
    name, data, _ = await read_upload(request)
    return await save_source(session, user.id, course.id, name, data)


async def save_source(
    session: AsyncSession,
    owner_id: uuid.UUID,
    course_id: uuid.UUID,
    name: str,
    data: bytes,
    shares: Sequence[SourceShare] = (),
) -> Source:
    """Check and store the file, save the source with its shares, and start its job."""
    # Only .pdf, .docx and .pptx, and the content must match the extension (decision of Metin,
    # 19.12.2026; rag.md section 3, FR-14). Opening a ZIP directory with many members takes
    # seconds, so it runs in a thread and the API can answer other requests (review of #177).
    file_format = await asyncio.to_thread(detect_format, data)
    if file_format is None or not name.lower().endswith(f".{file_format}"):
        raise _unsupported()
    # Two uploads at the same time can both pass this check. This is accepted (sources.md 5.1).
    count = await session.scalar(
        select(func.count()).where(Source.student_id == owner_id, Source.course_id == course_id)
    )
    if count >= MAX_SOURCES:
        raise ProblemError(
            409,
            "source_limit_reached",
            f"Bu derste {MAX_SOURCES} kaynağın var. Yeni kaynak için önce birini sil.",
        )

    # This order leaves no file without a row, also if the API stops in the middle
    # (assignments.md section 3.1). If a later step fails, the cleanup deletes the file.
    key = new_source_key(file_format)
    await record_files(session, [key])
    await session.commit()
    try:
        await get_storage().write(key, data)
    except StorageError as error:
        log.error("The file %s cannot be stored: %s", key, error)
        raise _not_stored() from error

    job = Job(user_id=owner_id, type="source_processing", status="waiting")
    session.add(job)
    await session.flush()
    source = Source(
        student_id=owner_id,
        course_id=course_id,
        file_name=_clean_name(name, file_format),
        format=file_format,
        size_bytes=len(data),
        storage_key=key,
        status="processing",
        job_id=job.id,
    )
    session.add(source)
    await session.flush()
    for share in shares:
        share.source_id = source.id
    session.add_all(shares)
    kept = await session.scalar(
        delete(StorageDeletion)
        .where(StorageDeletion.storage_key == key)
        .returning(StorageDeletion.storage_key)
    )
    if kept is None:
        # The upload was slower than the age limit of the cleanup, so the file can be deleted.
        # Write the key again: the file can also be stored after the cleanup.
        await session.rollback()
        await record_files(session, [key])
        await session.commit()
        log.error("The cleanup took the file %s during its upload.", key)
        raise _not_stored()
    await session.commit()
    async with queue.connect() as redis:
        await queue.enqueue(redis, job.id)
    return source


@router.get("/courses/{course_id}/sources", response_model=list[SourceOut])
async def list_sources(course: OwnCourse, user: Student, session: Session) -> list[SourceOut]:
    rows = await session.execute(
        _visible(user.id)
        .where(Source.course_id == course.id)
        .order_by(Source.created_at.desc(), Source.id)
    )
    return [_out(source, owner, user.id) for source, owner in rows]


@router.get("/sources/{source_id}", response_model=SourceOut)
async def get_source(source_id: uuid.UUID, user: Student, session: Session) -> SourceOut:
    row = (await session.execute(_visible(user.id).where(Source.id == source_id))).one_or_none()
    if row is None:
        raise _not_found()
    source, owner = row
    return _out(source, owner, user.id)


@router.delete("/sources/{source_id}", status_code=204)
async def delete_source(source_id: uuid.UUID, user: Student, session: Session) -> None:
    await remove_source(session, source_id, user.id)


async def remove_source(session: AsyncSession, source_id: uuid.UUID, owner_id: uuid.UUID) -> None:
    """Delete an own source. The database deletes the passages and the shares. The cleanup of
    the worker deletes the file."""
    key = await session.scalar(
        delete(Source)
        .where(Source.id == source_id, Source.student_id == owner_id)
        .returning(Source.storage_key)
    )
    if key is None:
        raise _not_found()
    await record_files(session, [key])
    await session.commit()


@router.get("/sources/{source_id}/file")
async def download_source_file(source: OwnSource, session: Session) -> Response:
    await session.commit()  # Do not keep a connection during the download from the storage.
    try:
        data = await get_storage().read(source.storage_key)
    except StorageError as error:
        log.error("The file of source %s cannot be read: %s", source.id, error)
        raise ProblemError(503, STORAGE_UNAVAILABLE, MESSAGES[STORAGE_UNAVAILABLE]) from error
    # RFC 5987: the name can have Turkish letters and quotes.
    name = quote(source.file_name, safe="")
    return Response(
        data,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}"},
    )

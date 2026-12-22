"""Assignments, account deletion and portal import of an administrator.

WBS-2.3 (FR-07 to FR-09, UC-02) and `startImport` of WBS-3.3 (FR-12, UC-02 A2).
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.deps import Session, require_role
from app.api.jobs import JobOut
from app.api.me import SubjectOut
from app.api.problems import ProblemError
from app.db.models import Job, User
from app.services import assignments, deletion
from app.worker import queue

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])

Administrator = Annotated[User, Depends(require_role("administrator"))]


class AdministratorOut(BaseModel):
    id: uuid.UUID
    full_name: str


class StudentRef(BaseModel):
    id: uuid.UUID
    full_name: str
    class_name: str


class TeacherOut(BaseModel):
    id: uuid.UUID
    full_name: str
    subject: SubjectOut
    students: list[StudentRef]


class MissingSubject(BaseModel):
    subject: SubjectOut
    teacher_name: str | None = None


class UnassignedStudent(StudentRef):
    subjects: list[MissingSubject]


class AssignmentTree(BaseModel):
    administrators: list[AdministratorOut]
    teachers: list[TeacherOut]
    unassigned_students: list[UnassignedStudent]


class TeacherBody(BaseModel):
    teacher_id: uuid.UUID


class AdministratorBody(BaseModel):
    administrator_id: uuid.UUID


def _not_found(detail: str) -> ProblemError:
    # The same answer for a person of another group and for an unknown ID.
    return ProblemError(404, "not_found", detail)


@router.get("/assignments", response_model=AssignmentTree, response_model_exclude_none=True)
async def get_assignments(admin: Administrator, session: Session) -> dict:
    return await assignments.get_tree(session, admin)


@router.put("/students/{student_id}/teacher", status_code=204)
async def set_student_teacher(
    student_id: uuid.UUID, body: TeacherBody, admin: Administrator, session: Session
) -> None:
    if not await assignments.has_student(session, admin, student_id):
        raise _not_found("Öğrenci bulunamadı.")
    if not await assignments.has_teacher(session, admin, body.teacher_id):
        raise ProblemError(409, "teacher_not_in_group", "Bu öğretmen senin grubunda değil.")
    if not await assignments.set_teacher(session, student_id, body.teacher_id):
        raise _not_found("Öğrencinin bu branşta dersi yok.")
    await session.commit()


@router.put("/teachers/{teacher_id}/administrator", status_code=204)
async def set_teacher_administrator(
    teacher_id: uuid.UUID, body: AdministratorBody, admin: Administrator, session: Session
) -> None:
    if not await assignments.move_teacher(session, admin, teacher_id, body.administrator_id):
        raise _not_found("Öğretmen veya yönetici bulunamadı.")
    await session.commit()


@router.put("/students/{student_id}/administrator", status_code=204)
async def set_student_administrator(
    student_id: uuid.UUID, body: AdministratorBody, admin: Administrator, session: Session
) -> None:
    if not await assignments.move_student(session, admin, student_id, body.administrator_id):
        raise _not_found("Öğrenci veya yönetici bulunamadı.")
    await session.commit()


@router.delete("/users/{user_id}", status_code=204)
async def delete_user(user_id: uuid.UUID, admin: Administrator, session: Session) -> None:
    user = await session.get(User, user_id)
    if user is not None and user.role == "administrator":
        raise ProblemError(403, "forbidden", "Yönetici hesapları silinemez.")
    if not (
        await assignments.has_student(session, admin, user_id)
        or await assignments.has_teacher(session, admin, user_id)
    ):
        raise _not_found("Kullanıcı bulunamadı.")
    await deletion.delete_user(session, user_id)
    await session.commit()


@router.post("/imports", response_model=JobOut, status_code=202)
async def start_import(admin: Administrator, session: Session) -> Job:
    """The worker runs the import (`app.services.portal.setup.run_import_job`)."""
    job = Job(user_id=admin.id, type="portal_import", status="waiting")
    session.add(job)
    await session.commit()
    await session.refresh(job)
    # ponytail: a new Redis pool for each import, like retryJob. Imports are rare.
    async with queue.connect() as redis:
        await queue.enqueue(redis, job.id)
    return job

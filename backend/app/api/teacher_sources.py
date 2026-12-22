"""Teacher source endpoints of the contract (#187, FR-42, FR-07; sources.md section 5.6)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.datastructures import FormData

from app.api.courses import Named
from app.api.deps import Session, Teacher
from app.api.problems import ProblemError
from app.api.sources import SourceOut, read_upload, remove_source, save_source
from app.db.models import Course, SchoolClass, Source, SourceShare, StudentTeacher, Subject, User

router = APIRouter(prefix="/api/v1/teacher", tags=["teacher"])


class TeacherCourse(BaseModel):
    """Contract schema `TeacherCourse`."""

    id: uuid.UUID
    name: str
    subject: Named
    classes: list[Named]


async def get_teacher_course(course_id: uuid.UUID, user: Teacher, session: Session) -> Course:
    """`x-access: assigned` for a course: it is of the subject of the teacher (FR-07)."""
    course = await session.scalar(
        select(Course).where(Course.id == course_id, Course.subject_id == user.subject_id)
    )
    if course is None:
        raise ProblemError(404, "not_found", "Ders bulunamadı.")
    return course


AssignedCourse = Annotated[Course, Depends(get_teacher_course)]


def _invalid_target() -> ProblemError:
    return ProblemError(422, "validation_error", "Sınıf veya öğrenci seç. İkisini birlikte seçme.")


def _read_target(form: FormData) -> tuple[uuid.UUID | None, list[uuid.UUID]]:
    """The class or the students of the form: exactly one of them, and no student two times."""
    try:
        classes = [uuid.UUID(value) for value in form.getlist("class_id")]
        students = [uuid.UUID(value) for value in form.getlist("student_ids")]
    except (ValueError, AttributeError) as error:  # AttributeError: the part is a file.
        raise _invalid_target() from error
    if len(classes) + bool(students) != 1 or len(set(students)) != len(students):
        raise _invalid_target()
    return (classes[0] if classes else None), students


async def _shares(
    session: AsyncSession, teacher_id: uuid.UUID, course_id: uuid.UUID, form: FormData
) -> list[SourceShare]:
    """The shares for the target of the form. All its students are assigned to the teacher."""
    class_id, student_ids = _read_target(form)
    target = User.class_id == class_id if class_id else User.id.in_(student_ids)
    assigned = list(
        await session.scalars(
            select(User.id)
            .join(StudentTeacher, StudentTeacher.student_id == User.id)
            .where(
                StudentTeacher.teacher_id == teacher_id,
                StudentTeacher.course_id == course_id,
                target,
            )
        )
    )
    # A class needs one student or more of the teacher. The same answer for an unknown ID.
    if not assigned or (student_ids and len(assigned) != len(student_ids)):
        raise ProblemError(404, "not_found", "Sınıf veya öğrenci bulunamadı.")
    if class_id:
        return [SourceShare(course_id=course_id, shared_by=teacher_id, class_id=class_id)]
    return [
        SourceShare(course_id=course_id, shared_by=teacher_id, student_id=student_id)
        for student_id in student_ids
    ]


@router.get("/courses")
async def list_teacher_courses(user: Teacher, session: Session) -> list[TeacherCourse]:
    """All courses of the subject, each with the classes of the assigned students."""
    rows = await session.execute(
        select(Course, Subject)
        .join(Subject, Subject.id == Course.subject_id)
        .where(Course.subject_id == user.subject_id)
        .order_by(Course.name, Course.id)
    )
    courses = {
        course.id: TeacherCourse(
            id=course.id,
            name=course.name,
            subject=Named(id=subject.id, name=subject.name),
            classes=[],
        )
        for course, subject in rows
    }
    classes = await session.execute(
        select(StudentTeacher.course_id, SchoolClass.id, SchoolClass.name)
        .join(User, User.id == StudentTeacher.student_id)
        .join(SchoolClass, SchoolClass.id == User.class_id)
        .where(StudentTeacher.teacher_id == user.id, StudentTeacher.course_id.in_(courses))
        .distinct()
        .order_by(SchoolClass.name, SchoolClass.id)
    )
    for course_id, class_id, name in classes:
        courses[course_id].classes.append(Named(id=class_id, name=name))
    return list(courses.values())


@router.get("/courses/{course_id}/sources", response_model=list[SourceOut])
async def list_teacher_sources(
    course: AssignedCourse, user: Teacher, session: Session
) -> list[Source]:
    sources = await session.scalars(
        select(Source)
        .where(Source.student_id == user.id, Source.course_id == course.id)
        .order_by(Source.created_at.desc(), Source.id)
    )
    return list(sources)


@router.post("/courses/{course_id}/sources", response_model=SourceOut, status_code=202)
async def upload_teacher_source(
    course: AssignedCourse, user: Teacher, session: Session, request: Request
) -> Source:
    # End the transaction of the access check. A slow upload must not keep a connection.
    await session.commit()
    name, data, form = await read_upload(request)
    shares = await _shares(session, user.id, course.id, form)
    await session.commit()  # The check of the file format can take seconds.
    return await save_source(session, user.id, course.id, name, data, shares)


@router.delete("/sources/{source_id}", status_code=204)
async def delete_teacher_source(source_id: uuid.UUID, user: Teacher, session: Session) -> None:
    await remove_source(session, source_id, user.id)

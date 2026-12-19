"""Student course list and curriculum."""

from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import OwnCourse, Session, Student
from app.db.models import Course, SchoolClass, Subject, TeachingAssignment, Topic, Unit

router = APIRouter(prefix="/api/v1", tags=["courses"])


class Named(BaseModel):
    id: UUID
    name: str


class CourseSummary(Named):
    subject: Named
    class_name: str


class CourseUnit(Named):
    topics: list[Named]


class CourseDetail(CourseSummary):
    units: list[CourseUnit]


def _courses(class_id: UUID | None):
    return (
        select(Course, Subject, SchoolClass.name)
        .select_from(Course)
        .join(Subject, Subject.id == Course.subject_id)
        .join(TeachingAssignment, TeachingAssignment.course_id == Course.id)
        .join(SchoolClass, SchoolClass.id == TeachingAssignment.class_id)
        .where(SchoolClass.id == class_id)
        .order_by(Course.name, Course.id)
    )


def _summary(course: Course, subject: Subject, class_name: str) -> CourseSummary:
    return CourseSummary(
        id=course.id,
        name=course.name,
        class_name=class_name,
        subject=Named(id=subject.id, name=subject.name),
    )


@router.get("/courses")
async def list_courses(user: Student, session: Session) -> list[CourseSummary]:
    rows = await session.execute(_courses(user.class_id))
    return [_summary(*row) for row in rows]


@router.get("/courses/{course_id}")
async def get_course(course: OwnCourse, user: Student, session: Session) -> CourseDetail:
    row = (await session.execute(_courses(user.class_id).where(Course.id == course.id))).one()
    rows = await session.execute(
        select(Unit, Topic)
        .outerjoin(Topic, Topic.unit_id == Unit.id)
        .where(Unit.course_id == course.id)
        .order_by(Unit.position, Topic.position)
    )
    units: dict[UUID, CourseUnit] = {}
    for unit, topic in rows:
        if unit.id not in units:
            units[unit.id] = CourseUnit(id=unit.id, name=unit.name, topics=[])
        if topic is not None:
            units[unit.id].topics.append(Named(id=topic.id, name=topic.name))
    return CourseDetail(**_summary(*row).model_dump(), units=list(units.values()))

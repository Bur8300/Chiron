"""Assignments of students, teachers and administrators (WBS-2.3, FR-07, FR-08, UC-02).

See docs/design/assignments.md. The caller commits.
"""

import uuid
from typing import Any

from sqlalchemy import select, union, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.db.models import (
    Course,
    SchoolClass,
    StudentAdministrator,
    StudentTeacher,
    Subject,
    TeacherAdministrator,
    TeachingAssignment,
    User,
)


async def has_student(session: AsyncSession, admin: User, student_id: uuid.UUID) -> bool:
    """It locks the assignment until the commit, so the student cannot leave the group before."""
    row = await session.get(StudentAdministrator, student_id, with_for_update=True)
    return row is not None and row.administrator_id == admin.id


async def has_teacher(session: AsyncSession, admin: User, teacher_id: uuid.UUID) -> bool:
    """It locks the assignment until the commit, so the teacher cannot leave the group before."""
    row = await session.get(TeacherAdministrator, teacher_id, with_for_update=True)
    return row is not None and row.administrator_id == admin.id


def _name(user: User) -> str:
    return f"{user.first_name} {user.last_name}"


def _student(student: User, class_name: str | None) -> dict[str, Any]:
    return {"id": student.id, "full_name": _name(student), "class_name": class_name or ""}


async def get_tree(session: AsyncSession, admin: User) -> dict[str, Any]:
    """The contract schema `AssignmentTree`."""
    by_name = (User.first_name, User.last_name, User.id)
    administrators = await session.scalars(
        select(User).where(User.role == "administrator", User.id != admin.id).order_by(*by_name)
    )
    teachers = {
        teacher.id: {
            "id": teacher.id,
            "full_name": _name(teacher),
            "subject": subject,
            "students": [],
        }
        for teacher, subject in await session.execute(
            select(User, Subject)
            .join(TeacherAdministrator, TeacherAdministrator.teacher_id == User.id)
            .join(Subject, Subject.id == User.subject_id)
            .where(TeacherAdministrator.administrator_id == admin.id)
            .order_by(*by_name)
        )
    }

    own_students = (
        select(User, SchoolClass.name)
        .join(StudentAdministrator, StudentAdministrator.student_id == User.id)
        .outerjoin(SchoolClass, SchoolClass.id == User.class_id)
        .where(StudentAdministrator.administrator_id == admin.id)
        .order_by(*by_name)
    )
    # DISTINCT: a teacher can teach a student in two courses of the subject.
    pairs = own_students.add_columns(StudentTeacher.teacher_id).join(
        StudentTeacher, StudentTeacher.student_id == User.id
    )
    for student, class_name, teacher_id in await session.execute(pairs.distinct()):
        if teacher_id in teachers:
            teachers[teacher_id]["students"].append(_student(student, class_name))

    # Each course of the class, with the teacher of the student in this course.
    teacher = aliased(User)
    courses = (
        own_students.add_columns(Subject, teacher)
        .outerjoin(TeachingAssignment, TeachingAssignment.class_id == User.class_id)
        .outerjoin(Course, Course.id == TeachingAssignment.course_id)
        .outerjoin(Subject, Subject.id == Course.subject_id)
        .outerjoin(
            StudentTeacher,
            (StudentTeacher.student_id == User.id) & (StudentTeacher.course_id == Course.id),
        )
        .outerjoin(teacher, teacher.id == StudentTeacher.teacher_id)
        .order_by(Subject.name, Course.id)
    )
    unassigned: dict[uuid.UUID, dict[str, Any]] = {}
    for student, class_name, subject, current in await session.execute(courses):
        if current is not None and current.id in teachers:
            continue
        item = unassigned.setdefault(student.id, _student(student, class_name) | {"subjects": {}})
        if subject is not None:
            entry = item["subjects"].setdefault(
                subject.id, {"subject": subject, "teacher_name": None}
            )
            if current is not None:
                entry["teacher_name"] = _name(current)
    return {
        "administrators": [{"id": a.id, "full_name": _name(a)} for a in administrators],
        "teachers": list(teachers.values()),
        "unassigned_students": [
            item | {"subjects": list(item["subjects"].values())} for item in unassigned.values()
        ],
    }


async def set_teacher(session: AsyncSession, student_id: uuid.UUID, teacher_id: uuid.UUID) -> bool:
    """The teacher takes the student in all courses of the subject. False: there is no course."""
    subject_id = select(User.subject_id).where(User.id == teacher_id).scalar_subquery()
    class_courses = (
        select(TeachingAssignment.course_id)
        .join(User, User.class_id == TeachingAssignment.class_id)
        .where(User.id == student_id)
    )
    # Also rows of an old class. Otherwise the old teacher still sees the student.
    old_courses = select(StudentTeacher.course_id).where(StudentTeacher.student_id == student_id)
    course_ids = await session.scalars(
        select(Course.id).where(
            Course.subject_id == subject_id, Course.id.in_(union(class_courses, old_courses))
        )
    )
    rows = [
        {"student_id": student_id, "course_id": course_id, "teacher_id": teacher_id}
        for course_id in course_ids
    ]
    if not rows:
        return False
    statement = insert(StudentTeacher).values(rows)
    await session.execute(
        statement.on_conflict_do_update(
            index_elements=["student_id", "course_id"],
            set_={"teacher_id": statement.excluded.teacher_id},
        )
    )
    return True


async def _move(session: AsyncSession, admin: User, target_id: uuid.UUID, table, person) -> bool:
    """One statement checks the group and moves the person. False: nothing moved."""
    is_administrator = (
        select(User.id).where(User.id == target_id, User.role == "administrator").exists()
    )
    moved = await session.scalar(
        update(table)
        .where(person, table.administrator_id == admin.id, is_administrator)
        .values(administrator_id=target_id)
        .returning(table.administrator_id)
    )
    return moved is not None


async def move_teacher(
    session: AsyncSession, admin: User, teacher_id: uuid.UUID, target_id: uuid.UUID
) -> bool:
    person = TeacherAdministrator.teacher_id == teacher_id
    return await _move(session, admin, target_id, TeacherAdministrator, person)


async def move_student(
    session: AsyncSession, admin: User, student_id: uuid.UUID, target_id: uuid.UUID
) -> bool:
    person = StudentAdministrator.student_id == student_id
    return await _move(session, admin, target_id, StudentAdministrator, person)

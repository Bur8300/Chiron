"""Which sources a student can use (FR-07, FR-16, FR-42; sources.md section 5.6)."""

import uuid

from sqlalchemy import ColumnElement, or_, select

from app.db.models import Source, SourceShare, StudentTeacher, User


def usable_by(student_id: uuid.UUID) -> ColumnElement[bool]:
    """A condition on `Source`: an own source, or a source that a teacher shared.

    A share with a class reaches only the students of the class that the teacher has in this
    course. The condition reads the class and the teacher of the student now, not at the time of
    the share: a student who moves to another teacher loses the source (decision of Burak,
    22.12.2026).

    Use it only to read. To delete a source or to download its file, check the owner.
    """
    class_id = select(User.class_id).where(User.id == student_id).scalar_subquery()
    shared = (
        select(SourceShare.id)
        .join(StudentTeacher, StudentTeacher.teacher_id == SourceShare.shared_by)
        .where(
            SourceShare.source_id == Source.id,
            or_(SourceShare.student_id == student_id, SourceShare.class_id == class_id),
            StudentTeacher.student_id == student_id,
            StudentTeacher.course_id == Source.course_id,
        )
        .correlate(Source)
        .exists()
    )
    return or_(Source.student_id == student_id, shared)

"""Import the portal data into the database: `python -m app.services.portal.setup` (WBS-3.3).

The setup import (FR-12, portal data design section 4) runs it once on an empty database.
A second run adds only what is new, so it is safe to run again:

- School data (subjects, classes, courses, units, topics, assessments) is added when the
  portal ID is new.
- Users are added when the portal ID is new. A deleted user comes back as a new account
  that is not active (database design, section 1).
- Assignments are added when one of their users is new, and grades only for the new users.
  The assignments of existing users do not change, because administrators keep them up to
  date in Chiron (FR-08). A new user can only fill a place that has no user, for example the
  course of a deleted teacher who comes back.

The command also prints an activation code for each administrator who is not active (#183).
Administrators give the codes to the other users.

The import reads all portal data first, then writes it in one transaction. If the portal is
not reachable, `PortalUnavailableError` stops the import and nothing changes.

`startImport` (FR-12, UC-02 A2) runs the same import as a `portal_import` job of the worker.
`read_student_grades` reads the grades of one student at activation and login (FR-11).
"""

import asyncio
import logging
import uuid
from collections import defaultdict
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import models as m
from app.db.session import session_factory
from app.services.auth import codes
from app.services.planner import generate_plans_for_missing_students
from app.services.portal.adapter import (
    Grades,
    MockPortal,
    PortalAdapter,
    PortalUnavailableError,
)
from app.worker.runner import HANDLERS, JobError

log = logging.getLogger(__name__)


async def _insert_new(session: AsyncSession, model: type[m.Base], rows: list[dict]) -> None:
    """Insert the rows. Skip a row that already exists (same primary key or unique key)."""
    if rows:
        await session.execute(insert(model).values(rows).on_conflict_do_nothing())


async def _ids(session: AsyncSession, key: Any, only: set | None = None) -> dict[str, uuid.UUID]:
    """Portal ID (or subject name) -> Chiron ID, for the rows of the table of `key`.

    With `only`, read only these portal IDs, not the whole table.
    """
    query = select(key, key.class_.id)
    if only is not None:
        query = query.where(key.in_(list(only)))
    return dict((await session.execute(query)).all())


async def import_portal(session: AsyncSession, portal: PortalAdapter) -> int:
    """Import the portal data and commit. Return the number of new users."""
    school = await portal.get_school()
    users = await portal.list_users()
    assignments = await portal.list_assignments()
    curriculum = await portal.get_curriculum()
    class_grades = [await portal.get_class_grades(c["class_id"]) for c in school["classes"]]

    courses = curriculum["courses"]
    await _insert_new(session, m.Subject, [{"name": s} for s in {c["subject"] for c in courses}])
    subject_ids = await _ids(session, m.Subject.name)
    await _insert_new(
        session,
        m.SchoolClass,
        [
            {
                "portal_class_id": c["class_id"],
                "name": c["name"],
                "grade_level": c["grade_level"],
                "section": c["section"],
            }
            for c in school["classes"]
        ],
    )
    class_ids = await _ids(session, m.SchoolClass.portal_class_id)
    await _insert_new(
        session,
        m.Course,
        [
            {
                "portal_course_id": c["course_id"],
                "name": c["name"],
                "subject_id": subject_ids[c["subject"]],
                "grade_level": c["grade_level"],
            }
            for c in courses
        ],
    )
    course_ids = await _ids(session, m.Course.portal_course_id)
    await _insert_new(
        session,
        m.Unit,
        [
            {
                "portal_unit_id": u["unit_id"],
                "course_id": course_ids[u["course_id"]],
                "position": u["position"],
                "name": u["name"],
            }
            for u in curriculum["units"]
        ],
    )
    unit_ids = await _ids(session, m.Unit.portal_unit_id)
    await _insert_new(
        session,
        m.Topic,
        [
            {
                "portal_topic_id": t["topic_id"],
                "unit_id": unit_ids[t["unit_id"]],
                "position": t["position"],
                "name": t["name"],
            }
            for t in curriculum["topics"]
        ],
    )

    new_users = await _insert_users(session, users, assignments, courses, subject_ids, class_ids)
    user_ids = await _ids(session, m.User.portal_id)
    await _insert_assignments(session, assignments, new_users, user_ids, course_ids, class_ids)
    # The grades of existing students come with the grade read (FR-11).
    await _store_grades(session, class_grades, {p: user_ids[p] for p in new_users})
    await session.execute(
        update(m.User)
        .where(m.User.portal_id.in_(list(new_users)), m.User.role == "student")
        .values(grades_read_at=datetime.now(UTC))
    )
    await session.commit()
    return len(new_users)


async def _insert_users(session, users, assignments, courses, subject_ids, class_ids) -> set[str]:
    """Insert the users with a new portal ID. Return their portal IDs."""
    # users.json has no subject. A teacher gets the subject of the courses they teach.
    course_subject = {c["course_id"]: c["subject"] for c in courses}
    taught: dict[str, set[str]] = defaultdict(set)
    for row in assignments["teaching"]:
        taught[row["teacher_id"]].add(course_subject[row["course_id"]])

    rows, skipped = [], 0
    for user in users:
        subject_id = None
        if user["role"] == "teacher":
            subjects = taught[user["portal_id"]]
            if len(subjects) != 1:  # Each teacher has one subject (migration 0006).
                skipped += 1
                continue
            subject_id = subject_ids[subjects.pop()]
        rows.append(
            {
                "portal_id": user["portal_id"],
                "role": user["role"],
                "first_name": user["first_name"],
                "last_name": user["last_name"],
                "class_id": class_ids.get(user["class_id"]) if user["role"] == "student" else None,
                "subject_id": subject_id,
            }
        )
    if skipped:  # The log does not show portal IDs (session.py).
        log.warning(
            "%d teachers with no subject or more than one subject are not imported.", skipped
        )
    if not rows:
        return set()
    result = await session.execute(
        insert(m.User).values(rows).on_conflict_do_nothing().returning(m.User.portal_id)
    )
    return set(result.scalars())


async def _insert_assignments(session, assignments, new_users, user_ids, course_ids, class_ids):
    await _insert_new(
        session,
        m.TeachingAssignment,
        [
            {
                "course_id": course_ids[t["course_id"]],
                "class_id": class_ids[t["class_id"]],
                "teacher_id": user_ids.get(t["teacher_id"]),
            }
            for t in assignments["teaching"]
        ],
    )
    # The delete of a teacher leaves the course without a teacher (ON DELETE SET NULL).
    for t in assignments["teaching"]:
        if t["teacher_id"] in new_users:
            await session.execute(
                update(m.TeachingAssignment)
                .where(
                    m.TeachingAssignment.course_id == course_ids[t["course_id"]],
                    m.TeachingAssignment.class_id == class_ids[t["class_id"]],
                    m.TeachingAssignment.teacher_id.is_(None),
                )
                .values(teacher_id=user_ids[t["teacher_id"]])
            )
    await _insert_new(
        session,
        m.StudentTeacher,
        [
            {
                "student_id": user_ids[a["student_id"]],
                "course_id": course_ids[a["course_id"]],
                "teacher_id": user_ids[a["teacher_id"]],
            }
            for a in assignments["student_teacher"]
            if (a["student_id"] in new_users or a["teacher_id"] in new_users)
            and a["student_id"] in user_ids
            and a["teacher_id"] in user_ids
        ],
    )
    await _insert_new(
        session,
        m.TeacherAdministrator,
        [
            {"teacher_id": user_ids[a["teacher_id"]], "administrator_id": user_ids[a["admin_id"]]}
            for a in assignments["teacher_admin"]
            if (a["teacher_id"] in new_users or a["admin_id"] in new_users)
            and a["teacher_id"] in user_ids
            and a["admin_id"] in user_ids
        ],
    )
    await _insert_new(
        session,
        m.StudentAdministrator,
        [
            {"student_id": user_ids[a["student_id"]], "administrator_id": user_ids[a["admin_id"]]}
            for a in assignments["student_admin"]
            if (a["student_id"] in new_users or a["admin_id"] in new_users)
            and a["student_id"] in user_ids
            and a["admin_id"] in user_ids
        ],
    )


async def _store_grades(
    session: AsyncSession, portal_grades: list[Grades], students: dict[str, uuid.UUID]
) -> None:
    """Add the new assessments, and the grades of `students` (portal ID -> Chiron ID).

    An assessment of a course, class or topic that Chiron does not have yet is skipped with its
    grades. A later import adds the course (portal data design, section 4).
    """
    portal_assessments = [a for grades in portal_grades for a in grades["assessments"]]
    # Read only the IDs that the assessments use, not the whole tables.
    course_ids = await _ids(
        session, m.Course.portal_course_id, {a["course_id"] for a in portal_assessments}
    )
    class_ids = await _ids(
        session, m.SchoolClass.portal_class_id, {a["class_id"] for a in portal_assessments}
    )
    topic_ids = await _ids(
        session,
        m.Topic.portal_topic_id,
        {t["topic_id"] for a in portal_assessments for t in a["topics"]},
    )
    user_ids = await _ids(
        session, m.User.portal_id, {a["teacher_id"] for a in portal_assessments if a["teacher_id"]}
    )
    assessments = [
        a
        for a in portal_assessments
        if a["course_id"] in course_ids
        and a["class_id"] in class_ids
        and all(t["topic_id"] in topic_ids for t in a["topics"])
    ]
    await _insert_new(
        session,
        m.Assessment,
        [
            {
                "portal_assessment_id": a["assessment_id"],
                "course_id": course_ids[a["course_id"]],
                "class_id": class_ids[a["class_id"]],
                "teacher_id": user_ids.get(a["teacher_id"]),
                "title": a["title"],
                "type": a["type"],
                "date": date.fromisoformat(a["date"]),
            }
            for a in assessments
        ],
    )
    assessment_ids = await _ids(
        session, m.Assessment.portal_assessment_id, {a["assessment_id"] for a in assessments}
    )
    max_points = {
        (a["assessment_id"], t["topic_id"]): t["max_points"]
        for a in assessments
        for t in a["topics"]
    }
    await _insert_new(
        session,
        m.AssessmentTopic,
        [
            {
                "assessment_id": assessment_ids[assessment],
                "topic_id": topic_ids[topic],
                "max_points": points,
            }
            for (assessment, topic), points in max_points.items()
        ],
    )
    # Check the points against the stored maximum. The insert above does not change the
    # maximum of an existing assessment topic (database design, section 4).
    limits = {
        (assessment, topic): points
        for assessment, topic, points in await session.execute(
            select(
                m.AssessmentTopic.assessment_id,
                m.AssessmentTopic.topic_id,
                m.AssessmentTopic.max_points,
            ).where(
                m.AssessmentTopic.assessment_id.in_(
                    [assessment_ids[a["assessment_id"]] for a in assessments]
                )
            )
        )
    }
    rows, rejected = [], 0
    for grade in (g for grades in portal_grades for g in grades["grades"]):
        if grade["student_id"] not in students:
            continue
        key = (assessment_ids.get(grade["assessment_id"]), topic_ids.get(grade["topic_id"]))
        limit = limits.get(key)
        if limit is None:
            continue  # The assessment was skipped above.
        if not 0 <= grade["points"] <= limit:
            rejected += 1
            continue
        rows.append(
            {
                "assessment_id": key[0],
                "topic_id": key[1],
                "student_id": students[grade["student_id"]],
                "points": grade["points"],
            }
        )
    if rejected:
        log.warning("%d grades outside 0 to max_points are not imported.", rejected)
    await _insert_new(session, m.Grade, rows)


async def read_student_grades(session: AsyncSession, student: m.User) -> None:
    """The grade read at activation and login, then commit (FR-11, UC-01 step 4).

    The grades of the portal replace the stored grades (portal data design, section 4, rule 6).
    If the portal is not reachable or the read fails, the student keeps the last grades and the
    time of the last read (UC-01 E3, rule 7).
    """
    # ponytail: no time-out. The mock portal answers at once. Add one with a real portal.
    try:
        grades = await get_portal().get_student_grades(student.portal_id)
    except PortalUnavailableError:
        log.warning("The portal is not reachable. The student keeps the last grades (UC-01 E3).")
        return
    try:
        # A savepoint: an error undoes only the grade read, not the activation or the login.
        async with session.begin_nested():
            await session.execute(delete(m.Grade).where(m.Grade.student_id == student.id))
            await _store_grades(session, [grades], {student.portal_id: student.id})
            await session.execute(
                update(m.User)
                .where(m.User.id == student.id)
                .values(grades_read_at=datetime.now(UTC))
            )
    except Exception:  # UC-01 E3: the login continues with the last grades.
        log.exception("The grade read failed. The student keeps the last grades.")
    await session.commit()


def get_portal() -> PortalAdapter:
    # ponytail: the mock portal is the only portal. A real adapter replaces MockPortal here.
    return MockPortal()


async def run_import_job(job: m.Job, deadline: datetime | None) -> None:
    """The `portal_import` job of `startImport`. It has no time limit (runner.TIME_LIMITED)."""
    try:
        async with session_factory()() as session:
            await import_portal(session, get_portal())
    except PortalUnavailableError as error:
        raise JobError(
            "portal_unavailable", "Portala şu an ulaşılamıyor. Lütfen daha sonra tekrar dene."
        ) from error
    # New students get a plan for this week now, not on the next Monday (study-planner.md
    # section 1). The import is saved, so a planner error does not fail the job: the weekly run
    # makes the missing plans later.
    try:
        await generate_plans_for_missing_students()
    except Exception:
        log.exception("The plans of the new students failed. The weekly run makes them.")


HANDLERS["portal_import"] = run_import_job


async def main() -> None:
    async with session_factory()() as session:
        new_users = await import_portal(session, get_portal())
        issued = await codes.issue_for_new_administrators(session)
        await session.commit()
    log.info("Portal import done: %d new users.", new_users)
    if issued:
        # Printed, not logged: the logs have no secrets (access and privacy design, 7.3).
        print("Activation codes of the administrators. They work one time, for 14 days:")
        for user, code, _ in issued:
            print(f"{user.portal_id}  {code}")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())

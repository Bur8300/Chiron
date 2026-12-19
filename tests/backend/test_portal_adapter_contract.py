"""Reusable PortalAdapter contract (WBS-3.2, portal data design sections 3 and 5)."""

from asyncio import run
from datetime import date
from operator import itemgetter

import pytest
from pydantic import TypeAdapter

from app.services.portal import MockPortal, PortalAdapter, PortalUnavailableError
from app.services.portal.adapter import Assignments, Curriculum, Grades, SchoolInfo, User


# Replace only these fixtures for another adapter. Use a stable, populated test school.
@pytest.fixture(params=["setup", "updated"])
def portal(request) -> PortalAdapter:
    return MockPortal(snapshot=request.param)


@pytest.fixture
def offline_portal() -> PortalAdapter:
    return MockPortal(unavailable=True)


def checked(schema, result):
    """Reject type coercion and fields outside the public record types."""
    validated = TypeAdapter(schema).validate_python(result, strict=True)
    assert validated == result
    return result


def index(rows, *fields):
    key = itemgetter(*fields)
    records = {key(row): row for row in rows}
    assert len(records) == len(rows), f"Duplicate key for {fields}"
    return records


def test_school_users_and_assignments(portal: PortalAdapter) -> None:
    async def check():
        school = checked(SchoolInfo, await portal.get_school())
        classes = index(school["classes"], "class_id")
        users = index(checked(list[User], await portal.list_users()), "portal_id")
        courses = index((await portal.get_curriculum())["courses"], "course_id")
        assignments = checked(Assignments, await portal.list_assignments())
        assert classes and users and courses
        for user in users.values():
            if user["class_id"] is not None:
                assert user["role"] == "student"
                assert user["class_id"] in classes

        teaching = index(assignments["teaching"], "course_id", "class_id")
        for (course, group), row in teaching.items():
            assert course in courses and group in classes
            assert users[row["teacher_id"]]["role"] == "teacher"

        # A student can move to another teacher independently of the class (FR-08).
        links = index(assignments["student_teacher"], "student_id", "course_id")
        for (student, course), row in links.items():
            assert users[student]["role"] == "student"
            assert course in courses
            assert users[row["teacher_id"]]["role"] == "teacher"

        for role in ("teacher", "student"):
            admins = index(assignments[f"{role}_admin"], f"{role}_id")
            for member, row in admins.items():
                assert users[member]["role"] == role
                assert users[row["admin_id"]]["role"] == "administrator"

    run(check())


def test_curriculum_parent_keys_and_positions(portal: PortalAdapter) -> None:
    curriculum = checked(Curriculum, run(portal.get_curriculum()))
    parents = index(curriculum["courses"], "course_id")
    for collection, parent, child in (
        ("units", "course_id", "unit_id"),
        ("topics", "unit_id", "topic_id"),
        ("contents", "topic_id", "content_id"),
    ):
        rows = curriculum[collection]
        for row in rows:
            assert row[parent] in parents
        if collection != "contents":
            index(rows, parent, "position")
            assert all(row["position"] >= 1 for row in rows)
        parents = index(rows, child)


def grade_rows(result: Grades):
    return index(result["grades"], "assessment_id", "student_id", "topic_id")


def test_student_reads_match_class_reads(portal: PortalAdapter) -> None:
    async def check():
        classes = (await portal.get_school())["classes"]
        users = await portal.list_users()
        curriculum = await portal.get_curriculum()
        units = index(curriculum["units"], "unit_id")
        topics = index(curriculum["topics"], "topic_id")
        teaching = index((await portal.list_assignments())["teaching"], "course_id", "class_id")
        students = {u["portal_id"]: u["class_id"] for u in users if u["role"] == "student"}
        assert students
        for group in classes:
            class_id = group["class_id"]
            result = checked(Grades, await portal.get_class_grades(class_id))
            assessments = index(result["assessments"], "assessment_id")
            limits = {}
            for aid, assessment in assessments.items():
                course = assessment["course_id"]
                assert assessment["class_id"] == class_id
                assert assessment["teacher_id"] == teaching[course, class_id]["teacher_id"]
                assert date.fromisoformat(assessment["date"]).isoformat() == assessment["date"]
                parts = index(assessment["topics"], "topic_id")
                assert parts
                for tid, part in parts.items():
                    assert units[topics[tid]["unit_id"]]["course_id"] == course
                    limits[aid, tid] = part["max_points"]

            grades = grade_rows(result)
            for (aid, sid, tid), grade in grades.items():
                assert students[sid] == class_id
                assert 0 <= grade["points"] <= limits[aid, tid]

            for sid, assigned in students.items():
                if assigned != class_id:
                    continue
                personal = checked(Grades, await portal.get_student_grades(sid))
                assert index(personal["assessments"], "assessment_id") == assessments
                # Preserve absences. An invented zero is also an extra grade.
                assert grade_rows(personal) == {k: v for k, v in grades.items() if k[1] == sid}

        for sid, assigned in students.items():
            if assigned is None:
                assert await portal.get_student_grades(sid) == {"assessments": [], "grades": []}

    run(check())


def test_offline_reads_never_return_empty_success(offline_portal: PortalAdapter) -> None:
    async def check():
        for read in (
            offline_portal.get_school,
            offline_portal.list_users,
            offline_portal.list_assignments,
            offline_portal.get_curriculum,
            lambda: offline_portal.get_student_grades("unknown"),
            lambda: offline_portal.get_class_grades("unknown"),
        ):
            with pytest.raises(PortalUnavailableError):
                await read()

    run(check())

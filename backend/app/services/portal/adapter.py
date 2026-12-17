"""The portal adapter (WBS-3.3, portal data design section 5).

The rest of the backend uses only `PortalAdapter`, so a real portal adapter can replace
`MockPortal`. The records use the field names of the portal data design (section 3).
"""

import copy
import json
from functools import cache
from pathlib import Path
from typing import Any, Literal, Protocol, TypedDict, runtime_checkable

MOCK_DATA = Path(__file__).parent / "mock_data"
SNAPSHOTS = ("setup", "updated")


class PortalUnavailableError(Exception):
    """The portal is not reachable. The caller keeps the last data (UC-01 E3, UC-12 A1)."""


class School(TypedDict):
    school_id: str
    name: str
    school_year: str
    term: int


class SchoolClass(TypedDict):
    class_id: str
    name: str
    grade_level: int
    section: str


class SchoolInfo(TypedDict):
    school: School
    classes: list[SchoolClass]


class User(TypedDict):
    portal_id: str
    role: Literal["student", "teacher", "administrator"]
    first_name: str
    last_name: str
    class_id: str | None


class Teaching(TypedDict):
    teacher_id: str
    course_id: str
    class_id: str


class StudentTeacher(TypedDict):
    student_id: str
    course_id: str
    teacher_id: str


class TeacherAdmin(TypedDict):
    teacher_id: str
    admin_id: str


class StudentAdmin(TypedDict):
    student_id: str
    admin_id: str


class Assignments(TypedDict):
    teaching: list[Teaching]
    student_teacher: list[StudentTeacher]
    teacher_admin: list[TeacherAdmin]
    student_admin: list[StudentAdmin]


class Course(TypedDict):
    course_id: str
    name: str
    subject: str
    grade_level: int


class Unit(TypedDict):
    unit_id: str
    course_id: str
    position: int
    name: str


class Topic(TypedDict):
    topic_id: str
    unit_id: str
    position: int
    name: str


class Content(TypedDict):
    content_id: str
    topic_id: str
    title: str
    type: Literal["video", "document", "practice_test"]
    url: str


class Curriculum(TypedDict):
    courses: list[Course]
    units: list[Unit]
    topics: list[Topic]
    contents: list[Content]


class AssessmentTopic(TypedDict):
    topic_id: str
    max_points: int


class Assessment(TypedDict):
    assessment_id: str
    course_id: str
    class_id: str
    teacher_id: str
    title: str
    type: Literal["exam", "quiz"]
    date: str  # YYYY-MM-DD
    topics: list[AssessmentTopic]


class Grade(TypedDict):
    assessment_id: str
    student_id: str
    topic_id: str
    points: int


class Grades(TypedDict):
    """Assessments and grade rows. A missing grade row means "no grade" (section 3.5)."""

    assessments: list[Assessment]
    grades: list[Grade]


@runtime_checkable
class PortalAdapter(Protocol):
    """Each operation raises `PortalUnavailableError` when the portal is not reachable."""

    async def get_school(self) -> SchoolInfo: ...
    async def list_users(self) -> list[User]: ...
    async def list_assignments(self) -> Assignments: ...
    async def get_curriculum(self) -> Curriculum: ...
    async def get_student_grades(self, student_id: str) -> Grades: ...
    async def get_class_grades(self, class_id: str) -> Grades: ...


@cache
def _load(snapshot: str) -> dict[str, Any]:
    """All mock lists of one snapshot, read once. Callers get copies (`MockPortal._data`).

    ponytail: blocking file reads inside the async operations, once for each snapshot (a few
    small files). Use a thread (`asyncio.to_thread`) if a slow source ever replaces them.
    """
    if snapshot not in SNAPSHOTS:  # Also when a test sets `MockPortal.snapshot` to a typo.
        raise ValueError(f"snapshot must be one of {SNAPSHOTS}, not {snapshot!r}")
    data: dict[str, Any] = {}
    for name in ("school", "users", "curriculum", "assignments", "grades"):
        data.update(json.loads((MOCK_DATA / f"{name}.json").read_text(encoding="utf-8")))
    if snapshot == "updated":
        _apply_term_update(data)
    return data


def _apply_term_update(data: dict[str, Any]) -> None:
    """Apply `term_update.json` (portal data design, section 5)."""
    update = json.loads((MOCK_DATA / "term_update.json").read_text(encoding="utf-8"))
    data["users"] += update["users_added"]
    data["student_admin"] += update["student_admin"]
    data["assessments"] += update["assessments_added"]
    data["grades"] += update["grades_added"]
    for row in update["student_teacher"]:
        key = (row["student_id"], row["course_id"])
        rows = data["student_teacher"]
        rows[:] = [r for r in rows if (r["student_id"], r["course_id"]) != key] + [row]
    changed = {
        (g["assessment_id"], g["student_id"], g["topic_id"]): g for g in update["grades_changed"]
    }
    for grade in data["grades"]:
        new = changed.get((grade["assessment_id"], grade["student_id"], grade["topic_id"]))
        if new:
            grade["points"] = new["points"]


class MockPortal:
    """Reads the mock data files (portal data design, section 6).

    Settings for tests (section 5): `snapshot` "setup" gives the base files, "updated" adds
    `term_update.json`. With `unavailable` on, every operation raises `PortalUnavailableError`.
    """

    def __init__(
        self, snapshot: Literal["setup", "updated"] = "setup", unavailable: bool = False
    ) -> None:
        if snapshot not in SNAPSHOTS:
            raise ValueError(f"snapshot must be one of {SNAPSHOTS}, not {snapshot!r}")
        self.snapshot = snapshot
        self.unavailable = unavailable

    def _data(self, *names: str) -> dict[str, Any]:
        if self.unavailable:
            raise PortalUnavailableError("The mock portal is set to unavailable.")
        data = _load(self.snapshot)
        return copy.deepcopy({name: data[name] for name in names})

    async def get_school(self) -> SchoolInfo:
        return self._data("school", "classes")

    async def list_users(self) -> list[User]:
        return self._data("users")["users"]

    async def list_assignments(self) -> Assignments:
        return self._data("teaching", "student_teacher", "teacher_admin", "student_admin")

    async def get_curriculum(self) -> Curriculum:
        return self._data("courses", "units", "topics", "contents")

    async def get_student_grades(self, student_id: str) -> Grades:
        """The assessments of the class of the student, and the grade rows of the student."""
        users = self._data("users")["users"]
        student = next(
            (u for u in users if u["portal_id"] == student_id and u["role"] == "student"),
            None,
        )
        if student is None or student["class_id"] is None:
            return {"assessments": [], "grades": []}
        grades = await self.get_class_grades(student["class_id"])
        grades["grades"] = [g for g in grades["grades"] if g["student_id"] == student_id]
        return grades

    async def get_class_grades(self, class_id: str) -> Grades:
        data = self._data("assessments", "grades")
        assessments = [a for a in data["assessments"] if a["class_id"] == class_id]
        ids = {a["assessment_id"] for a in assessments}
        return {
            "assessments": assessments,
            "grades": [g for g in data["grades"] if g["assessment_id"] in ids],
        }

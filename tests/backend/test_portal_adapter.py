"""The mock portal adapter (WBS-3.3, portal data design section 5).

The counts and cases come from the mock data (portal data design, sections 2 and 7).
"""

import asyncio
import json
from collections.abc import Callable, Coroutine

import pytest

from app.services.portal import MockPortal, PortalAdapter, PortalUnavailableError
from app.services.portal.adapter import MOCK_DATA

run = asyncio.run


def success_rate(result, student_id: str, topic_id: str) -> float:
    """Section 3.5: 100 x SUM(points) / SUM(max_points), over the graded assessments."""
    max_points = {
        (a["assessment_id"], t["topic_id"]): t["max_points"]
        for a in result["assessments"]
        for t in a["topics"]
    }
    rows = [
        g for g in result["grades"] if g["student_id"] == student_id and g["topic_id"] == topic_id
    ]
    earned = sum(g["points"] for g in rows)
    possible = sum(max_points[(g["assessment_id"], topic_id)] for g in rows)
    return round(100 * earned / possible, 1)


def test_the_mock_is_a_portal_adapter() -> None:
    portal: PortalAdapter = MockPortal()
    assert isinstance(portal, PortalAdapter)


def test_school_and_classes() -> None:
    result = run(MockPortal().get_school())
    assert result["school"]["school_id"] == "OKUL-01"
    assert [c["class_id"] for c in result["classes"]] == ["10-A", "10-B"]


def test_users_with_role_and_class() -> None:
    users = run(MockPortal().list_users())
    roles = [u["role"] for u in users]
    assert (roles.count("student"), roles.count("teacher"), roles.count("administrator")) == (
        30,
        4,
        2,
    )
    elif_ = next(u for u in users if u["portal_id"] == "OGR-1001")
    assert (elif_["first_name"], elif_["class_id"]) == ("Elif", "10-A")


def test_assignments() -> None:
    result = run(MockPortal().list_assignments())
    counts = {name: len(rows) for name, rows in result.items()}
    assert counts == {"teaching": 6, "student_teacher": 90, "teacher_admin": 4, "student_admin": 30}


def test_curriculum() -> None:
    result = run(MockPortal().get_curriculum())
    counts = {name: len(rows) for name, rows in result.items()}
    assert counts == {"courses": 3, "units": 14, "topics": 42, "contents": 94}


def test_grades_of_a_student() -> None:
    result = run(MockPortal().get_student_grades("OGR-1001"))
    assert {g["student_id"] for g in result["grades"]} == {"OGR-1001"}
    assert {a["class_id"] for a in result["assessments"]} == {"10-A"}
    # Section 7.1: Elif has 45.0% in Mol Kavramı.
    assert success_rate(result, "OGR-1001", "KIM10-U1-T2") == 45.0


def test_grades_of_a_class() -> None:
    result = run(MockPortal().get_class_grades("10-B"))
    assert {a["class_id"] for a in result["assessments"]} == {"10-B"}
    # Every grade row of a 10-B assessment in the file, and no other row.
    data = json.loads((MOCK_DATA / "grades.json").read_text(encoding="utf-8"))
    class_b = {a["assessment_id"] for a in data["assessments"] if a["class_id"] == "10-B"}
    assert result["grades"] == [g for g in data["grades"] if g["assessment_id"] in class_b]
    # Section 7.1: Deniz Şahin has 47.5% in Kimyanın Temel Kanunları before the update.
    assert success_rate(result, "OGR-1016", "KIM10-U1-T1") == 47.5


@pytest.mark.parametrize("student_id", ["OGR-9999", "OGT-2001"])
def test_a_student_that_is_not_in_the_portal_has_no_grades(student_id: str) -> None:
    assert run(MockPortal().get_student_grades(student_id)) == {"assessments": [], "grades": []}


def test_the_updated_snapshot_applies_the_term_update() -> None:
    portal = MockPortal(snapshot="updated")
    users = run(portal.list_users())
    assignments = run(portal.list_assignments())

    # Section 7.3: two new students, one changed teacher, one new quiz, one corrected grade.
    assert {"OGR-1031", "OGR-1032"} <= {u["portal_id"] for u in users}
    assert len(users) == 38
    assert len(assignments["student_admin"]) == 32
    moved = [
        row
        for row in assignments["student_teacher"]
        if (row["student_id"], row["course_id"]) == ("OGR-1005", "KIM10")
    ]
    assert moved == [{"student_id": "OGR-1005", "course_id": "KIM10", "teacher_id": "OGT-2002"}]

    deniz = run(portal.get_student_grades("OGR-1016"))
    assert success_rate(deniz, "OGR-1016", "KIM10-U1-T1") == 67.5

    class_a = run(portal.get_class_grades("10-A"))
    new_quiz = [g for g in class_a["grades"] if g["assessment_id"] == "FIZ10-10A-KS2"]
    assert len(new_quiz) == 15


def test_a_class_that_is_not_in_the_portal_has_no_grades() -> None:
    assert run(MockPortal().get_class_grades("12-Z")) == {"assessments": [], "grades": []}


def test_an_unknown_snapshot_is_an_error() -> None:
    # A typo must not give the setup data, so that a test cannot pass for the wrong reason.
    with pytest.raises(ValueError):
        MockPortal(snapshot="update")  # type: ignore[arg-type]
    portal = MockPortal()
    portal.snapshot = "update"  # type: ignore[assignment]
    with pytest.raises(ValueError):
        run(portal.list_users())


def test_a_new_student_without_a_class_has_no_grades() -> None:
    result = run(MockPortal(snapshot="updated").get_student_grades("OGR-1032"))
    assert result == {"assessments": [], "grades": []}


def test_a_test_can_switch_to_the_update_and_back() -> None:
    portal = MockPortal()
    portal.snapshot = "updated"
    assert len(run(portal.list_users())) == 38
    portal.snapshot = "setup"
    assert len(run(portal.list_users())) == 36
    deniz = run(portal.get_student_grades("OGR-1016"))
    assert success_rate(deniz, "OGR-1016", "KIM10-U1-T1") == 47.5


def test_a_caller_cannot_change_the_mock_data() -> None:
    portal = MockPortal()
    run(portal.list_users()).clear()
    run(portal.get_school())["classes"][0]["name"] = "changed"
    assert len(run(portal.list_users())) == 36
    assert run(portal.get_school())["classes"][0]["name"] == "10-A"


OPERATIONS: list[Callable[[MockPortal], Coroutine[None, None, object]]] = [
    lambda p: p.get_school(),
    lambda p: p.list_users(),
    lambda p: p.list_assignments(),
    lambda p: p.get_curriculum(),
    lambda p: p.get_student_grades("OGR-1001"),
    lambda p: p.get_class_grades("10-A"),
]


@pytest.mark.parametrize("operation", OPERATIONS)
def test_every_operation_fails_when_the_portal_is_unavailable(
    operation: Callable[[MockPortal], Coroutine[None, None, object]],
) -> None:
    # UC-01 E3, UC-12 A1: the caller keeps the last data and shows the time of the last read.
    portal = MockPortal(unavailable=True)
    with pytest.raises(PortalUnavailableError):
        run(operation(portal))

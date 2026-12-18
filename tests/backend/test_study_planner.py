"""Check the inputs for the hand calculations in docs/testing/study-planner.md (WBS-6.2)."""

import asyncio
from collections import defaultdict
from fractions import Fraction

import pytest

from app.services.portal import MockPortal


def topic_rates(snapshot, class_id, topic):
    """Count only assessed work with a grade. Keep the exact fraction until comparison."""
    data = asyncio.run(MockPortal(snapshot).get_class_grades(class_id))
    maximum = {
        exam["assessment_id"]: part["max_points"]
        for exam in data["assessments"]
        for part in exam["topics"]
        if part["topic_id"] == topic
    }
    earned, possible = defaultdict(int), defaultdict(int)
    for grade in data["grades"]:
        if grade["topic_id"] == topic:
            student = grade["student_id"]
            earned[student] += grade["points"]
            possible[student] += maximum[grade["assessment_id"]]
    return {s: Fraction(100 * points, possible[s]) for s, points in earned.items()}


@pytest.mark.parametrize(
    "student,topic,rate",
    [
        ("OGR-1001", "KIM10-U1-T2", 45),  # (7 + 11) / (15 + 25)
        ("OGR-1001", "KIM10-U1-T4", 56),  # 14 / 25
        ("OGR-1004", "MAT10-U1-T2", Fraction(80, 3)),  # 8 / 30
        ("OGR-1004", "FIZ10-U1-T2", 35),  # 14 / 40
        ("OGR-1007", "KIM10-U1-T4", 60),
        ("OGR-1012", "FIZ10-U1-T1", 90),  # 36 / 40, absent from the quiz
    ],
)
def test_sample_rates(student, topic, rate):
    assert topic_rates("setup", "10-A", topic)[student] == rate


def test_class_rule_inputs_include_the_student_but_exclude_missing_grades():
    rates = topic_rates("setup", "10-A", "KIM10-U1-T1")
    assert (rates["OGR-1001"], len(rates), sum(rates.values()) / len(rates)) == (70, 15, 88.5)
    small = topic_rates("setup", "10-B", "KIM10-U2-T1")
    assert (small["OGR-1027"], len(small), sum(small.values()) / len(small)) == (70, 4, 87.5)
    assert "OGR-1013" not in topic_rates("setup", "10-A", "KIM10-U2-T1")


def test_corrected_grade_changes_the_next_plan_input():
    # PLN-08. The second grade changes from 12/25 to 20/25. The first stays at 7/15.
    before = topic_rates("setup", "10-B", "KIM10-U1-T1")
    after = topic_rates("updated", "10-B", "KIM10-U1-T1")
    assert (before["OGR-1016"], after["OGR-1016"]) == (47.5, 67.5)
    assert sum(after.values()) / len(after) - after["OGR-1016"] < 15

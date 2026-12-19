"""Tests of the setup import of the portal data (WBS-3.3, FR-12, portal data design section 4)."""

import asyncio

from app.db.session import session_factory
from app.services.portal import MockPortal
from app.services.portal.setup import import_portal

COUNTS = """
SELECT (SELECT count(*) FROM subjects) AS subjects, (SELECT count(*) FROM classes) AS classes,
    (SELECT count(*) FROM courses) AS courses, (SELECT count(*) FROM units) AS units,
    (SELECT count(*) FROM topics) AS topics, (SELECT count(*) FROM users) AS users,
    (SELECT count(*) FROM teaching_assignments) AS teaching,
    (SELECT count(*) FROM student_teachers) AS student_teacher,
    (SELECT count(*) FROM teacher_administrators) AS teacher_admin,
    (SELECT count(*) FROM student_administrators) AS student_admin,
    (SELECT count(*) FROM assessments) AS assessments,
    (SELECT count(*) FROM assessment_topics) AS assessment_topics,
    (SELECT count(*) FROM grades) AS grades
"""

# The counts of the mock data (portal data design, sections 2 and 3).
SETUP = {
    "subjects": 3,
    "classes": 2,
    "courses": 3,
    "units": 14,
    "topics": 42,
    "users": 36,
    "teaching": 6,
    "student_teacher": 90,
    "teacher_admin": 4,
    "student_admin": 30,
    "assessments": 14,
    "grades": 437,
}

TEACHER_OF = """
SELECT t.portal_id FROM student_teachers st
JOIN users s ON s.id = st.student_id JOIN users t ON t.id = st.teacher_id
JOIN courses c ON c.id = st.course_id
WHERE s.portal_id = '{student}' AND c.portal_course_id = '{course}'
"""


def run_import(portal) -> None:
    """Each run has its own event loop. The cached engine belongs to one loop (test_job_queue)."""

    async def go() -> None:
        try:
            async with session_factory()() as session:
                await import_portal(session, portal)
        finally:
            await session_factory().kw["bind"].dispose()

    try:
        asyncio.run(go())
    finally:
        session_factory.cache_clear()


def counts(sql) -> dict:
    row = dict(sql(COUNTS)[0])
    del row["assessment_topics"]
    return row


def test_setup_import_fills_the_database(app_database, sql):
    run_import(MockPortal())

    assert counts(sql) == SETUP
    assert sql("SELECT count(*) FROM assessment_topics")[0][0] > 0
    # The accounts are not active yet (portal data design, section 4, rule 2).
    assert sql("SELECT count(*) FROM users WHERE password_hash IS NOT NULL")[0][0] == 0
    assert sql(TEACHER_OF.format(student="OGR-1001", course="KIM10"))[0][0] == "OGT-2001"


def test_chiron_uses_its_own_ids(app_database, sql):
    run_import(MockPortal())

    row = sql("SELECT id::text, portal_id FROM users WHERE portal_id = 'OGR-1001'")[0]
    assert row["id"] != row["portal_id"]
    class_id = sql("SELECT class_id::text FROM users WHERE portal_id = 'OGR-1001'")[0][0]
    assert class_id == sql("SELECT id::text FROM classes WHERE portal_class_id = '10-A'")[0][0]


def test_each_teacher_gets_the_subject_of_the_courses_they_teach(app_database, sql):
    """users.json has no subject. Migration 0006 needs one for each teacher."""
    run_import(MockPortal())

    rows = sql(
        "SELECT u.portal_id, s.name FROM users u JOIN subjects s ON s.id = u.subject_id "
        "WHERE u.role = 'teacher' ORDER BY u.portal_id"
    )
    assert [tuple(r) for r in rows] == [
        ("OGT-2001", "Kimya"),
        ("OGT-2002", "Kimya"),
        ("OGT-2003", "Matematik"),
        ("OGT-2004", "Fizik"),
    ]


def test_the_import_sets_the_grade_read_time_of_the_students(app_database, sql):
    run_import(MockPortal())

    assert (
        sql("SELECT count(*) FROM users WHERE role = 'student' AND grades_read_at IS NULL")[0][0]
        == 0
    )
    assert (
        sql("SELECT count(*) FROM users WHERE role <> 'student' AND grades_read_at IS NOT NULL")[0][
            0
        ]
        == 0
    )


def test_a_second_run_adds_nothing(app_database, sql):
    run_import(MockPortal())
    ids = sql("SELECT id, portal_id FROM users ORDER BY portal_id")

    run_import(MockPortal())

    assert counts(sql) == SETUP
    assert sql("SELECT id, portal_id FROM users ORDER BY portal_id") == ids


def test_a_later_run_adds_only_new_users_and_keeps_the_assignments(app_database, sql):
    """Portal data design, section 7.3: OGR-1031 and OGR-1032 are new.
    The portal moves OGR-1005 to OGT-2002 in Kimya, but Chiron keeps OGT-2001 (FR-08)."""
    run_import(MockPortal())

    run_import(MockPortal(snapshot="updated"))

    assert sql("SELECT count(*) FROM users")[0][0] == SETUP["users"] + 2
    assert sql(TEACHER_OF.format(student="OGR-1031", course="KIM10"))[0][0] == "OGT-2001"
    assert sql(TEACHER_OF.format(student="OGR-1005", course="KIM10"))[0][0] == "OGT-2001"
    assert (
        sql(
            "SELECT count(*) FROM student_administrators sa JOIN users u ON u.id = sa.student_id "
            "WHERE u.portal_id IN ('OGR-1031', 'OGR-1032')"
        )[0][0]
        == 2
    )


def test_a_deleted_user_comes_back_as_a_new_inactive_account(app_database, sql):
    """Database design, section 1 (Burak, 16.11.2026)."""
    run_import(MockPortal())
    old_id = sql("SELECT id FROM users WHERE portal_id = 'OGR-1001'")[0][0]
    sql("DELETE FROM users WHERE portal_id = 'OGR-1001'")

    run_import(MockPortal())

    row = sql("SELECT id, password_hash FROM users WHERE portal_id = 'OGR-1001'")[0]
    assert row["id"] != old_id
    assert row["password_hash"] is None
    assert sql(TEACHER_OF.format(student="OGR-1001", course="KIM10"))[0][0] == "OGT-2001"


def test_a_teacher_who_comes_back_gets_the_assignments_again(app_database, sql):
    """Portal data design, section 4, rule 4: a new user comes "with their assignments".
    The delete sets `teaching_assignments.teacher_id` to NULL and removes the student links."""
    run_import(MockPortal())
    sql("DELETE FROM users WHERE portal_id = 'OGT-2001'")

    run_import(MockPortal())

    assert counts(sql) == SETUP
    assert sql("SELECT count(*) FROM teaching_assignments WHERE teacher_id IS NULL")[0][0] == 0
    assert sql(TEACHER_OF.format(student="OGR-1001", course="KIM10"))[0][0] == "OGT-2001"


def test_an_administrator_who_comes_back_gets_the_assignments_again(app_database, sql):
    """Rule 4 for a new administrator. The administrator links use ON DELETE RESTRICT, so the
    test deletes them first."""
    run_import(MockPortal())
    admin = sql(
        "SELECT a.portal_id FROM teacher_administrators ta JOIN users a "
        "ON a.id = ta.administrator_id LIMIT 1"
    )[0][0]
    sql(
        f"DELETE FROM teacher_administrators WHERE administrator_id = "
        f"(SELECT id FROM users WHERE portal_id = '{admin}')",
        f"DELETE FROM student_administrators WHERE administrator_id = "
        f"(SELECT id FROM users WHERE portal_id = '{admin}')",
        f"DELETE FROM users WHERE portal_id = '{admin}'",
    )

    run_import(MockPortal())

    assert counts(sql) == SETUP


class TooManyPoints(MockPortal):
    """The first grade row has more points than the maximum of its topic."""

    async def get_class_grades(self, class_id):
        grades = await super().get_class_grades(class_id)
        if class_id == "10-A":
            grades["grades"][0]["points"] = 1000
        return grades


def test_a_grade_over_the_maximum_points_is_not_imported(app_database, sql):
    """Database design, section 4: the database does not check it, so the import does."""
    run_import(TooManyPoints())

    assert sql("SELECT count(*) FROM grades")[0][0] == SETUP["grades"] - 1
    assert (
        sql(
            "SELECT count(*) FROM grades g JOIN assessment_topics t "
            "ON t.assessment_id = g.assessment_id AND t.topic_id = g.topic_id "
            "WHERE g.points > t.max_points"
        )[0][0]
        == 0
    )

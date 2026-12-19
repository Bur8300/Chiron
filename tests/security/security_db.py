"""Seed data and database helpers of the security and privacy tests (WBS-10.3)."""

import uuid

from app.db.models import User
from app.services.auth.sessions import create_access_token

AUTH = "/api/v1/auth"


def uid(number: int) -> str:
    return str(uuid.UUID(int=number))


CHEMISTRY, CLASS, KIM10, UNIT, TOPIC = uid(1), uid(2), uid(3), uid(4), uid(5)
ASSESSMENT = uid(6)
ELIF, IRMAK, DEFNE = uid(21), uid(22), uid(23)
MURAT = uid(31)
AYSE = uid(41)

# Made-up people of the mock portal (NFR-05). No account is active.
SEED = f"""
INSERT INTO subjects (id, name) VALUES ('{CHEMISTRY}', 'Kimya');
INSERT INTO classes (id, portal_class_id, name, grade_level, section)
    VALUES ('{CLASS}', '10-A', '10-A', 10, 'A');
INSERT INTO courses (id, portal_course_id, name, subject_id, grade_level)
    VALUES ('{KIM10}', 'KIM10', 'Kimya 10', '{CHEMISTRY}', 10);
INSERT INTO units (id, portal_unit_id, course_id, position, name)
    VALUES ('{UNIT}', 'KIM10-U1', '{KIM10}', 1, 'Atom');
INSERT INTO topics (id, portal_topic_id, unit_id, position, name)
    VALUES ('{TOPIC}', 'KIM10-U1-T1', '{UNIT}', 1, 'Atom modelleri');
INSERT INTO users (id, portal_id, role, first_name, last_name, class_id, subject_id) VALUES
    ('{ELIF}', 'OGR-1001', 'student', 'Elif', 'Aksoy', '{CLASS}', NULL),
    ('{IRMAK}', 'OGR-1002', 'student', 'Irmak', 'Yıldırım', '{CLASS}', NULL),
    ('{DEFNE}', 'OGR-1003', 'student', 'Defne', 'Çelik', '{CLASS}', NULL),
    ('{MURAT}', 'OGT-2001', 'teacher', 'Murat', 'Ercan', NULL, '{CHEMISTRY}'),
    ('{AYSE}', 'YON-3001', 'administrator', 'Ayşe', 'Tunç', NULL, NULL);
INSERT INTO teaching_assignments (course_id, class_id, teacher_id)
    VALUES ('{KIM10}', '{CLASS}', '{MURAT}');
INSERT INTO student_teachers (student_id, course_id, teacher_id) VALUES
    ('{ELIF}', '{KIM10}', '{MURAT}'), ('{IRMAK}', '{KIM10}', '{MURAT}'),
    ('{DEFNE}', '{KIM10}', '{MURAT}');
INSERT INTO teacher_administrators (teacher_id, administrator_id) VALUES ('{MURAT}', '{AYSE}');
INSERT INTO student_administrators (student_id, administrator_id) VALUES
    ('{ELIF}', '{AYSE}'), ('{IRMAK}', '{AYSE}'), ('{DEFNE}', '{AYSE}');
INSERT INTO assessments (id, portal_assessment_id, course_id, class_id, teacher_id, title, type,
    date) VALUES ('{ASSESSMENT}', 'KIM10-S1', '{KIM10}', '{CLASS}', '{MURAT}', '1. Sınav',
    'exam', '2026-11-02');
INSERT INTO assessment_topics (assessment_id, topic_id, max_points)
    VALUES ('{ASSESSMENT}', '{TOPIC}', 20);
"""


def bearer(user_id: str, role: str) -> dict[str, str]:
    token = create_access_token(User(id=uuid.UUID(user_id), role=role))
    return {"Authorization": f"Bearer {token}"}


def text_columns(db) -> list[tuple[str, str]]:
    """All text columns of the application tables: (table, column)."""
    rows = db(
        "SELECT table_name, column_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND table_name <> 'alembic_version' "
        "AND data_type IN ('text', 'character varying', 'character') "
        "ORDER BY table_name, column_name"
    )
    return [(row["table_name"], row["column_name"]) for row in rows]


def tables(db) -> list[str]:
    rows = db(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' "
        "AND table_type = 'BASE TABLE' AND table_name <> 'alembic_version' ORDER BY table_name"
    )
    return [row["table_name"] for row in rows]


def find_text(db, needle: str) -> list[str]:
    """The columns that have `needle` in a value: ["table.column", ...]."""
    literal = needle.replace("'", "''")
    found = []
    for table, column in text_columns(db):
        rows = db(
            f'SELECT count(*) AS n FROM "{table}" WHERE strpos("{column}", \'{literal}\') > 0'
        )
        if rows[0]["n"]:
            found.append(f"{table}.{column}")
    return found

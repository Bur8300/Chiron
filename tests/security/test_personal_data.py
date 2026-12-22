"""NFR-04 and NFR-05: only needed personal data, and no real student data (WBS-10.3).

NFR-04: "The system shall store only the personal data its functions need." The access and
privacy design, section 7.1, lists the data. These tests check the database schema against it.
A new personal column makes them fail. Then the team updates section 7.1 and this file.

NFR-05: "No real student data shall be used during development and testing." The tests check
the mock portal data and the test files: no national ID number, e-mail address, phone number or
birth date, and only the made-up portal IDs.
"""

import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MOCK_DATA = REPO / "backend" / "app" / "services" / "portal" / "mock_data"
# Development and test data sets: the mock portal and all test files.
DATA_FOLDERS = [MOCK_DATA, REPO / "tests"]
TEXT_SUFFIXES = {".json", ".py", ".ts", ".tsx", ".md", ".csv", ".txt", ".yaml", ".yml", ".sql"}

# Access and privacy design, section 7.1: portal ID, name, role, class, password hash,
# activation time and the time of the last grade read. The subject is the subject of a teacher.
USER_COLUMNS = {
    "id",
    "portal_id",
    "role",
    "first_name",
    "last_name",
    "class_id",
    "subject_id",
    "password_hash",
    "activated_at",
    "grades_read_at",
    "weekly_hour_cap",
    "created_at",
}
# Section 7.1: "Chiron does not keep e-mail addresses, national ID numbers, birth dates or
# phone numbers." English and Turkish names of such columns.
FORBIDDEN_NAMES = re.compile(
    r"mail|phone|telefon|national|kimlik|tckn|birth|dogum|doğum|address|adres|gender|cinsiyet",
    re.IGNORECASE,
)
MOCK_USER_FIELDS = {"portal_id", "role", "first_name", "last_name", "class_id"}
MOCK_PORTAL_ID = re.compile(r"^(OGR|OGT|YON)-\d{4}$")

EMAIL = re.compile(r"[\w.+-]+@([\w-]+\.)+[a-z]{2,}", re.IGNORECASE)
# Domains for examples (RFC 2606, RFC 6761). They belong to nobody.
EXAMPLE_DOMAINS = re.compile(r"@(.+\.)?(example\.(com|org|net)|test|invalid|localhost)$", re.I)
# A Turkish mobile number: 05xx xxx xx xx, also with +90 and with spaces or hyphens.
PHONE = re.compile(r"(?<![\w-])(\+90[\s-]?|0)5\d{2}[\s-]?\d{3}[\s-]?\d{2}[\s-]?\d{2}(?![\w-])")
ELEVEN_DIGITS = re.compile(r"(?<!\d)[1-9]\d{10}(?!\d)")


def is_national_id(number: str) -> bool:
    """The check digits of a Turkish national ID number (T.C. Kimlik No)."""
    d = [int(c) for c in number]
    tenth = ((d[0] + d[2] + d[4] + d[6] + d[8]) * 7 - (d[1] + d[3] + d[5] + d[7])) % 10
    return d[0] != 0 and d[9] == tenth and d[10] == sum(d[:10]) % 10


def data_files() -> list[Path]:
    return sorted(
        path
        for folder in DATA_FOLDERS
        for path in folder.rglob("*")
        if path.is_file()
        and path.suffix in TEXT_SUFFIXES
        and "node_modules" not in path.parts
        and "__pycache__" not in path.parts
    )


def mock_users() -> list[dict]:
    users = json.loads((MOCK_DATA / "users.json").read_text(encoding="utf-8"))["users"]
    update = json.loads((MOCK_DATA / "term_update.json").read_text(encoding="utf-8"))
    return users + update["users_added"]


# ---------------------------------------------------------------- NFR-04


def test_the_users_table_keeps_only_the_listed_data(db) -> None:
    rows = db(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND table_name = 'users'"
    )
    assert {row["column_name"] for row in rows} == USER_COLUMNS


def test_no_table_has_a_column_for_data_that_chiron_does_not_keep(db) -> None:
    rows = db(
        "SELECT table_name || '.' || column_name AS name FROM information_schema.columns "
        "WHERE table_schema = 'public'"
    )
    assert [row["name"] for row in rows if FORBIDDEN_NAMES.search(row["name"])] == []


# ---------------------------------------------------------------- NFR-05


def test_the_mock_portal_says_that_its_data_is_fake() -> None:
    school = json.loads((MOCK_DATA / "school.json").read_text(encoding="utf-8"))
    assert "No real people" in school["dataset"]["note"]


def test_mock_users_have_only_the_listed_fields() -> None:
    assert {key for user in mock_users() for key in user} == MOCK_USER_FIELDS


def test_mock_users_have_only_made_up_portal_ids() -> None:
    assert [u["portal_id"] for u in mock_users() if not MOCK_PORTAL_ID.match(u["portal_id"])] == []


def test_the_scan_finds_the_data_that_it_looks_for() -> None:
    # Made-up values. 10000000146 has correct check digits.
    assert is_national_id("10000000146")
    assert not is_national_id("10000000147")
    assert EMAIL.search("elif.aksoy@gmail.com")
    assert EXAMPLE_DOMAINS.search("@okul.example.com")
    assert PHONE.search("Tel: 0532 123 45 67")
    assert PHONE.search("+90 532-123-45-67")
    assert not PHONE.search("OGR-05321234567")


def test_the_data_files_have_no_personal_data() -> None:
    found = {}
    for path in data_files():
        if path == Path(__file__):
            continue  # This file has the made-up values of the scan test.
        text = path.read_text(encoding="utf-8", errors="replace")
        values = [n for n in ELEVEN_DIGITS.findall(text) if is_national_id(n)]
        values += [m.group() for m in EMAIL.finditer(text) if not EXAMPLE_DOMAINS.search(m.group())]
        values += [m.group() for m in PHONE.finditer(text)]
        if values:
            found[str(path.relative_to(REPO))] = values
    assert len(data_files()) > 20  # The scan reads the files.
    assert found == {}

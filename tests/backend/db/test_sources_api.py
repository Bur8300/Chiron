"""Tests of the source endpoints (WBS-4.3, sources.md section 5; FR-13, FR-15, FR-16, FR-17).

These tests replace `get_current_user` with a fixed user (see test_job_api.py). They need
PostgreSQL and Redis (infra/docker-compose.yml). The storage is a local folder.
"""

import asyncio
import re
import uuid
from types import SimpleNamespace
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from redis import Redis

from app.ai.rag.office import detect_format
from app.api import sources
from app.api.deps import get_current_user
from app.db.models import MAX_SOURCE_BYTES
from app.main import app
from app.services.storage import LocalStorage, StorageError
from app.worker import queue
from office_factory import make_docx, make_pptx, make_zip, with_padding

SUBJECT = "00000000-0000-0000-0000-000000000001"
CLASS = uuid.UUID("00000000-0000-0000-0000-000000000002")
COURSE = "00000000-0000-0000-0000-000000000003"
OTHER_COURSE = "00000000-0000-0000-0000-000000000004"
NOT_TAKEN = "00000000-0000-0000-0000-000000000005"
STUDENT = uuid.UUID("00000000-0000-0000-0000-000000000010")
CLASSMATE = uuid.UUID("00000000-0000-0000-0000-000000000011")
TEACHER = uuid.UUID("00000000-0000-0000-0000-000000000012")

SEED = f"""
INSERT INTO subjects (id, name) VALUES ('{SUBJECT}', 'Fizik');
INSERT INTO classes (id, portal_class_id, name, grade_level, section)
    VALUES ('{CLASS}', '10-A', '10-A', 10, 'A');
INSERT INTO courses (id, portal_course_id, name, subject_id, grade_level) VALUES
    ('{COURSE}', 'FIZ10', 'Fizik 10', '{SUBJECT}', 10),
    ('{OTHER_COURSE}', 'FIZ10S', 'Fizik 10 Seçmeli', '{SUBJECT}', 10),
    ('{NOT_TAKEN}', 'FIZ11', 'Fizik 11', '{SUBJECT}', 11);
INSERT INTO users (id, portal_id, role, first_name, last_name, class_id) VALUES
    ('{STUDENT}', 'OGR-1001', 'student', 'Elif', 'Aksoy', '{CLASS}'),
    ('{CLASSMATE}', 'OGR-1002', 'student', 'Can', 'Demir', '{CLASS}');
INSERT INTO users (id, portal_id, role, first_name, last_name, subject_id)
    VALUES ('{TEACHER}', 'OGT-2001', 'teacher', 'Ayşe', 'Tunç', '{SUBJECT}');
INSERT INTO teaching_assignments (teacher_id, class_id, course_id) VALUES
    ('{TEACHER}', '{CLASS}', '{COURSE}'),
    ('{TEACHER}', '{CLASS}', '{OTHER_COURSE}');
"""
PDF = b"%PDF-1.7 test"
FIELDS = {
    "shared_by",
    "id",
    "course_id",
    "file_name",
    "format",
    "size_bytes",
    "status",
    "failure_code",
    "failure_message",
    "job_id",
    "created_at",
}


@pytest.fixture
def db(app_database, redis_url, sql, tmp_path, monkeypatch):
    monkeypatch.delenv("GCS_BUCKET", raising=False)
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path))
    sql(SEED)
    return sql


@pytest.fixture
def client(db):
    with TestClient(app, raise_server_exceptions=False) as client:
        login(STUDENT)
        yield client
    app.dependency_overrides.clear()


def login(user_id: uuid.UUID, role: str = "student") -> None:
    user = SimpleNamespace(id=user_id, role=role, class_id=CLASS)
    app.dependency_overrides[get_current_user] = lambda: user


def upload(client, data: bytes = PDF, name: str = "ders.pdf", course: str = COURSE):
    return client.post(f"/api/v1/courses/{course}/sources", files={"file": (name, data)})


def add_source(
    sql, tmp_path=None, *, student=STUDENT, course=COURSE, status="ready", name="a.pdf", age=0
):
    """A source that is `age` minutes old. With `tmp_path`, its file is in the storage."""
    source_id, key = uuid.uuid4(), f"sources/{uuid.uuid4()}.pdf"
    if tmp_path:
        asyncio.run(LocalStorage(tmp_path).write(key, PDF))
    sql(
        "INSERT INTO sources (id, student_id, course_id, file_name, format, size_bytes, "
        f"storage_key, status, created_at) VALUES ('{source_id}', '{student}', '{course}', "
        f"'{name}', 'pdf', {len(PDF)}, '{key}', '{status}', now() - interval '{age} minutes')"
    )
    return source_id, key


def deletions(sql) -> list[str]:
    return [row["storage_key"] for row in sql("SELECT storage_key FROM storage_deletions")]


def files(tmp_path) -> list[str]:
    return [p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file()]


def assert_problem(response, status: int, code: str) -> None:
    assert response.status_code == status
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == code


def assert_nothing_saved(sql, tmp_path) -> None:
    assert sql("SELECT id FROM sources") == []
    assert sql("SELECT id FROM jobs") == []
    assert files(tmp_path) == []
    assert deletions(sql) == []


# ---------------------------------------------------------------- uploadSource


def test_upload_stores_the_file_and_starts_the_job(client, db, tmp_path, redis_url):
    response = upload(client)

    assert response.status_code == 202
    body = response.json()
    assert body.keys() == FIELDS
    assert (body["course_id"], body["file_name"], body["format"]) == (COURSE, "ders.pdf", "pdf")
    assert (body["size_bytes"], body["status"]) == (len(PDF), "processing")

    [source] = db("SELECT id, student_id, storage_key, job_id FROM sources")
    assert (str(source["id"]), source["student_id"]) == (body["id"], STUDENT)
    assert re.fullmatch(r"sources/[0-9a-f-]{36}\.pdf", source["storage_key"])
    assert (tmp_path / source["storage_key"]).read_bytes() == PDF
    assert deletions(db) == []

    [job] = db("SELECT id, user_id, type, status FROM jobs")
    assert tuple(job) == (source["job_id"], STUDENT, "source_processing", "waiting")
    assert body["job_id"] == str(job["id"])
    with Redis.from_url(redis_url, decode_responses=True) as redis:
        assert redis.lrange(queue.QUEUE_KEY, 0, -1) == [str(job["id"])]


def test_upload_of_exactly_the_limit_is_accepted(client, db):
    response = upload(client, PDF.ljust(MAX_SOURCE_BYTES, b"x"))
    assert response.status_code == 202
    assert response.json()["size_bytes"] == MAX_SOURCE_BYTES


def test_upload_one_byte_over_the_limit_is_refused(client, db, tmp_path):
    assert_problem(upload(client, PDF.ljust(MAX_SOURCE_BYTES + 1, b"x")), 413, "file_too_large")
    assert_nothing_saved(db, tmp_path)


@pytest.mark.parametrize(
    "data", [b"", b"hello", b"\xd0\xcf\x11\xe0 old doc", b"PK\x03\x04 docx", b" %PDF-1.7"]
)
def test_upload_that_is_not_a_pdf_is_refused(client, db, tmp_path, data):
    # The name ends with .pdf. Only the content counts.
    response = upload(client, data)
    assert_problem(response, 415, "unsupported_format")
    # FR-15: the message lists the accepted formats (FR-13, FR-14).
    assert all(name in response.json()["detail"] for name in ("PDF", "DOCX", "PPTX"))
    assert_nothing_saved(db, tmp_path)


@pytest.mark.parametrize(
    ("data", "name", "expected"),
    [
        (make_docx([("p", "Atom çekirdekten oluşur.")]), "notlar.docx", "docx"),
        (make_pptx([{"title": "Atom"}]), "sunum.pptx", "pptx"),
        (PDF, "DERS.PDF", "pdf"),  # The extension is not case-sensitive.
    ],
)
def test_upload_of_a_docx_or_a_pptx_is_accepted(client, db, tmp_path, data, name, expected):
    """FR-14 (#168): the format comes from the file signature (rag.md section 3)."""
    response = upload(client, data, name)

    assert response.status_code == 202, response.text
    assert (response.json()["format"], response.json()["file_name"]) == (expected, name)
    [source] = db("SELECT storage_key FROM sources")
    assert source["storage_key"].endswith(f".{expected}")
    assert (tmp_path / source["storage_key"]).read_bytes() == data


@pytest.mark.parametrize(
    ("data", "name"),
    [
        (PDF, "notlar.txt"),
        (PDF, "notlar"),
        (PDF, "notlar.docx"),
        (make_docx([("p", "Atom çekirdekten oluşur.")]), "notlar.pdf"),
        (make_docx([("p", "Atom çekirdekten oluşur.")]), "notlar.zip"),
        (make_pptx([{"title": "Atom"}]), "sunum.docx"),
    ],
    ids=["pdf-txt", "pdf-no-extension", "pdf-docx", "docx-pdf", "docx-zip", "pptx-docx"],
)
def test_upload_whose_content_does_not_match_its_extension_is_refused(
    client, db, tmp_path, data, name
):
    """Decision of Metin, 19.12.2026 (#168, rag.md section 3): only .pdf, .docx and .pptx,
    and the content must match the extension."""
    assert_problem(upload(client, data, name), 415, "unsupported_format")
    assert_nothing_saved(db, tmp_path)


def test_upload_larger_than_100_mb_unpacked_is_refused(client, db, tmp_path):
    """Decision of Burak, 19.12.2026 (#170): a ZIP bomb is refused at upload."""
    bomb = with_padding(make_docx([("p", "Atom çekirdekten oluşur.")]), 100_000_001)
    assert len(bomb) < 1_000_000  # Small packed, so the 32 MB limit does not stop it.

    assert_problem(upload(client, bomb, "notlar.docx"), 415, "unsupported_format")
    assert_nothing_saved(db, tmp_path)


def test_upload_opens_the_archive_outside_the_event_loop(client, db, tmp_path, monkeypatch):
    """Review of Burak on #177: a ZIP with many members blocked the API for 6.8 seconds."""
    loops = []

    def recording_detect_format(data):
        try:
            loops.append(asyncio.get_running_loop())
        except RuntimeError:
            loops.append(None)  # No event loop in this thread: the API can do other work.
        return detect_format(data)

    monkeypatch.setattr(sources, "detect_format", recording_detect_format)
    response = upload(client, make_docx([("p", "Atom çekirdekten oluşur.")]), "notlar.docx")

    assert response.status_code == 202
    assert loops == [None]


@pytest.mark.parametrize("members", [["notes.txt"], ["word/other.xml"], ["ppt/slides/x.xml"]])
def test_upload_of_a_zip_that_is_not_a_docx_or_a_pptx_is_refused(client, db, tmp_path, members):
    assert_problem(upload(client, make_zip(members), "arsiv.docx"), 415, "unsupported_format")
    assert_nothing_saved(db, tmp_path)


@pytest.mark.parametrize(
    "body",
    [
        {"data": {"other": "x"}},
        {"json": {"file": "x"}},
        {"data": {"file": "text, not a file"}},
        {"content": b"broken", "headers": {"Content-Type": "multipart/form-data"}},
    ],
)
def test_upload_without_a_file_is_refused(client, db, tmp_path, body):
    response = client.post(f"/api/v1/courses/{COURSE}/sources", **body)
    assert_problem(response, 415, "unsupported_format")
    assert_nothing_saved(db, tmp_path)


def test_upload_to_a_course_with_20_sources_is_refused(client, db, tmp_path):
    for status in ["ready"] * 18 + ["processing", "failed"]:
        add_source(db, status=status)
    assert_problem(upload(client), 409, "source_limit_reached")
    assert files(tmp_path) == []
    assert deletions(db) == []


def test_limit_counts_only_this_course_and_this_student(client, db):
    for _ in range(19):
        add_source(db)
    add_source(db, course=OTHER_COURSE)
    add_source(db, student=CLASSMATE)
    assert upload(client).status_code == 202


def test_upload_to_a_course_that_the_student_does_not_take(client, db, tmp_path):
    assert_problem(upload(client, course=NOT_TAKEN), 404, "not_found")
    assert_nothing_saved(db, tmp_path)


@pytest.mark.parametrize(
    ("sent", "saved"),
    [
        ("Ünite 1 ğüşıöç.pdf", "Ünite 1 ğüşıöç.pdf"),
        ("/home/elif/ders.pdf", "ders.pdf"),
        ("C:\\Belgeler\\ders.pdf", "ders.pdf"),
        ("a\x00b\x1f.pdf", "ab.pdf"),
        ("x" * 300 + ".pdf", "x" * 251 + ".pdf"),
    ],
)
def test_file_name_is_a_clean_base_name(client, db, sent, saved):
    # A raw body: the client library changes some characters of a name.
    body = (
        b'--b\r\nContent-Disposition: form-data; name="file"; filename="'
        + sent.encode()
        + b'"\r\n\r\n'
        + PDF
        + b"\r\n--b--\r\n"
    )
    response = client.post(
        f"/api/v1/courses/{COURSE}/sources",
        content=body,
        headers={"Content-Type": "multipart/form-data; boundary=b"},
    )
    assert response.status_code == 202
    assert response.json()["file_name"] == saved


def send_endless_upload(headers=()) -> tuple[int, int]:
    """Send a body that never ends, without Content-Length. Returns (status, read bytes)."""
    start = b'--b\r\nContent-Disposition: form-data; name="file"; filename="a.pdf"\r\n\r\n%PDF-'
    read, status = 0, 0

    async def receive():
        nonlocal read
        assert read < 2 * MAX_SOURCE_BYTES, "The API does not stop reading."
        chunk = start if read == 0 else b"x" * 1_000_000
        read += len(chunk)
        return {"type": "http.request", "body": chunk, "more_body": True}

    async def send(message):
        nonlocal status
        status = message.get("status", status)

    path = f"/api/v1/courses/{COURSE}/sources"
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": [(b"content-type", b"multipart/form-data; boundary=b"), *headers],
        "client": ("127.0.0.1", 1),
        "server": ("test", 80),
    }
    asyncio.run(app(scope, receive, send))
    return status, read


def test_api_stops_reading_at_the_limit(db, tmp_path):
    login(STUDENT)
    try:
        status, read = send_endless_upload()
    finally:
        app.dependency_overrides.clear()
    assert status == 413
    assert read <= MAX_SOURCE_BYTES + 2_000_000
    assert_nothing_saved(db, tmp_path)


def test_api_does_not_read_the_file_of_an_anonymous_caller(db):
    assert send_endless_upload() == (401, 0)


def test_storage_error_saves_no_source(client, db, monkeypatch):
    async def write(self, key, data):
        raise StorageError("no answer")

    monkeypatch.setattr(LocalStorage, "write", write)
    assert_problem(upload(client), 503, "storage_unavailable")
    assert db("SELECT id FROM sources") == []
    assert db("SELECT id FROM jobs") == []
    # The write can be half done. The cleanup deletes the file.
    assert len(deletions(db)) == 1


def during_the_write(monkeypatch, action) -> None:
    """Run `action` after the file is stored and before the source is saved."""
    write = LocalStorage.write

    async def slow_write(self, key, data):
        await write(self, key, data)
        await asyncio.to_thread(action)

    monkeypatch.setattr(LocalStorage, "write", slow_write)


def test_database_error_leaves_the_file_to_the_cleanup(client, db, tmp_path, monkeypatch):
    # The account is deleted during the upload, so the source cannot be saved.
    during_the_write(monkeypatch, lambda: db(f"DELETE FROM users WHERE id = '{STUDENT}'"))
    assert upload(client).status_code == 500
    assert db("SELECT id FROM sources") == []
    assert db("SELECT id FROM jobs") == []
    assert files(tmp_path) == deletions(db) != []


def test_upload_fails_if_the_cleanup_took_its_file(client, db, tmp_path, monkeypatch):
    # The upload took longer than 45 minutes. A source without its file must never exist.
    during_the_write(monkeypatch, lambda: db("DELETE FROM storage_deletions"))
    assert_problem(upload(client), 503, "storage_unavailable")
    assert db("SELECT id FROM sources") == []
    assert db("SELECT id FROM jobs") == []
    # The file can be written after the cleanup, so the next run must look at it again.
    assert files(tmp_path) == deletions(db) != []


# ---------------------------------------------------------------- listSources


def test_list_gives_the_own_sources_of_the_course_newest_first(client, db):
    old, _ = add_source(db, age=20)
    new, _ = add_source(db, age=5, status="failed")
    middle, _ = add_source(db, age=10)
    add_source(db, course=OTHER_COURSE)
    add_source(db, student=CLASSMATE)

    response = client.get(f"/api/v1/courses/{COURSE}/sources")

    assert response.status_code == 200
    assert [s["id"] for s in response.json()] == [str(new), str(middle), str(old)]
    assert all(s.keys() == FIELDS for s in response.json())


def test_list_of_a_course_that_the_student_does_not_take(client):
    assert_problem(client.get(f"/api/v1/courses/{NOT_TAKEN}/sources"), 404, "not_found")


# ---------------------------------------------------------------- getSource


def test_get_shows_why_a_source_failed(client, db):
    source_id, _ = add_source(db, status="failed")
    db(
        "UPDATE sources SET failure_code = 'no_readable_text', failure_message = 'Metin yok.' "
        f"WHERE id = '{source_id}'"
    )
    response = client.get(f"/api/v1/sources/{source_id}")
    assert response.status_code == 200
    body = response.json()
    assert body.keys() == FIELDS
    assert (body["status"], body["failure_code"]) == ("failed", "no_readable_text")
    assert body["failure_message"] == "Metin yok."


# ---------------------------------------------------------------- deleteSource


def test_delete_removes_the_source_and_gives_its_file_to_the_cleanup(client, db, tmp_path):
    source_id, key = add_source(db, tmp_path)
    kept, _ = add_source(db)
    db(
        "INSERT INTO passages (id, source_id, position, text, page) "
        f"VALUES ('{uuid.uuid4()}', '{source_id}', 0, 'metin', 1)"
    )
    response = client.delete(f"/api/v1/sources/{source_id}")
    assert (response.status_code, response.content) == (204, b"")
    assert [row["id"] for row in db("SELECT id FROM sources")] == [kept]
    assert db("SELECT id FROM passages") == []
    assert deletions(db) == [key]
    assert_problem(client.delete(f"/api/v1/sources/{source_id}"), 404, "not_found")


# ---------------------------------------------------------------- downloadSourceFile


def test_download_gives_the_original_file_and_name(client, db, tmp_path):
    name = 'Ünite 1 "özet".pdf'
    source_id, _ = add_source(db, tmp_path, name=name)
    response = client.get(f"/api/v1/sources/{source_id}/file")
    assert (response.status_code, response.content) == (200, PDF)
    assert response.headers["content-type"] == "application/octet-stream"
    expected = f"attachment; filename*=UTF-8''{quote(name, safe='')}"
    assert response.headers["content-disposition"] == expected


def test_download_when_the_storage_does_not_answer(client, db):
    source_id, _ = add_source(db)  # No file in the storage.
    response = client.get(f"/api/v1/sources/{source_id}/file")
    assert_problem(response, 503, "storage_unavailable")


# ---------------------------------------------------------------- access (NFR-03)

OPERATIONS = [
    ("POST", "/api/v1/courses/{course}/sources"),
    ("GET", "/api/v1/courses/{course}/sources"),
    ("GET", "/api/v1/sources/{source}"),
    ("DELETE", "/api/v1/sources/{source}"),
    ("GET", "/api/v1/sources/{source}/file"),
]


@pytest.mark.parametrize(("method", "path"), OPERATIONS)
def test_only_a_logged_in_student_has_access(client, db, tmp_path, method, path):
    source_id, _ = add_source(db, tmp_path)
    url = path.format(course=COURSE, source=source_id)
    for role in ("teacher", "administrator"):
        login(TEACHER, role)
        assert_problem(client.request(method, url), 403, "forbidden")
    app.dependency_overrides.clear()
    assert_problem(client.request(method, url), 401, "unauthorized")
    assert len(db("SELECT id FROM sources")) == 1


@pytest.mark.parametrize(("method", "path"), OPERATIONS[2:])
def test_source_of_a_classmate_is_not_found(client, db, tmp_path, method, path):
    source_id, _ = add_source(db, tmp_path, student=CLASSMATE)
    assert_problem(client.request(method, path.format(source=source_id)), 404, "not_found")
    assert_problem(client.request(method, path.format(source=uuid.uuid4())), 404, "not_found")
    assert len(db("SELECT id FROM sources")) == 1


def test_courses_only_show_current_class_and_ordered_curriculum(client, db):
    db(f"""
        INSERT INTO units (id, portal_unit_id, course_id, position, name) VALUES
        ('{uuid.UUID(int=90)}', 'u2', '{COURSE}', 2, 'Empty'),
        ('{uuid.UUID(int=91)}', 'u1', '{COURSE}', 1, 'Motion');
        INSERT INTO topics (id, portal_topic_id, unit_id, position, name) VALUES
        ('{uuid.UUID(int=92)}', 't2', '{uuid.UUID(int=91)}', 2, 'Speed'),
        ('{uuid.UUID(int=93)}', 't1', '{uuid.UUID(int=91)}', 1, 'Distance');
    """)
    courses = client.get("/api/v1/courses")
    assert courses.status_code == 200
    assert {row["id"] for row in courses.json()} == {COURSE, OTHER_COURSE}
    summary = next(row for row in courses.json() if row["id"] == COURSE)
    assert summary == {
        "id": COURSE,
        "name": "Fizik 10",
        "class_name": "10-A",
        "subject": {"id": SUBJECT, "name": "Fizik"},
    }
    detail = client.get(f"/api/v1/courses/{COURSE}").json()
    units = detail.pop("units")
    assert detail == summary
    assert [unit["name"] for unit in units] == ["Motion", "Empty"]
    assert [topic["name"] for topic in units[0]["topics"]] == ["Distance", "Speed"]
    assert units[1]["topics"] == []
    assert client.get(f"/api/v1/courses/{NOT_TAKEN}").status_code == 404


def test_courses_require_student_and_handle_no_class(client):
    app.dependency_overrides.clear()
    paths = ["/api/v1/courses", f"/api/v1/courses/{COURSE}"]
    for path in paths:
        assert client.get(path).status_code == 401
    for role in ("teacher", "administrator"):
        login(TEACHER, role)
        for path in paths:
            assert client.get(path).status_code == 403
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=STUDENT, role="student", class_id=None
    )
    response = client.get(paths[0])
    assert response.status_code == 200
    assert response.json() == []
    assert client.get(paths[1]).status_code == 404

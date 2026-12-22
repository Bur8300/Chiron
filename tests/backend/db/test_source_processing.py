"""The `source_processing` job (WBS-4.3, sources.md section 6).

These tests need PostgreSQL and Redis (infra/docker-compose.yml). EVREN is the fake provider.
"""

import asyncio
import subprocess
import sys
import threading
import uuid
from datetime import timedelta

import pytest

import app.services.sources.processing  # noqa: F401  (registers the handler)
from app.ai.rag.embedding import MODEL
from app.ai.rag.passages import make_passages
from app.services.storage import LocalStorage
from app.worker import runner
from fake_llm import Failure, Reply, server_error
from office_factory import make_docx, make_pptx
from pdf_factory import make_pdf

SUBJECT = "00000000-0000-0000-0000-000000000001"
COURSE = "00000000-0000-0000-0000-000000000003"
STUDENT = "00000000-0000-0000-0000-000000000010"
SEED = f"""
INSERT INTO subjects (id, name) VALUES ('{SUBJECT}', 'Fizik');
INSERT INTO courses (id, portal_course_id, name, subject_id, grade_level)
    VALUES ('{COURSE}', 'FIZ10', 'Fizik 10', '{SUBJECT}', 10);
INSERT INTO users (id, portal_id, role, first_name, last_name)
    VALUES ('{STUDENT}', 'OGR-1001', 'student', 'Elif', 'Aksoy');
"""
PAGE = "Kuvvet, bir cismin hareket durumunu değiştiren etkidir. Birimi newtondur. " * 2


@pytest.fixture
def db(app_database, redis_url, sql, tmp_path, monkeypatch, fake_llm):
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path))
    monkeypatch.setenv("EVREN_BASE_URL", fake_llm.base_url)
    monkeypatch.setenv("EVREN_API_KEY", "test-key")
    sql(SEED)
    return sql


def add_source(sql, tmp_path, data: bytes | None, fmt: str = "pdf") -> tuple[uuid.UUID, uuid.UUID]:
    """A `processing` source with its waiting job. `data=None`: the file is not in the storage."""
    job_id, source_id = uuid.uuid4(), uuid.uuid4()
    key = f"sources/{uuid.uuid4()}.{fmt}"
    if data is not None:
        asyncio.run(LocalStorage(tmp_path).write(key, data))
    sql(
        "INSERT INTO jobs (id, user_id, type, status) "
        f"VALUES ('{job_id}', '{STUDENT}', 'source_processing', 'waiting')",
        "INSERT INTO sources (id, student_id, course_id, file_name, format, size_bytes, "
        f"storage_key, status, job_id) VALUES ('{source_id}', '{STUDENT}', '{COURSE}', "
        f"'a.{fmt}', '{fmt}', {len(data or b'x')}, '{key}', 'processing', '{job_id}')",
    )
    return source_id, job_id


def state(sql, source_id, job_id):
    [source] = sql(
        f"SELECT status, failure_code, failure_message FROM sources WHERE id = '{source_id}'"
    )
    [job] = sql(f"SELECT status, error_code FROM jobs WHERE id = '{job_id}'")
    return tuple(source), tuple(job)


def passage_rows(sql, source_id):
    return sql(
        "SELECT position, page, text, is_short, vector_dims(embedding) AS dims "
        f"FROM passages WHERE source_id = '{source_id}' ORDER BY position"
    )


def test_ready_with_passages(db, tmp_path):
    source_id, job_id = add_source(db, tmp_path, make_pdf([PAGE, "2.\n\n" + PAGE, PAGE]))
    asyncio.run(runner.run_job(job_id))
    assert state(db, source_id, job_id) == (("ready", None, None), ("done", None))
    rows = passage_rows(db, source_id)
    assert [r["position"] for r in rows] == list(range(len(rows)))
    assert sorted({r["page"] for r in rows}) == [1, 2, 3]
    assert all(r["dims"] == 1024 for r in rows)
    assert all(any(c.isalpha() for c in r["text"]) for r in rows)


def test_docx_passages_have_their_heading(db, tmp_path):
    """FR-14, FR-18 (#168): a DOCX citation points to the nearest heading (rag.md 3.2)."""
    data = make_docx([("h1", "Kuvvet"), ("p", PAGE), ("h1", "Hareket"), ("p", PAGE)])
    source_id, job_id = add_source(db, tmp_path, data, "docx")

    asyncio.run(runner.run_job(job_id))

    assert state(db, source_id, job_id) == (("ready", None, None), ("done", None))
    rows = db(
        f"SELECT page, slide, heading FROM passages WHERE source_id = '{source_id}' "
        "ORDER BY position"
    )
    assert {tuple(row) for row in rows} == {(None, None, "Kuvvet"), (None, None, "Hareket")}
    assert db(f"SELECT count(*) FROM source_toc_entries WHERE source_id = '{source_id}'") == [(0,)]


def test_pptx_passages_have_their_slide(db, tmp_path):
    """FR-14, FR-18 (#168): a PPTX citation points to the slide (rag.md 3.3)."""
    data = make_pptx([{"title": "Kuvvet", "boxes": [(2, 1, PAGE)]}, {"boxes": [(2, 1, PAGE)]}])
    source_id, job_id = add_source(db, tmp_path, data, "pptx")

    asyncio.run(runner.run_job(job_id))

    assert state(db, source_id, job_id) == (("ready", None, None), ("done", None))
    rows = db(f"SELECT page, slide, heading FROM passages WHERE source_id = '{source_id}'")
    assert {tuple(row) for row in rows} == {(None, 1, None), (None, 2, None)}


def test_pptx_without_text_is_no_readable_text(db, tmp_path):
    source_id, job_id = add_source(db, tmp_path, make_pptx([{}]), "pptx")

    asyncio.run(runner.run_job(job_id))

    (source, job) = state(db, source_id, job_id)
    assert (source[:2], job) == (("failed", "no_readable_text"), ("failed", "no_readable_text"))


def test_toc_rows_for_a_long_pdf(db, tmp_path):
    outline = [("Ünite 1", 1, 3), ("Bölüm 1.1", 2, 5), ("Ünite 2", 1, 40)]
    source_id, job_id = add_source(db, tmp_path, make_pdf([PAGE] * 60, outline=outline))
    asyncio.run(runner.run_job(job_id))
    rows = db(
        "SELECT position, level, title, page FROM source_toc_entries "
        f"WHERE source_id = '{source_id}' ORDER BY position"
    )
    assert [tuple(r) for r in rows] == [
        (0, 1, "Ünite 1", 3),
        (1, 2, "Bölüm 1.1", 5),
        (2, 1, "Ünite 2", 40),
    ]


@pytest.mark.parametrize(
    ("data", "code", "message"),
    [
        (make_pdf([PAGE])[:200], "unreadable_file", "Dosya açılamadı. Dosya bozuk olabilir."),
        (
            make_pdf([PAGE], user_password="x"),
            "encrypted_file",
            "Dosya şifreli. Şifresiz bir PDF yükle.",
        ),
        (
            make_pdf(["", ""]),
            "no_readable_text",
            "Dosyada okunabilir metin yok. Taranmış bir belge olabilir.",
        ),
        (None, "storage_unavailable", "Dosya okunamadı. Lütfen tekrar dene."),
    ],
)
def test_failure_codes(db, tmp_path, data, code, message):
    source_id, job_id = add_source(db, tmp_path, data)
    asyncio.run(runner.run_job(job_id))
    assert state(db, source_id, job_id) == (("failed", code, message), ("failed", code))
    assert passage_rows(db, source_id) == []


def test_evren_down_is_ai_unavailable(db, tmp_path, fake_llm):
    fake_llm.reply(MODEL, server_error(), server_error(), server_error())
    source_id, job_id = add_source(db, tmp_path, make_pdf([PAGE]))
    asyncio.run(runner.run_job(job_id))
    assert state(db, source_id, job_id)[0][:2] == ("failed", "ai_unavailable")
    assert passage_rows(db, source_id) == []


def test_text_without_a_passage_is_no_readable_text(db, tmp_path):
    # Readable characters, but no letter: no passage can be stored.
    source_id, job_id = add_source(db, tmp_path, make_pdf(["123 456 789 " * 10]))
    asyncio.run(runner.run_job(job_id))
    assert state(db, source_id, job_id)[0][:2] == ("failed", "no_readable_text")


def slow_reply(fake_llm, pdf_page: str, delay: float) -> None:
    count = len(make_passages([(1, pdf_page)]))
    vectors = [{"index": i, "embedding": [0.0] * 1023 + [1.0]} for i in range(count)]
    fake_llm.reply(MODEL, Failure(200, body={"data": vectors}, delay=delay))


def test_timeout_writes_nothing(db, tmp_path, fake_llm):
    slow_reply(fake_llm, PAGE, delay=3)
    source_id, job_id = add_source(db, tmp_path, make_pdf([PAGE]))
    asyncio.run(runner.run_job(job_id, time_limit=timedelta(seconds=1)))
    assert state(db, source_id, job_id) == (
        ("failed", "timeout", runner.MESSAGES["timeout"]),
        ("failed", "timeout"),
    )
    assert passage_rows(db, source_id) == []


def test_source_deleted_during_the_job(db, tmp_path, fake_llm):
    slow_reply(fake_llm, PAGE, delay=1.5)
    source_id, job_id = add_source(db, tmp_path, make_pdf([PAGE]))
    timer = threading.Timer(0.5, lambda: db(f"DELETE FROM sources WHERE id = '{source_id}'"))
    timer.start()
    asyncio.run(runner.run_job(job_id))
    timer.join()
    [job] = db(f"SELECT status, error_code FROM jobs WHERE id = '{job_id}'")
    assert tuple(job) == ("done", None)
    assert db(f"SELECT count(*) FROM passages WHERE source_id = '{source_id}'")[0][0] == 0


def test_nul_in_the_page_text(db, tmp_path, monkeypatch):
    from pypdf import PageObject

    original = PageObject.extract_text
    monkeypatch.setattr(
        PageObject, "extract_text", lambda self, *a, **k: original(self, *a, **k) + "\x00son"
    )
    source_id, job_id = add_source(db, tmp_path, make_pdf([PAGE]))
    asyncio.run(runner.run_job(job_id))
    assert state(db, source_id, job_id)[0][0] == "ready"


# ---------------------------------------------------------------- OCR of formula pages (#188)

# `make_pdf` encodes cp1252: use only cp1252 math symbols (= + × ÷ < >), never Δ.
FORMULA = PAGE + "F = m × a , a = v ÷ t , x + y = z , p < q > r"
OCR_TEXT = "Newton yasası: $F = m \\cdot a$ ve bu sayfa OCR ile okunmuştur."


def page_texts(sql, source_id) -> dict[int, str]:
    texts: dict[int, str] = {}
    for row in passage_rows(sql, source_id):
        texts[row["page"]] = texts.get(row["page"], "") + row["text"]
    return texts


def test_a_formula_page_gets_the_ocr_text(db, tmp_path, fake_llm):
    fake_llm.reply("dots-ocr", OCR_TEXT)
    source_id, job_id = add_source(db, tmp_path, make_pdf([PAGE, FORMULA, PAGE]))

    asyncio.run(runner.run_job(job_id))

    assert state(db, source_id, job_id) == (("ready", None, None), ("done", None))
    texts = page_texts(db, source_id)
    assert "F = m · a ve bu sayfa OCR ile okunmuştur" in texts[2]
    assert "$" not in texts[2] and "F = m × a" not in texts[2]
    assert "Kuvvet" in texts[1] and "Kuvvet" in texts[3]
    assert len(fake_llm.ocr_requests()) == 1


def test_a_skipped_page_read_by_ocr_has_passages(db, tmp_path, fake_llm, monkeypatch):
    from pypdf import PageObject

    original = PageObject.extract_text

    def extract(self, *args, **kwargs):
        text = original(self, *args, **kwargs)
        if "BOZUK" in text:
            raise ValueError("broken page")
        return text

    monkeypatch.setattr(PageObject, "extract_text", extract)
    fake_llm.reply("dots-ocr", OCR_TEXT)
    source_id, job_id = add_source(db, tmp_path, make_pdf([PAGE, "BOZUK " + PAGE, PAGE]))

    asyncio.run(runner.run_job(job_id))

    assert state(db, source_id, job_id)[0][0] == "ready"
    texts = page_texts(db, source_id)
    assert sorted(texts) == [1, 2, 3]
    assert "okunmuştur" in texts[2] and "BOZUK" not in texts[2]


def test_the_table_of_contents_uses_the_pypdf_text(db, tmp_path, fake_llm):
    outline = [("Ünite 1", 1, 3), ("Bölüm 1.1", 2, 5)]
    pages = [PAGE] * 2 + [FORMULA] * 4 + [PAGE] * 54
    source_id, job_id = add_source(db, tmp_path, make_pdf(pages, outline=outline))

    asyncio.run(runner.run_job(job_id))

    assert len(fake_llm.ocr_requests()) == 4
    rows = db(
        "SELECT level, title, page FROM source_toc_entries "
        f"WHERE source_id = '{source_id}' ORDER BY position"
    )
    assert [tuple(r) for r in rows] == [(1, "Ünite 1", 3), (2, "Bölüm 1.1", 5)]


def test_ocr_failure_keeps_the_pypdf_text_and_the_job_is_done(db, tmp_path, fake_llm):
    fake_llm.reply("dots-ocr", server_error(), server_error())
    source_id, job_id = add_source(db, tmp_path, make_pdf([PAGE, FORMULA]))

    asyncio.run(runner.run_job(job_id))

    assert state(db, source_id, job_id) == (("ready", None, None), ("done", None))
    assert "F = m × a" in page_texts(db, source_id)[2]
    assert len(fake_llm.ocr_requests()) == 2


def test_many_formula_pages_and_little_time_still_finish(db, tmp_path, fake_llm, monkeypatch):
    """The first pages get OCR, the others keep the pypdf text, and the job is done."""
    from app.ai.rag import ocr

    monkeypatch.setattr(ocr, "EMBEDDING_RESERVE_SECONDS", 1.5)
    monkeypatch.setattr(ocr, "MIN_REQUEST_SECONDS", 0.6)
    fake_llm.reply("dots-ocr", *[Reply(OCR_TEXT, delay=0.5) for _ in range(12)])
    source_id, job_id = add_source(db, tmp_path, make_pdf([FORMULA] * 12))

    asyncio.run(runner.run_job(job_id, time_limit=timedelta(seconds=3)))

    assert state(db, source_id, job_id) == (("ready", None, None), ("done", None))
    texts = page_texts(db, source_id)
    read = [page for page in range(1, 13) if "okunmuştur" in texts[page]]
    assert 1 <= len(read) < 12
    assert read == list(range(1, len(read) + 1))


def test_a_source_deleted_during_ocr_is_not_saved(db, tmp_path, fake_llm):
    fake_llm.reply("dots-ocr", Reply(OCR_TEXT, delay=1.5))
    source_id, job_id = add_source(db, tmp_path, make_pdf([PAGE, FORMULA]))
    timer = threading.Timer(0.5, lambda: db(f"DELETE FROM sources WHERE id = '{source_id}'"))
    timer.start()

    asyncio.run(runner.run_job(job_id))
    timer.join()

    [job] = db(f"SELECT status, error_code FROM jobs WHERE id = '{job_id}'")
    assert tuple(job) == ("done", None)
    assert len(fake_llm.ocr_requests()) == 1
    assert db(f"SELECT count(*) FROM passages WHERE source_id = '{source_id}'")[0][0] == 0


def test_handler_is_registered():
    assert runner.HANDLERS["source_processing"] is app.services.sources.processing.process_source


def test_worker_process_registers_the_handler():
    # A new process: only the imports of `python -m app.worker` count, not those of this file.
    code = (
        "import app.worker.__main__\n"
        "from app.worker.runner import HANDLERS\n"
        "assert 'source_processing' in HANDLERS, sorted(HANDLERS)\n"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr

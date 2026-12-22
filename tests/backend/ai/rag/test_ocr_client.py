"""The OCR client: requests, limits and time rules (#188, ocr.md sections 5.3, 5.4, 5.6)."""

import asyncio
import io
import logging
import time
from datetime import UTC, datetime, timedelta

import pytest
from pypdf import PdfReader, PdfWriter

from app.ai.rag import ocr
from app.ai.rag.ocr import read_pages, request_timeout
from fake_llm import (
    DEFAULT_OCR_TEXT,
    Disconnect,
    Failure,
    Reply,
    invalid_api_key,
    rate_limited,
)
from pdf_factory import make_pdf

PDF = make_pdf([f"Sayfa {n} metni." for n in range(1, 9)])


@pytest.fixture
def evren(fake_llm, monkeypatch):
    monkeypatch.setenv("EVREN_BASE_URL", fake_llm.base_url)
    monkeypatch.setenv("EVREN_API_KEY", "test-key")
    return fake_llm


def read(numbers, deadline=None, pdf=PDF):
    return asyncio.run(read_pages(pdf, numbers, deadline))


def in_seconds(seconds):
    return datetime.now(UTC) + timedelta(seconds=seconds)


@pytest.mark.parametrize(
    "left, expected",
    [(None, 30.0), (100, 30.0), (50, 10.0), (45, 5.0), (44, None), (40, None)],
)
def test_request_timeout(left, expected):
    assert request_timeout(left) == expected


def test_the_page_text_is_converted_and_cleaned(evren):
    evren.reply("dots-ocr", "### Kare\n$90^{\\circ}$")

    assert read([2]) == {2: "Kare\n90°"}
    [request] = evren.ocr_requests()
    assert request.body["model"] == "dots-ocr"
    pages = PdfReader(io.BytesIO(request.body["file"])).pages
    assert len(pages) == 1
    assert "Sayfa 2" in pages[0].extract_text()


def test_429_then_success(evren):
    evren.reply("dots-ocr", rate_limited(), "metin 1")
    start = time.monotonic()

    assert read([1]) == {1: "metin 1"}
    assert time.monotonic() - start >= 1.0
    assert len(evren.ocr_requests()) == 2


def test_two_429_keep_the_pypdf_text(evren):
    evren.reply("dots-ocr", rate_limited(), rate_limited())

    assert read([1]) == {}
    assert len(evren.ocr_requests()) == 2


def test_a_connection_error_is_retried(evren):
    evren.reply("dots-ocr", Disconnect(), "metin")

    assert read([1]) == {1: "metin"}


def test_401_is_not_retried_and_logged(evren, caplog):
    evren.reply("dots-ocr", invalid_api_key())

    assert read([1]) == {}
    assert len(evren.ocr_requests()) == 1
    assert any(r.levelno == logging.ERROR and "401" in r.getMessage() for r in caplog.records)


def test_a_slow_answer_keeps_the_pypdf_text(evren, monkeypatch):
    monkeypatch.setattr(ocr, "REQUEST_TIMEOUT_SECONDS", 0.3)
    monkeypatch.setattr(ocr, "MIN_REQUEST_SECONDS", 0.1)
    monkeypatch.setattr(ocr, "RETRY_PAUSE_SECONDS", 0.01)
    evren.reply("dots-ocr", Reply("x", delay=2), Reply("x", delay=2))
    start = time.monotonic()

    assert read([1]) == {}
    assert time.monotonic() - start < 1.5
    assert len(evren.ocr_requests()) == 2


def test_no_page_starts_when_44_s_are_left(evren):
    assert read([1], deadline=in_seconds(44)) == {}
    assert evren.ocr_requests() == []


def test_at_most_4_requests_for_two_calls_at_the_same_time(evren):
    evren.reply("dots-ocr", *[Reply("metin", delay=0.4) for _ in range(8)])

    async def both():
        return await asyncio.gather(
            read_pages(PDF, [1, 2, 3, 4], None), read_pages(PDF, [5, 6, 7, 8], None)
        )

    start = time.monotonic()
    first, second = asyncio.run(both())

    assert len(first) == len(second) == 4
    assert time.monotonic() - start >= 0.75


def test_ocr_concurrency_0_sends_nothing(evren, monkeypatch):
    monkeypatch.setenv("OCR_CONCURRENCY", "0")

    assert read([1]) == {}
    assert evren.ocr_requests() == []


def test_without_an_api_key_no_ocr(evren, monkeypatch):
    monkeypatch.delenv("EVREN_API_KEY")

    assert read([1]) == {}
    assert evren.ocr_requests() == []


def test_an_empty_answer_keeps_the_pypdf_text(evren):
    evren.reply("dots-ocr", "  $ $ ")

    assert read([1]) == {}
    assert len(evren.ocr_requests()) == 1


@pytest.mark.parametrize("body", ["not json", {"model": "dots-ocr"}])
def test_an_answer_without_text_keeps_the_pypdf_text(evren, body):
    evren.reply("dots-ocr", Failure(200, body=body), Failure(200, body=body))

    assert read([1]) == {}
    assert len(evren.ocr_requests()) == 2


def test_a_page_that_cannot_be_copied_is_not_sent(evren, monkeypatch):
    add_page = PdfWriter.add_page

    def failing(self, page, *args, **kwargs):
        if "Sayfa 2" in page.extract_text():
            raise ValueError("broken page")
        return add_page(self, page, *args, **kwargs)

    monkeypatch.setattr(PdfWriter, "add_page", failing)

    assert read([1, 2]) == {1: DEFAULT_OCR_TEXT}
    assert len(evren.ocr_requests()) == 1


def test_the_log_has_no_page_text(evren, caplog):
    caplog.set_level(logging.DEBUG)
    evren.reply("dots-ocr", "gizli formül metni")

    read([1])

    assert caplog.records
    assert not any("gizli" in r.getMessage() for r in caplog.records)


def test_no_page_is_built_when_no_request_can_start(evren, monkeypatch):
    built = []
    add_page = PdfWriter.add_page

    def counting(self, page, *args, **kwargs):
        built.append(page)
        return add_page(self, page, *args, **kwargs)

    monkeypatch.setattr(PdfWriter, "add_page", counting)

    assert read([1, 2, 3], deadline=in_seconds(44)) == {}
    assert built == []


def test_a_page_is_built_only_when_its_request_can_start(evren, monkeypatch):
    # With 46 s left, the first 4 pages start. When they end, less than 45 s are left.
    built = []
    add_page = PdfWriter.add_page

    def counting(self, page, *args, **kwargs):
        built.append(page)
        return add_page(self, page, *args, **kwargs)

    monkeypatch.setattr(PdfWriter, "add_page", counting)
    evren.reply("dots-ocr", *[Reply("metin", delay=1.5) for _ in range(8)])

    assert len(read(list(range(1, 9)), deadline=in_seconds(46))) == 4
    assert len(built) == 4


def test_the_log_has_no_latex_of_a_page(evren, caplog):
    caplog.set_level(logging.DEBUG)
    evren.reply("dots-ocr", "Metin $a \\end{array} gizli$ son.")

    read([1])

    assert not any("array" in r.getMessage() or "gizli" in r.getMessage() for r in caplog.records)

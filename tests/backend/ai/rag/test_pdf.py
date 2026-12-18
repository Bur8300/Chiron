"""PDF parsing and its failure codes (WBS-4.3, rag.md section 3.1, sources.md section 6.2)."""

from datetime import UTC, datetime, timedelta

import pytest
from pypdf import PageObject

from app.ai.rag.errors import DeadlinePassed, SourceError
from app.ai.rag.pdf import parse_pdf
from pdf_factory import make_pdf

TEXT = "Uzun bir sayfa metni burada yer alır ve okunur. " * 3


def failure_code(data: bytes) -> str:
    with pytest.raises(SourceError) as error:
        parse_pdf(data, None)
    return error.value.code


def test_reads_turkish_text():
    parsed = parse_pdf(make_pdf(["Işık ğüşöç İĞÜŞÖÇ", TEXT]), None)
    assert parsed.page_count == 2
    assert parsed.pages[0][0] == 1
    assert "Işık ğüşöç İĞÜŞÖÇ" in parsed.pages[0][1]


def test_lines_stay_lines():
    parsed = parse_pdf(make_pdf(["Birinci satır\nİkinci satır", TEXT]), None)
    assert parsed.pages[0][1].split("\n") == ["Birinci satır", "İkinci satır"]


def test_broken_pdf():
    assert failure_code(make_pdf([TEXT])[:200]) == "unreadable_file"


def test_not_a_pdf():
    assert failure_code(b"hello, this is not a PDF") == "unreadable_file"


def test_pdf_with_user_password():
    assert failure_code(make_pdf([TEXT], user_password="gizli")) == "encrypted_file"


def test_pdf_with_only_owner_password_is_read():
    parsed = parse_pdf(make_pdf([TEXT], owner_password="sahip"), None)
    assert "Uzun bir sayfa" in parsed.pages[0][1]


def test_pdf_without_readable_text():
    assert failure_code(make_pdf(["", "", "kısa"])) == "no_readable_text"


def test_one_empty_page_is_fine():
    parsed = parse_pdf(make_pdf(["", TEXT]), None)
    assert [number for number, _ in parsed.pages] == [1, 2]


def test_error_has_turkish_message():
    with pytest.raises(SourceError) as error:
        parse_pdf(make_pdf([TEXT], user_password="gizli"), None)
    assert error.value.message == "Dosya şifreli. Şifresiz bir PDF yükle."


def test_failed_page_is_skipped(monkeypatch):
    original = PageObject.extract_text

    def extract(self, *args, **kwargs):
        text = original(self, *args, **kwargs)
        if "BOZUK" in text:
            raise ValueError("broken page")
        return text

    monkeypatch.setattr(PageObject, "extract_text", extract)
    parsed = parse_pdf(make_pdf([TEXT, "BOZUK " + TEXT, TEXT]), None)
    assert parsed.skipped_pages == [2]
    assert [number for number, _ in parsed.pages] == [1, 3]


def test_all_pages_failed(monkeypatch):
    def extract(self, *args, **kwargs):
        raise ValueError("broken page")

    monkeypatch.setattr(PageObject, "extract_text", extract)
    assert failure_code(make_pdf([TEXT, TEXT])) == "unreadable_file"


def test_deadline_passed():
    with pytest.raises(DeadlinePassed):
        parse_pdf(make_pdf([TEXT] * 3), datetime.now(UTC) - timedelta(seconds=1))

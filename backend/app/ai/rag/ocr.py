"""OCR of the formula pages of a PDF with EVREN `dots-ocr` (WBS-4.3, #188, docs/design/ocr.md).

pypdf breaks the formulas of MEB books into symbol-font junk, for example
`mA mB 180+=+= c__ _ _ii i iW WWX`. The `source_processing` job sends only these pages, and the
pages that pypdf cannot read, to `dots-ocr`. A page without a usable OCR result keeps its pypdf
text, so OCR never fails a job.
"""

import asyncio
import html
import io
import logging
import os
import re
import threading
import time
import unicodedata
import weakref
from collections import Counter
from datetime import UTC, datetime

import httpx
from pylatexenc.latex2text import LatexNodes2Text
from pypdf import PdfReader, PdfWriter

from app.ai.rag.embedding import DEFAULT_BASE_URL
from app.ai.rag.passages import clean_text

# Section 5.2: a page with at least this share of math symbols (Unicode `Sm`) goes to OCR.
# Measured on 21.12.2026: Tarih 11 has no page over 0.1%, Matematik 11 has 18% of its pages
# at 2% or more (section 3.3).
MATH_SHARE = 0.02

# Section 3.3: the symbol font of a formula gives runs such as `c____`, `%%%%`, `66@@` and
# `jjjj`. Table of contents dots, table lines (`----`, `====`) and numbers do not match.
_SYMBOL_FONT_RUN = re.compile(r"[^\W\d_]_{2,}|[%@`]{2,}|([^\W\d_])\1{3,}")


# Section 5.5: the `dots-ocr` answer has LaTeX between `$`, HTML tables and Markdown marks.
_TABLE = re.compile(r"<table\b.*?</table>", re.S | re.I)
_ROW = re.compile(r"<tr\b.*?</tr>", re.S | re.I)
_CELL = re.compile(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", re.S | re.I)
# Only the tags of a `dots-ocr` answer: a bare `<` or `>` in a formula or a sentence stays.
_TAG = re.compile(
    r"</?(?:table|thead|tbody|tfoot|tr|td|th|caption|p|div|span|b|i|u|em|strong|sup|sub)\b[^<>]*>",
    re.I,
)
_LINE_BREAK = re.compile(r"<br\s*/?>", re.I)
_DISPLAY_MATH = re.compile(r"\$\$(.+?)\$\$", re.S)
_INLINE_MATH = re.compile(r"\$([^$\n]+?)\$")
_MATH_SPAN = re.compile(r"\$\$.+?\$\$|\$[^$\n]+?\$", re.S)
_HIDDEN = re.compile(r"\x00(\d+)\x00")
# A `$...$` without one of these is not math, for example `cirolar ($), ... ($)`.
_MATH_SIGN = re.compile(r"[\\^_{}=<>]")
_HEADING = re.compile(r"^#{1,6}[ \t]+", re.M)
_LIST_ITEM = re.compile(r"^[ \t]*[*-][ \t]+", re.M)
_BOLD = re.compile(r"\*\*(.+?)\*\*")
# pylatexenc gives `90^∘` for `90^{\circ}` and drops the hat of `\widehat{A}`.
_DEGREE = re.compile(r"\^\s*\{?\s*\\circ\s*\}?")
_HAT = re.compile(r"\\(?:wide)?hat\s*\{\s*([^{}\s])\s*\}")
# pylatexenc writes `m ·a` and `x^2`: put the space back and use small digits.
_OPERATOR = re.compile(r"\s*([=<>·×÷≤≥≠±⊥∥→])\s*")
_POWER = re.compile(r"\^([0-9]+)")
_INDEX = re.compile(r"_([0-9]+)")
_SUPERSCRIPT = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_SUBSCRIPT = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
_LATEX = LatexNodes2Text()


def _math(latex: str) -> str:
    """One formula as readable text. A formula that pylatexenc cannot read keeps its LaTeX."""
    prepared = _HAT.sub(lambda m: m.group(1) + "\u0302", _DEGREE.sub("°", latex))
    try:
        text = _LATEX.latex_to_text(prepared)
    except Exception:  # pylatexenc has no common error class; keep the text of the formula.
        return latex.strip()
    text = _OPERATOR.sub(r" \1 ", text)
    text = _POWER.sub(lambda m: m.group(1).translate(_SUPERSCRIPT), text)
    text = _INDEX.sub(lambda m: m.group(1).translate(_SUBSCRIPT), text)
    return unicodedata.normalize("NFC", text.strip())


def _inline(match: re.Match[str]) -> str:
    content = match.group(1)
    return _math(content) if _MATH_SIGN.search(content) else match.group(0)


def _table(match: re.Match[str]) -> str:
    rows = []
    for row in _ROW.findall(match.group(0)):
        cells = [_TAG.sub("", cell).strip() for cell in _CELL.findall(row)]
        rows.append(" | ".join(cells))
    return "\n".join(rows)


def to_plain_text(text: str) -> str:
    """The `dots-ocr` text as plain text for a passage (section 5.5): LaTeX as readable text,
    HTML tables as one line for each row, no Markdown marks. It does not clean the text."""
    # The `<` and `>` of a formula are not HTML: `$a<b$ ve $b>c$` has no `<b ... >` tag.
    spans: list[str] = []

    def hide(match: re.Match[str]) -> str:
        spans.append(match.group(0))
        return f"\x00{len(spans) - 1}\x00"

    text = _MATH_SPAN.sub(hide, text)
    text = _TABLE.sub(_table, text)
    text = html.unescape(_TAG.sub("", _LINE_BREAK.sub("\n", text)))
    text = _HIDDEN.sub(lambda m: spans[int(m.group(1))], text)
    text = _DISPLAY_MATH.sub(lambda m: _math(m.group(1)), text)
    text = _INLINE_MATH.sub(_inline, text)
    text = _HEADING.sub("", text)
    text = _LIST_ITEM.sub("", text)
    return _BOLD.sub(r"\1", text)


def _math_share(text: str) -> float:
    chars = [char for char in text if not char.isspace()]
    if not chars:
        return 0.0
    return sum(unicodedata.category(char) == "Sm" for char in chars) / len(chars)


def select_pages(pages: list[tuple[int, str]], skipped: list[int]) -> list[int]:
    """The page numbers (from 1, ascending) that go to OCR (section 5.2).

    `pages` is the cleaned pypdf text of each read page, `skipped` the pages that pypdf could
    not read. A page with no text or with only a glyph name (`/i.loclTRK`) does not go.
    """
    selected = set(skipped)
    for number, text in pages:
        if _math_share(text) >= MATH_SHARE or _SYMBOL_FONT_RUN.search(text):
            selected.add(number)
    return sorted(selected)


def merge_pages(pages: list[tuple[int, str]], ocr_text: dict[int, str]) -> list[tuple[int, str]]:
    """The pypdf pages with the OCR text where it exists, and the skipped pages that OCR read,
    in the order of the pages (section 5.1)."""
    merged = dict(pages)
    merged.update(ocr_text)
    return sorted(merged.items())


# ---------------------------------------- the client (sections 5.3, 5.4, 5.6)

MODEL = "dots-ocr"
# Section 5.3. One page takes 10-20 s on EVREN (test of 21.12.2026, Fizik 10).
REQUEST_TIMEOUT_SECONDS = 30.0
RETRY_PAUSE_SECONDS = 1.0
# The embeddings and the save need this time after OCR. No request starts later.
EMBEDDING_RESERVE_SECONDS = 40.0
# A shorter request cannot finish a page.
MIN_REQUEST_SECONDS = 5.0
# EVREN refuses these requests. A new attempt gets the same answer.
NO_RETRY = {400, 401, 403, 404, 422}

log = logging.getLogger(__name__)
# pylatexenc logs the parse errors of a formula at INFO, with parts of the formula. The log
# never has the text of a page (section 5.6).
logging.getLogger("pylatexenc").setLevel(logging.WARNING)

# One semaphore for each event loop (each test runs its own loop), as in embedding.py.
_semaphores: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = (
    weakref.WeakKeyDictionary()
)


def _semaphore() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    if loop not in _semaphores:
        _semaphores[loop] = asyncio.Semaphore(_concurrency())
    return _semaphores[loop]


def _concurrency() -> int:
    """OCR requests at the same time in this worker process. 0 turns OCR off."""
    return int(os.environ.get("OCR_CONCURRENCY", "4"))


def request_timeout(seconds_left: float | None) -> float | None:
    """The time-out of the next request, or None when no request can start (section 5.3)."""
    if seconds_left is None:
        return REQUEST_TIMEOUT_SECONDS
    timeout = min(REQUEST_TIMEOUT_SECONDS, seconds_left - EMBEDDING_RESERVE_SECONDS)
    return timeout if timeout >= MIN_REQUEST_SECONDS else None


def _seconds_left(deadline: datetime | None) -> float | None:
    if deadline is None:
        return None
    return (deadline - datetime.now(UTC)).total_seconds()


def _open(data: bytes) -> PdfReader | None:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            reader.decrypt("")
        return reader
    except Exception as error:  # pypdf has no common error class.
        log.warning("The PDF cannot be opened for OCR: %s", type(error).__name__)
        return None


def _copy(reader: PdfReader, lock: threading.Lock, number: int) -> bytes:
    """One page as its own PDF (section 5.4). pypdf reads the shared file, so one at a time."""
    with lock:
        writer = PdfWriter()
        writer.add_page(reader.pages[number - 1])
        buffer = io.BytesIO()
        writer.write(buffer)
        return buffer.getvalue()


async def _page(
    client: httpx.AsyncClient,
    number: int,
    book: tuple[PdfReader, threading.Lock],
    deadline: datetime | None,
    fallbacks: Counter[str],
) -> str | None:
    """The plain text of one page, or None: then the page keeps its pypdf text.

    The page PDF is built only when its request can start, so a page that never starts costs
    no time and no memory.
    """
    reason = "no_time"
    pdf: bytes | None = None
    try:
        async with _semaphore():
            for attempt in range(2):
                if attempt:
                    await asyncio.sleep(RETRY_PAUSE_SECONDS)
                timeout = request_timeout(_seconds_left(deadline))
                if timeout is None:
                    reason = "no_time"
                    break
                if pdf is None:
                    try:
                        pdf = await asyncio.to_thread(_copy, *book, number)
                    except Exception as error:  # pypdf has no common error class.
                        log.warning(
                            "Page %d cannot be copied for OCR: %s", number, type(error).__name__
                        )
                        reason = "not_copied"
                        break
                try:
                    response = await client.post(
                        "/ocr",
                        data={"model": MODEL},
                        files={"file": (f"page-{number}.pdf", pdf, "application/pdf")},
                        timeout=timeout,
                    )
                except httpx.TimeoutException:
                    reason = "timeout"
                    if timeout < REQUEST_TIMEOUT_SECONDS:
                        break  # The deadline cut the request short: no time for a new one.
                    continue
                except httpx.TransportError:
                    reason = "connection"
                    continue
                status = response.status_code
                if status in NO_RETRY:
                    log.error(
                        "EVREN refused the OCR request of page %d with status %d.", number, status
                    )
                    reason = "refused"
                    break
                if status == 429 or status >= 500:
                    reason = f"status_{status}"
                    continue
                if status != 200:
                    log.warning(
                        "EVREN answered the OCR request of page %d with status %d.", number, status
                    )
                    reason = f"status_{status}"
                    break
                try:
                    text = response.json()["text"]
                    if not isinstance(text, str):
                        raise TypeError
                except (ValueError, KeyError, TypeError):
                    reason = "invalid_answer"
                    continue
                plain = clean_text(to_plain_text(text))
                if any(char.isalnum() for char in plain):
                    return plain
                reason = "empty"
                break
    except Exception as error:  # OCR never fails the job (section 5.3).
        log.warning("The OCR of page %d failed: %s", number, type(error).__name__)
        reason = "error"
    fallbacks[reason] += 1
    return None


async def read_pages(data: bytes, numbers: list[int], deadline: datetime | None) -> dict[int, str]:
    """The cleaned plain text of the pages that OCR read. The other pages keep their pypdf text.

    The pages start in the order of `numbers`, so the first pages get OCR when time is short.
    """
    if not numbers:
        return {}
    key = os.environ.get("EVREN_API_KEY")
    if _concurrency() <= 0 or not key:
        log.info("OCR is off: %d selected pages keep the pypdf text.", len(numbers))
        return {}
    start = time.monotonic()
    fallbacks: Counter[str] = Counter()
    reader = None
    if request_timeout(_seconds_left(deadline)) is None:
        fallbacks["no_time"] = len(numbers)
    else:
        reader = await asyncio.to_thread(_open, data)
        if reader is None:
            fallbacks["not_copied"] = len(numbers)
    if reader is None:
        log.info("OCR: %d pages selected, 0 read, fallbacks %s.", len(numbers), dict(fallbacks))
        return {}
    book = (reader, threading.Lock())
    base_url = os.environ.get("EVREN_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    headers = {"Authorization": f"Bearer {key}"}
    async with httpx.AsyncClient(base_url=base_url, headers=headers) as client:
        texts = await asyncio.gather(
            *(_page(client, number, book, deadline, fallbacks) for number in numbers)
        )
    result = {number: text for number, text in zip(numbers, texts, strict=True) if text is not None}
    log.info(
        "OCR: %d pages selected, %d read, fallbacks %s, %.1f s.",
        len(numbers),
        len(result),
        dict(sorted(fallbacks.items())),
        time.monotonic() - start,
    )
    return result

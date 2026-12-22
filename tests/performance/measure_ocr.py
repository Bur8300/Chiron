"""Measure the OCR of the formula pages of real PDFs with the real EVREN `dots-ocr` (WBS-4.3, #188).

Not a pytest test: it sends real requests and costs EVREN tokens (about 3,000 for one OCR page,
docs/design/ocr.md section 3.4). Run it by hand from `backend/`, with EVREN_API_KEY in the
environment (it is not in the repository):

    uv run python ../tests/performance/measure_ocr.py ../example_books/kitap.pdf ...
    uv run python ../tests/performance/measure_ocr.py --deadline-seconds 120 --show 2 kitap.pdf
    uv run python ../tests/performance/measure_ocr.py --pages 1-120 kitap.pdf
    uv run python ../tests/performance/measure_ocr.py --select-only kitap.pdf

It does the steps of the `source_processing` job with the same deadline: parse, select the
pages, OCR, merge, make the passages and embed. It prints the time of each step and the time
that was left at the end. `--show N` prints the start of the OCR text of N pages.
`--pages A-B` uses only these pages, as one unit of a book that is larger than the upload
limit. `--select-only` counts the selected pages and sends no request.
Outside the peak hours of EVREN (Monday to Friday, 09:00 to 18:00) the price is lower.
"""

import argparse
import asyncio
import io
import logging
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pypdf import PdfReader, PdfWriter

# The script is outside `backend/`, so Python does not find the `app` package by itself.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from app.ai.rag.embedding import embed_texts  # noqa: E402
from app.ai.rag.ocr import merge_pages, read_pages, select_pages  # noqa: E402
from app.ai.rag.passages import make_passages  # noqa: E402
from app.ai.rag.pdf import parse_pdf  # noqa: E402
from app.db.models import MAX_SOURCE_BYTES  # noqa: E402


def cut(data: bytes, pages: str) -> bytes:
    first, last = (int(n) for n in pages.split("-"))
    reader, writer = PdfReader(io.BytesIO(data)), PdfWriter()
    for page in reader.pages[first - 1 : last]:
        writer.add_page(page)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


async def measure(path: Path, args: argparse.Namespace) -> None:
    data = path.read_bytes() if not args.pages else cut(path.read_bytes(), args.pages)
    name = path.name if not args.pages else f"{path.name} pages {args.pages}"
    if len(data) > MAX_SOURCE_BYTES:
        print(f"{name}: {len(data)} bytes, larger than {MAX_SOURCE_BYTES}, skipped")
        return
    start = time.monotonic()
    deadline = datetime.now(UTC) + timedelta(seconds=args.deadline_seconds)
    parsed = await asyncio.to_thread(parse_pdf, data, None if args.select_only else deadline)
    selected = select_pages(parsed.pages, parsed.skipped_pages)
    if args.select_only:
        share = 100 * len(selected) / parsed.page_count
        print(f"{name}: {parsed.page_count} pages, {len(selected)} selected ({share:.0f}%)")
        return
    parsed_at = time.monotonic()
    ocr_text = await read_pages(data, selected, deadline)
    ocr_at = time.monotonic()
    passages = make_passages(merge_pages(parsed.pages, ocr_text))
    await embed_texts([passage.text for passage in passages], deadline)
    done = time.monotonic()
    left = (deadline - datetime.now(UTC)).total_seconds()
    share = 100 * len(selected) / parsed.page_count
    print(
        f"{name}: {parsed.page_count} pages, {len(selected)} selected ({share:.0f}%), "
        f"{len(ocr_text)} read by OCR, {len(passages)} passages\n"
        f"  parse {parsed_at - start:.1f} s, OCR {ocr_at - parsed_at:.1f} s, "
        f"embed {done - ocr_at:.1f} s, total {done - start:.1f} s, {left:.1f} s left"
    )
    pypdf = dict(parsed.pages)
    for number in sorted(ocr_text)[: args.show]:
        print(f"  --- page {number}, pypdf:\n{pypdf.get(number, '(skipped)')[:300]}")
        print(f"  --- page {number}, OCR:\n{ocr_text[number][:300]}")


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("paths", nargs="+", type=Path)
    parser.add_argument("--deadline-seconds", type=float, default=120.0)
    parser.add_argument("--show", type=int, default=0)
    parser.add_argument("--pages", help="A-B: use only these pages")
    parser.add_argument("--select-only", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="  log: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    for path in args.paths:
        await measure(path, args)


if __name__ == "__main__":
    asyncio.run(main())

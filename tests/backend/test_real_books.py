"""Parsing of real MEB books (WBS-4.3, sources.md section 8). Local only.

Set CHIRON_BOOKS_DIR to a folder of PDF books (for example `example_books/`, which git ignores).
The books have a copyright, so they are never in the repository, and CI skips this test.
The embeddings are not part of this test. `tests/performance/measure_embedding.py` measures
them with a real EVREN key.
"""

import os
import time
from pathlib import Path

import pytest

from app.ai.rag.passages import MAX_TOKENS, count_tokens, make_passages
from app.ai.rag.pdf import parse_pdf
from app.ai.rag.toc import find_toc
from app.db.models import MAX_SOURCE_BYTES

# Half of the 2-minute job limit (NFR-18). The slowest book took 14 s (sources.md section 9).
PARSE_LIMIT_SECONDS = 60

BOOKS_DIR = os.environ.get("CHIRON_BOOKS_DIR")
BOOKS = (
    sorted(
        path for path in Path(BOOKS_DIR).rglob("*.pdf") if path.stat().st_size <= MAX_SOURCE_BYTES
    )
    if BOOKS_DIR
    else []
)

pytestmark = pytest.mark.skipif(
    not BOOKS_DIR, reason="CHIRON_BOOKS_DIR is not set. The real books are only on local machines."
)


@pytest.mark.parametrize("path", BOOKS or [None], ids=lambda path: path.name if path else "none")
def test_book_is_parsed_in_time(path):
    if path is None:
        pytest.fail(f"No PDF of at most {MAX_SOURCE_BYTES} bytes in {BOOKS_DIR}.")
    start = time.monotonic()
    parsed = parse_pdf(path.read_bytes(), None)
    passages = make_passages(parsed.pages)
    find_toc(parsed)
    assert time.monotonic() - start < PARSE_LIMIT_SECONDS
    assert passages
    assert all(count_tokens(passage.text) <= MAX_TOKENS for passage in passages)

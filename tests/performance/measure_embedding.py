"""Measure the processing time of real PDFs with the real EVREN embeddings (WBS-4.3).

Not a pytest test: it sends real requests and costs EVREN tokens. Run it by hand from
`backend/`, with EVREN_API_KEY in the environment (it is not in the repository):

    uv run python ../tests/performance/measure_embedding.py ../example_books/mantik.pdf ...

It prints the parse time, the embedding time and the number of passages of each file.
Outside the peak hours of EVREN (Monday to Friday, 09:00 to 18:00) the price is lower.
"""

import asyncio
import sys
import time
from pathlib import Path

# The script is outside `backend/`, so Python does not find the `app` package by itself.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from app.ai.rag.embedding import embed_texts  # noqa: E402
from app.ai.rag.passages import make_passages  # noqa: E402
from app.ai.rag.pdf import parse_pdf  # noqa: E402
from app.ai.rag.toc import find_toc  # noqa: E402
from app.db.models import MAX_SOURCE_BYTES  # noqa: E402


async def measure(path: Path) -> None:
    if path.stat().st_size > MAX_SOURCE_BYTES:
        print(f"{path.name}: larger than {MAX_SOURCE_BYTES} bytes, skipped")
        return
    start = time.monotonic()
    parsed = parse_pdf(path.read_bytes(), None)
    passages = make_passages(parsed.pages)
    toc = find_toc(parsed)
    parsed_at = time.monotonic()
    await embed_texts([passage.text for passage in passages], None)
    done = time.monotonic()
    print(
        f"{path.name}: {parsed.page_count} pages, {len(passages)} passages, "
        f"{len(toc)} contents entries, parse {parsed_at - start:.1f} s, "
        f"embed {done - parsed_at:.1f} s, total {done - start:.1f} s"
    )


async def main(paths: list[str]) -> None:
    for path in paths:
        await measure(Path(path))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    asyncio.run(main(sys.argv[1:]))

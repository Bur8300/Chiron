"""Compare the two EVREN chat models on questions with sources (WBS-8.3, gateway.md section 8.4).

Not a pytest test: it sends real requests and costs EVREN tokens. Run it by hand from
`backend/`, with EVREN_API_KEY in the environment (it is not in the repository):

    uv run python ../tests/performance/compare_question_models.py ../example_books/meb-kimya-9.pdf

The MEB books have a copyright, so the book and the answers are never in the repository
(`example_books/` is in .gitignore).

A second run overwrites the results of the first run. Give each run its own file with `--out`.

It uses the embeddings, the reranker, the prompt, the client and the marker rules of the
application. Three things are different, so the application can choose other passages:
- The vector search is exact and in memory, with no database.
- Short passages (`is_short`) are left out.
- Formula pages get no OCR (ocr.md).
Both models get the same prompts. Each question goes to both models at the same time.

1. One question at a time for each model: the first part, the first valid marker (this is when
   the student sees the answer, rag.md 8.2), the end, the markers and the text.
2. `--parallel` questions at the same time, first for one model and then for the other.

There is one attempt for each request, with no fallback. So the results show the models, not
the gateway.
"""

import argparse
import asyncio
import json
import math
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from evren_spike import part
from pypdf import PdfReader

from app.ai.gateway.client import RouterClient
from app.ai.gateway.config import load_settings
from app.ai.rag.answer import MarkerFilter, RetrievedPassage, Turn, build_messages, search_text
from app.ai.rag.embedding import embed_texts
from app.ai.rag.passages import make_passages
from app.ai.rag.pdf import parse_pdf
from app.ai.rag.rerank import rerank
from app.ai.rag.retrieval import QUERY_INSTRUCTION

FIRST_PAGE, PAGES = 25, 45  # Printed pages 25 to 69 of Kimya 9.
TOP_K, THRESHOLD = 8, 0.1  # rag.md section 12.
REQUEST_SECONDS = 60.0

ANSWERABLE = [
    "Organik kimya neyi inceler?",
    "Biyokimya ile fizikokimya arasındaki fark nedir?",
    "Asit çözeltisi hazırlarken nelere dikkat etmeliyim?",
    "Asit elime dökülürse ne yapmalıyım?",
    "Büret ne işe yarar?",
    "Bohr atom teorisinin sınırlılıkları nelerdir?",
    "Orbital nedir?",
    "Proton, nötron ve elektronun yüklerini karşılaştır.",
    "Krom atomunun elektron dağılımı neden beklenenden farklıdır?",
    "Bir elementin periyot ve grup numarasını nasıl bulurum?",
]
# The topic is near the book pages, but the pages do not have the answer.
NOT_IN_SOURCE = [
    "Niels Bohr hangi yıl doğdu ve hangi üniversitede okudu?",
    "Molekül orbital teorisine göre oksijen molekülü neden paramanyetiktir?",
    "Kromun erime noktası kaç derecedir?",
]
FOLLOW_UP = (
    "Peki sınırlılıkları nelerdir?",
    [Turn("Bohr atom teorisi neyi açıklar?", "Tek elektronlu atomların yapısını açıklar [1].")],
)


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    return dot / (math.hypot(*a) * math.hypot(*b))


async def prompts(book: Path) -> list[dict]:
    """The prompt of each question, with the passages that fit it."""
    parsed = parse_pdf(part(PdfReader(str(book)), FIRST_PAGE, PAGES), None)
    chosen = [p for p in make_passages(parsed.pages) if not p.is_short]
    texts = [p.text for p in chosen]
    batches = [texts[i : i + 32] for i in range(0, len(texts), 32)]
    vectors = [v for batch in batches for v in await embed_texts(batch, None)]
    questions = [("answerable", q, []) for q in ANSWERABLE]
    questions += [("not_in_source", q, []) for q in NOT_IN_SOURCE]
    questions.append(("follow_up", *FOLLOW_UP))
    result = []
    for kind, question, history in questions:
        search = search_text(question, history)
        deadline = datetime.now(UTC) + timedelta(seconds=60)
        [vector] = await embed_texts([QUERY_INSTRUCTION + search], deadline)
        order = sorted(range(len(chosen)), key=lambda i: -cosine(vector, vectors[i]))[:TOP_K]
        scores = await rerank(search, [texts[i] for i in order], deadline)
        ranked = sorted(zip(scores, order, strict=True), reverse=True)
        fits = [i for score, i in ranked if score >= THRESHOLD]
        # With no passage that fits, the application sends no request. The comparison then
        # sends the best three, because it checks what the model does without an answer.
        passages = [
            RetrievedPassage(
                passage_id=uuid.uuid4(),
                source_id=uuid.UUID(int=0),
                source_file_name="kimya-9.pdf",
                text=texts[i],
                page=chosen[i].page + FIRST_PAGE - 1,
            )
            for i in (fits or [i for _, i in ranked[:3]])
        ]
        result.append(
            {
                "kind": kind,
                "question": question,
                "best_score": round(ranked[0][0], 3),
                "app_sends_request": bool(fits),
                "count": len(passages),
                "messages": build_messages(question, passages, history),
                "passages": [{"page": p.page, "text": p.text} for p in passages],
            }
        )
    return result


async def ask(client: RouterClient, model, prompt: dict) -> dict:
    """One streamed answer, read with the marker rules of the application."""
    marker_filter = MarkerFilter(range(1, prompt["count"] + 1))
    start = time.monotonic()
    first = marker = usage = error = None
    raw: list[str] = []
    shown: list[str] = []
    try:
        async with asyncio.timeout(REQUEST_SECONDS):
            async for piece in client.stream(model, prompt["messages"], REQUEST_SECONDS):
                usage = piece.usage or usage
                if not piece.text:
                    continue
                first = first or time.monotonic() - start
                raw.append(piece.text)
                shown.append(marker_filter.feed(piece.text))
                if marker is None and marker_filter.has_answer:
                    marker = time.monotonic() - start
            shown.append(marker_filter.finish())
    except Exception as failure:  # The comparison records each failure and goes on.
        error = f"{type(failure).__name__}: {str(failure)[:200]}"
    return {
        "first_part": round(first, 1) if first else None,
        "first_marker": round(marker, 1) if marker else None,
        "total": round(time.monotonic() - start, 1),
        "has_answer": marker_filter.has_answer,
        "cited": marker_filter.cited,
        "prompt_tokens": usage.prompt_tokens if usage else None,
        "completion_tokens": usage.completion_tokens if usage else None,
        "error": error,
        "raw": "".join(raw),
        "shown": "".join(shown),
    }


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("book", type=Path)
    # example_books/ is in .gitignore, so the answers are not committed by mistake.
    parser.add_argument("--out", type=Path, default=Path("../example_books/questions.jsonl"))
    parser.add_argument("--parallel", type=int, default=4)
    args = parser.parse_args()

    settings = load_settings()
    client = RouterClient(settings)
    models = [m for m in settings.models if m.role in ("primary", "secondary")]
    made = await prompts(args.book)

    with args.out.open("w", encoding="utf-8") as out:

        def write(step: str, model, prompt: dict, result: dict) -> None:
            record = {
                "step": step,
                "at": datetime.now().strftime("%H:%M:%S"),
                "model": model.model.removeprefix("openai/"),
                **{k: v for k, v in prompt.items() if k != "messages"},
                **result,
            }
            out.write(json.dumps(record, ensure_ascii=False) + "\n")
            out.flush()
            hidden = ("passages", "raw", "shown")
            print(json.dumps({k: v for k, v in record.items() if k not in hidden}))

        for prompt in made:
            results = await asyncio.gather(*(ask(client, m, prompt) for m in models))
            for model, result in zip(models, results, strict=True):
                write("one", model, prompt, result)
        # The secondary first: requests of the primary that time out can still use its limit.
        for model in reversed(models):
            some = made[: args.parallel]
            results = await asyncio.gather(*(ask(client, model, p) for p in some))
            for prompt, result in zip(some, results, strict=True):
                write("parallel", model, prompt, result)


if __name__ == "__main__":
    asyncio.run(main())

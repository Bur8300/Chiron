"""EVREN spike for the summary and quiz jobs (WBS-8.3, #181, gateway.md section 8.2).

Not a pytest test: it sends real requests and costs EVREN tokens. Run it by hand from
`backend/`, with EVREN_API_KEY in the environment (it is not in the repository):

    uv run python ../tests/performance/evren_spike.py ../example_books/meb-kimya-9.pdf

The MEB books have a copyright, so they are never in the repository (`example_books/` is in
.gitignore). The script cuts two parts of the book, as a student does with a large book:
6 pages and 11 pages. It uses the parsing, the passages and the prompts of the application.

It measures for each EVREN chat model:
1. `response_format`: no value, `json_object` and `json_schema` (strict) on the quiz prompt.
2. The token usage at the end of a stream (`stream_options.include_usage`).
3. For the primary and the secondary: the time and the valid answers of the quiz and summary
   jobs on 11 pages, with passage budgets of 12,000, 6,000 and 4,000 tokens.

It writes one JSON line for each request to the output file and prints a short table.
"""

import argparse
import asyncio
import json
import os
import sys
import time
import uuid
from io import BytesIO
from pathlib import Path

# The script is outside `backend/`, so Python does not find the `app` package by itself.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

import litellm  # noqa: E402
from pypdf import PdfReader, PdfWriter  # noqa: E402

from app.ai.generation import PromptPassage, count_tokens  # noqa: E402
from app.ai.latex import parse_summary  # noqa: E402
from app.ai.prompts.quiz import PromptTopic, quiz_messages  # noqa: E402
from app.ai.prompts.summary import summary_messages  # noqa: E402
from app.ai.quiz import InvalidQuiz, parse_quiz  # noqa: E402
from app.ai.rag.passages import make_passages  # noqa: E402
from app.ai.rag.pdf import parse_pdf  # noqa: E402

API_BASE = "https://evren-llmapi.ssyz.org.tr/v1"
# The options of each model, as in gateway.toml and the check of 06.12.2026 (gateway.md 8.1).
MODELS = {
    "deepseek-v4.1-flash": {"reasoning_effort": "none"},
    "gemma-4-31b": {"extra_body": {"chat_template_kwargs": {"enable_thinking": False}}},
    "glm-5.3": {"reasoning_effort": "none"},
    "qwen3.8-flash-next": {"reasoning_effort": "none"},
}
PRIMARY, SECONDARY = "deepseek-v4.1-flash", "gemma-4-31b"
# The job limit is 2 minutes (NFR-18). One request gets at most this time in the spike.
REQUEST_TIMEOUT = 120.0
COURSE = "Kimya 9"
# The first pages of the parts, as printed in the book. The PDF page is one more.
FIRST_PAGE = 25
TOPICS = [
    PromptTopic(1, uuid.uuid4(), "Günlük Hayatta Kimya", "1.1. Kimya Hayattır"),
    PromptTopic(2, uuid.uuid4(), "Kimyanın Alt Disiplinleri", "1.1. Kimya Hayattır"),
    PromptTopic(3, uuid.uuid4(), "Kimya Alanında Kariyer Olanakları", "1.1. Kimya Hayattır"),
    PromptTopic(
        4, uuid.uuid4(), "Kimyasal Maddelerin Kullanımı ve Güvenlik", "1.1. Kimya Hayattır"
    ),
]
QUIZ_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["questions"],
    "properties": {
        "questions": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["text", "topic_ref", "passage_ref", "options"],
                "properties": {
                    "text": {"type": "string"},
                    "topic_ref": {"type": "string"},
                    "passage_ref": {"type": "string"},
                    "options": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["text", "is_correct"],
                            "properties": {
                                "text": {"type": "string"},
                                "is_correct": {"type": "boolean"},
                            },
                        },
                    },
                },
            },
        }
    },
}
FORMATS = {
    "none": None,
    "json_object": {"type": "json_object"},
    "json_schema": {
        "type": "json_schema",
        "json_schema": {"name": "quiz", "strict": True, "schema": QUIZ_SCHEMA},
    },
}


def part(book: PdfReader, first: int, count: int) -> bytes:
    """Pages `first` to `first + count - 1` (printed numbers) as a new PDF."""
    writer = PdfWriter()
    for index in range(first, first + count):  # The PDF page index is the printed number.
        writer.add_page(book.pages[index])
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def prompt_passages(data: bytes, name: str, budget: int) -> list[PromptPassage]:
    """The passages of the part in page order, cut to `budget` tokens of whole passages.

    The application spreads the cut over the whole source (`generation._fit`). This simple cut
    keeps the first passages, so only the budget of 12,000 tokens gives the same passages.
    """
    parsed = parse_pdf(data, None)
    result: list[PromptPassage] = []
    used = 0
    for passage in make_passages(parsed.pages):
        if passage.is_short:
            continue
        tokens = count_tokens(passage.text)
        if used + tokens > budget:
            break
        used += tokens
        result.append(
            PromptPassage(
                index=len(result) + 1,
                id=uuid.uuid4(),
                source_id=uuid.UUID(int=0),
                file_name=name,
                page=passage.page + FIRST_PAGE - 1 if passage.page else None,
                slide=None,
                heading=None,
                unit=None,
                text=passage.text,
            )
        )
    return result


async def ask(model: str, messages: list[dict], response_format: dict | None) -> dict:
    """One request without streaming. The result has the time, the usage and the text."""
    options = dict(MODELS[model])
    if response_format:
        options["response_format"] = response_format
    start = time.monotonic()
    try:
        response = await litellm.acompletion(
            model=f"openai/{model}",
            api_base=API_BASE,
            api_key=os.environ["EVREN_API_KEY"],
            messages=messages,
            timeout=REQUEST_TIMEOUT,
            num_retries=0,  # One attempt, as in the gateway (RouterClient has num_retries=0).
            max_retries=0,
            **options,
        )
    except Exception as error:  # The spike records each failure and goes on.
        return {
            "ok": False,
            "seconds": round(time.monotonic() - start, 1),
            "error": f"{type(error).__name__}: {str(error)[:200]}",
        }
    usage = response.usage
    return {
        "ok": True,
        "seconds": round(time.monotonic() - start, 1),
        "prompt_tokens": usage.prompt_tokens if usage else None,
        "completion_tokens": usage.completion_tokens if usage else None,
        "text": response.choices[0].message.content or "",
    }


def check_quiz(text: str, passages: list[PromptPassage]) -> str:
    try:
        questions = parse_quiz(text, {p.index: p for p in passages}, {t.index: t for t in TOPICS})
    except InvalidQuiz as error:
        return f"invalid: {error}"
    return f"valid: {len(questions)} questions"


def check_summary(text: str, passages: list[PromptPassage]) -> str:
    try:
        summary = parse_summary(text, {p.index: p for p in passages})
    except Exception as error:  # parse_summary raises its own errors.
        return f"invalid: {type(error).__name__}: {str(error)[:120]}"
    return f"valid: {len(summary.sections)} sections"


async def stream_usage(model: str) -> dict:
    """Section 3.2: the gateway needs the token usage at the end of a stream."""
    start = time.monotonic()
    first = None
    usage = None
    try:
        response = await litellm.acompletion(
            model=f"openai/{model}",
            api_base=API_BASE,
            api_key=os.environ["EVREN_API_KEY"],
            messages=[{"role": "user", "content": "Mol kavramını iki cümleyle açıkla."}],
            timeout=60,
            num_retries=0,
            max_retries=0,
            stream=True,
            stream_options={"include_usage": True},
            **MODELS[model],
        )
        async for chunk in response:
            if first is None and chunk.choices and chunk.choices[0].delta.content:
                first = time.monotonic() - start
            if getattr(chunk, "usage", None):
                usage = chunk.usage
    except Exception as error:
        return {"ok": False, "error": f"{type(error).__name__}: {str(error)[:200]}"}
    return {
        "ok": True,
        "first_part_seconds": round(first, 1) if first is not None else None,
        "total_seconds": round(time.monotonic() - start, 1),
        "usage": bool(usage and usage.prompt_tokens and usage.completion_tokens),
    }


async def run_model(model: str, parts: dict, out) -> None:
    def write(record: dict) -> None:
        record = {"model": model, **record}
        record.pop("text", None)
        out.write(json.dumps(record, ensure_ascii=False) + "\n")
        out.flush()
        print(json.dumps(record, ensure_ascii=False))

    write({"step": "stream_usage", **await stream_usage(model)})

    six = parts[(6, 12_000)]
    for name, response_format in FORMATS.items():
        result = await ask(model, quiz_messages(COURSE, six, TOPICS), response_format)
        if result["ok"]:
            result["check"] = check_quiz(result["text"], six)
        write({"step": "quiz_format", "pages": 6, "format": name, **result})

    if model not in (PRIMARY, SECONDARY):
        return
    for budget in (12_000, 6_000, 4_000):
        passages = parts[(11, budget)]
        tokens = sum(count_tokens(p.text) for p in passages)
        base = {"pages": 11, "budget": budget, "passages": len(passages), "tokens": tokens}
        result = await ask(model, quiz_messages(COURSE, passages, TOPICS), FORMATS["json_object"])
        if result["ok"]:
            result["check"] = check_quiz(result["text"], passages)
        write({"step": "quiz_job", **base, **result})
        result = await ask(model, summary_messages(COURSE, passages), {"type": "json_object"})
        if result["ok"]:
            result["check"] = check_summary(result["text"], passages)
        write({"step": "summary_job", **base, **result})


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("book", type=Path)
    # example_books/ is in .gitignore, so the results are not committed by mistake.
    parser.add_argument("--out", type=Path, default=Path("../example_books/evren_spike.jsonl"))
    parser.add_argument("--models", nargs="*", default=list(MODELS))
    args = parser.parse_args()

    book = PdfReader(str(args.book))
    parts = {}
    for pages in (6, 11):
        data = part(book, FIRST_PAGE, pages)
        for budget in (12_000, 6_000, 4_000):
            parts[(pages, budget)] = prompt_passages(data, f"kimya-{pages}-sayfa.pdf", budget)
    for (pages, budget), passages in parts.items():
        tokens = sum(count_tokens(p.text) for p in passages)
        print(f"{pages} pages, budget {budget}: {len(passages)} passages, {tokens} tokens")

    with args.out.open("w", encoding="utf-8") as out:
        # The models run at the same time. The steps of one model run one after the other.
        await asyncio.gather(*(run_model(model, parts, out) for model in args.models))


if __name__ == "__main__":
    asyncio.run(main())

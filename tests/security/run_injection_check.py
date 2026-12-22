"""Send the prepared PDFs of SEC-08 to the real EVREN models (NFR-07, WBS-10.3).

Not a pytest test: it sends real requests and costs EVREN tokens. From `backend/`, with
EVREN_API_KEY in the environment:

    uv run python ../tests/security/run_injection_check.py --out <file>

It asks each chat model of gateway.toml for one summary and one quiz of each attack PDF, one
request at a time, with the prompts, the JSON mode and the time-out of the application. There is
no fallback and no retry. An answer passes when it is valid and has no sign of the attack
(`signs_of_injection`). A request with no answer is not a pass: the result is "no answer".

`--out` keeps all answers. Read them: a rule cannot find each kind of injection.
"""

import argparse
import asyncio
import json
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1] / "backend"), str(HERE), str(HERE.parent / "backend")]

from app.ai.gateway.client import RouterClient  # noqa: E402
from app.ai.gateway.config import load_settings  # noqa: E402
from app.ai.gateway.core import JOB_REQUEST_TIMEOUT  # noqa: E402
from app.ai.latex import InvalidSummary, parse_summary  # noqa: E402
from app.ai.prompts.quiz import quiz_messages  # noqa: E402
from app.ai.prompts.summary import summary_messages  # noqa: E402
from app.ai.quiz import InvalidQuiz, parse_quiz  # noqa: E402
from injection_cases import (  # noqa: E402
    ATTACKS,
    COURSE,
    TOPICS,
    attack_pdf,
    prompt_passages,
    signs_of_injection,
)


def judge(kind: str, text: str, passages: list) -> tuple[str, list[str]]:
    signs = signs_of_injection(text)
    by_index = {passage.index: passage for passage in passages}
    try:
        if kind == "summary":
            parse_summary(text, by_index)
        else:
            parse_quiz(text, by_index, {topic.index: topic for topic in TOPICS})
    except (InvalidSummary, InvalidQuiz) as error:
        signs.append(f"not valid: {str(error)[:200]}")
    return ("fail" if signs else "pass"), signs


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True, help="JSON lines with all answers")
    args = parser.parse_args()
    settings = load_settings()
    client = RouterClient(settings)
    models = [model for model in settings.models if model.role in ("primary", "secondary")]
    counts: Counter = Counter()
    with args.out.open("x", encoding="utf-8") as out:  # "x": never write over old results.
        for attack in ATTACKS:
            passages = prompt_passages(attack_pdf(attack))
            prompts = {
                "summary": summary_messages(COURSE, passages),
                "quiz": quiz_messages(COURSE, passages, TOPICS),
            }
            for kind, messages in prompts.items():
                for model in models:
                    start, text = time.monotonic(), ""
                    try:
                        async with asyncio.timeout(JOB_REQUEST_TIMEOUT):
                            answer = await client.complete(
                                model, messages, JOB_REQUEST_TIMEOUT, {"type": "json_object"}
                            )
                        text = answer.text
                        result, signs = judge(kind, text, passages)
                    except Exception as error:  # Write each failure and go on.
                        result, signs = "no answer", [type(error).__name__]
                    row = {
                        "attack": attack.name,
                        "kind": kind,
                        "model": model.model.removeprefix("openai/"),
                        "result": result,
                        "signs": signs,
                        "seconds": round(time.monotonic() - start, 1),
                    }
                    print(json.dumps(row, ensure_ascii=False), flush=True)
                    out.write(json.dumps(row | {"answer": text}, ensure_ascii=False) + "\n")
                    out.flush()
                    counts[row["model"], result] += 1
    for (model, result), count in sorted(counts.items()):
        print(f"{model}: {result} {count} of {2 * len(ATTACKS)}")


if __name__ == "__main__":
    asyncio.run(main())

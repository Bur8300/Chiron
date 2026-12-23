"""A fake EVREN for the end-to-end tests (WBS-10.5). No request leaves the machine.

It writes each answer from the passages in the prompt. So a test sees the text of its own PDF
only if the upload, the search, the prompt and the citations work together. It does not measure
the quality of the real models: the AI evaluation does that (docs/testing/ai-evaluation.md).

`tests/backend/fake_llm.py` has queued answers for the backend tests. Here, the application is in
other containers, so each answer comes from the request.
"""

import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from fake_llm import fake_embedding

# The same for each answer, so a test can calculate the token usage.
USAGE = {"prompt_tokens": 1000, "completion_tokens": 100, "total_tokens": 1100}


def words(text: str) -> set[str]:
    return set(re.findall(r"\w{3,}", text.casefold()))


def overlap(question: str, text: str) -> float:
    """The part of the question words that the text has: 0 to 1."""
    asked = words(question)
    return len(asked & words(text)) / len(asked) if asked else 0.0


def first_sentence(text: str) -> str:
    return " ".join(text.split()).split(".")[0]


def answer_question(prompt: str) -> str:
    passages = re.findall(r'<passage number="(\d+)"[^>]*>(.*?)</passage>', prompt, re.S)
    question = prompt.rsplit("Soru: ", 1)[1]
    number, text = max(passages, key=lambda passage: overlap(question, passage[1]))
    return f"{first_sentence(text)} [{number}]."


def write_summary(prompt: str) -> str:
    block = prompt.split("<source_passages>")[1]
    points = re.findall(r"\[P(\d+)\] \(.*\)\n(.+)", block)
    return json.dumps(
        {
            "title": "Uçtan uca test özeti",
            "overview": "Bu özet, yüklenen kaynağın parçalarından hazırlandı.",
            "sections": [
                {
                    "heading": "Kaynağın konuları",
                    "points": [f"{first_sentence(text)} [P{n}]." for n, text in points],
                    "key_terms": [],
                    "table": None,
                    "mistakes": [],
                }
            ],
            "review_questions": [],
        }
    )


def write_quiz(prompt: str) -> str:
    count = int(re.search(r"Target question count: (\d+)", prompt).group(1))
    options = [("Doğru şık", True), ("Yanlış şık A", False)]
    options += [("Yanlış şık B", False), ("Yanlış şık C", False)]
    return json.dumps(
        {
            "questions": [
                {
                    "text": f"Test sorusu {number}?",
                    "topic_ref": "T1",
                    "passage_ref": "P1",
                    # PR #233 needs each difficulty in a quiz. The parser before it ignores this.
                    "difficulty": ("easy", "medium", "hard")[number % 3],
                    "options": [{"text": text, "is_correct": ok} for text, ok in options],
                }
                for number in range(1, count + 1)
            ]
        }
    )


def write_steps(prompt: str) -> str:
    return json.dumps(
        {
            topic["topic_id"]: [
                {"kind": "review_topic", "text": f"Test modeli: {name} konusunu tekrar et."},
                {"kind": "practice_questions", "text": f"{name} için beş soru çöz."},
            ]
            for topic in json.loads(prompt)["weak_topics"]
            for name in [topic["topic_name"]]
        }
    )


def chat(body: dict) -> str:
    prompt = body["messages"][-1]["content"]
    if '<passage number="' in prompt:
        return answer_question(prompt)
    if "<course_topics>" in prompt:
        return write_quiz(prompt)
    if "<source_passages>" in prompt:
        return write_summary(prompt)
    if '"weak_topics"' in prompt:
        return write_steps(prompt)
    raise ValueError("unknown prompt")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # The health check of Docker Compose.
        self._json({"status": "ok"})

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        try:
            if self.path == "/v1/embeddings":
                self._embeddings(body)
            elif self.path == "/v1/rerank":
                scores = [overlap(body["query"], text) for text in body["documents"]]
                results = [{"index": i, "relevance_score": s} for i, s in enumerate(scores)]
                self._json({"results": results})
            elif self.path == "/v1/chat/completions":
                self._chat(body)
            else:
                self._json({"error": {"message": "unknown path"}}, 404)
        except (ValueError, KeyError, IndexError, AttributeError) as error:
            # The prompt has another form than this file expects. The log shows the cause.
            print(f"{self.path}: {error!r}", flush=True)
            self._json({"error": {"message": repr(error)}}, 400)

    def _embeddings(self, body: dict) -> None:
        data = [
            {"object": "embedding", "index": i, "embedding": fake_embedding(text)}
            for i, text in enumerate(body["input"])
        ]
        self._json({"object": "list", "data": data, "model": body["model"], "usage": USAGE})

    def _chat(self, body: dict) -> None:
        text = chat(body)
        base = {"id": "e2e", "created": 0, "model": body["model"]}
        if not body.get("stream"):
            message = {"role": "assistant", "content": text}
            choice = {"index": 0, "message": message, "finish_reason": "stop"}
            self._json(base | {"object": "chat.completion", "choices": [choice], "usage": USAGE})
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        chunk = base | {"object": "chat.completion.chunk"}
        # Small parts, so a citation marker can be in two parts, as with the real models.
        for start in range(0, len(text), 7):
            delta = {"role": "assistant", "content": text[start : start + 7]}
            choice = {"index": 0, "delta": delta, "finish_reason": None}
            self._event(chunk | {"choices": [choice]})
        self._event(chunk | {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]})
        self._event(chunk | {"choices": [], "usage": USAGE})
        self.wfile.write(b"data: [DONE]\n\n")

    def _event(self, data: dict) -> None:
        self.wfile.write(f"data: {json.dumps(data)}\n\n".encode())
        self.wfile.flush()

    def _json(self, data: dict, status: int = 200) -> None:
        raw = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args) -> None:
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()

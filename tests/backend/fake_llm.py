"""Fake OpenAI-compatible LLM provider for the backend tests (WBS-1.5).

EVREN has an OpenAI-compatible API (gateway design, section 3.1). This fake serves the same
endpoints on localhost, so the code under test sends real HTTP requests but no request leaves
the machine and no test costs money:

- POST /v1/chat/completions (with and without "stream": true)
- POST /v1/embeddings
- POST /v1/ocr (multipart `model` and `file`, as EVREN `dots-ocr`, ocr.md section 5.4)

The fake is a real HTTP server and not a mock of one HTTP library, because LiteLLM can use
httpx or aiohttp. Each request is recorded, so a test can check what the code sent.

A test queues the responses of a model with `FakeLLMProvider.reply`. Each request to the
model takes the next response from the queue. A response is one of:

- `Reply`: an answer. It can wait before the first part (`delay`) and it can break the
  stream after some parts (`break_after_parts`).
- `Failure`: an HTTP error, for example 429 with `Retry-After`, 5xx, 401, 403 or 400.
  It can also be a status 200 with a body that is not a valid answer.
- `Disconnect`: a connection error. The fake closes the connection with no response.

These cover the failures of the gateway design, section 4.1. The format of the EVREN error
for a used-up daily quota is not known yet (section 5.5). When WBS-8.3 finds it, write it as a
`Failure` with the same status and body.
"""

from __future__ import annotations

import base64
import email.parser
import email.policy
import hashlib
import json
import math
import re
import socket
import struct
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

# Size of the passage vectors: vector(1024) in the database (RAG design, section 6).
EMBEDDING_DIMENSIONS = 1024

# A closed port on this machine. A request to it fails with a connection error.
# conftest.py sends the requests without `api_base` here.
UNREACHABLE_API_BASE = "http://127.0.0.1:1/v1"

# The text of an OCR answer when the test queued none.
DEFAULT_OCR_TEXT = "Fake OCR text."

_WORD = re.compile(r"\w+", re.UNICODE)

# Errors when the client closed the connection first, for example after its time-out.
_CLIENT_GONE = (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)


def count_tokens(text: str) -> int:
    """Count the tokens of a text in the fake. One word is one token."""
    return len(_WORD.findall(text))


def fake_embedding(text: str, dimensions: int = EMBEDDING_DIMENSIONS) -> list[float]:
    """Make a deterministic unit vector from the words of a text.

    Each word adds +1 or -1 to one dimension (feature hashing). Texts that share words get a
    higher cosine similarity, so retrieval tests can rank passages without a real model.
    """
    vector = [0.0] * dimensions
    for word in _WORD.findall(text.casefold()):
        digest = hashlib.sha256(word.encode()).digest()
        index = int.from_bytes(digest[:4], "little") % dimensions
        vector[index] += 1.0 if digest[4] % 2 == 0 else -1.0
    norm = math.sqrt(sum(value * value for value in vector))
    if norm == 0:
        # A text with no words still needs a valid unit vector.
        vector[0] = 1.0
        return vector
    return [value / norm for value in vector]


@dataclass
class Reply:
    """One chat completion answer of the fake.

    - If a token count is None, the fake counts the words (see `count_tokens`).
    - `delay`: seconds before the first part of a stream, or before the full answer.
    - `break_after_parts`: only for a stream. Send this number of text parts, then cut the
      connection with no end of the stream.
    """

    text: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    finish_reason: str = "stop"
    delay: float = 0.0
    break_after_parts: int | None = None


@dataclass
class Failure:
    """One error response of the fake, in the error format of the OpenAI API.

    - `retry_after`: the value of the `Retry-After` header in seconds.
    - `body`: send this body instead of the OpenAI error object. Use it for an invalid
      answer (for example a status 200 with no `choices`) or for a provider-specific error.
    - `delay`: seconds before the response.
    """

    status: int
    message: str = "Fake provider error."
    type: str | None = None
    code: str | None = None
    retry_after: int | None = None
    body: dict[str, Any] | str | None = None
    delay: float = 0.0


@dataclass
class Disconnect:
    """The fake closes the connection before it sends any response: a connection error.

    - `delay`: seconds before the fake closes the connection.
    """

    delay: float = 0.0


Response = Reply | Failure | Disconnect


def rate_limited(retry_after: int | None = None) -> Failure:
    return Failure(429, "Rate limit reached.", "rate_limit_error", retry_after=retry_after)


def server_error(status: int = 500) -> Failure:
    return Failure(status, "The server had an error.", "server_error")


def invalid_api_key() -> Failure:
    return Failure(401, "Incorrect API key provided.", "invalid_request_error", "invalid_api_key")


def forbidden() -> Failure:
    return Failure(403, "You do not have access to this model.", "invalid_request_error")


def bad_request(message: str = "The prompt is too long.") -> Failure:
    return Failure(400, message, "invalid_request_error", "context_length_exceeded")


@dataclass
class RecordedRequest:
    """One HTTP request that the fake received."""

    path: str
    headers: dict[str, str]
    body: dict[str, Any]

    @property
    def model(self) -> str | None:
        return self.body.get("model")


class FakeLLMProvider:
    """An OpenAI-compatible provider on localhost.

    Use the `fake_llm` fixture in a test. The fixture resets the fake before and after each
    test.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._responses: dict[str, deque[Response]] = {}
        self._embeddings: dict[str, list[float]] = {}
        self._requests: list[RecordedRequest] = []
        # A reset stops the waits of `delay`, so a slow response does not outlive its test.
        self._cancel = threading.Event()
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(self))
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    # Life cycle

    def start(self) -> FakeLLMProvider:
        self._thread.start()
        return self

    def stop(self) -> None:
        self._cancel.set()
        self._server.shutdown()
        self._server.server_close()
        self._thread.join()

    def reset(self) -> None:
        with self._lock:
            self._cancel.set()
            self._cancel = threading.Event()
            self._responses.clear()
            self._embeddings.clear()
            self._requests.clear()

    # Setup in a test

    @property
    def base_url(self) -> str:
        """The API base, as for EVREN: `https://evren-llmapi.ssyz.org.tr/v1`."""
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}/v1"

    def reply(self, model: str, *responses: str | Response) -> None:
        """Queue responses for a model. Each request takes the next response.

        A string is a `Reply` with this text. When the queue of a model is empty, a chat
        request gets `default_reply_text(model)` and an embedding request gets the vectors
        of `fake_embedding`. An embedding request accepts only a `Failure` or a
        `Disconnect` from the queue.
        """
        queue = [r if isinstance(r, Reply | Failure | Disconnect) else Reply(r) for r in responses]
        with self._lock:
            self._responses.setdefault(model, deque()).extend(queue)

    def set_embedding(self, text: str, vector: list[float]) -> None:
        """Use this vector for this exact text instead of `fake_embedding`."""
        with self._lock:
            self._embeddings[text] = vector

    # Checks in a test

    @property
    def requests(self) -> list[RecordedRequest]:
        with self._lock:
            return list(self._requests)

    def chat_requests(self, model: str | None = None) -> list[RecordedRequest]:
        return [
            r
            for r in self.requests
            if r.path.endswith("/chat/completions") and (model is None or r.model == model)
        ]

    def embedding_requests(self) -> list[RecordedRequest]:
        return [r for r in self.requests if r.path.endswith("/embeddings")]

    def ocr_requests(self) -> list[RecordedRequest]:
        """The body of an OCR request is {"model": str, "file": bytes}."""
        return [r for r in self.requests if r.path.endswith("/ocr")]

    # Used by the request handler

    def _record(self, request: RecordedRequest) -> threading.Event:
        with self._lock:
            self._requests.append(request)
            return self._cancel

    def _next_response(self, model: str) -> Response | None:
        with self._lock:
            queue = self._responses.get(model)
            return queue.popleft() if queue else None

    def _embedding(self, text: str, dimensions: int) -> list[float]:
        with self._lock:
            vector = self._embeddings.get(text)
        return vector if vector is not None else fake_embedding(text, dimensions)


def default_reply_text(model: str) -> str:
    return f"Fake answer from {model}."


def _prompt_text(messages: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for message in messages:
        content = message.get("content")
        if isinstance(content, str):
            parts.append(content)
        elif isinstance(content, list):
            parts.extend(p.get("text", "") for p in content if isinstance(p, dict))
    return "\n".join(parts)


def _form(content_type: str, raw: bytes) -> dict[str, Any]:
    """The fields of a multipart body: text for a text field, bytes for a file."""
    message = email.parser.BytesParser(policy=email.policy.default).parsebytes(
        f"Content-Type: {content_type}\r\n\r\n".encode() + raw
    )
    fields: dict[str, Any] = {}
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        data = part.get_payload(decode=True)
        fields[name] = data if part.get_filename() else data.decode()
    return fields


class _Cancelled(Exception):
    """The test ended while the fake waited for a `delay`."""


def _make_handler(provider: FakeLLMProvider) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            # Keep the pytest output clean.
            pass

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            content_type = self.headers.get("Content-Type", "")
            if content_type.startswith("multipart/form-data"):
                body = _form(content_type, raw)
            else:
                body = json.loads(raw or b"{}")
            self._cancel = provider._record(
                RecordedRequest(
                    path=self.path,
                    headers={k.lower(): v for k, v in self.headers.items()},
                    body=body,
                )
            )
            try:
                if self.path.endswith("/chat/completions"):
                    self._chat(body)
                elif self.path.endswith("/embeddings"):
                    self._embeddings(body)
                elif self.path.endswith("/ocr"):
                    self._ocr(body)
                else:
                    self._json(404, {"error": {"message": f"Unknown path {self.path}"}})
            except (_Cancelled, *_CLIENT_GONE):
                self.close_connection = True

        def _wait(self, seconds: float) -> None:
            if seconds > 0 and self._cancel.wait(seconds):
                raise _Cancelled

        # Chat completions

        def _chat(self, body: dict[str, Any]) -> None:
            model = body.get("model", "")
            response = provider._next_response(model) or Reply(default_reply_text(model))
            if isinstance(response, Failure):
                self._failure(response)
                return
            if isinstance(response, Disconnect):
                self._disconnect(response)
                return
            reply = response
            prompt_tokens = reply.prompt_tokens
            if prompt_tokens is None:
                prompt_tokens = count_tokens(_prompt_text(body.get("messages", [])))
            completion_tokens = reply.completion_tokens
            if completion_tokens is None:
                completion_tokens = count_tokens(reply.text)
            usage = {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
            }
            completion_id = f"chatcmpl-{uuid.uuid4().hex}"
            created = int(time.time())

            if not body.get("stream"):
                self._wait(reply.delay)
                self._json(
                    200,
                    {
                        "id": completion_id,
                        "object": "chat.completion",
                        "created": created,
                        "model": model,
                        "choices": [
                            {
                                "index": 0,
                                "message": {"role": "assistant", "content": reply.text},
                                "finish_reason": reply.finish_reason,
                            }
                        ],
                        "usage": usage,
                    },
                )
                return

            def chunk(delta: dict[str, Any], finish_reason: str | None) -> dict[str, Any]:
                return {
                    "id": completion_id,
                    "object": "chat.completion.chunk",
                    "created": created,
                    "model": model,
                    "choices": [{"index": 0, "delta": delta, "finish_reason": finish_reason}],
                }

            # One part for each word, as a provider streams small parts.
            parts = [chunk({"content": p}, None) for p in re.findall(r"\S+\s*", reply.text)]
            if reply.break_after_parts is not None:
                parts = parts[: reply.break_after_parts]
            end = [chunk({}, reply.finish_reason)]
            # OpenAI sends the usage in an extra part only when the client asks for it.
            if (body.get("stream_options") or {}).get("include_usage"):
                end.append({**chunk({}, None), "choices": [], "usage": usage})

            # The provider accepts the request at once. The answer can start later.
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Transfer-Encoding", "chunked")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            self._event(chunk({"role": "assistant", "content": ""}, None))
            self._wait(reply.delay)
            for part in parts:
                self._event(part)
            if reply.break_after_parts is not None:
                # Cut the connection inside the chunked body. The client sees an
                # incomplete response, as when a provider stops in the middle of an answer.
                self.connection.shutdown(socket.SHUT_RDWR)
                return
            for event in end:
                self._event(event)
            self._write_chunk(b"data: [DONE]\n\n")
            self._write_chunk(b"")

        def _event(self, event: dict[str, Any]) -> None:
            self._write_chunk(f"data: {json.dumps(event)}\n\n".encode())

        def _write_chunk(self, data: bytes) -> None:
            self.wfile.write(f"{len(data):x}\r\n".encode() + data + b"\r\n")
            self.wfile.flush()

        # Embeddings

        def _embeddings(self, body: dict[str, Any]) -> None:
            response = provider._next_response(body.get("model", ""))
            if isinstance(response, Failure):
                self._failure(response)
                return
            if isinstance(response, Disconnect):
                self._disconnect(response)
                return
            if isinstance(response, Reply):
                message = (
                    "Test setup error: an embedding request accepts only a Failure or a Disconnect."
                )
                self._json(500, {"error": {"message": message}})
                return
            texts = body.get("input", [])
            if isinstance(texts, str):
                texts = [texts]
            dimensions = int(body.get("dimensions") or EMBEDDING_DIMENSIONS)
            as_base64 = body.get("encoding_format") == "base64"
            data = []
            for index, text in enumerate(texts):
                vector = provider._embedding(text, dimensions)
                embedding: list[float] | str = vector
                if as_base64:
                    # The OpenAI SDK asks for base64 by default: little-endian float32.
                    packed = struct.pack(f"<{len(vector)}f", *vector)
                    embedding = base64.b64encode(packed).decode()
                data.append({"object": "embedding", "index": index, "embedding": embedding})
            tokens = sum(count_tokens(t) for t in texts)
            self._json(
                200,
                {
                    "object": "list",
                    "model": body.get("model", ""),
                    "data": data,
                    "usage": {"prompt_tokens": tokens, "total_tokens": tokens},
                },
            )

        # OCR

        def _ocr(self, body: dict[str, Any]) -> None:
            model = body.get("model", "")
            response = provider._next_response(model) or Reply(DEFAULT_OCR_TEXT)
            if isinstance(response, Failure):
                self._failure(response)
                return
            if isinstance(response, Disconnect):
                self._disconnect(response)
                return
            self._wait(response.delay)
            page = {"page": 1, "width": 1000, "height": 1400, "text": response.text}
            self._json(200, {"model": model, "text": response.text, "pages": [page]})

        # Shared

        def _disconnect(self, disconnect: Disconnect) -> None:
            self._wait(disconnect.delay)
            # Close the connection with no status line, so the client gets a connection error.
            self.connection.shutdown(socket.SHUT_RDWR)
            self.close_connection = True

        def _failure(self, failure: Failure) -> None:
            self._wait(failure.delay)
            headers = {}
            if failure.retry_after is not None:
                headers["Retry-After"] = str(failure.retry_after)
            body = failure.body
            if body is None:
                body = {
                    "error": {
                        "message": failure.message,
                        "type": failure.type,
                        "param": None,
                        "code": failure.code,
                    }
                }
            self._json(failure.status, body, headers)

        def _json(
            self,
            status: int,
            payload: dict[str, Any] | str,
            headers: dict[str, str] | None = None,
        ) -> None:
            data = (payload if isinstance(payload, str) else json.dumps(payload)).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(data)

    return Handler

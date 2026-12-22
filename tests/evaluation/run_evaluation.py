r"""Run the AI evaluation with the real EVREN models (WBS-10.2, #87; NFR-20, NFR-21, FR-19).

Not a pytest test: it sends real requests and costs EVREN tokens. It needs EVREN_API_KEY,
DATABASE_URL and REDIS_URL in the environment, `tectonic` on PATH, and the PDF files of
`questions.yaml` in `tests/evaluation/sources/<id>/<id>.pdf`. The Docker image has `tectonic`.
From the repository root, with infra/docker-compose.yml running and EVREN_API_KEY set:

    docker build -f infra/Dockerfile -t chiron-evaluation .
    docker run --rm --user root --network infra_default \
      -v "$PWD/tests/evaluation:/chiron/tests/evaluation" \
      -e CHIRON_BACKEND=/app -e EVREN_API_KEY \
      -e DATABASE_URL=postgresql+asyncpg://chiron:chiron@db:5432/chiron \
      -e REDIS_URL=redis://redis:6379/14 \
      chiron-evaluation python /chiron/tests/evaluation/run_evaluation.py

It uses the real API, on a free local port, and the real job handlers:

1. Upload the sources and process them. A part of a split book is one file.
2. Ask each question with all files selected, as in rag.md section 10.
3. Make two summaries for each file and each style.

It has its own database, `chiron_evaluation`, on the server of DATABASE_URL. The results go to
`--results` after each step. A second run continues: it skips the finished sources, questions
and summaries. A question with `ai_unavailable` gets one more try. Each other error is a result,
because more tries would give a better score. For a new measurement, use a new `--results`.
"""

import argparse
import asyncio
import hashlib
import io
import json
import os
import secrets
import sys
import tempfile
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = Path(os.environ.get("CHIRON_BACKEND", HERE.parents[1] / "backend"))
DATABASE = "chiron_evaluation"
STYLES = ("quick_review", "detailed", "exam_prep")
SUMMARY_RUNS = 2  # 30 summaries: with 15, one failure is 93.3% and fails NFR-21.
FIRST_TEXT_SECONDS = 20  # NFR-09
# The account limit of EVREN is 8 requests at the same time. Production uses it too.
PARALLEL = 2
COURSE_PATH = "/api/v1/courses/{}/{}"


# ---------------------------------------------------------------- scores (tested in CI)


def files_of(source: dict) -> list[tuple[str, int, int]]:
    """The uploaded files of a source: name, first page and last page in the whole book."""
    parts = source.get("parts")
    if not parts:
        return [(f"{source['id']}.pdf", 1, source["pages"])]
    return [(f"{source['id']}-{n}.pdf", *part) for n, part in enumerate(parts, start=1)]


def cited_pages(citations: list[dict], sources: list[dict]) -> set[tuple[str, int]]:
    """The cited pages as (source ID, page of the whole book)."""
    first = {name: (s["id"], start) for s in sources for name, start, _ in files_of(s)}
    pages = set()
    for citation in citations:
        source, start = first[citation["source_file_name"]]
        pages.add((source, start + citation["location"]["page"] - 1))
    return pages


def is_correct(question: dict, citations: list[dict], sources: list[dict]) -> bool:
    """NFR-20: one citation or more points to an expected page."""
    expected = {(question["source"], page) for page in question["pages"]}
    return bool(expected & cited_pages(citations, sources))


def summary_plan(sources: dict[str, str]) -> dict[str, tuple[str, str]]:
    """The source ID and the style of each summary. `sources` has the ID of each file."""
    return {
        f"{Path(name).stem}-{style}" + (f"-{run}" if run > 1 else ""): (source_id, style)
        for run in range(1, SUMMARY_RUNS + 1)
        for name, source_id in sources.items()
        for style in STYLES
    }


def totals(questions: list[dict], off_topic: list[dict], summaries: list[dict]) -> dict:
    correct = sum(q["correct"] for q in questions)
    asked = questions + off_topic
    # NFR-09 is for the cited answers. Results of an older script have no time.
    times = [q["first_text"] for q in questions if q["status"] == "answered" and "first_text" in q]
    return {
        "correct_of_all": (correct, len(questions)),
        "correct_of_answers": (correct, sum(q["status"] == "answered" for q in questions)),
        "first_text_in_20_seconds": (sum(t <= FIRST_TEXT_SECONDS for t in times), len(times)),
        "off_topic_refused": (sum(q["status"] == "no_answer" for q in off_topic), len(off_topic)),
        "summaries_compiled": (sum(s["status"] == "done" for s in summaries), len(summaries)),
        "ai_unavailable_retries": (sum(q.get("retried", False) for q in asked), len(asked)),
    }


# ---------------------------------------------------------------- setup


def read_source(source: dict) -> bytes:
    path = HERE / "sources" / source["id"] / f"{source['id']}.pdf"
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != source["sha256"]:
        sys.exit(f"{path} is not the file of questions.yaml (SHA-256).")
    return data


def cut(data: bytes, first: int, last: int) -> bytes:
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter()
    for page in PdfReader(io.BytesIO(data)).pages[first - 1 : last]:
        writer.add_page(page)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def prepare_database() -> None:
    """Create `chiron_evaluation` if it does not exist, and run the migrations."""
    import asyncpg
    from alembic.config import Config
    from sqlalchemy.engine import make_url

    from alembic import command

    url = make_url(os.environ["DATABASE_URL"])

    async def create() -> None:
        dsn = url.set(drivername="postgresql").render_as_string(hide_password=False)
        connection = await asyncpg.connect(dsn)
        try:
            if not await connection.fetchval(
                "SELECT 1 FROM pg_database WHERE datname = $1", DATABASE
            ):
                await connection.execute(f'CREATE DATABASE "{DATABASE}"')
        finally:
            await connection.close()

    asyncio.run(create())
    os.environ["DATABASE_URL"] = url.set(database=DATABASE).render_as_string(hide_password=False)
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    config.set_main_option("sqlalchemy.url", os.environ["DATABASE_URL"].replace("%", "%%"))
    command.upgrade(config, "head")


async def seed() -> tuple[uuid.UUID, uuid.UUID]:
    """A made-up student with one course. The IDs of the student and the course."""
    from sqlalchemy import select, text

    from app.db.models import Course, User
    from app.db.session import session_factory

    async with session_factory()() as session:
        student = await session.scalar(select(User.id).where(User.role == "student"))
        if student is None:
            ids = {name: uuid.uuid4() for name in ("subject", "class", "course", "student")}
            for statement in (
                "INSERT INTO subjects (id, name) VALUES (:subject, 'Değerlendirme')",
                "INSERT INTO classes (id, portal_class_id, name, grade_level, section) "
                "VALUES (:class, '9-A', '9-A', 9, 'A')",
                "INSERT INTO courses (id, portal_course_id, name, subject_id, grade_level) "
                "VALUES (:course, 'DEG9', 'Değerlendirme', :subject, 9)",
                "INSERT INTO teaching_assignments (course_id, class_id) VALUES (:course, :class)",
                "INSERT INTO users (id, portal_id, role, first_name, last_name, class_id) "
                "VALUES (:student, 'OGR-9001', 'student', 'Deneme', 'Öğrenci', :class)",
            ):
                names = {n: i for n, i in ids.items() if f":{n}" in statement}
                await session.execute(text(statement), names)
            await session.commit()
            student = ids["student"]
        return student, await session.scalar(select(Course.id))


# ---------------------------------------------------------------- the three steps


class Evaluation:
    def __init__(self, client, course: uuid.UUID, data: dict, results: Path) -> None:
        self.client, self.course, self.data = client, course, data
        self.path = results / "results.json"
        self.results = results
        self.saved = {"sources": {}, "questions": {}, "off_topic": {}, "summaries": {}}
        if self.path.exists():
            self.saved |= json.loads(self.path.read_text(encoding="utf-8"))
        self.best_score: dict[str, float] = {}
        self.slots = asyncio.Semaphore(PARALLEL)

    def save(self, group: str, key: str, row: dict) -> None:
        self.saved[group][key] = row
        text = json.dumps(self.saved, ensure_ascii=False, indent=1)
        self.path.write_text(text, encoding="utf-8")
        shown = {k: v for k, v in row.items() if k in ("status", "correct", "error", "seconds")}
        print(f"{group} {key}: {shown}", flush=True)

    async def run_job(self, job_id: str) -> dict:
        from app.worker.runner import run_job

        await run_job(uuid.UUID(job_id))
        return (await self.client.get(f"/api/v1/jobs/{job_id}")).raise_for_status().json()

    async def upload(self) -> dict[str, str]:
        """The source ID of each file. It uses a file that is already `ready`."""
        path = COURSE_PATH.format(self.course, "sources")
        listed = (await self.client.get(path)).raise_for_status().json()
        ready = {s["file_name"]: s["id"] for s in listed if s["status"] == "ready"}
        for source in self.data["sources"]:
            missing = [part for part in files_of(source) if part[0] not in ready]
            content = read_source(source) if missing else b""
            for name, first, last in missing:
                part = cut(content, first, last) if source.get("parts") else content
                start = time.monotonic()
                response = await self.client.post(path, files={"file": (name, part)})
                body = response.raise_for_status().json()
                job = await self.run_job(body["job_id"])
                row = {"status": job["status"], "error": job["error_code"], "bytes": len(part)}
                self.save("sources", name, row | {"seconds": round(time.monotonic() - start, 1)})
                if job["status"] != "done":
                    sys.exit(f"{name} was not processed: {job['error_code']}")
                ready[name] = body["id"]
        return {name: ready[name] for s in self.data["sources"] for name, *_ in files_of(s)}

    async def ask(
        self, group: str, question: dict, source_ids: list[str], retried: bool = False
    ) -> None:
        name, body, first_text = "error", {"code": "stream_ended"}, None
        async with self.slots:
            start = time.monotonic()
            async with self.client.stream(
                "POST",
                COURSE_PATH.format(self.course, "questions"),
                json={"question": question["question"], "source_ids": source_ids},
            ) as response:
                if response.status_code != 200:
                    # For example the token limit. It is not an answer, so the run stops.
                    await response.aread()
                    raise RuntimeError(f"{response.status_code}: {response.text[:300]}")
                event = None
                async for line in response.aiter_lines():
                    key, _, value = line.partition(": ")
                    if key == "event":
                        event = value
                    elif key == "data" and event == "answer.delta" and first_text is None:
                        first_text = round(time.monotonic() - start, 1)
                    elif key == "data" and event in ("answer.done", "error"):
                        name, body = event, json.loads(value)
            seconds = round(time.monotonic() - start, 1)
        row = {"status": "error", "correct": False, "seconds": seconds, "citations": []}
        row |= {"first_text": first_text, "retried": retried}
        if name == "answer.done":
            citations = body["citations"]
            pages = sorted(cited_pages(citations, self.data["sources"]))
            row["status"] = "answered" if body["has_answer"] else "no_answer"
            row |= {"answer": body["answer"], "citations": pages}
            if group == "questions":
                row["correct"] = is_correct(question, citations, self.data["sources"])
        else:
            row["error"] = body["code"]
        row["best_score"] = self.best_score.get(question["question"])
        self.save(group, question["id"], row)

    async def summarize(self, key: str, source_id: str, style: str) -> None:
        async with self.slots:
            start = time.monotonic()
            response = await self.client.post(
                COURSE_PATH.format(self.course, "summaries"),
                json={"source_ids": [source_id], "style": style},
            )
            body = response.raise_for_status().json()
            job = await self.run_job(body["job"]["id"])
            seconds = round(time.monotonic() - start, 1)
        if job["status"] == "done":
            pdf = await self.client.get(f"/api/v1/summaries/{body['id']}/pdf")
            (self.results / f"{key}.pdf").write_bytes(pdf.raise_for_status().content)
        row = {"status": job["status"], "error": job["error_code"], "seconds": seconds}
        self.save("summaries", key, row)

    async def run(self, limit: int | None) -> None:
        sources = await self.upload()
        ids = list(sources.values())
        for group in ("questions", "off_topic"):
            rows, saved = {q["id"]: q for q in self.data[group][:limit]}, self.saved[group]
            left = [key for key in rows if key not in saved]
            await asyncio.gather(*(self.ask(group, rows[key], ids) for key in left))
            again = [
                key
                for key in rows
                if saved[key].get("error") == "ai_unavailable" and not saved[key].get("retried")
            ]
            await asyncio.gather(*(self.ask(group, rows[key], ids, retried=True) for key in again))
        # A failed summary is a result of NFR-21. It is not repeated.
        plan = list(summary_plan(sources).items())[:limit]
        left = [(key, *entry) for key, entry in plan if key not in self.saved["summaries"]]
        await asyncio.gather(*(self.summarize(*entry) for entry in left))


@asynccontextmanager
async def served(api) -> AsyncIterator[str]:
    """The address of the API on a free local port. Without a server, httpx collects the whole
    answer first, so the time of the first text is not visible."""
    import uvicorn

    config = uvicorn.Config(api, host="127.0.0.1", port=0, lifespan="off", log_level="warning")
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    while not server.started:
        if task.done():
            await task
            raise RuntimeError("The API did not start.")
        await asyncio.sleep(0.05)
    try:
        yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    finally:
        server.should_exit = True
        await task


async def evaluate(args: argparse.Namespace, data: dict) -> dict:
    import httpx

    import app.worker.__main__  # noqa: F401  It imports the module of each job handler.
    from app.ai.rag.rerank import rerank
    from app.ai.rag.retrieval import Retriever, _embed_question
    from app.api.questions import get_retriever
    from app.db.models import User
    from app.db.session import close_engine
    from app.main import app as api
    from app.services.auth.sessions import create_access_token

    student, course = await seed()

    def sign_in(request: httpx.Request) -> httpx.Request:
        """A new token for each request: a token is valid for 15 minutes, a full run is longer."""
        token = create_access_token(User(id=student, role="student"))
        request.headers["Authorization"] = f"Bearer {token}"
        return request

    async with (
        served(api) as address,
        httpx.AsyncClient(base_url=address, auth=sign_in, timeout=None) as client,
    ):
        evaluation = Evaluation(client, course, data, args.results)

        async def scored(question, documents, deadline):
            """The real reranker. It also keeps the best score, to check the threshold."""
            scores = await rerank(question, documents, deadline)
            evaluation.best_score[question] = max(scores, default=0.0)
            return scores

        api.dependency_overrides[get_retriever] = lambda: Retriever(_embed_question, scored)
        try:
            await evaluation.run(args.limit)
        finally:
            await close_engine()
    return evaluation.saved


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--results", type=Path, default=HERE / "results" / "run-1")
    parser.add_argument("--limit", type=int, help="only the first N of each group, for a trial")
    args = parser.parse_args()
    needed = ("EVREN_API_KEY", "DATABASE_URL", "REDIS_URL")
    if missing := [name for name in needed if name not in os.environ]:
        sys.exit(f"Set {', '.join(missing)}.")

    import yaml

    data = yaml.safe_load((HERE / "questions.yaml").read_text(encoding="utf-8"))
    args.results.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(BACKEND))
    # The values of production (infra/README.md). One made-up student sends all requests, so
    # the limits of a student (FR-37) do not apply here.
    os.environ.setdefault("RAG_TOP_K", "8")
    os.environ.setdefault("RAG_RERANK_THRESHOLD", "0.1")
    os.environ.setdefault("CHIRON_DAILY_TOKEN_LIMIT", "20000000")
    os.environ.setdefault("CHIRON_MONTHLY_TOKEN_LIMIT", "20000000")
    os.environ.setdefault("JWT_SECRET", secrets.token_hex(32))
    os.environ.pop("GCS_BUCKET", None)
    prepare_database()
    with tempfile.TemporaryDirectory() as storage:
        os.environ["STORAGE_DIR"] = storage
        saved = asyncio.run(evaluate(args, data))
    groups = [list(saved[g].values()) for g in ("questions", "off_topic", "summaries")]
    for name, (count, of) in totals(*groups).items():
        print(f"{name}: {count} of {of} ({100 * count / of if of else 0:.1f}%)")


if __name__ == "__main__":
    main()

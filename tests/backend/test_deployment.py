"""Tests of the deployment changes (WBS-9.2, deployment design sections 3, 4, 5 and 12)."""

import asyncio
import os
import shutil
import signal
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pypdf import PdfReader
from starlette.exceptions import HTTPException

import app
from app.api.problems import http_problem
from app.db.session import session_factory
from app.main import add_web_app
from app.worker import runner

# ---------------------------------------------------------------- database pool (section 4)


@pytest.fixture
def pool(monkeypatch: pytest.MonkeyPatch):
    # The engine connects only at the first query, so no database is needed here.
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://chiron:chiron@localhost:5432/chiron")

    def make():
        session_factory.cache_clear()
        return session_factory().kw["bind"].pool

    yield make
    session_factory.cache_clear()


def test_each_process_opens_at_most_6_connections(pool, monkeypatch) -> None:
    monkeypatch.delenv("DB_POOL_SIZE", raising=False)
    connections = pool()
    assert connections.size() == 6
    # No overflow: the default overflow of 10 would allow 16 connections.
    assert connections._max_overflow == 0


def test_the_pool_size_comes_from_the_environment(pool, monkeypatch) -> None:
    monkeypatch.setenv("DB_POOL_SIZE", "3")
    assert pool().size() == 3


# ---------------------------------------------------------------- web application (section 3)


@pytest.fixture
def web(tmp_path: Path) -> TestClient:
    (tmp_path / "index.html").write_text("<html>Chiron</html>", encoding="utf-8")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    api = FastAPI()
    api.add_exception_handler(HTTPException, http_problem)

    @api.get("/api/v1/me")
    def me() -> dict[str, str]:
        return {"name": "Elif"}

    @api.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    add_web_app(api, str(tmp_path))
    return TestClient(api)


def test_the_root_is_the_web_application(web: TestClient) -> None:
    response = web.get("/")
    assert response.status_code == 200
    assert "Chiron" in response.text


@pytest.mark.parametrize("path", ["/", "/giris"])
def test_the_browser_does_not_keep_an_old_index_html(web: TestClient, path: str) -> None:
    # After a deployment, an old index.html asks for JS files that do not exist any more.
    assert web.get(path).headers["cache-control"] == "no-cache"


def test_a_file_of_the_web_application_is_served(web: TestClient) -> None:
    assert web.get("/assets/app.js").text == "console.log(1)"


@pytest.mark.parametrize("path", ["/giris", "/dersler/42/kaynaklar"])
def test_a_page_of_the_web_application_returns_index_html(web: TestClient, path: str) -> None:
    # The React router shows the page, so a reload of a page address works.
    response = web.get(path)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "Chiron" in response.text


def test_the_api_and_health_routes_still_work(web: TestClient) -> None:
    assert web.get("/api/v1/me").json() == {"name": "Elif"}
    assert web.get("/health").json() == {"status": "ok"}


@pytest.mark.parametrize("path", ["/api/v1/unknown", "/api", "/api/v2/me"])
def test_an_unknown_api_path_is_a_problem_not_index_html(web: TestClient, path: str) -> None:
    response = web.get(path)
    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == "not_found"


def test_a_missing_file_with_an_extension_is_not_index_html(web: TestClient) -> None:
    # An old file name after a new deployment must not load index.html as JavaScript.
    assert web.get("/assets/old.js").status_code == 404


def test_without_a_web_directory_nothing_is_mounted(tmp_path: Path) -> None:
    api = FastAPI()
    api.add_exception_handler(HTTPException, http_problem)
    add_web_app(api, None)
    add_web_app(api, str(tmp_path / "missing"))
    response = TestClient(api).get("/giris")
    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"


# ---------------------------------------------------------------- worker stop (section 5)


class OneJobRedis:
    """Gives one job, then an empty queue. Counts the calls of `brpop`."""

    def __init__(self) -> None:
        self.brpop_calls = 0

    async def brpop(self, keys, timeout):
        self.brpop_calls += 1
        if self.brpop_calls == 1:
            return (keys[0], str(uuid.uuid4()))
        await asyncio.sleep(0.01)
        return None

    async def llen(self, key) -> int:
        return 0


def test_the_worker_takes_no_new_job_after_the_stop(monkeypatch) -> None:
    """With all slots busy, a stop must not take one more job when a slot is free again."""
    monkeypatch.setattr(runner, "CONCURRENCY", 1)

    async def scenario() -> int:
        job_started, finish = asyncio.Event(), asyncio.Event()

        async def no_sweep(redis, time_limit) -> None:
            await asyncio.Event().wait()

        async def run_job(job_id, *, time_limit) -> None:
            job_started.set()
            await finish.wait()

        monkeypatch.setattr(runner, "_sweep_forever", no_sweep)
        monkeypatch.setattr(runner, "run_job", run_job)
        redis, stop = OneJobRedis(), asyncio.Event()
        worker = asyncio.create_task(runner.work(redis, stop))
        await asyncio.wait_for(job_started.wait(), 1)
        stop.set()  # SIGTERM while the only slot is busy.
        finish.set()  # The job ends, so the slot is free again.
        await asyncio.wait_for(worker, 1)
        return redis.brpop_calls

    assert asyncio.run(scenario()) == 1


@pytest.mark.skipif(sys.platform == "win32", reason="asyncio has no signal handlers on Windows")
def test_sigterm_sets_the_stop_event() -> None:
    from app.worker.__main__ import stop_on_sigterm

    async def scenario() -> None:
        stop = asyncio.Event()
        stop_on_sigterm(stop)
        os.kill(os.getpid(), signal.SIGTERM)
        await asyncio.wait_for(stop.wait(), 1)

    asyncio.run(scenario())


# ---------------------------------------------------------------- LaTeX engine (section 12)

TURKISH = "ÇĞİÖŞÜçğıöşü"


def test_tectonic_compiles_turkish_text_offline(tmp_path) -> None:
    """#165, summary-quiz.md section 3.2: the worker image and CI have Tectonic, and the
    warm-up file put all its packages in the cache. The summary job runs Tectonic with
    `--untrusted --only-cached`, so it never downloads a package."""
    if not shutil.which("tectonic"):
        if os.environ.get("CI"):
            pytest.fail("tectonic is not installed. CI must compile the summary PDF (NFR-21).")
        pytest.skip("tectonic is not installed.")
    warm_up = Path(app.__file__).parent / "ai" / "templates" / "warmup.tex"

    result = subprocess.run(
        ["tectonic", "--untrusted", "--only-cached", "--outdir", str(tmp_path), str(warm_up)],
        capture_output=True,
        text=True,
        timeout=20,  # The compile limit of the summary job (summary-quiz.md, section 3.2).
    )

    assert result.returncode == 0, result.stderr
    text = PdfReader(tmp_path / "warmup.pdf").pages[0].extract_text()
    assert TURKISH in text  # A missing glyph is left out of the PDF.

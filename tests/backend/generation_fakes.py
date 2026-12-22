"""Shared helpers of the summary and quiz tests (WBS-5.2, docs/design/summary-quiz.md).

The tests use only the interfaces that exist before WBS-5.3 and WBS-5.4:

- the endpoints of `contracts/openapi.yaml`,
- the worker: `app.worker.__main__` imports each job handler, and `runner.run_job` runs a job,
- the LLM gateway: `app.ai.gateway.get_gateway` gives the gateway. The tests replace it with
  the real gateway on the fake provider of WBS-1.5, so no request leaves the machine,
- the LaTeX engine: the worker runs `tectonic` from PATH (summary-quiz.md, section 3.2).
  A test puts a fake `tectonic` first on PATH to make the compile fail or take too long.
"""

import asyncio
import json
import os
import stat
import sys
import uuid
from dataclasses import replace
from pathlib import Path

from app.ai import gateway as gateway_module
from app.ai.gateway import Gateway, get_gateway
from app.ai.gateway.client import RouterClient
from app.ai.gateway.config import ModelConfig, load_settings
from app.ai.gateway.usage import SqlUsageStore
from app.db.models import User
from app.db.session import session_factory
from app.main import app
from app.services.auth.sessions import create_access_token
from app.worker import runner

# Model name as the fake provider sees it (without the "openai/" prefix of LiteLLM).
PRIMARY_MODEL = "deepseek-v4.1-flash"
# The monthly limit of the test gateway (FR-37). QUZ-06 fills it.
MONTHLY_LIMIT = 3_000_000

SUBJECT = "00000000-0000-0000-0000-000000000001"
CLASS = "00000000-0000-0000-0000-000000000002"
COURSE = "00000000-0000-0000-0000-000000000003"
UNIT = "00000000-0000-0000-0000-000000000004"
TOPICS = {
    "atom": "00000000-0000-0000-0000-000000000005",
    "bonds": "00000000-0000-0000-0000-000000000006",
}
STUDENT = "00000000-0000-0000-0000-000000000010"
OTHER_STUDENT = "00000000-0000-0000-0000-000000000011"
SOURCE_A = "00000000-0000-0000-0000-0000000000a1"
SOURCE_B = "00000000-0000-0000-0000-0000000000a2"

# 8 passages: the quiz target is min(10, max(5, passage count)) = 8 (summary-quiz.md, 4.1).
PASSAGES = {
    SOURCE_A: [
        "Atom, çekirdek ve çevresindeki elektronlardan oluşur.",
        "Proton sayısı elementin atom numarasını belirler.",
        "İzotop atomların proton sayısı aynı, nötron sayısı farklıdır.",
        "Elektronlar çekirdeğin çevresindeki katmanlarda bulunur.",
    ],
    SOURCE_B: [
        "İyonik bağ, elektron alışverişi ile oluşur.",
        "Kovalent bağ, elektronların ortaklaşa kullanılması ile oluşur.",
        "Metalik bağ, metal katyonları ile serbest elektronlar arasındadır.",
        "Bağ oluşurken atomlar kararlı yapıya ulaşır.",
    ],
}


def seed(sql, passages: dict[str, list[str]] = PASSAGES) -> None:
    """A course with two topics, a student with two ready sources, and another student."""
    sql(
        f"INSERT INTO subjects (id, name) VALUES ('{SUBJECT}', 'Kimya')",
        "INSERT INTO classes (id, portal_class_id, name, grade_level, section) "
        f"VALUES ('{CLASS}', '10-A', '10-A', 10, 'A')",
        "INSERT INTO courses (id, portal_course_id, name, subject_id, grade_level) "
        f"VALUES ('{COURSE}', 'KIM10', 'Kimya 10', '{SUBJECT}', 10)",
        f"INSERT INTO teaching_assignments (course_id, class_id) VALUES ('{COURSE}', '{CLASS}')",
        "INSERT INTO units (id, portal_unit_id, course_id, position, name) "
        f"VALUES ('{UNIT}', 'KIM10-U1', '{COURSE}', 1, 'Atom ve Bağlar')",
        "INSERT INTO topics (id, portal_topic_id, unit_id, position, name) VALUES "
        f"('{TOPICS['atom']}', 'KIM10-U1-T1', '{UNIT}', 1, 'Atomun Yapısı'), "
        f"('{TOPICS['bonds']}', 'KIM10-U1-T2', '{UNIT}', 2, 'Kimyasal Bağlar')",
        "INSERT INTO users (id, portal_id, role, first_name, last_name, class_id) VALUES "
        f"('{STUDENT}', 'OGR-1001', 'student', 'Elif', 'Aksoy', '{CLASS}'), "
        f"('{OTHER_STUDENT}', 'OGR-1002', 'student', 'Can', 'Demir', '{CLASS}')",
    )
    for number, (source_id, texts) in enumerate(passages.items(), start=1):
        sql(
            "INSERT INTO sources (id, student_id, course_id, file_name, format, size_bytes, "
            f"storage_key, status) VALUES ('{source_id}', '{STUDENT}', '{COURSE}', "
            f"'kaynak-{number}.pdf', 'pdf', 1000, 'key-{source_id}', 'ready')"
        )
        for position, text in enumerate(texts, start=1):
            quoted = text.replace("'", "''")
            sql(
                "INSERT INTO passages (source_id, position, text, page) "
                f"VALUES ('{source_id}', {position}, '{quoted}', {position})"
            )


def _gateway(fake_llm, monthly_limit: int) -> Gateway:
    """The real gateway with the fake provider as EVREN (as in test_question_api.py)."""
    models = [
        ModelConfig(
            role=role,
            provider="evren",
            model=f"openai/{name}",
            family=family,
            tier="free",
            api_base=fake_llm.base_url,
            api_key_env="EVREN_API_KEY",
            data_terms="test",
        )
        for role, name, family in (
            ("primary", PRIMARY_MODEL, "deepseek"),
            ("secondary", "gemma-4-31b", "gemma"),
        )
    ]
    # The EVREN quota, its reset time and the time zone come from backend/gateway.toml.
    settings = replace(
        load_settings(env={}),
        models=models,
        job_models=None,  # `load_settings` has no key here. None: jobs use the order of `models`.
        monthly_token_limit=monthly_limit,
        daily_token_limit=monthly_limit,
    )
    client = RouterClient(settings, env={"EVREN_API_KEY": "test"})
    return Gateway(settings, client, SqlUsageStore(session_factory()))


def use_fake_gateway(monkeypatch, fake_llm, monthly_limit: int = MONTHLY_LIMIT) -> None:
    """The API (`Depends(get_gateway)`) and the worker (`get_gateway()`) use the fake provider.

    A new gateway for each call: the engine of its usage store belongs to one event loop.
    """

    def make() -> Gateway:
        return _gateway(fake_llm, monthly_limit)

    monkeypatch.setattr(gateway_module, "get_gateway", make)
    # monkeypatch removes the override after the test, also when the test fails.
    monkeypatch.setitem(app.dependency_overrides, get_gateway, make)


def headers(student: str = STUDENT) -> dict[str, str]:
    token = create_access_token(User(id=uuid.UUID(student), role="student"))
    return {"Authorization": f"Bearer {token}"}


def run_job(job_id: str, **kwargs) -> None:
    """Run one job in the worker, in its own event loop (test_job_queue.py)."""
    import app.worker.__main__  # noqa: F401  It imports the module of each job handler.

    async def go() -> None:
        try:
            await runner.run_job(uuid.UUID(job_id), **kwargs)
        finally:
            await session_factory().kw["bind"].dispose()

    session_factory.cache_clear()  # The TestClient runs in its own loop and caches an engine.
    try:
        asyncio.run(go())
    finally:
        session_factory.cache_clear()


def install_fake_tectonic(directory: Path, monkeypatch, code: str) -> None:
    """Put a fake `tectonic` first on PATH. It runs the Python `code` with the arguments.

    A shell script and a `.cmd` file start the same code, so the fake also runs on Windows (#222).
    """
    directory.mkdir(exist_ok=True)
    script = directory / "fake_tectonic.py"
    script.write_text(code, encoding="utf-8")
    unix = directory / "tectonic"
    unix.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n', encoding="utf-8")
    unix.chmod(unix.stat().st_mode | stat.S_IEXEC)
    (directory / "tectonic.cmd").write_text(
        f'@"{sys.executable}" "{script}" %*\r\n@exit /b %errorlevel%\r\n', encoding="utf-8"
    )
    monkeypatch.setenv("PATH", f"{directory}{os.pathsep}{os.environ['PATH']}")


def fake_tectonic(directory: Path, monkeypatch, *, exit_code: int = 1, seconds: int = 0) -> None:
    """A fake `tectonic` that waits `seconds`, writes no PDF and exits."""
    code = f"import sys, time\ntime.sleep({seconds})\nsys.exit({exit_code})\n"
    install_fake_tectonic(directory, monkeypatch, code)


def pdf_tectonic(directory: Path, monkeypatch) -> None:
    """A fake `tectonic` that writes a small PDF next to its input, like the real one."""
    code = (
        "import pathlib, sys\n"
        "pathlib.Path(sys.argv[-1]).with_suffix('.pdf').write_bytes(b'%PDF-1.4 fake')\n"
    )
    install_fake_tectonic(directory, monkeypatch, code)


def chat_text(request) -> str:
    """All message texts of one recorded chat request."""
    return "\n".join(str(m.get("content", "")) for m in request.body["messages"])


def as_json(value) -> str:
    return json.dumps(value, ensure_ascii=False)

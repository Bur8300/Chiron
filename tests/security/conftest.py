"""Fixtures of the security and privacy tests (WBS-10.3).

The tests use the same test database, Redis and provider guard as the backend tests. pytest
reads a conftest.py only for the tests below its folder, so this file loads the two conftest
files of tests/backend and uses their fixtures.
"""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

TESTS_DIR = Path(__file__).resolve().parents[1]
# tests/backend/conftest.py imports fake_llm from its folder.
sys.path.insert(0, str(TESTS_DIR / "backend"))


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_shared = _load("chiron_backend_conftest", TESTS_DIR / "backend" / "conftest.py")
_db = _load("chiron_backend_db_conftest", TESTS_DIR / "backend" / "db" / "conftest.py")

# The autouse guard: no test sends a request to a real AI provider.
_no_real_providers = _shared._no_real_providers
database_url = _db.database_url
alembic_config = _db.alembic_config
sql = _db.sql
app_database = _db.app_database
redis_url = _db.redis_url

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from security_db import SEED  # noqa: E402


@pytest.fixture
def db(app_database, redis_url, sql):
    sql(SEED)
    return sql


@pytest.fixture
def client(db):
    with TestClient(app) as client:
        yield client

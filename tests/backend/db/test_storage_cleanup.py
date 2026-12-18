"""The cleanup of deleted files (WBS-4.3, sources.md section 4.4).

These tests need PostgreSQL (infra/docker-compose.yml). The storage is a local folder.
"""

import asyncio
import uuid

import pytest

from app.services.storage import LocalStorage, StorageError
from app.worker import __main__ as worker
from app.worker import cleanup


@pytest.fixture
def db(app_database, sql):
    return sql


def add_row(sql, minutes: int) -> str:
    """A row of `storage_deletions` that is `minutes` old. Returns its key."""
    key = f"sources/{uuid.uuid4()}.pdf"
    sql(
        "INSERT INTO storage_deletions (storage_key, created_at) "
        f"VALUES ('{key}', now() - interval '{minutes} minutes')"
    )
    return key


def add_file(root, key: str):
    asyncio.run(LocalStorage(root).write(key, b"%PDF-"))
    return root / key


def keys(sql) -> set[str]:
    return {row["storage_key"] for row in sql("SELECT storage_key FROM storage_deletions")}


def test_old_row_deletes_the_file_and_the_row(db, tmp_path):
    path = add_file(tmp_path, add_row(db, minutes=46))
    assert asyncio.run(cleanup.cleanup_once(LocalStorage(tmp_path))) == 1
    assert not path.exists()
    assert keys(db) == set()


def test_missing_file_counts_as_deleted(db, tmp_path):
    add_row(db, minutes=46)
    assert asyncio.run(cleanup.cleanup_once(LocalStorage(tmp_path))) == 1
    assert keys(db) == set()


def test_row_under_45_minutes_stays(db, tmp_path):
    # The upload of this file can still be active.
    key = add_row(db, minutes=44)
    path = add_file(tmp_path, key)
    assert asyncio.run(cleanup.cleanup_once(LocalStorage(tmp_path))) == 0
    assert path.exists()
    assert keys(db) == {key}


@pytest.mark.parametrize("error", [StorageError("no answer"), ValueError("bad key")])
def test_failed_delete_keeps_only_its_row(db, tmp_path, caplog, error):
    bad = add_row(db, minutes=60)
    good = add_file(tmp_path, add_row(db, minutes=50))

    class Storage(LocalStorage):
        async def delete(self, key):
            if key == bad:
                raise error
            await super().delete(key)

    assert asyncio.run(cleanup.cleanup_once(Storage(tmp_path))) == 1
    assert not good.exists()
    assert keys(db) == {bad}
    assert [r.levelname for r in caplog.records if bad in r.getMessage()] == ["ERROR"]


def test_one_run_takes_the_100_oldest_rows(db, tmp_path):
    newest = add_row(db, minutes=46)
    db(
        "INSERT INTO storage_deletions (storage_key, created_at) "
        "SELECT 'sources/' || n || '.pdf', now() - interval '2 hours' "
        "FROM generate_series(1, 100) AS n"
    )
    assert asyncio.run(cleanup.cleanup_once(LocalStorage(tmp_path))) == 100
    assert keys(db) == {newest}


def test_two_workers_do_not_take_the_same_row(db, tmp_path):
    key = add_row(db, minutes=46)
    deleted = []

    async def go():
        started, finish = asyncio.Event(), asyncio.Event()

        class Storage(LocalStorage):
            async def delete(self, key):
                deleted.append(key)
                started.set()
                await finish.wait()

        storage = Storage(tmp_path)
        first = asyncio.create_task(cleanup.cleanup_once(storage))
        await asyncio.wait_for(started.wait(), 10)
        # The first worker still has the row. The second one skips it and does not wait.
        assert await asyncio.wait_for(cleanup.cleanup_once(storage), 10) == 0
        finish.set()
        assert await first == 1

    asyncio.run(go())
    assert deleted == [key]


def test_loop_continues_after_an_error(monkeypatch, tmp_path, caplog):
    runs = []

    async def go():
        second = asyncio.Event()

        async def cleanup_once(storage):
            runs.append(storage)
            if len(runs) == 1:
                raise OSError("the database does not answer")
            second.set()

        monkeypatch.setattr(cleanup, "cleanup_once", cleanup_once)
        monkeypatch.setattr(cleanup, "CLEANUP_EVERY_SECONDS", 0.01)
        loop = asyncio.create_task(cleanup.cleanup_forever(LocalStorage(tmp_path)))
        await asyncio.wait_for(second.wait(), 10)
        loop.cancel()

    asyncio.run(go())
    assert "Cleanup failed." in caplog.text


def test_worker_process_runs_the_cleanup(db, redis_url, tmp_path, monkeypatch):
    monkeypatch.delenv("GCS_BUCKET", raising=False)
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path))
    path = add_file(tmp_path, add_row(db, minutes=46))

    async def go():
        main = asyncio.create_task(worker.main())
        try:
            async with asyncio.timeout(10):
                while path.exists():
                    await asyncio.sleep(0.05)
        finally:
            main.cancel()
            await asyncio.gather(main, return_exceptions=True)

    asyncio.run(go())

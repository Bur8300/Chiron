"""Delete the files of `storage_deletions` from the storage (WBS-4.3, sources.md section 4.4).

A row means: "this file must be deleted". The upload, the source deletion and the account
deletion write the rows. This is a loop in the worker, not a job: a job type needs a migration.
"""

import asyncio
import logging
from datetime import timedelta

from sqlalchemy import func, select

from app.db.models import StorageDeletion
from app.db.session import session_factory
from app.services.storage import Storage

CLEANUP_EVERY_SECONDS = 300
# The upload writes its row before the file. A younger row can belong to an active upload.
CLEANUP_MIN_AGE = timedelta(minutes=45)
CLEANUP_BATCH = 100

log = logging.getLogger(__name__)


async def cleanup_once(storage: Storage) -> int:
    """Delete the files of the oldest rows, then the rows. Returns the number of deleted rows.

    The rows stay locked until the commit, so two workers never take the same row. If the
    worker stops before the commit, the rows stay. The next run then finds no file, and a
    missing file counts as deleted.
    """
    deleted = 0
    async with session_factory()() as session:
        rows = await session.scalars(
            select(StorageDeletion)
            .where(StorageDeletion.created_at < func.now() - CLEANUP_MIN_AGE)
            .order_by(StorageDeletion.created_at)
            .limit(CLEANUP_BATCH)
            .with_for_update(skip_locked=True)
        )
        for row in rows.all():
            try:
                await storage.delete(row.storage_key)
            except Exception:  # One bad file must not stop the others. The next run tries again.
                log.exception("The file %s cannot be deleted.", row.storage_key)
                continue
            await session.delete(row)
            deleted += 1
        await session.commit()
    return deleted


async def cleanup_forever(storage: Storage) -> None:
    while True:
        try:
            if deleted := await cleanup_once(storage):
                log.info("Deleted %d files from the storage.", deleted)
        except Exception:
            log.exception("Cleanup failed.")
        await asyncio.sleep(CLEANUP_EVERY_SECONDS)

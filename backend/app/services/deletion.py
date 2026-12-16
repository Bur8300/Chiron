"""Account deletion and the files that it leaves (WBS-2.3, FR-09, NFR-06).

See docs/design/assignments.md, section 3. WBS-4.3 deletes the files of `storage_deletions`.
"""

import uuid
from collections.abc import Iterable

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Job, Source, StorageDeletion, Summary, User


async def record_files(session: AsyncSession, storage_keys: Iterable[str]) -> None:
    """Remember files to delete. Commit it together with the deletion of their rows."""
    if rows := [{"storage_key": key} for key in storage_keys]:
        await session.execute(insert(StorageDeletion).values(rows).on_conflict_do_nothing())


async def delete_user(session: AsyncSession, user_id: uuid.UUID) -> None:
    """Delete the user and all rows of the user. The caller checks the access and commits."""
    # All lock holders use this order: jobs (by ID), user, sources, summaries. Otherwise two of
    # them can wait for each other. The worker locks a job and then inserts rows that point to the
    # user, and it locks a job before the source of the job.
    await session.execute(
        select(Job.id).where(Job.user_id == user_id).order_by(Job.id).with_for_update()
    )
    # An upload needs the user row. It waits for this lock, and then its user does not exist.
    await session.execute(select(User.id).where(User.id == user_id).with_for_update())
    # The locks wait for a worker that saves a key at this moment.
    sources = await session.scalars(
        select(Source.storage_key)
        .where(Source.student_id == user_id)
        .order_by(Source.id)
        .with_for_update()
    )
    summaries = await session.scalars(
        select(Summary.pdf_storage_key)
        .where(Summary.student_id == user_id)
        .order_by(Summary.id)
        .with_for_update()
    )
    await record_files(session, [*sources, *(key for key in summaries if key)])
    await session.execute(delete(User).where(User.id == user_id))

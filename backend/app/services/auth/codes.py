"""One-time activation and password reset codes (#183, FR-02, FR-07).

The rules are in docs/design/access-privacy.md, section 2.1. The caller commits.
"""

import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal, NamedTuple

from sqlalchemy import Select, delete, select, union, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    ActivationCode,
    StudentAdministrator,
    StudentTeacher,
    TeacherAdministrator,
    User,
)
from app.services.auth import passwords

Purpose = Literal["activation", "password_reset"]

# No 0, O, 1, I and L: people copy the code from paper.
ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
LENGTH = 8
LIFETIME = timedelta(days=14)


class IssuedCode(NamedTuple):
    user: User
    code: str  # Only here in plain text. The database has the hash.
    expires_at: datetime


class FoundCode(NamedTuple):
    id: uuid.UUID
    user_id: uuid.UUID


def _normalize(code: str) -> str:
    """People can type the code without the hyphen, with spaces or in lower case."""
    return "".join(code.split()).replace("-", "").upper()


def users_in_scope(staff: User) -> Select[tuple[User]]:
    """The users that get codes from this teacher or administrator (FR-07)."""
    if staff.role == "teacher":
        ids = select(StudentTeacher.student_id).where(StudentTeacher.teacher_id == staff.id)
    else:
        ids = union(
            select(StudentAdministrator.student_id).where(
                StudentAdministrator.administrator_id == staff.id
            ),
            select(TeacherAdministrator.teacher_id).where(
                TeacherAdministrator.administrator_id == staff.id
            ),
        )
    return select(User).where(User.id.in_(ids)).order_by(User.first_name, User.last_name, User.id)


async def issue(
    session: AsyncSession, users: list[User], purpose: Purpose, created_by: uuid.UUID | None
) -> list[IssuedCode]:
    """A new code for each user. The unused codes of the same purpose stop working."""
    await session.commit()  # Give the connection back. The hashes of a class take a second.
    expires_at = datetime.now(UTC) + LIFETIME
    issued, rows = [], {}
    for user in users:
        code = "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))
        rows[user.id] = ActivationCode(
            user_id=user.id,
            # Argon2id, like a password: a fast hash of 8 characters is easy to break.
            code_hash=await passwords.hash_password(code),
            purpose=purpose,
            created_by=created_by,
            expires_at=expires_at,
        )
        issued.append(IssuedCode(user, f"{code[:4]}-{code[4:]}", expires_at))
    # Lock the users, so that two requests at the same time leave only one active code. The
    # order prevents a deadlock. A user who was deleted in the meantime is not in the result.
    present = set(
        await session.scalars(
            select(User.id)
            .where(User.id.in_(rows))
            .order_by(User.id)
            .with_for_update(key_share=True)
        )
    )
    await session.execute(
        delete(ActivationCode).where(
            ActivationCode.user_id.in_(present),
            ActivationCode.purpose == purpose,
            ActivationCode.used_at.is_(None),
        )
    )
    session.add_all(row for user_id, row in rows.items() if user_id in present)
    await session.flush()
    return [item for item in issued if item.user.id in present]


async def find(
    session: AsyncSession, portal_id: str, code: str, purpose: Purpose
) -> FoundCode | None:
    """The active code of the user, if `code` is correct. It does not use the code yet.

    An unknown portal ID takes the same time as a wrong code (FR-05).
    """
    row = (
        await session.execute(
            select(ActivationCode)
            .join(User, User.id == ActivationCode.user_id)
            .where(
                User.portal_id == portal_id,
                ActivationCode.purpose == purpose,
                ActivationCode.used_at.is_(None),
                ActivationCode.expires_at > datetime.now(UTC),
            )
            .order_by(ActivationCode.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    await session.commit()  # Give the connection back during the slow hash.
    correct = await passwords.verify_password(_normalize(code), row.code_hash if row else None)
    return FoundCode(row.id, row.user_id) if row and correct else None


async def use(session: AsyncSession, code_id: uuid.UUID) -> bool:
    """Mark the code as used. False: another request used or replaced it, or it is too old."""
    now = datetime.now(UTC)
    used = await session.scalar(
        update(ActivationCode)
        .where(
            ActivationCode.id == code_id,
            ActivationCode.used_at.is_(None),
            ActivationCode.expires_at > now,
        )
        .values(used_at=now)
        .returning(ActivationCode.id)
    )
    return used is not None


async def issue_for_new_administrators(session: AsyncSession) -> list[IssuedCode]:
    """Codes for the administrators who are not active. Nobody else can give them a code."""
    administrators = await session.scalars(
        select(User)
        .where(User.role == "administrator", User.password_hash.is_(None))
        .order_by(User.portal_id)
    )
    return await issue(session, list(administrators), "activation", None)

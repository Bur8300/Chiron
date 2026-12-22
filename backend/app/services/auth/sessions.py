"""Access tokens and refresh tokens (WBS-2.3). See docs/design/sessions.md, section 3.2."""

import hashlib
import os
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import RefreshToken, User

ACCESS_TOKEN_LIFETIME = timedelta(minutes=15)
REFRESH_TOKEN_LIFETIME = timedelta(days=30)
# Tabs of one browser share the cookie and can refresh with the same token at the same time.
REUSE_TOLERANCE = timedelta(seconds=10)
ALGORITHM = "HS256"
MIN_SECRET_BYTES = 32


def jwt_secret() -> str:
    secret = os.environ.get("JWT_SECRET", "")
    if len(secret.encode()) < MIN_SECRET_BYTES:
        raise RuntimeError(f"JWT_SECRET must have at least {MIN_SECRET_BYTES} bytes.")
    return secret


def create_access_token(user: User) -> str:
    """The role is only for the client. The API reads the role from the database."""
    now = datetime.now(UTC)
    claims = {
        "sub": str(user.id),
        "role": user.role,
        "iat": now,
        "exp": now + ACCESS_TOKEN_LIFETIME,
    }
    return jwt.encode(claims, jwt_secret(), ALGORITHM)


def read_access_token(token: str) -> uuid.UUID | None:
    """The user ID of a valid token, or None."""
    try:
        claims = jwt.decode(token, jwt_secret(), [ALGORITHM], options={"require": ["exp", "sub"]})
        return uuid.UUID(claims["sub"])
    except (jwt.InvalidTokenError, ValueError):
        return None


def _hash(token: str) -> str:
    # The token has 256 random bits, so a fast hash is enough.
    return hashlib.sha256(token.encode()).hexdigest()


def _add_token(session: AsyncSession, user_id: uuid.UUID, family_id: uuid.UUID) -> str:
    token = secrets.token_urlsafe(32)
    session.add(
        RefreshToken(
            user_id=user_id,
            family_id=family_id,
            token_hash=_hash(token),
            expires_at=datetime.now(UTC) + REFRESH_TOKEN_LIFETIME,
        )
    )
    return token


async def start(session: AsyncSession, user: User, password_hash: str | None) -> str | None:
    """Start a session on one device: a new token family. Returns the refresh token.

    `password_hash` is the hash that the caller checked or set. None: the password changed after
    that, or the account was deleted. A password reset ends all sessions, so a login with the
    old password that runs at the same time must not start a new one.
    """
    current = await session.scalar(
        select(User.password_hash).where(User.id == user.id).with_for_update(key_share=True)
    )
    if current is None or current != password_hash:
        await session.rollback()
        return None
    await session.execute(
        delete(RefreshToken).where(
            RefreshToken.user_id == user.id, RefreshToken.expires_at <= datetime.now(UTC)
        )
    )
    token = _add_token(session, user.id, uuid.uuid4())
    await session.commit()
    return token


async def _find(session: AsyncSession, token: str) -> tuple[User, RefreshToken] | None:
    """The token and its user. It locks the user, so that the changes of the tokens of one user
    run one after the other. Two statements: the second one sees the changes of the first lock
    holder."""
    token_hash = _hash(token)
    user = await session.scalar(
        select(User)
        .join(RefreshToken, RefreshToken.user_id == User.id)
        .where(RefreshToken.token_hash == token_hash)
        .with_for_update(of=User, key_share=True)
    )
    row = await session.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    return (user, row) if user and row else None


async def _revoke(session: AsyncSession, *where) -> None:
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.revoked_at.is_(None), *where)
        .values(revoked_at=datetime.now(UTC))
    )


async def rotate(session: AsyncSession, token: str) -> tuple[User, str] | None:
    """Replace the refresh token. Returns None if the token is not valid."""
    found = await _find(session, token)
    if found is None:
        return None
    user, row = found
    now = datetime.now(UTC)
    if row.expires_at <= now:
        return None
    if row.revoked_at is None:
        row.revoked_at = now
    else:
        active = select(RefreshToken.id).where(
            RefreshToken.family_id == row.family_id, RefreshToken.revoked_at.is_(None)
        )
        if await session.scalar(active.limit(1)) is None:
            # The session ended before: a logout or the revocation of all devices. The old
            # device is not a thief, so it must not end the new sessions of the user.
            return None
        if now - row.revoked_at >= REUSE_TOLERANCE:
            # Someone else probably has a copy of the token.
            await _revoke(session, RefreshToken.user_id == user.id)
            await session.commit()
            return None
    new_token = _add_token(session, user.id, row.family_id)
    await session.commit()
    return user, new_token


async def revoke_all(session: AsyncSession, user_id: uuid.UUID) -> None:
    """End the sessions of the user on all devices. The caller commits."""
    await _revoke(session, RefreshToken.user_id == user_id)


async def revoke_family(session: AsyncSession, token: str) -> None:
    """End the session of this device. An unknown token changes nothing."""
    if found := await _find(session, token):
        await _revoke(session, RefreshToken.family_id == found[1].family_id)
        await session.commit()

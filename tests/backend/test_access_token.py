"""Tests of the access token (WBS-2.3, access and privacy design, section 3.1)."""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.db.models import User
from app.services.auth.sessions import create_access_token, jwt_secret, read_access_token

USER = User(id=uuid.UUID("00000000-0000-0000-0000-000000000010"), role="student")


def token(key: str | None = None, algorithm: str = "HS256", **changes) -> str:
    claims = {"sub": str(USER.id), "role": "student"}
    claims["exp"] = datetime.now(UTC) + timedelta(minutes=5)
    claims = {k: v for k, v in (claims | changes).items() if v is not None}
    return jwt.encode(claims, jwt_secret() if key is None else key, algorithm)


def test_token_has_the_user_the_role_and_15_minutes() -> None:
    claims = jwt.decode(create_access_token(USER), jwt_secret(), ["HS256"])
    assert claims["sub"] == str(USER.id)
    assert claims["role"] == "student"
    assert claims["exp"] - claims["iat"] == 900


def test_own_token_is_valid() -> None:
    assert read_access_token(create_access_token(USER)) == USER.id
    assert read_access_token(token()) == USER.id


@pytest.mark.parametrize(
    "bad",
    [
        lambda: "not-a-token",
        lambda: token(key="another-key-" + "x" * 32),
        lambda: token(key="", algorithm="none"),
        lambda: token(exp=datetime.now(UTC) - timedelta(seconds=1)),
        lambda: token(exp=None),
        lambda: token(sub=None),
        lambda: token(sub="OGR-1001"),
    ],
    ids=["text", "other key", "alg none", "expired", "no exp", "no sub", "sub is no uuid"],
)
def test_other_tokens_are_refused(bad) -> None:
    assert read_access_token(bad()) is None


@pytest.mark.parametrize("secret", [None, "", "x" * 31])
def test_the_key_needs_32_bytes(monkeypatch, secret) -> None:
    monkeypatch.delenv("JWT_SECRET")
    if secret is not None:
        monkeypatch.setenv("JWT_SECRET", secret)
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        jwt_secret()

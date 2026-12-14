"""Password rules and hashes (WBS-2.3, FR-02, NFR-01). See docs/design/sessions.md, section 3.1."""

import asyncio
import unicodedata
from functools import cache
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

# The minimum of the OWASP Password Storage Cheat Sheet. More memory is a risk for the
# Cloud Run instance when a class logs in together.
_hasher = PasswordHasher(memory_cost=19456, time_cost=2, parallelism=1)
_COMMON_PASSWORDS = Path(__file__).with_name("common_passwords.txt")


def normalize(password: str) -> str:
    """One Unicode form (NFC). Devices can send the same Turkish letter in two forms."""
    return unicodedata.normalize("NFC", password)


@cache
def _common_passwords() -> frozenset[str]:
    lines = _COMMON_PASSWORDS.read_text(encoding="utf-8").splitlines()
    return frozenset(normalize(line).casefold() for line in lines if not line.startswith("# "))


def is_weak(password: str, portal_id: str) -> bool:
    """A common password, or the same as the portal ID. Upper and lower case are the same."""
    folded = normalize(password).casefold()
    return folded in _common_passwords() or folded == portal_id.casefold()


@cache
def dummy_hash() -> str:
    return _hasher.hash("no account has this password")


def _verify(password: str, password_hash: str | None) -> bool:
    try:
        # With no hash, do the same work. The time then does not tell which accounts exist (FR-05).
        _hasher.verify(password_hash or dummy_hash(), normalize(password))
    except VerifyMismatchError:
        return False
    return password_hash is not None


async def hash_password(password: str) -> str:
    return await asyncio.to_thread(_hasher.hash, normalize(password))


async def verify_password(password: str, password_hash: str | None) -> bool:
    return await asyncio.to_thread(_verify, password, password_hash)

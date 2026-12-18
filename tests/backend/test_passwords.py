"""Tests of the password rules and hashes (WBS-2.3, FR-02, NFR-01)."""

import asyncio
import unicodedata

import pytest

from app.services.auth import passwords
from app.services.auth.passwords import hash_password, is_weak, verify_password

PASSWORD = "mavi-kalem-42"


def make_hash(password: str) -> str:
    return asyncio.run(hash_password(password))


def verify(password: str, password_hash: str | None) -> bool:
    return asyncio.run(verify_password(password, password_hash))


def test_hash_is_argon2id_with_the_owasp_minimum() -> None:
    assert make_hash(PASSWORD).startswith("$argon2id$v=19$m=19456,t=2,p=1$")


def test_each_hash_has_its_own_salt() -> None:
    assert make_hash(PASSWORD) != make_hash(PASSWORD)


def test_verify_accepts_only_the_right_password() -> None:
    password_hash = make_hash(PASSWORD)
    assert verify(PASSWORD, password_hash)
    assert not verify("mavi-kalem-43", password_hash)


def test_verify_without_a_hash_is_false_and_does_the_same_work(monkeypatch) -> None:
    """An unknown or inactive account. The time must not tell that (FR-05)."""
    hasher, checked = passwords._hasher, []

    class Spy:
        hash = hasher.hash

        def verify(self, password_hash: str, password: str) -> bool:
            checked.append(password_hash)
            return hasher.verify(password_hash, password)

    monkeypatch.setattr(passwords, "_hasher", Spy())
    assert not verify(PASSWORD, None)
    assert [h[:30] for h in checked] == ["$argon2id$v=19$m=19456,t=2,p=1$"[:30]]


def test_both_unicode_forms_of_a_turkish_password_are_the_same() -> None:
    password = "güneşli-çiçek"
    decomposed = unicodedata.normalize("NFD", password)
    assert decomposed != password
    assert verify(decomposed, make_hash(password))


@pytest.mark.parametrize("password", ["password1", "PASSWORD1", "fenerbahce1907", "ogr-1001"])
def test_common_password_and_portal_id_are_weak(password: str) -> None:
    assert is_weak(password, "OGR-1001")


def test_other_passwords_are_not_weak() -> None:
    assert not is_weak(PASSWORD, "OGR-1001")


def test_comment_lines_of_the_list_are_not_passwords() -> None:
    assert not is_weak("# Common passwords (WBS-2.3).", "OGR-1001")

"""One-time codes for the tests that activate an account or reset a password (#183)."""

import asyncio

from app.services.auth import passwords

CODE = "ABCD-2345"


def add_code(sql, portal_id: str, purpose: str = "activation", code: str = CODE) -> str:
    """Store an unused code of the user, as the API does. Return the code."""
    code_hash = asyncio.run(passwords.hash_password(code.replace("-", "")))
    sql(
        "INSERT INTO activation_codes (user_id, code_hash, purpose, expires_at) "
        f"SELECT id, '{code_hash}', '{purpose}', now() + interval '14 days' "
        f"FROM users WHERE portal_id = '{portal_id}'"
    )
    return code

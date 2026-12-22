"""NFR-01: the system stores passwords only as salted hashes (WBS-10.3).

The check of the Requirements Specification is "a database check that no plain passwords are
stored". These tests use the real API and then read the database. The access and privacy
design, section 2, gives the hash: Argon2id with a random salt for each password.
"""

from code_factory import add_code
from security_db import AUTH, DEFNE, IRMAK, find_text

PASSWORD = "Kırmızı-kalem-2026"
HASH_PREFIX = "$argon2id$v=19$m=19456,t=2,p=1$"


def activate(client, db, portal_id: str, password: str = PASSWORD) -> dict:
    body = {"portal_id": portal_id, "password": password}
    body["activation_code"] = add_code(db, portal_id)
    response = client.post(f"{AUTH}/activate", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def password_hash(db, user_id: str) -> str:
    return db(f"SELECT password_hash FROM users WHERE id = '{user_id}'")[0]["password_hash"]


def test_the_database_keeps_an_argon2id_hash(client, db) -> None:
    activate(client, db, "OGR-1002")
    stored = password_hash(db, IRMAK)
    assert stored.startswith(HASH_PREFIX)
    assert PASSWORD not in stored


def test_two_accounts_with_the_same_password_have_different_salts(client, db) -> None:
    activate(client, db, "OGR-1002")
    activate(client, db, "OGR-1003")
    irmak, defne = password_hash(db, IRMAK), password_hash(db, DEFNE)
    # $argon2id$v=19$m=...,t=...,p=...$<salt>$<hash>
    assert irmak.split("$")[4] != defne.split("$")[4]
    assert irmak != defne


def test_no_column_has_the_plain_password_after_all_auth_flows(client, db) -> None:
    pair = activate(client, db, "OGR-1002")
    login = client.post(f"{AUTH}/login", json={"portal_id": "OGR-1002", "password": PASSWORD})
    assert login.status_code == 200, login.text
    refreshed = client.post(f"{AUTH}/refresh", json={"refresh_token": pair["refresh_token"]})
    assert refreshed.status_code == 200, refreshed.text
    wrong = client.post(f"{AUTH}/login", json={"portal_id": "OGR-1003", "password": PASSWORD})
    assert wrong.status_code == 401

    assert find_text(db, PASSWORD) == []
    # The one-time code is also only a hash (access and privacy design, section 2.1).
    assert find_text(db, "ABCD-2345") == find_text(db, "ABCD2345") == []
    # Also not in another Unicode form or in lower case.
    assert find_text(db, PASSWORD.casefold()) == []


def test_the_database_keeps_no_refresh_token_in_plain_text(client, db) -> None:
    # Access and privacy design, section 7.1: Chiron keeps only refresh token hashes.
    tokens = [activate(client, db, "OGR-1002")["refresh_token"]]
    login = client.post(f"{AUTH}/login", json={"portal_id": "OGR-1002", "password": PASSWORD})
    tokens.append(login.json()["refresh_token"])
    refreshed = client.post(f"{AUTH}/refresh", json={"refresh_token": tokens[-1]})
    tokens.append(refreshed.json()["refresh_token"])

    assert db("SELECT count(*) AS n FROM refresh_tokens")[0]["n"] == 3
    for token in tokens:
        assert find_text(db, token) == []


def test_only_one_column_is_for_passwords(db) -> None:
    rows = db(
        "SELECT table_name || '.' || column_name AS name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND (column_name ILIKE '%password%' "
        "OR column_name ILIKE '%secret%' OR column_name ILIKE '%token%')"
    )
    names = {row["name"] for row in rows}
    # token_usage has token counts, not tokens.
    assert names == {
        "users.password_hash",
        "refresh_tokens.token_hash",
        "token_usage.prompt_tokens",
        "token_usage.completion_tokens",
    }

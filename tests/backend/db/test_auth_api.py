"""Tests of activateAccount, login, refreshTokens and logout (WBS-2.3, FR-02 to FR-05, FR-40).

These tests need PostgreSQL and Redis (see test_job_queue.py).
"""

import asyncio
import threading
import unicodedata
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db.session import session_factory
from app.main import add_cors, app
from app.services.auth import passwords
from code_factory import CODE, add_code

ACTIVE = "00000000-0000-0000-0000-000000000010"
NEW = "00000000-0000-0000-0000-000000000011"
PASSWORD = "mavi-kalem-42"
COOKIE = "chiron_refresh"
AUTH = "/api/v1/auth"


@pytest.fixture(scope="module")
def password_hash() -> str:
    return asyncio.run(passwords.hash_password(PASSWORD))


@pytest.fixture
def db(app_database, redis_url, sql, password_hash):
    sql(
        "INSERT INTO users (id, portal_id, role, first_name, last_name, password_hash, "
        f"activated_at) VALUES ('{ACTIVE}', 'OGR-1001', 'student', 'Elif', 'Aksoy', "
        f"'{password_hash}', now())",
        "INSERT INTO users (id, portal_id, role, first_name, last_name) "
        f"VALUES ('{NEW}', 'OGR-1002', 'student', 'Irmak', 'Yıldırım')",
    )
    add_code(sql, "OGR-1002")
    return sql


@pytest.fixture
def client(db):
    # https, because the cookie is `Secure`.
    with TestClient(app, base_url="https://testserver") as client:
        yield client


def login(client, portal_id="OGR-1001", password=PASSWORD, kind="mobile"):
    body = {"portal_id": portal_id, "password": password, "client": kind}
    return client.post(f"{AUTH}/login", json=body)


def activate(client, portal_id="OGR-1002", password=PASSWORD, kind="mobile"):
    body = {"portal_id": portal_id, "password": password, "client": kind}
    body["activation_code"] = CODE
    return client.post(f"{AUTH}/activate", json=body)


def refresh(client, token):
    return client.post(f"{AUTH}/refresh", json={"refresh_token": token})


def logout(client, token):
    return client.post(f"{AUTH}/logout", json={"refresh_token": token})


def together(*calls) -> list:
    """Run the calls at the same time in threads."""
    barrier = threading.Barrier(len(calls))

    def run(call):
        barrier.wait()
        return call()

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(run, calls))


def active_tokens(db, user_id=ACTIVE) -> int:
    return db(
        "SELECT count(*) AS n FROM refresh_tokens "
        f"WHERE user_id = '{user_id}' AND revoked_at IS NULL"
    )[0]["n"]


def assert_problem(response, status: int, code: str) -> None:
    assert response.status_code == status, response.text
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == code


# ---------------------------------------------------------------- activateAccount


def test_activation_sets_the_password_and_logs_in(client, db) -> None:
    response = activate(client)
    assert response.status_code == 200
    assert response.json().keys() == {"access_token", "refresh_token", "token_type", "expires_in"}
    (row,) = db(f"SELECT password_hash, activated_at FROM users WHERE id = '{NEW}'")
    assert row["password_hash"].startswith("$argon2id$")
    assert row["activated_at"] is not None
    assert login(client, "OGR-1002").status_code == 200


def test_unknown_and_active_accounts_give_the_same_activation_error(client) -> None:
    unknown, active = activate(client, "OGR-9999"), activate(client, "OGR-1001")
    assert_problem(unknown, 400, "activation_failed")
    assert unknown.json() == active.json()


def test_only_one_of_two_activations_works(client) -> None:
    passwords = ("mavi-kalem-42", "yesil-defter-7")
    results = together(*(lambda p=p: (p, activate(client, password=p)) for p in passwords))
    assert sorted(response.status_code for _, response in results) == [200, 400]
    winner = next(p for p, response in results if response.status_code == 200)
    assert login(client, "OGR-1002", winner).status_code == 200


@pytest.mark.parametrize("password", ["password1", "fenerbahce1907", "ogr-1002"])
def test_activation_refuses_weak_passwords(client, db, password) -> None:
    assert_problem(activate(client, password=password), 422, "weak_password")
    assert db(f"SELECT password_hash FROM users WHERE id = '{NEW}'")[0]["password_hash"] is None


def test_weak_passwords_do_not_lock_the_portal_id(client) -> None:
    for _ in range(6):
        activate(client, password="password1")
    assert activate(client).status_code == 200


@pytest.mark.parametrize(
    ("password", "status"),
    [("çşğüöıa", 422), ("çşğüöıab", 200), ("ş" * 128, 200), ("ş" * 129, 422)],
)
@pytest.mark.parametrize("form", ["NFC", "NFD"])
def test_password_length_counts_turkish_letters_once(client, password, status, form) -> None:
    response = activate(client, password=unicodedata.normalize(form, password))
    assert response.status_code == status
    if status == 422:
        assert_problem(response, 422, "validation_error")


# ---------------------------------------------------------------- login


def test_all_login_failures_give_the_same_answer(client) -> None:
    """FR-05: an unknown ID, a wrong password, an inactive account and a very long password."""
    responses = [
        login(client, "OGR-9999"),
        login(client, password="yanlis-sifre"),
        login(client, "OGR-1002"),
        login(client, password="x" * 100_000),
    ]
    for response in responses:
        assert_problem(response, 401, "login_failed")
        assert response.json() == responses[0].json()


def test_spaces_around_the_portal_id_are_ignored(client) -> None:
    assert login(client, "  OGR-1001 ").status_code == 200


@pytest.mark.parametrize("portal_id", ["", "   ", "OGR\x001001"])
def test_a_portal_id_that_is_not_possible_is_a_validation_error(client, portal_id) -> None:
    assert_problem(login(client, portal_id), 422, "validation_error")


def test_mobile_login_returns_the_refresh_token_in_the_body(client, db) -> None:
    response = login(client)
    body = response.json()
    assert (body["token_type"], body["expires_in"]) == ("bearer", 900)
    assert "set-cookie" not in response.headers
    assert response.headers["cache-control"] == "no-store"
    (row,) = db("SELECT token_hash FROM refresh_tokens")
    assert body["refresh_token"] not in row["token_hash"]


def test_web_login_returns_the_refresh_token_only_in_the_cookie(client) -> None:
    response = login(client, kind="web")
    assert "refresh_token" not in response.json()
    name, *attributes = response.headers["set-cookie"].split("; ")
    assert name.startswith(f"{COOKIE}=")
    assert {a.lower() for a in attributes} == {
        "httponly",
        "secure",
        "samesite=strict",
        "path=/api/v1/auth",
        "max-age=2592000",
    }


def test_login_deletes_the_expired_tokens_of_the_user(client, db) -> None:
    login(client)
    db("UPDATE refresh_tokens SET expires_at = now() - interval '1 second'")
    login(client)
    assert db("SELECT count(*) AS n FROM refresh_tokens")[0]["n"] == 1


def test_five_wrong_passwords_lock_the_portal_id(client) -> None:
    for _ in range(5):
        assert login(client, password="yanlis-sifre").status_code == 401
    response = login(client)
    assert_problem(response, 429, "too_many_attempts")
    assert 0 < int(response.headers["retry-after"]) <= 900
    assert_problem(activate(client, "OGR-1001"), 429, "too_many_attempts")


def test_a_login_resets_the_failed_attempts(client) -> None:
    for _ in range(2):
        for _ in range(4):
            login(client, password="yanlis-sifre")
        assert login(client).status_code == 200


def test_one_ip_address_has_20_attempts_in_a_minute(client) -> None:
    for number in range(20):
        assert login(client, f"OGR-5{number:03}").status_code == 401
    assert_problem(login(client), 429, "too_many_attempts")


def test_activation_has_the_ip_limit(client) -> None:
    for number in range(20):
        assert activate(client, f"OGR-5{number:03}").status_code == 400
    assert_problem(activate(client), 429, "too_many_attempts")


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("login", r'{"portal_id": "OGR-1001", "password": "\ud800abcdefgh"}'),
        (
            "activate",
            r'{"portal_id": "OGR-1002", "activation_code": "A", "password": "\ud800abcdefgh"}',
        ),
        (
            "activate",
            r'{"portal_id": "OGR-1002", "activation_code": "\ud800", "password": "mavi-kalem-42"}',
        ),
        ("refresh", r'{"refresh_token": "\ud800"}'),
        ("logout", r'{"refresh_token": "\ud800"}'),
    ],
)
def test_text_that_is_not_unicode_is_a_validation_error(client, path, body) -> None:
    headers = {"Content-Type": "application/json"}
    response = client.post(f"{AUTH}/{path}", content=body, headers=headers)
    assert_problem(response, 422, "validation_error")


def test_login_holds_no_database_connection_during_the_hash(client, monkeypatch) -> None:
    """A class that logs in together must not use all connections."""
    pool = session_factory().kw["bind"].pool
    in_use = []

    async def verify(password: str, password_hash: str | None) -> bool:
        in_use.append(pool.checkedout())
        return True

    monkeypatch.setattr(passwords, "verify_password", verify)
    assert login(client).status_code == 200
    assert in_use == [0]


def test_the_api_does_not_start_without_the_key(db, monkeypatch) -> None:
    monkeypatch.delenv("JWT_SECRET")
    with pytest.raises(RuntimeError, match="JWT_SECRET"), TestClient(app):
        pass


def test_the_dummy_hash_is_ready_at_startup(db) -> None:
    """Otherwise the first login with an unknown ID takes longer (FR-05)."""
    passwords.dummy_hash.cache_clear()
    with TestClient(app):
        assert passwords.dummy_hash.cache_info().currsize == 1


def test_database_errors_do_not_show_the_values(db) -> None:
    """The log must not have portal IDs or hashes (access and privacy design, section 7.3)."""

    async def fail() -> None:
        async with session_factory()() as session:
            await session.execute(text("SELECT * FROM missing WHERE id = :id"), {"id": "OGR-1001"})

    with pytest.raises(DBAPIError) as error:
        asyncio.run(fail())
    assert "OGR-1001" not in str(error.value)


# ---------------------------------------------------------------- refreshTokens


def test_refresh_gives_a_new_token_in_the_same_family(client, db) -> None:
    old = login(client).json()["refresh_token"]
    response = refresh(client, old)
    assert response.status_code == 200
    assert response.json()["refresh_token"] != old
    assert refresh(client, response.json()["refresh_token"]).status_code == 200
    assert db("SELECT count(DISTINCT family_id) AS n FROM refresh_tokens")[0]["n"] == 1
    assert active_tokens(db) == 1


def test_web_refresh_uses_the_cookie(client) -> None:
    login(client, kind="web")
    old = client.cookies[COOKIE]
    response = client.post(f"{AUTH}/refresh")
    assert response.status_code == 200
    assert "refresh_token" not in response.json()
    assert client.cookies[COOKIE] != old


def test_the_body_wins_over_the_cookie(client) -> None:
    login(client, kind="web")
    cookie = client.cookies[COOKIE]
    response = refresh(client, login(client).json()["refresh_token"])
    assert "refresh_token" in response.json()
    assert client.cookies[COOKIE] == cookie


def test_refresh_without_a_valid_token_is_unauthorized(client, db) -> None:
    assert_problem(client.post(f"{AUTH}/refresh"), 401, "unauthorized")
    assert_problem(refresh(client, "unknown"), 401, "unauthorized")
    token = login(client).json()["refresh_token"]
    db("UPDATE refresh_tokens SET expires_at = now() - interval '1 second'")
    assert_problem(refresh(client, token), 401, "unauthorized")


def test_two_tabs_can_refresh_at_the_same_time(client, db) -> None:
    token = login(client).json()["refresh_token"]
    results = together(lambda: refresh(client, token), lambda: refresh(client, token))
    assert [response.status_code for response in results] == [200, 200]
    for response in results:
        assert refresh(client, response.json()["refresh_token"]).status_code == 200
    assert db("SELECT count(DISTINCT family_id) AS n FROM refresh_tokens")[0]["n"] == 1


def test_late_reuse_revokes_all_devices_of_the_user(client, db) -> None:
    stolen = login(client).json()["refresh_token"]
    other_device = login(client).json()["refresh_token"]
    activate(client)
    refresh(client, stolen)
    db(
        "UPDATE refresh_tokens SET revoked_at = now() - interval '11 seconds' "
        "WHERE revoked_at IS NOT NULL"
    )
    assert_problem(refresh(client, stolen), 401, "unauthorized")
    assert active_tokens(db) == 0
    assert active_tokens(db, NEW) == 1
    assert_problem(refresh(client, other_device), 401, "unauthorized")


def make_old(db) -> None:
    """Move all revocations out of the 10 seconds of tolerance."""
    db(
        "UPDATE refresh_tokens SET revoked_at = now() - interval '1 hour' "
        "WHERE revoked_at IS NOT NULL"
    )


def test_old_devices_do_not_end_a_new_login_after_a_reuse(client, db) -> None:
    """The phone lost its session in the revocation of all devices. It is not a thief."""
    laptop = login(client).json()["refresh_token"]
    phone = login(client).json()["refresh_token"]
    refresh(client, laptop)
    make_old(db)
    refresh(client, laptop)
    assert active_tokens(db) == 0
    new_laptop = login(client).json()["refresh_token"]
    make_old(db)
    assert_problem(refresh(client, phone), 401, "unauthorized")
    assert refresh(client, new_laptop).status_code == 200


def test_a_token_of_an_old_logout_does_not_end_other_devices(client, db) -> None:
    """The browser did not get the answer of the logout, so it still has the cookie."""
    browser = login(client).json()["refresh_token"]
    logout(client, browser)
    make_old(db)
    phone = login(client).json()["refresh_token"]
    assert_problem(refresh(client, browser), 401, "unauthorized")
    assert refresh(client, phone).status_code == 200


# ---------------------------------------------------------------- logout


def test_logout_ends_the_session_of_only_this_device(client) -> None:
    phone = login(client).json()["refresh_token"]
    tablet = login(client).json()["refresh_token"]
    assert logout(client, phone).status_code == 204
    # A late refresh of another tab, just after the logout. It is not a stolen token.
    assert_problem(refresh(client, phone), 401, "unauthorized")
    assert refresh(client, tablet).status_code == 200


def test_a_used_token_does_not_work_after_the_logout(client) -> None:
    first = login(client).json()["refresh_token"]
    second = refresh(client, first).json()["refresh_token"]
    logout(client, second)
    assert_problem(refresh(client, first), 401, "unauthorized")


def test_logout_with_a_used_token_ends_the_whole_family(client, db) -> None:
    first = login(client).json()["refresh_token"]
    refresh(client, first)
    assert logout(client, first).status_code == 204
    assert active_tokens(db) == 0


def test_logout_at_the_same_time_as_a_refresh_leaves_no_session(client, db) -> None:
    for _ in range(10):
        token = login(client).json()["refresh_token"]
        together(lambda t=token: refresh(client, t), lambda t=token: logout(client, t))
        assert active_tokens(db) == 0


def test_web_logout_deletes_the_cookie(client, db) -> None:
    login(client, kind="web")
    assert client.post(f"{AUTH}/logout").status_code == 204
    assert COOKIE not in client.cookies
    assert active_tokens(db) == 0


def test_logout_does_not_tell_which_tokens_exist(client) -> None:
    assert client.post(f"{AUTH}/logout").status_code == 204
    assert logout(client, "unknown").status_code == 204


# ---------------------------------------------------------------- CORS


def test_cors_allows_only_the_listed_origins(monkeypatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "capacitor://localhost, https://localhost")
    api = FastAPI()
    add_cors(api)
    client = TestClient(api)
    allowed = client.get("/", headers={"Origin": "capacitor://localhost"}).headers
    assert allowed["access-control-allow-origin"] == "capacitor://localhost"
    assert allowed["access-control-expose-headers"] == "Retry-After"
    assert "access-control-allow-credentials" not in allowed
    other = client.get("/", headers={"Origin": "https://evil.example"}).headers
    assert "access-control-allow-origin" not in other

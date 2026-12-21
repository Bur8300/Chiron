"""One-time activation and reset codes (#183, FR-02, FR-05, FR-07; access-privacy.md 2.1).

These tests need PostgreSQL and Redis. The people come from test_dashboard_api.py: Murat
teaches Elif (10-A) and Irmak (10-B), Nurcan teaches Can (10-A). Ayşe has Elif, Irmak, Derya
and Murat in her group.
"""

import asyncio
import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from test_dashboard_api import (
    AYSE,
    CAN,
    CLASS_10A,
    CLASS_10B,
    DERYA,
    ELIF,
    IRMAK,
    KEMAL,
    MURAT,
    NURCAN,
    SEED,
    bearer,
)

from app.db.session import session_factory
from app.main import app
from app.services.auth import passwords
from app.services.portal import MockPortal, setup
from code_factory import CODE, add_code

AUTH = "/api/v1/auth"
PASSWORD, NEW_PASSWORD = "mavi-kalem-42", "yesil-defter-7"
FORMAT = re.compile(r"^[2-9A-HJKMNP-Z]{4}-[2-9A-HJKMNP-Z]{4}$")


@pytest.fixture
def db(app_database, redis_url, sql):
    sql(
        SEED,
        "INSERT INTO teacher_administrators (teacher_id, administrator_id) "
        f"VALUES ('{MURAT}', '{AYSE}'), ('{NURCAN}', '{KEMAL}')",
    )
    return sql


@pytest.fixture
def client(db):
    with TestClient(app, base_url="https://testserver") as client:
        yield client


def issue(client, user, purpose="activation", staff=MURAT, role="teacher"):
    return client.post(
        f"/api/v1/users/{user}/access-codes", json={"purpose": purpose}, headers=bearer(staff, role)
    )


def bulk(client, staff=MURAT, role="teacher", **body):
    body = {"purpose": "activation"} | body
    return client.post("/api/v1/users/access-codes/bulk", json=body, headers=bearer(staff, role))


def activate(client, portal_id="OGR-1001", code=CODE, password=PASSWORD):
    body = {"portal_id": portal_id, "activation_code": code, "password": password}
    return client.post(f"{AUTH}/activate", json=body)


def reset(client, portal_id="OGR-1001", code=CODE, password=NEW_PASSWORD):
    body = {"portal_id": portal_id, "reset_code": code, "password": password}
    return client.post(f"{AUTH}/reset-password", json=body)


def login(client, password, portal_id="OGR-1001"):
    return client.post(f"{AUTH}/login", json={"portal_id": portal_id, "password": password})


def together(*calls) -> list:
    barrier = threading.Barrier(len(calls))

    def run(call):
        barrier.wait()
        return call()

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(run, calls))


@pytest.fixture
def active(client, db):
    """Elif has an active account."""
    add_code(db, "OGR-1001")
    assert activate(client).status_code == 200


# ---------------------------------------------------------------- issue


def test_the_api_shows_the_code_one_time_and_keeps_a_hash(client, db):
    response = issue(client, ELIF)

    assert response.status_code == 201, response.text
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert FORMAT.match(body["code"])
    assert (body["user_id"], body["portal_id"], body["full_name"], body["purpose"]) == (
        ELIF,
        "OGR-1001",
        "Elif Aksoy",
        "activation",
    )
    left = datetime.fromisoformat(body["expires_at"]) - datetime.now(UTC)
    assert timedelta(days=13, hours=23) < left <= timedelta(days=14)
    (row,) = db("SELECT code_hash, created_by::text FROM activation_codes")
    # A short code needs a slow hash. A fast hash of 8 characters is easy to break.
    assert row["code_hash"].startswith("$argon2id$")
    assert row["created_by"] == MURAT


def test_the_code_of_the_api_activates_the_account(client, db):
    code = issue(client, ELIF).json()["code"]

    assert activate(client, code=code).status_code == 200
    assert login(client, PASSWORD).status_code == 200
    assert db("SELECT used_at FROM activation_codes")[0]["used_at"] is not None


def test_two_codes_at_the_same_time_leave_one_active_code(client, db):
    responses = together(*[lambda: issue(client, ELIF)] * 4)

    assert [response.status_code for response in responses] == [201] * 4
    assert db("SELECT count(*) AS n FROM activation_codes")[0]["n"] == 1


def test_a_new_code_does_not_change_the_code_of_another_purpose_or_user(client, db):
    unused = "SELECT count(*) AS n FROM activation_codes WHERE used_at IS NULL"
    for user in (ELIF, IRMAK):
        assert issue(client, user).status_code == 201
    # Elif is active now. The unused activation code stays in the table.
    db(f"UPDATE users SET password_hash = 'x', activated_at = now() WHERE id = '{ELIF}'")
    assert issue(client, ELIF, "password_reset").status_code == 201

    assert issue(client, ELIF, "password_reset").status_code == 201
    assert db(unused)[0]["n"] == 3


def test_a_code_that_the_user_cannot_use_is_refused(client, db, active):
    """The same rule as for the bulk request, but with an answer that tells the reason."""
    before = db("SELECT count(*) AS n FROM activation_codes")

    for user, purpose, code in [
        (ELIF, "activation", "account_already_active"),
        (IRMAK, "password_reset", "account_not_active"),
    ]:
        response = issue(client, user, purpose)
        assert (response.status_code, response.json()["code"]) == (409, code)
    # A person outside the scope stays unknown, also with a wrong purpose (FR-07).
    assert issue(client, CAN, "password_reset").status_code == 404
    assert db("SELECT count(*) AS n FROM activation_codes") == before


def test_an_administrator_gives_a_code_to_a_teacher_of_the_group(client):
    assert issue(client, MURAT, staff=AYSE, role="administrator").status_code == 201
    assert issue(client, NURCAN, staff=AYSE, role="administrator").status_code == 404
    assert issue(client, AYSE, staff=AYSE, role="administrator").status_code == 404


# ---------------------------------------------------------------- bulk


def test_a_teacher_gets_the_codes_of_the_assigned_students_of_a_class(client):
    response = bulk(client, class_id=CLASS_10A)

    assert response.status_code == 201, response.text
    assert response.headers["cache-control"] == "no-store"
    assert [row["user_id"] for row in response.json()] == [ELIF]  # Not Can: Nurcan teaches him.


def test_bulk_leaves_out_users_outside_the_scope(client, db):
    response = bulk(client, user_ids=[IRMAK, CAN, ELIF, NURCAN])

    assert [row["user_id"] for row in response.json()] == [ELIF, IRMAK]  # Ordered by name.
    assert db("SELECT count(*) AS n FROM activation_codes")[0]["n"] == 2


def test_bulk_codes_of_an_administrator_can_include_teachers(client):
    response = bulk(client, AYSE, "administrator", user_ids=[MURAT, DERYA, CAN])

    assert [row["user_id"] for row in response.json()] == [DERYA, MURAT]


def test_bulk_gives_codes_only_to_users_who_can_use_them(client, active):
    """An active account needs no activation code. An inactive account has no password to reset."""
    both = [ELIF, IRMAK]

    assert [r["user_id"] for r in bulk(client, user_ids=both).json()] == [IRMAK]
    codes = bulk(client, user_ids=both, purpose="password_reset").json()
    assert [r["user_id"] for r in codes] == [ELIF]


def test_a_class_without_assigned_students_gives_an_empty_list(client):
    response = bulk(client, NURCAN, class_id=CLASS_10B)

    assert (response.status_code, response.json()) == (201, [])


@pytest.mark.parametrize(
    "target",
    [{}, {"user_ids": []}, {"user_ids": [ELIF, ELIF]}, {"class_id": CLASS_10A, "user_ids": [ELIF]}],
    ids=["none", "empty", "duplicate", "both"],
)
def test_bulk_needs_exactly_one_target(client, target):
    response = bulk(client, **target)

    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"


# ---------------------------------------------------------------- activate


@pytest.mark.parametrize("typed", ["ABCD-2345", "abcd2345", " abcd 2345 "])
def test_a_user_can_type_the_code_without_the_exact_format(client, db, typed):
    add_code(db, "OGR-1001")

    assert activate(client, code=typed).status_code == 200


def test_all_activation_failures_give_the_same_answer(client, db):
    """FR-05: the answer does not tell which portal IDs exist or are active."""
    add_code(db, "OGR-1001")
    assert activate(client).status_code == 200  # Active, and the code is used.
    add_code(db, "OGR-1002")
    db("UPDATE activation_codes SET expires_at = now() WHERE used_at IS NULL")  # Expired.
    add_code(db, "OGR-1003")
    add_code(db, "OGR-1004", "password_reset")

    responses = {
        "unknown": activate(client, "OGR-9999"),
        "used": activate(client, "OGR-1001"),
        "expired": activate(client, "OGR-1002"),
        "wrong": activate(client, "OGR-1003", "WXYZ-6789"),
        "short": activate(client, "OGR-1003", "A"),
        "other purpose": activate(client, "OGR-1004"),
        "no code": activate(client, "OGT-2001"),
    }
    for name, response in responses.items():
        assert response.status_code == 400, name
        assert response.json() == responses["unknown"].json(), name
    assert responses["unknown"].json()["code"] == "activation_failed"
    active = db("SELECT portal_id FROM users WHERE password_hash IS NOT NULL")
    assert [row["portal_id"] for row in active] == ["OGR-1001"]


def test_a_failed_activation_does_not_use_the_code(client, db):
    add_code(db, "OGR-1001")

    assert activate(client, code="WXYZ-6789").status_code == 400
    assert activate(client, password="password1").status_code == 422
    assert activate(client).status_code == 200


def test_activation_without_a_code_is_a_validation_error(client, db):
    add_code(db, "OGR-1001")

    response = client.post(f"{AUTH}/activate", json={"portal_id": "OGR-1001", "password": PASSWORD})
    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"


# ---------------------------------------------------------------- reset


def test_a_reset_changes_the_password_and_ends_the_other_sessions(client, db, active):
    old = login(client, PASSWORD).json()["refresh_token"]
    before = db(f"SELECT activated_at FROM users WHERE id = '{ELIF}'")[0]["activated_at"]
    add_code(db, "OGR-1001", "password_reset")

    response = reset(client)

    assert response.status_code == 200, response.text
    assert client.post(f"{AUTH}/refresh", json={"refresh_token": old}).status_code == 401
    new = {"refresh_token": response.json()["refresh_token"]}
    assert client.post(f"{AUTH}/refresh", json=new).status_code == 200
    assert login(client, PASSWORD).status_code == 401
    assert login(client, NEW_PASSWORD).status_code == 200
    # The account was active before, so the activation time stays.
    assert db(f"SELECT activated_at FROM users WHERE id = '{ELIF}'")[0]["activated_at"] == before


def test_all_reset_failures_give_the_same_answer_and_keep_the_password(client, db, active):
    add_code(db, "OGR-1001", code="WXYZ-6789")  # An activation code of an active account.
    add_code(db, "OGR-1002", "password_reset")  # The account is not active.

    responses = [
        reset(client, "OGR-9999"),
        reset(client, "OGR-1001", "WXYZ-6789"),
        reset(client, "OGR-1002"),
    ]
    for response in responses:
        assert response.status_code == 400
        assert response.json() == responses[0].json()
    assert login(client, PASSWORD).status_code == 200


def test_only_one_of_two_resets_works(client, db, active):
    add_code(db, "OGR-1001", "password_reset")

    results = together(lambda: reset(client), lambda: reset(client, password="mor-kalem-99"))

    assert sorted(response.status_code for response in results) == [200, 400]


def test_a_login_during_a_reset_starts_no_session(client, db, active, monkeypatch):
    """The login checks the old password, then the reset commits, then the login continues."""
    db("DELETE FROM refresh_tokens")
    code = add_code(db, "OGR-1001", "password_reset")
    verify = passwords.verify_password
    resets = []

    async def verify_then_reset(password, password_hash):
        correct = await verify(password, password_hash)
        if password == PASSWORD and not resets:
            resets.append(None)  # Only for the login, not for the check of the reset code.
            resets.append(await asyncio.to_thread(reset, client, "OGR-1001", code))
        return correct

    monkeypatch.setattr(passwords, "verify_password", verify_then_reset)
    response = login(client, PASSWORD)

    assert resets[1].status_code == 200
    assert (response.status_code, response.json()["code"]) == (401, "login_failed")
    # Only the session of the reset.
    assert db("SELECT count(*) AS n FROM refresh_tokens WHERE revoked_at IS NULL")[0]["n"] == 1


def test_a_reset_refuses_a_weak_password(client, db, active):
    add_code(db, "OGR-1001", "password_reset")

    response = reset(client, password="password1")
    assert (response.status_code, response.json()["code"]) == (422, "weak_password")
    assert reset(client).status_code == 200


def test_resets_and_logins_share_the_attempts_of_the_portal_id(client, db, active):
    add_code(db, "OGR-1001", "password_reset")
    for _ in range(3):
        assert login(client, "yanlis-sifre").status_code == 401
    for _ in range(2):
        assert reset(client, code="WXYZ-6789").status_code == 400

    assert reset(client).status_code == 429


# ---------------------------------------------------------------- setup import


def run_setup() -> None:
    try:
        asyncio.run(setup.main())
    finally:
        session_factory.cache_clear()


def test_the_setup_import_prints_codes_for_administrators_who_are_not_active(
    app_database, redis_url, sql, capsys, caplog, monkeypatch
):
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(setup, "get_portal", MockPortal)
    run_setup()
    codes = dict(re.findall(r"(YON-\d+)\s+(\S+)", capsys.readouterr().out))

    admins = sql("SELECT portal_id FROM users WHERE role = 'administrator' ORDER BY portal_id")
    assert sorted(codes) == [row["portal_id"] for row in admins]
    assert all(FORMAT.match(code) for code in codes.values())
    assert not [code for code in codes.values() if code in caplog.text]
    first, *others = sorted(codes)
    with TestClient(app, base_url="https://testserver") as client:
        assert activate(client, first, codes[first]).status_code == 200
    session_factory.cache_clear()

    # A later run gives new codes, but not to an administrator with an active account.
    run_setup()
    again = dict(re.findall(r"(YON-\d+)\s+(\S+)", capsys.readouterr().out))
    assert sorted(again) == others

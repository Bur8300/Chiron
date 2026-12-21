"""Security tests of the one-time activation and reset codes (#196; #183, FR-02, FR-05, FR-07).

The rules come from docs/design/access-privacy.md, sections 2.1 and 4, and from
contracts/openapi.yaml (createAccessCode, createBulkAccessCodes, activateAccount,
resetPassword).

#183 builds the codes. Until then every test here fails, so the module is a strict xfail:
when #183 lands, these tests pass, CI fails on XPASS, and the #183 PR removes `pytestmark`.
"""

import re
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from test_dashboard_api import (
    AYSE,
    CAN,
    CLASS_10A,
    DERYA,
    ELIF,
    HAKAN,
    IRMAK,
    KEMAL,
    MURAT,
    NURCAN,
    SEED,
    bearer,
)

from app.main import app

pytestmark = pytest.mark.xfail(strict=True, reason="#183: the one-time codes are not built yet")

AUTH = "/api/v1/auth"
PASSWORD = "mavi-kalem-42"
# 8 characters without 0, O, 1, I and L (access-privacy.md section 2.1).
CODE = re.compile(r"^[A-HJKMNP-Z2-9]{4}-[A-HJKMNP-Z2-9]{4}$")
GROUPS = f"""
INSERT INTO teacher_administrators (teacher_id, administrator_id) VALUES
    ('{MURAT}', '{AYSE}'),
    ('{HAKAN}', '{AYSE}'),
    ('{NURCAN}', '{KEMAL}');
"""


@pytest.fixture
def db(app_database, redis_url, sql):
    sql(SEED)
    sql(GROUPS)
    return sql


@pytest.fixture
def client(db):
    with TestClient(app, base_url="https://testserver") as client:
        yield client


def issue(client, staff, role, user, purpose="activation"):
    return client.post(
        f"/api/v1/users/{user}/access-codes", json={"purpose": purpose}, headers=bearer(staff, role)
    )


def code_for(client, user, purpose="activation", staff=MURAT, role="teacher") -> str:
    response = issue(client, staff, role, user, purpose)
    assert response.status_code == 201, response.text
    return response.json()["code"]


def activate(client, portal_id, code, password=PASSWORD):
    body = {"portal_id": portal_id, "activation_code": code, "password": password}
    body["client"] = "mobile"
    return client.post(f"{AUTH}/activate", json=body)


def reset(client, portal_id, code, password="yesil-defter-7"):
    body = {"portal_id": portal_id, "reset_code": code, "password": password, "client": "mobile"}
    return client.post(f"{AUTH}/reset-password", json=body)


def problem(response, status: int, code: str) -> dict:
    assert response.status_code == status, response.text
    assert response.json()["code"] == code
    return response.json()


# ---------------------------------------------------------------- issue (FR-02, NFR-04)


def test_a_code_has_8_safe_characters_and_14_days(client, db):
    response = issue(client, MURAT, "teacher", ELIF)

    assert response.status_code == 201, response.text
    body = response.json()
    assert (body["user_id"], body["portal_id"], body["purpose"]) == (ELIF, "OGR-1001", "activation")
    assert CODE.match(body["code"]), body["code"]
    expires = datetime.fromisoformat(body["expires_at"])
    assert abs(expires - (datetime.now(UTC) + timedelta(days=14))) < timedelta(minutes=5)
    # The database keeps only the hash.
    (row,) = db(f"SELECT code_hash FROM activation_codes WHERE user_id = '{ELIF}'")
    assert body["code"] not in row["code_hash"]
    assert body["code"].replace("-", "") not in row["code_hash"]


def test_a_code_works_one_time(client):
    code = code_for(client, ELIF)

    assert activate(client, "OGR-1001", code).status_code == 200
    first = problem(activate(client, "OGR-1001", code, "yesil-defter-7"), 400, "activation_failed")
    # A used code and an unknown portal ID give the same answer (FR-05).
    assert first == activate(client, "OGR-9999", code).json()


def test_a_new_code_makes_the_old_code_invalid(client):
    old = code_for(client, ELIF)
    new = code_for(client, ELIF)

    problem(activate(client, "OGR-1001", old), 400, "activation_failed")
    assert activate(client, "OGR-1001", new).status_code == 200


def test_an_expired_code_does_not_work(client, db):
    code = code_for(client, ELIF)
    db(
        "UPDATE activation_codes SET expires_at = now() - interval '1 second' "
        f"WHERE user_id = '{ELIF}'"
    )

    expired = problem(activate(client, "OGR-1001", code), 400, "activation_failed")
    assert expired == activate(client, "OGR-9999", code).json()


def test_activation_without_a_code_is_refused(client, db):
    code_for(client, ELIF)  # The account has a valid code, but the request does not send it.

    body = {"portal_id": "OGR-1001", "password": PASSWORD, "client": "mobile"}
    assert client.post(f"{AUTH}/activate", json=body).status_code == 422
    (row,) = db(f"SELECT activated_at FROM users WHERE id = '{ELIF}'")
    assert row["activated_at"] is None


def test_a_code_works_only_for_its_own_student(client):
    irmak = code_for(client, IRMAK)

    problem(activate(client, "OGR-1001", irmak), 400, "activation_failed")
    assert activate(client, "OGR-1002", irmak).status_code == 200


# ---------------------------------------------------------------- purpose (scope)


def test_an_activation_code_cannot_reset_a_password(client):
    code = code_for(client, ELIF)
    assert activate(client, "OGR-1001", code).status_code == 200
    activation = code_for(client, ELIF)

    problem(reset(client, "OGR-1001", activation), 400, "activation_failed")


def test_a_reset_code_cannot_activate_an_account(client):
    code = code_for(client, ELIF, "password_reset")

    problem(activate(client, "OGR-1001", code), 400, "activation_failed")
    assert activate(client, "OGR-1001", code_for(client, ELIF)).status_code == 200


def test_a_reset_ends_all_sessions_and_logs_in(client):
    tokens = activate(client, "OGR-1001", code_for(client, ELIF)).json()
    code = code_for(client, ELIF, "password_reset")

    response = reset(client, "OGR-1001", code)

    assert response.status_code == 200, response.text
    old = client.post(f"{AUTH}/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert old.status_code == 401
    login = {"portal_id": "OGR-1001", "password": "yesil-defter-7", "client": "mobile"}
    assert client.post(f"{AUTH}/login", json=login).status_code == 200
    problem(reset(client, "OGR-1001", code, "mor-kalem-99"), 400, "activation_failed")


# ---------------------------------------------------------------- rate limit (section 4)


def test_five_wrong_codes_lock_the_portal_id(client):
    code = code_for(client, ELIF)
    for _ in range(5):
        problem(activate(client, "OGR-1001", "AAAA-BBBB"), 400, "activation_failed")

    # The right code is also refused while the portal ID is locked.
    response = activate(client, "OGR-1001", code)
    problem(response, 429, "too_many_attempts")
    assert 0 < int(response.headers["retry-after"]) <= 900


def test_five_wrong_reset_codes_lock_the_portal_id(client):
    assert activate(client, "OGR-1001", code_for(client, ELIF)).status_code == 200
    code = code_for(client, ELIF, "password_reset")
    for _ in range(5):
        problem(reset(client, "OGR-1001", "AAAA-BBBB"), 400, "activation_failed")

    problem(reset(client, "OGR-1001", code), 429, "too_many_attempts")


# ---------------------------------------------------------------- who issues codes (FR-07)


@pytest.mark.parametrize(
    "user",
    [
        CAN,  # A student of another Kimya teacher (Nurcan).
        DERYA,  # A student without a teacher.
        NURCAN,  # A teacher.
        AYSE,  # An administrator.
    ],
    ids=["student_of_another_teacher", "student_without_teacher", "teacher", "administrator"],
)
def test_a_teacher_issues_codes_only_for_assigned_students(client, db, user):
    assert issue(client, MURAT, "teacher", ELIF).status_code == 201

    problem(issue(client, MURAT, "teacher", user), 404, "not_found")
    assert not db(f"SELECT id FROM activation_codes WHERE user_id = '{user}'")


def test_an_administrator_issues_codes_for_the_own_group(client, db):
    assert issue(client, AYSE, "administrator", DERYA).status_code == 201
    assert issue(client, AYSE, "administrator", MURAT).status_code == 201

    for user in (CAN, NURCAN, KEMAL):  # The group of Kemal, and Kemal.
        problem(issue(client, AYSE, "administrator", user), 404, "not_found")
    others = f"'{CAN}', '{NURCAN}', '{KEMAL}'"
    assert not db(f"SELECT id FROM activation_codes WHERE user_id IN ({others})")


def test_a_student_cannot_issue_codes(client):
    assert issue(client, MURAT, "teacher", ELIF).status_code == 201

    assert issue(client, IRMAK, "student", ELIF).status_code == 403


def test_bulk_codes_of_a_class_are_only_for_assigned_students(client):
    response = client.post(
        "/api/v1/users/access-codes/bulk",
        json={"purpose": "activation", "class_id": CLASS_10A},
        headers=bearer(MURAT, "teacher"),
    )

    # 10-A has Elif (Murat) and Can (Nurcan). Murat gets a code only for Elif.
    assert response.status_code == 201, response.text
    assert [row["user_id"] for row in response.json()] == [ELIF]
    assert all(CODE.match(row["code"]) for row in response.json())

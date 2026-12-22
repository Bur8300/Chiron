"""The logs have no passwords, tokens or personal values (WBS-10.3, NFR-04).

Access and privacy design, section 7.3: "the logs do not have passwords, tokens, file contents,
questions or answers". tests/backend/ai/test_gateway_privacy.py checks the gateway. These tests
check the authentication flows and the account deletion. Part 2 of WBS-10.3 adds the questions,
the answers and the file contents (PR #126, PR #148).

The access log of uvicorn does not run in the test client. It has the path, the status code and
the client IP address. The paths have only IDs (section 7.3).
"""

import asyncio
import logging

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db.session import session_factory
from code_factory import add_code
from security_db import AUTH, AYSE, ELIF, bearer

PASSWORD = "Kırmızı-kalem-2026"
QUESTION = "Atom modelim hakkında gizli soru"


@pytest.fixture
def logs(caplog: pytest.LogCaptureFixture) -> pytest.LogCaptureFixture:
    caplog.set_level(logging.DEBUG)
    return caplog


def log_text(caplog: pytest.LogCaptureFixture) -> str:
    """The messages and the tracebacks of all records."""
    lines = []
    for record in caplog.records:
        lines.append(record.getMessage())
        if record.exc_info:
            lines.append(logging.Formatter().formatException(record.exc_info))
    return "\n".join(lines)


def test_the_auth_flows_log_no_password_and_no_token(client, db, logs) -> None:
    body = {"portal_id": "OGR-1002", "password": PASSWORD}
    code = add_code(db, "OGR-1002")
    pair = client.post(f"{AUTH}/activate", json=body | {"activation_code": code})
    assert pair.status_code == 200, pair.text
    login = client.post(f"{AUTH}/login", json={"portal_id": "OGR-1002", "password": PASSWORD})
    refresh_token = login.json()["refresh_token"]
    refreshed = client.post(f"{AUTH}/refresh", json={"refresh_token": refresh_token})
    assert refreshed.status_code == 200, refreshed.text
    # A wrong password of an active account and a logout of the first session.
    wrong = client.post(f"{AUTH}/login", json={"portal_id": "OGR-1002", "password": PASSWORD + "x"})
    assert wrong.status_code == 401
    logout = client.post(f"{AUTH}/logout", json={"refresh_token": pair.json()["refresh_token"]})
    assert logout.status_code == 204
    # Reuse detection: the rotated token comes again after the tolerance of 10 seconds.
    db(
        "UPDATE refresh_tokens SET revoked_at = now() - interval '1 minute' "
        "WHERE revoked_at IS NOT NULL"
    )
    reused = client.post(f"{AUTH}/refresh", json={"refresh_token": refresh_token})
    assert reused.status_code == 401
    # The API ended all sessions of the user, also the one with the new token.
    after = client.post(
        f"{AUTH}/refresh", json={"refresh_token": refreshed.json()["refresh_token"]}
    )
    assert after.status_code == 401

    logged = log_text(logs)
    secrets = [
        code,
        PASSWORD,
        PASSWORD + "x",
        pair.json()["access_token"],
        pair.json()["refresh_token"],
        refresh_token,
        refreshed.json()["refresh_token"],
    ]
    assert [secret for secret in secrets if secret in logged] == []


def test_the_account_deletion_logs_no_name_and_no_content(client, db, logs) -> None:
    db(
        "INSERT INTO questions (student_id, course_id, question, answer, has_answer) "
        f"SELECT '{ELIF}', id, '{QUESTION}', 'Cevap', true FROM courses"
    )
    response = client.delete(f"/api/v1/admin/users/{ELIF}", headers=bearer(AYSE, "administrator"))
    assert response.status_code == 204

    logged = log_text(logs)
    assert [value for value in ("Elif", "Aksoy", "OGR-1001", QUESTION) if value in logged] == []


def test_a_database_error_does_not_list_the_values_of_the_query(app_database) -> None:
    # SQLAlchemy adds the values of a failed query to the error text. hide_parameters stops it.
    # The text of the driver or of PostgreSQL can still show one bad value (finding F-3 of
    # docs/testing/security-privacy.md). This test checks only the part of SQLAlchemy.
    async def failing_query() -> str:
        async with session_factory()() as session:
            try:
                # Division by zero: an error of PostgreSQL with a text value in the query.
                await session.execute(
                    text("SELECT CAST(:question AS text), 1 / 0"), {"question": QUESTION}
                )
            except DBAPIError as error:
                return str(error)
        raise AssertionError("The query did not fail.")

    message = asyncio.run(failing_query())
    assert "[SQL parameters hidden due to hide_parameters=True]" in message
    assert "division by zero" in message
    assert QUESTION not in message

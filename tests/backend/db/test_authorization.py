"""The access matrix: the role check of every operation (WBS-2.2, access design section 6).

The roles come from `x-roles` in `contracts/openapi.yaml`, so each new route is checked
without a change here. The data checks (`x-access`: another user's data) are in the tests of
each feature; the module docstring of this file lists them for the operations of today.

Data checks of the operations of today:
- getJob, retryJob (`own`): test_job_api.py, `test_job_of_another_user_is_not_found` and
  `test_retry_a_job_of_another_student`.
- getMe (`self`): test_me_api.py, `test_the_role_comes_from_the_database`.
- The course check (`own`): test_me_api.py, `test_other_courses_are_not_found`.
- The conversation operations (`own`): test_conversations_api.py,
  `test_conversation_of_another_student_is_not_found`.
- The administrator operations (`assigned`): test_admin_api.py, `..._outside_the_group_...`
  and `test_administrator_accounts_cannot_be_deleted`.
"""

import uuid
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from app.db.models import User
from app.main import app
from app.services.auth.sessions import create_access_token

CONTRACT = yaml.safe_load(
    (Path(__file__).resolve().parents[3] / "contracts" / "openapi.yaml").read_text(encoding="utf-8")
)
SUBJECT = "00000000-0000-0000-0000-000000000001"
USERS = {
    "student": "00000000-0000-0000-0000-000000000010",
    "teacher": "00000000-0000-0000-0000-000000000011",
    "administrator": "00000000-0000-0000-0000-000000000013",
}
NOT_A_USER = "00000000-0000-0000-0000-000000000099"


def protected_operations():
    """Each route of the application with `x-roles` in the contract.

    The routes come from the OpenAPI of the application. `app.routes` does not list the routes
    of the included routers in FastAPI 0.162 (they are `_IncludedRouter` objects).
    """
    for path, item in app.openapi()["paths"].items():
        for method in item:
            operation = CONTRACT["paths"][path][method]
            if "x-roles" in operation:
                yield pytest.param(
                    method.upper(), path, set(operation["x-roles"]), id=operation["operationId"]
                )


OPERATIONS = list(protected_operations())


@pytest.fixture
def client(app_database, redis_url, sql):
    sql(
        f"INSERT INTO subjects (id, name) VALUES ('{SUBJECT}', 'Kimya')",
        "INSERT INTO users (id, portal_id, role, first_name, last_name, class_id, subject_id) "
        f"VALUES ('{USERS['student']}', 'OGR-1001', 'student', 'Elif', 'Aksoy', NULL, NULL), "
        f"('{USERS['teacher']}', 'OGT-2001', 'teacher', 'Murat', 'Ercan', NULL, '{SUBJECT}'), "
        f"('{USERS['administrator']}', 'YON-3001', 'administrator', 'Ayşe', 'Tunç', NULL, NULL)",
    )
    with TestClient(app) as client:
        yield client


def call(client: TestClient, method: str, path: str, user_id: str | None, role: str = "student"):
    """Call the route with a random ID in each path parameter, and no body."""
    for name in [part[1:-1] for part in path.split("/") if part.startswith("{")]:
        path = path.replace(f"{{{name}}}", str(uuid.uuid4()))
    headers = {}
    if user_id:
        token = create_access_token(User(id=uuid.UUID(user_id), role=role))
        headers["Authorization"] = f"Bearer {token}"
    return client.request(method, path, headers=headers)


def test_the_matrix_has_the_operations_of_today() -> None:
    # A guard: if the routes cannot be read, the tests below must not pass with no cases.
    ids = {param.id for param in OPERATIONS}
    assert {"getMe", "getJob", "retryJob", "getAssignments", "deleteUser"} <= ids


@pytest.mark.parametrize(("method", "path", "roles"), OPERATIONS)
def test_without_a_valid_login_the_answer_is_401(client, method, path, roles) -> None:
    for user_id in (None, NOT_A_USER):  # No token, and the token of a user that does not exist.
        response = call(client, method, path, user_id)
        assert response.status_code == 401, response.text
        assert response.json()["code"] == "unauthorized"


@pytest.mark.parametrize("role", sorted(USERS))
@pytest.mark.parametrize(("method", "path", "roles"), OPERATIONS)
def test_each_role_gets_only_the_operations_of_the_contract(
    client, method, path, roles, role
) -> None:
    response = call(client, method, path, USERS[role], role)
    if role in roles:
        # The role check passes. The random IDs then give 404, or the missing body gives 422.
        assert response.status_code not in (401, 403), response.text
    else:
        assert response.status_code == 403, response.text
        assert response.json()["code"] == "forbidden"


@pytest.mark.parametrize(("method", "path", "roles"), OPERATIONS)
def test_the_role_comes_from_the_database_not_from_the_token(client, method, path, roles) -> None:
    # A teacher with a token that says "administrator" or "student" still has the teacher role.
    if "teacher" in roles:
        pytest.skip("Teachers can call this operation.")
    for claimed in sorted(roles):
        response = call(client, method, path, USERS["teacher"], claimed)
        assert response.status_code == 403, response.text

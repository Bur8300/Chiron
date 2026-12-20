from pathlib import Path

import pytest
import yaml
from openapi_spec_validator import validate

from app.db.models import MAX_SOURCE_BYTES
from app.main import app

CONTRACT_PATH = Path(__file__).resolve().parents[2] / "contracts" / "openapi.yaml"
HTTP_METHODS = {"get", "post", "put", "patch", "delete"}
PUBLIC_OPERATIONS = {
    "getHealth",
    "activateAccount",
    "login",
    "resetPassword",
    "refreshTokens",
    "logout",
}
ROLES = {"student", "teacher", "administrator"}
ACCESS_CHECKS = {"self", "own", "assigned", "none"}


@pytest.fixture(scope="module")
def contract() -> dict:
    return yaml.safe_load(CONTRACT_PATH.read_text(encoding="utf-8"))


def operations(contract: dict):
    for path, item in contract["paths"].items():
        for method, operation in item.items():
            if method in HTTP_METHODS:
                yield path, method, operation


def test_contract_is_valid_openapi(contract: dict) -> None:
    validate(contract)


def test_operation_ids_are_unique(contract: dict) -> None:
    ids = [operation["operationId"] for _, _, operation in operations(contract)]
    assert len(ids) == len(set(ids))


def test_protected_operations_document_unauthorized(contract: dict) -> None:
    for path, method, operation in operations(contract):
        if operation.get("security") == []:
            continue
        assert "401" in operation["responses"], f"{method.upper()} {path}"


def test_only_allowed_operations_are_public(contract: dict) -> None:
    public = {
        operation["operationId"]
        for _, _, operation in operations(contract)
        if operation.get("security") == []
    }
    assert public == PUBLIC_OPERATIONS


def test_protected_operations_declare_roles_and_access(contract: dict) -> None:
    for path, method, operation in operations(contract):
        if operation["operationId"] in PUBLIC_OPERATIONS:
            continue
        name = f"{method.upper()} {path}"
        roles = operation.get("x-roles")
        assert roles, name
        assert set(roles) <= ROLES, name
        assert operation.get("x-access") in ACCESS_CHECKS, name
        if set(roles) != ROLES or operation["x-access"] != "self":
            assert "403" in operation["responses"], name


def test_error_responses_use_problem_json(contract: dict) -> None:
    shared = contract["components"]["responses"]
    for path, method, operation in operations(contract):
        for status, response in operation["responses"].items():
            if not status.startswith(("4", "5")):
                continue
            if "$ref" in response:
                response = shared[response["$ref"].rsplit("/", 1)[-1]]
            assert list(response["content"]) == ["application/problem+json"], (
                f"{method.upper()} {path} {status}"
            )


def test_api_paths_use_version_prefix(contract: dict) -> None:
    for path in contract["paths"]:
        assert path == "/health" or path.startswith("/api/v1/"), path


def test_every_backend_route_is_in_contract(contract: dict) -> None:
    # The OpenAPI of the app, not `app.routes`: in FastAPI 0.162 `app.routes` does not list the
    # routes of the included routers, so the test checked only /health.
    routes = app.openapi()["paths"]
    assert "/api/v1/me" in routes  # A guard against an empty list of routes.
    for path, item in routes.items():
        assert path in contract["paths"], path
        for method in item:
            assert method in contract["paths"][path], f"{method.upper()} {path}"


# ---------------------------------------------------------------- access design (WBS-2.1)

REFRESH_COOKIE = "chiron_refresh"


def operation(contract: dict, operation_id: str) -> dict:
    for _, _, item in operations(contract):
        if item["operationId"] == operation_id:
            return item
    raise KeyError(operation_id)


def test_login_and_activate_document_rate_limit(contract: dict) -> None:
    for operation_id in ("login", "activateAccount", "resetPassword"):
        assert "429" in operation(contract, operation_id)["responses"], operation_id


def test_password_rules_match_access_design(contract: dict) -> None:
    password = contract["components"]["schemas"]["ActivateRequest"]["properties"]["password"]
    assert password["minLength"] == 8
    assert password["maxLength"] == 128


def test_refresh_and_logout_accept_the_refresh_cookie(contract: dict) -> None:
    for operation_id in ("refreshTokens", "logout"):
        item = operation(contract, operation_id)
        shared = contract["components"]["parameters"]
        parameters = [
            shared[p["$ref"].rsplit("/", 1)[-1]] if "$ref" in p else p
            for p in item.get("parameters", [])
        ]
        cookies = [p["name"] for p in parameters if p["in"] == "cookie"]
        assert cookies == [REFRESH_COOKIE], operation_id
        assert item["requestBody"]["required"] is False, operation_id


def test_contract_and_database_use_the_same_source_limit(contract: dict) -> None:
    """The contract and the CHECK constraint of sources give the same limit (FR-13)."""
    size = contract["components"]["schemas"]["Source"]["properties"]["size_bytes"]
    assert size["maximum"] == MAX_SOURCE_BYTES


def test_source_file_operations_document_storage_errors(contract: dict) -> None:
    """The upload and the download give 503 if the storage fails (sources.md, section 5)."""
    for operation_id in ("uploadSource", "downloadSourceFile"):
        response = operation(contract, operation_id)["responses"].get("503")
        assert response == {"$ref": "#/components/responses/StorageUnavailable"}, operation_id
    assert "StorageUnavailable" in contract["components"]["responses"]


# ---------------------------------------------------------------- study plan design (WBS-6.1)


def test_study_plan_contract_matches_planner_design(contract: dict) -> None:
    op = operation(contract, "getCurrentStudyPlan")
    assert op["x-roles"] == ["student"]
    assert op["x-access"] == "self"
    assert "200" in op["responses"]
    assert "404" in op["responses"]

    schemas = contract["components"]["schemas"]
    plan = schemas["StudyPlan"]["properties"]
    assert plan["status"]["enum"] == ["ready", "no_weak_topics", "no_grades"]

    item = schemas["StudyPlanItem"]["properties"]
    assert item["reason"]["enum"] == ["below_threshold", "below_class_average"]
    assert item["hours"]["minimum"] == 1
    assert item["hours"]["maximum"] == 4
    assert item["success_rate"]["minimum"] == 0
    assert item["success_rate"]["maximum"] == 100
    assert "null" in item["class_average"]["type"]

    step = schemas["StudyStep"]["properties"]
    assert step["kind"]["enum"] == ["review_topic", "practice_questions"]


def test_study_plan_has_the_date_of_the_grades(contract: dict) -> None:
    """UC-12 A1: the plan notes the date of its grades, also when the portal did not answer."""
    plan = contract["components"]["schemas"]["StudyPlan"]
    assert "grades_read_at" in plan["required"]
    date = plan["properties"]["grades_read_at"]
    assert date["type"] == ["string", "null"]
    assert date["format"] == "date-time"


# ---------------------------------------------------------------- mobile design (WBS-12.1)


def test_mobile_auth_contract_supports_body_refresh_token(contract: dict) -> None:
    schemas = contract["components"]["schemas"]
    client_type = schemas["ClientType"]
    assert "mobile" in client_type["enum"]
    assert client_type["default"] == "mobile"

    for schema_name in ("ActivateRequest", "LoginRequest"):
        assert "client" in schemas[schema_name]["properties"], schema_name

    assert "refresh_token" in schemas["TokenPair"]["properties"]
    assert schemas["RefreshRequest"]["required"] == ["refresh_token"]

    for operation_id in ("refreshTokens", "logout"):
        body_schema = operation(contract, operation_id)["requestBody"]["content"][
            "application/json"
        ]["schema"]
        assert body_schema == {"$ref": "#/components/schemas/RefreshRequest"}, operation_id


def test_mobile_upload_and_pdf_download_contracts(contract: dict) -> None:
    upload = operation(contract, "uploadSource")
    assert "multipart/form-data" in upload["requestBody"]["content"]
    assert "202" in upload["responses"]
    assert upload["x-roles"] == ["student"]

    pdf = operation(contract, "downloadSummaryPdf")
    assert pdf.get("security") != []
    assert "application/pdf" in pdf["responses"]["200"]["content"]
    assert "401" in pdf["responses"]
    assert "403" in pdf["responses"]
    assert pdf["x-roles"] == ["student"]


# ---------------------------------------------------------------- summary and quiz design (WBS-5.1)


def test_summary_and_quiz_job_contracts_match_design(contract: dict) -> None:
    for operation_id in ("createSummary", "createQuiz"):
        op = operation(contract, operation_id)
        assert op["x-roles"] == ["student"], operation_id
        assert op["x-access"] == "own", operation_id
        for status in ("202", "409", "429"):
            assert status in op["responses"], (operation_id, status)

    retry = operation(contract, "retryJob")
    assert retry["x-roles"] == ["student"]
    assert retry["x-access"] == "own"
    for status in ("202", "409", "429"):
        assert status in retry["responses"], status

    pdf = operation(contract, "downloadSummaryPdf")
    assert "application/pdf" in pdf["responses"]["200"]["content"]
    assert "409" in pdf["responses"]

    schemas = contract["components"]["schemas"]
    assert schemas["JobStatus"]["enum"] == ["waiting", "running", "done", "failed"]


def test_quiz_contract_hides_answers_before_submit_and_scores_after(contract: dict) -> None:
    schemas = contract["components"]["schemas"]

    option_props = schemas["QuizOption"]["properties"]
    assert "is_correct" not in option_props
    assert schemas["QuizOption"]["required"] == ["id", "text"]

    question = schemas["QuizQuestion"]
    assert set(question["required"]) == {"id", "text", "topic", "options"}

    quiz_ext = schemas["Quiz"]["allOf"][1]["properties"]
    assert quiz_ext["questions"]["maxItems"] == 10

    submit = operation(contract, "submitQuiz")
    assert submit["x-roles"] == ["student"]
    assert submit["x-access"] == "own"
    assert "200" in submit["responses"]
    assert "409" in submit["responses"]

    result = schemas["QuizResult"]
    assert set(result["required"]) == {"score", "questions", "topic_scores"}
    q_result = result["properties"]["questions"]["items"]
    q_result_req = set(q_result["required"])
    assert {"correct_option_id", "is_correct", "citation"} <= q_result_req
    citation_variants = q_result["properties"]["citation"]["anyOf"]
    assert {"$ref": "#/components/schemas/Citation"} in citation_variants
    assert {"type": "null"} in citation_variants


# ---------------------------------------------------------------- v1.1 product updates (#182)


def test_v1_1_access_code_and_reset_contracts(contract: dict) -> None:
    schemas = contract["components"]["schemas"]
    assert "activation_code" in schemas["ActivateRequest"]["properties"]
    reset_props = schemas["ResetPasswordRequest"]["properties"]
    assert {"portal_id", "reset_code", "password"} <= set(reset_props)
    assert reset_props["password"]["minLength"] == 8
    assert reset_props["password"]["maxLength"] == 128

    for op_id in ("createAccessCode", "createBulkAccessCodes"):
        op = operation(contract, op_id)
        assert op["x-roles"] == ["teacher", "administrator"], op_id
        assert op["x-access"] == "assigned", op_id


def test_v1_1_conversation_and_scoped_summary_contracts(contract: dict) -> None:
    for op_id in (
        "listConversations",
        "renameConversation",
        "deleteConversation",
        "listConversationQuestions",
    ):
        op = operation(contract, op_id)
        assert op["x-roles"] == ["student"], op_id
        assert op["x-access"] == "own", op_id

    schemas = contract["components"]["schemas"]
    assert "conversation_id" in schemas["QuestionRequest"]["allOf"][1]["properties"]
    summary_req = schemas["CreateSummaryRequest"]["allOf"][1]["properties"]
    assert summary_req["style"]["enum"] == ["quick_review", "detailed", "exam_prep"]
    assert summary_req["custom_prompt"]["maxLength"] == 800
    assert "topic_ids" in summary_req


def test_v1_1_teacher_mentor_and_token_analytics_contracts(contract: dict) -> None:
    for op_id in (
        "uploadTeacherSource",
        "createTeacherSummary",
        "createTeacherQuiz",
        "createStudyPlanNote",
    ):
        op = operation(contract, op_id)
        assert op["x-roles"] == ["teacher"], op_id
        assert op["x-access"] == "assigned", op_id

    for op_id in (
        "getTeacherQuiz",
        "removeTeacherQuizQuestion",
        "publishTeacherQuiz",
        "listTeacherQuizAssignments",
        "getTeacherQuizAssignmentResults",
    ):
        op = operation(contract, op_id)
        assert op["x-roles"] == ["teacher"], op_id
        assert op["x-access"] == "own", op_id

    analytics = operation(contract, "getDashboardTokenAnalytics")
    assert analytics["x-roles"] == ["teacher", "administrator"]
    assert analytics["x-access"] == "assigned"
    assert "200" in analytics["responses"]
    assert "text/csv" in analytics["responses"]["200"]["content"]

    for op_id, access in (
        ("listStudyPlans", "self"),
        ("updateStudyPlanStep", "own"),
        ("updateStudyPreferences", "self"),
    ):
        op = operation(contract, op_id)
        assert op["x-roles"] == ["student"], op_id
        assert op["x-access"] == access, op_id

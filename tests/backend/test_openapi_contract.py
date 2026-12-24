import re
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
    # `maintenance` is the reason of a v1.1 maintenance plan (review of #200).
    assert item["reason"]["enum"] == ["below_threshold", "below_class_average", "maintenance"]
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
        ("getStudyPreferences", "self"),
        ("updateStudyPreferences", "self"),
    ):
        op = operation(contract, op_id)
        assert op["x-roles"] == ["student"], op_id
        assert op["x-access"] == access, op_id


# ---------------------------------------------------------------- review of #200 (#182)


def schema_part(schema: dict) -> dict:
    """The object part of a schema: the schema, or the last part of its `allOf`."""
    return schema["allOf"][-1] if "allOf" in schema else schema


def target_choices(schema: dict) -> list[list[str]]:
    """The `required` lists of the `oneOf` choices of a schema."""
    return [choice["required"] for choice in schema_part(schema)["oneOf"]]


def test_activation_needs_the_one_time_code(contract: dict) -> None:
    """FR-02 (v1.1): a portal ID alone does not activate an account (#183)."""
    request = contract["components"]["schemas"]["ActivateRequest"]
    assert set(request["required"]) == {"portal_id", "activation_code", "password"}


def test_teacher_can_read_and_delete_own_material(contract: dict) -> None:
    """A teacher lists their courses, sources and summaries, and deletes a source."""
    expected = {
        "listTeacherCourses": "self",
        "listTeacherSources": "assigned",
        "deleteTeacherSource": "own",
        "listTeacherSummaries": "assigned",
        "downloadTeacherSummaryPdf": "own",
    }
    for op_id, access in expected.items():
        op = operation(contract, op_id)
        assert op["x-roles"] == ["teacher"], op_id
        assert op["x-access"] == access, op_id


def test_teacher_material_needs_a_target(contract: dict) -> None:
    """A class or a non-empty list of students. An empty request is not valid."""
    schemas = contract["components"]["schemas"]
    for name in ("PublishTeacherQuizRequest", "CreateTeacherSummaryRequest"):
        assert target_choices(schemas[name]) == [["class_id"], ["student_ids"]], name
        assert schema_part(schemas[name])["properties"]["student_ids"]["minItems"] == 1, name
    bulk = schemas["CreateBulkAccessCodesRequest"]
    assert target_choices(bulk) == [["class_id"], ["user_ids"]]
    assert bulk["properties"]["user_ids"]["minItems"] == 1

    upload = operation(contract, "uploadTeacherSource")["requestBody"]["content"]
    form = upload["multipart/form-data"]["schema"]
    assert form["required"] == ["file"]
    assert target_choices(form) == [["class_id"], ["student_ids"]]
    assert form["properties"]["student_ids"]["minItems"] == 1


def test_teacher_upload_documents_the_limit_and_a_wrong_target(contract: dict) -> None:
    responses = operation(contract, "uploadTeacherSource")["responses"]
    assert "source_limit_reached" in responses["409"]["description"]
    assert responses["422"] == {"$ref": "#/components/responses/ValidationError"}


def test_quiz_assignment_lists_its_students(contract: dict) -> None:
    """One assignment can go to a class or to several students."""
    assignment = contract["components"]["schemas"]["QuizAssignmentSummary"]
    assert "student_id" not in assignment["properties"]
    assert "student_ids" in assignment["required"]
    assert assignment["properties"]["student_ids"]["type"] == "array"


def test_shared_source_is_marked_and_selectable(contract: dict) -> None:
    schemas = contract["components"]["schemas"]
    shared_by = schemas["Source"]["properties"]["shared_by"]
    assert {"$ref": "#/components/schemas/TeacherRef"} in shared_by["anyOf"]
    assert {"type": "null"} in shared_by["anyOf"]
    assert "source_shares" in schemas["SourceSelection"]["description"]


def test_maintenance_items_have_their_own_reason(contract: dict) -> None:
    schemas = contract["components"]["schemas"]
    reasons = schemas["StudyPlanItem"]["properties"]["reason"]["enum"]
    assert reasons == ["below_threshold", "below_class_average", "maintenance"]
    assert (
        "below_class_average" not in schemas["StudyPlan"]["properties"]["plan_mode"]["description"]
    )


def test_teacher_quiz_question_has_a_citation(contract: dict) -> None:
    question = contract["components"]["schemas"]["TeacherQuizQuestion"]
    assert "citation" in question["required"]
    assert {"$ref": "#/components/schemas/Citation"} in question["properties"]["citation"]["anyOf"]


def test_study_plan_history_has_the_next_cursor(contract: dict) -> None:
    response = operation(contract, "listStudyPlans")["responses"]["200"]
    schema = response["content"]["application/json"]["schema"]
    assert schema == {"$ref": "#/components/schemas/StudyPlanPage"}
    page = contract["components"]["schemas"]["StudyPlanPage"]
    assert page["required"] == ["items", "next_cursor"]


def test_monthly_quota_percent_can_be_more_than_100(contract: dict) -> None:
    """The gateway checks the limit only before a request, so the usage can go over it."""
    report = contract["components"]["schemas"]["TokenAnalyticsReport"]
    quota = report["properties"]["by_student"]["items"]["properties"]["monthly_quota_percent"]
    assert "maximum" not in quota
    assert quota["minimum"] == 0


def test_old_rows_can_have_no_difficulty_or_priority_rank(contract: dict) -> None:
    schemas = contract["components"]["schemas"]
    null = {"type": "null"}
    for name in ("QuizQuestion", "TeacherQuizQuestion"):
        assert null in schemas[name]["properties"]["difficulty"]["anyOf"], name
    assert "null" in schemas["StudyPlanItem"]["properties"]["priority_rank"]["type"]


def test_token_analytics_has_the_filters_and_class_averages(contract: dict) -> None:
    """#189: purpose and role filters, and the average of each class."""
    analytics = operation(contract, "getDashboardTokenAnalytics")
    parameters = {parameter["name"]: parameter for parameter in analytics["parameters"]}
    assert parameters["purpose"]["schema"]["enum"] == [
        "question",
        "summary",
        "quiz",
        "study_plan",
        "teacher_quiz",
        "teacher_summary",
    ]
    assert parameters["role"]["schema"]["enum"] == ["student", "teacher"]
    report = contract["components"]["schemas"]["TokenAnalyticsReport"]
    assert "by_class" in report["required"]
    by_class = report["properties"]["by_class"]["items"]
    assert {"class_id", "class_name", "average_tokens"} <= set(by_class["required"])


def test_the_backend_has_the_operations_of_the_contract(contract: dict) -> None:
    """A page can call each endpoint of the contract, so no endpoint may be missing (#252)."""

    def route(method: str, path: str) -> tuple[str, str]:
        return method, re.sub(r"\{[^}]+\}", "{}", path)

    expected = {route(method, path) for path, method, _ in operations(contract)}
    actual = {
        route(method, path)
        for path, item in app.openapi()["paths"].items()
        for method in item
        if method in HTTP_METHODS
    }
    assert actual == expected

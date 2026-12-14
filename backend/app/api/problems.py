"""Error responses in the contract format `Problem` (RFC 9457, application/problem+json)."""

from http import HTTPStatus

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

# Codes and Turkish messages for the errors that FastAPI makes itself.
HTTP_ERRORS = {
    404: ("not_found", "Sayfa bulunamadı."),
    405: ("method_not_allowed", "Bu işlem bu adreste yapılamaz."),
}


class ProblemError(Exception):
    """Raise it in an endpoint. `detail` is a Turkish message that the client can show."""

    def __init__(
        self,
        status: int,
        code: str,
        detail: str,
        headers: dict[str, str] | None = None,
        **extra,
    ) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.detail = detail
        self.headers = headers
        self.extra = extra  # More `Problem` fields, for example `resets_at`.


def problem_body(status: int, code: str, detail: str, **extra) -> dict:
    """The `Problem` schema. The `error` event of a stream also uses it."""
    return {
        "type": "about:blank",
        "title": HTTPStatus(status).phrase,
        "status": status,
        "code": code,
        "detail": detail,
        **extra,
    }


def _problem(status: int, code: str, detail: str, headers=None, **extra) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        media_type="application/problem+json",
        headers=headers,
        content=problem_body(status, code, detail, **extra),
    )


async def problem_response(request: Request, error: ProblemError) -> JSONResponse:
    return _problem(error.status, error.code, error.detail, error.headers, **error.extra)


async def http_problem(request: Request, error: HTTPException) -> JSONResponse:
    """A path that does not exist (404) or a wrong method (405)."""
    code, detail = HTTP_ERRORS.get(error.status_code, ("http_error", str(error.detail)))
    return _problem(error.status_code, code, detail, error.headers)


async def validation_problem(request: Request, error: RequestValidationError) -> JSONResponse:
    """A bad path parameter is a resource that does not exist (404). Others are 422."""
    if any(e["loc"][0] == "path" for e in error.errors()):
        return _problem(404, "not_found", "Kayıt bulunamadı.")
    errors = [
        {"field": ".".join(str(part) for part in e["loc"][1:]), "message": e["msg"]}
        for e in error.errors()
    ]
    return _problem(422, "validation_error", "İstek geçerli değil.", errors=errors)

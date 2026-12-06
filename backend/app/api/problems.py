"""Error responses in the contract format `Problem` (RFC 9457, application/problem+json)."""

from http import HTTPStatus

from fastapi import Request
from fastapi.responses import JSONResponse


class ProblemError(Exception):
    """Raise it in an endpoint. `detail` is a Turkish message that the client can show."""

    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.detail = detail


async def problem_response(request: Request, error: ProblemError) -> JSONResponse:
    return JSONResponse(
        status_code=error.status,
        media_type="application/problem+json",
        content={
            "type": "about:blank",
            "title": HTTPStatus(error.status).phrase,
            "status": error.status,
            "code": error.code,
            "detail": error.detail,
        },
    )

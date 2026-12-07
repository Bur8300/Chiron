from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException

from app.api import jobs
from app.api.problems import ProblemError, http_problem, problem_response, validation_problem

app = FastAPI(title="Chiron")
# Contract: all errors use the Problem schema, also the errors that FastAPI makes.
app.add_exception_handler(ProblemError, problem_response)
app.add_exception_handler(HTTPException, http_problem)
app.add_exception_handler(RequestValidationError, validation_problem)
app.include_router(jobs.router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}

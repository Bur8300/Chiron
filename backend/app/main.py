from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException

from app.ai.gateway import load_settings
from app.api import jobs
from app.api.problems import ProblemError, http_problem, problem_response, validation_problem


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # Check the provider chain at startup (gateway design, section 3.2). A wrong chain stops here.
    load_settings()
    yield


app = FastAPI(title="Chiron", lifespan=lifespan)
# Contract: all errors use the Problem schema, also the errors that FastAPI makes.
app.add_exception_handler(ProblemError, problem_response)
app.add_exception_handler(HTTPException, http_problem)
app.add_exception_handler(RequestValidationError, validation_problem)
app.include_router(jobs.router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}

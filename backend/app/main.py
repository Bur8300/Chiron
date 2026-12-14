import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException

from app.ai.gateway import load_settings
from app.api import auth, jobs, me, passages, questions
from app.api.problems import ProblemError, http_problem, problem_response, validation_problem
from app.services.auth.passwords import dummy_hash
from app.services.auth.rate_limit import TooManyAttempts
from app.services.auth.sessions import jwt_secret


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # Check the provider chain at startup (gateway design, section 3.2). A wrong chain stops here.
    load_settings()
    # A missing or short key stops here, not at the first login.
    jwt_secret()
    # Make it now, so that the first login with an unknown portal ID is not slower (FR-05).
    dummy_hash()
    yield


def add_cors(api: FastAPI) -> None:
    """The mobile applications have another origin (access and privacy design, section 5)."""
    origins = [origin.strip() for origin in os.environ.get("CORS_ORIGINS", "").split(",")]
    api.add_middleware(
        CORSMiddleware,
        allow_origins=[origin for origin in origins if origin],
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=["Retry-After"],
    )


app = FastAPI(title="Chiron", lifespan=lifespan)
add_cors(app)
# Contract: all errors use the Problem schema, also the errors that FastAPI makes.
app.add_exception_handler(ProblemError, problem_response)
app.add_exception_handler(HTTPException, http_problem)
app.add_exception_handler(RequestValidationError, validation_problem)
app.add_exception_handler(TooManyAttempts, auth.too_many_attempts)
app.include_router(auth.router)
app.include_router(me.router)
app.include_router(jobs.router)
app.include_router(questions.router)
app.include_router(passages.router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}

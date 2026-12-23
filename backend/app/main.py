import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

import app.api.courses as courses
from app.ai.gateway import load_settings
from app.api import (
    access_codes,
    admin,
    auth,
    conversations,
    dashboard,
    jobs,
    me,
    passages,
    questions,
    quizzes,
    sources,
    study_plans,
    summaries,
    teacher_mentor,
    teacher_sources,
)
from app.api.problems import ProblemError, http_problem, problem_response, validation_problem
from app.db.session import close_engine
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
    # Close the database connections in this event loop, before it stops (#222).
    await close_engine()


def add_cors(api: FastAPI) -> None:
    """The mobile applications have another origin (access and privacy design, section 5)."""
    origins = [origin.strip() for origin in os.environ.get("CORS_ORIGINS", "").split(",")]
    api.add_middleware(
        CORSMiddleware,
        allow_origins=[origin for origin in origins if origin],
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=["Retry-After"],
    )


def add_web_app(api: FastAPI, directory: str | None) -> None:
    """Serve the built web application at `/` (deployment design, section 3).

    The web application and the API then have one origin, so the browser sends the refresh
    cookie. Call it after all routes: the routes come first, the files only after them. A page
    address like `/giris` is not a file, so `http_problem` returns `index.html` for it.
    """
    if not directory or not (Path(directory) / "index.html").is_file():
        return  # Tests and local runs without a built web application.
    api.state.web_index = Path(directory) / "index.html"
    api.mount("/", StaticFiles(directory=directory), name="web")


app = FastAPI(title="Chiron", lifespan=lifespan)
add_cors(app)
# Contract: all errors use the Problem schema, also the errors that FastAPI makes.
app.add_exception_handler(ProblemError, problem_response)
app.add_exception_handler(HTTPException, http_problem)
app.add_exception_handler(RequestValidationError, validation_problem)
app.add_exception_handler(TooManyAttempts, auth.too_many_attempts)
app.include_router(access_codes.router)
app.include_router(admin.router)
app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(me.router)
app.include_router(jobs.router)
app.include_router(courses.router)
app.include_router(sources.router)
app.include_router(questions.router)
app.include_router(conversations.router)
app.include_router(passages.router)
app.include_router(summaries.router)
app.include_router(quizzes.router)
app.include_router(study_plans.router)
app.include_router(study_plans.teacher_router)
app.include_router(teacher_mentor.router)
app.include_router(teacher_sources.router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


# The image sets CHIRON_WEB_DIR to the built web application (infra/Dockerfile).
add_web_app(app, os.environ.get("CHIRON_WEB_DIR"))

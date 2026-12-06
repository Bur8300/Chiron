from fastapi import FastAPI

from app.api import jobs
from app.api.problems import ProblemError, problem_response

app = FastAPI(title="Chiron")
app.add_exception_handler(ProblemError, problem_response)
app.include_router(jobs.router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}

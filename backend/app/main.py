from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.ai.gateway import load_settings


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # Check the provider chain at startup (gateway design, section 3.2). A wrong chain stops here.
    load_settings()
    yield


app = FastAPI(title="Chiron", lifespan=lifespan)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}

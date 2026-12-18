# One image for the API and the worker (deployment design, section 2; AGENTS.md section 2).
# Build from the repository root: docker build -f infra/Dockerfile -t chiron .
#
# Start commands:
#   API (default):  uvicorn on $PORT, also serves the web application (section 3)
#   Worker:         python -m app.worker
#   Migrations:     alembic upgrade head
#
# ponytail: no LaTeX engine yet. WBS-5.1 decides Tectonic or TeX Live (section 12),
# then add it to the final stage.

# ---- web application
FROM node:22-slim AS web
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- backend
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.9.18 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PYTHONUNBUFFERED=1
WORKDIR /app
# The dependencies first, so that a code change does not install them again.
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY backend/ ./
COPY --from=web /src/frontend/dist /app/web

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONPATH=/app \
    CHIRON_WEB_DIR=/app/web \
    PORT=8080
RUN useradd --system --no-create-home chiron
USER chiron

# --no-proxy-headers: the client address comes from TRUSTED_PROXY_COUNT in the app (section 4),
# not from uvicorn.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port \"$PORT\" --no-proxy-headers"]

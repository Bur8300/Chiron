# One image for the API and the worker (deployment design, section 2; AGENTS.md section 2).
# Build from the repository root: docker build -f infra/Dockerfile -t chiron .
#
# Start commands:
#   API (default):  uvicorn on $PORT, also serves the web application (section 3)
#   Worker:         python -m app.worker
#   Migrations:     alembic upgrade head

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

# Tectonic, the LaTeX engine of the summary PDF (summary-quiz.md, section 3.2). The static
# build needs no system libraries. CI installs the same file (ci.yml reads these two lines).
ARG TECTONIC_URL=https://github.com/tectonic-typesetting/tectonic/releases/download/tectonic%400.17.0/tectonic-0.17.0-x86_64-unknown-linux-musl.tar.gz
ARG TECTONIC_SHA256=8533d07f9ccbd7a65824b9e0459041bca34af1eb33daba48f59215593753a3b7
# The package cache is in the image, so the worker compiles with --only-cached and no network.
ENV TECTONIC_CACHE_DIR=/opt/tectonic
# DejaVu Sans has all Turkish letters. fontconfig-config lets Tectonic find it by name.
RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-dejavu-core fontconfig-config \
    && rm -rf /var/lib/apt/lists/*
RUN python -c "import sys, urllib.request; urllib.request.urlretrieve(*sys.argv[1:])" \
        "$TECTONIC_URL" /tmp/tectonic.tar.gz \
    && echo "$TECTONIC_SHA256  /tmp/tectonic.tar.gz" | sha256sum -c - \
    && tar -xzf /tmp/tectonic.tar.gz -C /usr/local/bin tectonic \
    && rm /tmp/tectonic.tar.gz
COPY backend/app/ai/templates/warmup.tex /tmp/warmup/
RUN tectonic --untrusted --outdir /tmp/warmup /tmp/warmup/warmup.tex \
    && rm -r /tmp/warmup && chmod -R a+rX "$TECTONIC_CACHE_DIR"

COPY backend/ ./
COPY --from=web /src/frontend/dist /app/web

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONPATH=/app \
    CHIRON_WEB_DIR=/app/web \
    PORT=8080 \
    # The user chiron has no home. Fontconfig writes its cache here (review of Burak on #166).
    XDG_CACHE_HOME=/tmp
RUN useradd --system --no-create-home chiron
USER chiron

# --no-proxy-headers: the client address comes from TRUSTED_PROXY_COUNT in the app (section 4),
# not from uvicorn.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port \"$PORT\" --no-proxy-headers"]

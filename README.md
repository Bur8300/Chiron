# Chiron

Chiron is an AI-powered study assistant for EBA-like Turkish online education portals, developed as the BLG 411E Software Engineering term project. Students upload course sources, ask questions answered with citations to those sources, generate summaries (PDF compiled from LaTeX) and quizzes, and get a weekly study plan for their weakest topics. Teachers and administrators follow the performance and AI token usage of the students assigned to them. Chiron is used through a web application and a mobile application for Android and iOS built from the same frontend with Capacitor. Portal integration is demonstrated with a mock EBA adapter.

## Team — Forge of Hephaistos

| Member | Development role | Management role |
|---|---|---|
| Burak Emre Polat | Backend / DevOps Developer | Project Manager, Product Owner |
| Metin Furkan Amarat | Backend / RAG Engineer | Test Lead |
| Hasan Yalçın Arıkanoğlu | AI / Study Planner Engineer | Requirements Analyst |
| Berkay Türk | Full-stack Developer | QA / CI-CD & Configuration Manager |
| Abdullah Faruk Özbek | Frontend Developer | UX / Documentation Lead |
| AI Agent (Claude Code) | Code, test and documentation drafting | — |

The AI agent works only on branches through PRs and never commits directly to `main`; everything it produces is reviewed by a team member before merging.

## Documents

All documents are kept in [`docs/`](docs/):

| Deliverable | File | Release |
|---|---|---|
| Project Charter | [`docs/Charter.md`](docs/Charter.md) | `charter-v1.0` |
| Project Plan | [`docs/ProjectPlan.md`](docs/ProjectPlan.md) | `project-plan-v1.0` |
| Requirements Spec | `docs/RequirementsSpec.md` | `requirements-spec-v1.0` |
| Requirements Analysis | `docs/RequirementsAnalysis.md` | `requirements-analysis-v1.0` |
| Design Spec | `docs/DesignSpec.md` | `design-spec-v1.0` |
| Test Spec | `docs/TestSpec.md` | `test-spec-v1.0` |

## Technology

- **Backend:** Python, FastAPI, SQLAlchemy, Alembic, PostgreSQL with pgvector, Redis job queue, pytest
- **Frontend:** React, TypeScript, Vite, Tailwind CSS, Vitest, Playwright
- **Mobile:** Capacitor (Android, iOS)
- **AI:** LiteLLM gateway, bge-m3 embeddings, PyMuPDF / Docling, Tectonic (LaTeX)
- **Infrastructure:** Docker, GCP (Cloud Run, Cloud SQL, Cloud Storage), GitHub Actions

## Workflow

- Every change goes through a branch and a PR to `main`; direct pushes to `main` are not allowed.
- Each document is written on its own `docs/<name>` branch and released from that branch by its deadline.
- Requests from customer meetings are recorded as issues with the `customer-requests` label within 48 hours.
- Tests live in the `tests/` folder.

See [the contribution and submission guide](docs/contributing.md) before opening a PR or submitting a course report.

## Run locally

Use Node.js 22, Python 3.12 and uv. These versions follow the scaffolding and CI work.

Start the frontend in one terminal, from the repository root:

```sh
cd frontend
npm ci
npm run dev
```

Open the local address printed by Vite, normally `http://localhost:5173`.

Start the backend in another terminal:

```sh
cd backend
uv sync --locked
uv run fastapi dev app/main.py
```

Set the variables below first. Without `JWT_SECRET`, the API does not start.
Open `http://localhost:8000/health`. The API returns `{"status":"ok"}`.
Login and the background jobs need PostgreSQL and Redis. Start them from the repository root:

```sh
docker compose -f infra/docker-compose.yml up -d --wait
```

Then set these variables, apply the migrations and start the worker in another terminal:

```sh
cd backend
export DATABASE_URL=postgresql+asyncpg://chiron:chiron@localhost:5432/chiron
export REDIS_URL=redis://localhost:6379/0
export JWT_SECRET="$(openssl rand -hex 32)"
uv run alembic upgrade head
uv run python -m app.worker
```

The API process also needs these variables. A new `JWT_SECRET` ends all access tokens, so keep the same value in a terminal. With the database and Redis variables set, `uv run pytest` also runs the database and job queue tests.
Without them, these tests are skipped and the coverage check (80%) fails locally. CI always runs them.
`CORS_ORIGINS` and `TRUSTED_PROXY_COUNT` are optional for the API ([sessions note](docs/design/sessions.md), section 4).
`WORKER_CONCURRENCY` (default 5) sets the number of parallel jobs in one worker. `LOST_WORKER_MINUTES` (default 30) sets when the worker fails a `portal_import` or `weekly_planning` job of a stopped worker.

Source processing (WBS-4.3, [sources design](docs/design/sources.md)) uses these variables:

| Variable | Use | Default |
|---|---|---|
| `EVREN_API_KEY` | Your own EVREN key for the embeddings. Keep it in `.env` (git ignores it). Never commit it. | None. Without it, processing fails with `ai_unavailable`. |
| `EVREN_BASE_URL` | EVREN API address | `https://evren-llmapi.ssyz.org.tr/v1` |
| `EMBEDDING_BATCH_SIZE` | Passages in one embedding request | 32 |
| `EMBEDDING_CONCURRENCY` | Embedding requests at the same time in one worker, for all jobs | 4 |
| `OCR_CONCURRENCY` | OCR requests (`dots-ocr`) at the same time in one worker, for all jobs. `0` turns OCR off. | 4 |
| `GCS_BUCKET` | Cloud Storage bucket of the uploaded files. Set only in production. | Not set: the local folder is used. |
| `STORAGE_DIR` | Local folder of the uploaded files | `storage` (in `backend/`, git ignores it) |
| `CHIRON_BOOKS_DIR` | Folder of real PDF books for `tests/backend/test_real_books.py`. Local only. | Not set: the test is skipped. |

Question answering (WBS-4.4, [RAG design](docs/design/rag.md), section 12) also uses `EVREN_API_KEY` and needs these variables in the API process:

| Variable | Use | Value |
|---|---|---|
| `RAG_TOP_K` | Passages that the search takes for one question | `8` |
| `RAG_RERANK_THRESHOLD` | Lowest reranker score of a passage that fits the question | `0.1` |

The code has no default for them. Without them, a question gets `ai_unavailable`.

The tests never use your EVREN key. To measure the real embedding time, run `uv run python ../tests/performance/measure_embedding.py <pdf>` from `backend/`. It uses EVREN tokens.

## Check a change

Frontend, from `frontend/`:

```sh
npm test
npm run lint
npm run build
```

Backend, from `backend/`:

```sh
uv run pytest
uv run ruff check . ../tests/backend
uv run ruff format --check . ../tests/backend
```

Use the check commands from the PR when it adds more tests.
The frontend foundation work adds browser accessibility and layout checks separately.

## Current work

Track the latest state on [GitHub Issues](https://github.com/Bur8300/Chiron/issues).
The merged skeleton comes from PR #38. The frontend foundation is issue #18.
The API contract is tracked in issues #10, #11 and #12.
The Requirements Specification is available on `docs/requirements-spec` while PR #7 is open:

```sh
git fetch origin
git show origin/docs/requirements-spec:docs/RequirementsSpec.md
```

Use the published release for the submitted version. The PR branch can contain later revisions.

## License

See [LICENSE](LICENSE).

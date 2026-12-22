# Deployment Design (WBS-9.1)

| Field | Details |
|---|---|
| WBS activity | WBS-9.1 Deployment design (task T-09, deliverable D-04, issue #74) |
| Owner | Berkay Türk |
| Status | Draft, 15.12.2026. Updated for PR #123 (WBS-2.3) and the review of Burak. The due date in the plan was 22.11.2026 (W5). |
| Depends on | WBS-1.1 (architecture and contract), WBS-4.1 (processing and retrieval design) |
| Limits | Nothing is deployed yet. No setting was checked in the GCP console. The prices are estimates from the price pages. |
| Used by | WBS-9.2 Docker, GCP setup and deployment pipeline (Berkay), WBS-2.3, WBS-4.3, WBS-5.3, WBS-6.1, WBS-8.3, WBS-10.3 |

This note describes how Chiron runs on Google Cloud (GCP): the services, the region, the environments, the secrets and the cost.
WBS-9.2 builds this design. NFR-25 asks that every change on `main` is deployed automatically after all tests pass.

Sources: Project Charter, Project Plan v1.1 (D-04, T-09, WBS-9.1, WBS-9.2, R-01), Requirements Specification v1.0 (NFR-02, NFR-05, NFR-08, NFR-09, NFR-10, NFR-18, NFR-19, NFR-25), the [architecture note](architecture.md), the [access and privacy design](access-privacy.md), the [database design](database.md), the [gateway design](gateway.md), the [processing and retrieval design](rag.md), the [sessions note](sessions.md) (WBS-2.3, PR #123), the open pull requests #119 and #121, and the web pages of Google Cloud and EVREN in section 13.
Section 13 lists each web source, what it supports and the date of the check. The prices in this note are estimates from these pages. They are not quotes.

## 1. Decisions

| Decision | Reason | Who |
|---|---|---|
| Chiron runs on a GCP account with the free trial ($300 for 90 days). | The demo period is at most 2 months. The estimated cost is about $175 for 2 months (section 10). | Berkay, 11.12.2026 |
| All GCP resources are in the region `europe-west1` (Belgium). | GCP has no region in Turkey before 2028 (section 13). `europe-west1` is closer to Turkey than a US region, so the answer time is shorter (NFR-08, NFR-09). Development and tests use only mock data (NFR-05). The database and the files are in Belgium. Before real student data, the team needs a KVKK decision for this. | Berkay, 11.12.2026 |
| The worker runs in a Cloud Run worker pool. The job queue is Memorystore for Valkey. | Both are managed by Google, so the team does not maintain a VM. The cost is about $56 for each month (section 10). | Berkay, 11.12.2026 |
| The API service also serves the built web application. The web application and the API have one origin. | The refresh cookie needs one origin (access and privacy design, section 3.2). One service has no extra cost. | Berkay, 11.12.2026 |
| The embedding model runs on EVREN, not on GCP. | Team decision of 06.12.2026 (rag.md, section 11). This answers "where bge-m3 runs" in WBS-9.1. | Team, 06.12.2026 |
| The settings of section 2: API 1 vCPU, 1 GiB, concurrency 20, maximum 2 instances, minimum 1 only on demo and load-test days; worker 2 GiB; Valkey `custom-pico` without a replica; Cloud SQL `db-g1-small` with 10 GB SSD. | The smallest settings that the expected load needs (sections 4, 5, 6 and 7). | Berkay, 14.12.2026; Cloud SQL tier and API size 15.12.2026 |
| `TRUSTED_PROXY_COUNT=1` in production. | A client cannot choose the address that the rate limit uses (section 4). | Berkay, 14.12.2026 |
| No staging environment. | It doubles the cost (section 9). | Berkay, 14.12.2026 |
| A budget alert at 50% and 90% of $300. After the final demo, the team deletes the resources. | The credits stay under control, and no cost continues after the project (section 10). | Berkay, 14.12.2026 |
| No high availability for Cloud SQL. | The demo is one day, and automatic backups are enough. | Burak, 14.12.2026 (review of this PR) |
| The worker adds the weekly planning job (section 8, option B). | Decision in the review of PR #119. | Burak, 14.12.2026 |
| If the Valkey connection does not work by 20.12.2026, Redis runs on a Compute Engine VM (section 7.1). | The code freeze is on 25.12.2026. | Berkay, 15.12.2026 |
| On `SIGTERM`, the worker stops taking new jobs. | A deployment does not interrupt new jobs (section 5). WBS-9.2 builds it. | Berkay, 14.12.2026 |

## 2. Overview

```mermaid
flowchart LR
    Web[Web browser] -->|HTTPS, one origin| API
    Phone[Android and iOS apps] -->|HTTPS, CORS| API
    subgraph GCP["GCP, europe-west1"]
        API["Cloud Run service<br/>API + web application files"]
        Worker["Cloud Run worker pool<br/>python -m app.worker"]
        SQL[("Cloud SQL<br/>PostgreSQL 17 + pgvector")]
        Valkey[("Memorystore for Valkey<br/>job queue")]
        GCS[("Cloud Storage<br/>sources and PDFs")]
        SM["Secret Manager"]
    end
    API --> SQL
    API --> Valkey
    API --> GCS
    Worker --> SQL
    Worker --> Valkey
    Worker --> GCS
    API -->|LLM, embedding, reranker| EVREN["EVREN (Turkey)"]
    Worker --> EVREN
    SM -.->|environment variables| API
    SM -.-> Worker
```

| Part | GCP product | Settings |
|---|---|---|
| API and web application | Cloud Run service | 1 vCPU, 1 GiB memory, concurrency 20. Request-based billing. Minimum 0 instances, maximum 2 instances. Request time-out 300 seconds (the default). |
| Worker | Cloud Run worker pool | 1 instance, 1 vCPU, 2 GiB memory. `WORKER_CONCURRENCY=5`. |
| Database | Cloud SQL for PostgreSQL 17, Enterprise edition | Tier `db-g1-small` (shared core, 1.7 GB), 10 GB SSD, automatic backups. No high availability. |
| Job queue | Memorystore for Valkey | Cluster mode disabled, node type `custom-pico` (1.25 GB). No replica. |
| Files | Cloud Storage | One bucket in `europe-west1`. Not public. |
| Secrets | Secret Manager | Section 9. |
| Container images | Artifact Registry | One repository in `europe-west1`. |

`AGENTS.md` (section 2) gives one backend code base with two processes. So WBS-9.2 builds **one Docker image** for the API and the worker. The two use different start commands. The image also contains the built web application (section 3) and the LaTeX engine of the summary job (section 12).

## 3. One origin for the web application and the API

The web application keeps the refresh token in the cookie `chiron_refresh`. The cookie is `HttpOnly`, `Secure` and `SameSite=Strict`, with the path `/api/v1/auth` (access and privacy design, section 3.2; `backend/app/api/auth.py`). The browser sends this cookie only to the same site and only over HTTPS.
Cloud Run gives each service its own address (`<service>-<id>.<region>.run.app`). Two services have two different sites, so the browser does not send the cookie from one to the other. Then the user must log in again after each page reload.

So the API service serves the web application too:

- The image builds the web application (`npm run build`) and copies `frontend/dist` into the backend image.
- FastAPI serves the API at `/api/v1` and the files of the web application at `/`.
- A path outside `/api` that is not a file (for example `/giris`) returns `index.html`, so the React router shows the page. The Problem error handler of WBS-1.7 then applies only to paths under `/api`.
- The API client of the web application already calls `/api/v1` on its own origin ([API client note](api-client.md)).
- The contract test `test_every_backend_route_is_in_contract` checks only API routes. The files are not API routes, so the contract does not change. WBS-9.2 must check this with the test.

The mobile applications do not use the cookie. They call the address of the API service with CORS (access and privacy design, section 5). `CORS_ORIGINS` in production contains `capacitor://localhost` and `https://localhost`.

Other options that this design does not use:

- **A load balancer** sends `/api` to the API and other paths to a second service or a bucket. It works, but it has a monthly cost and more setup.
- **Firebase Hosting** removes all cookies except `__session`, and it stops a request after 60 seconds. The refresh cookie and the answer stream do not work with it.

## 4. API service

- **Answer stream (NFR-09).** The answer is a server-sent event stream. Cloud Run streams the response. The request time-out is 300 seconds. The gateway time-outs (gateway design, section 4.2) end an answer long before this.
- **Upload size.** Cloud Run accepts at most 32 MiB (33,554,432 bytes) in an HTTP/1 request. A source has at most 32,000,000 bytes (database design, team decision of 06.12.2026). The multipart form adds less than 1 KB, so the upload stays under the limit.
- **Client IP address (access and privacy design, section 4).** The login rate limit needs the IP address of the client. The client can send its own `X-Forwarded-For` header. The Google front end adds the real address at the end of the list. The API reads `X-Forwarded-For` only when `TRUSTED_PROXY_COUNT` is more than 0. Then it takes that entry counted from the end (sessions note, section 3.4; `client_ip` in `backend/app/services/auth/rate_limit.py`).
  **Decision: `TRUSTED_PROXY_COUNT=1` in production.** Then the API takes the last address. With the default 0, the API uses the address of the connection. Behind the Google front end, this is probably not the address of the client, and then all users can share one rate limit.
  The rule "the last address is the client" comes from community sources, not from a Google document (section 13). WBS-9.2 checks it on the deployed service: send a request with a false `X-Forwarded-For` and check the address that the API logs.
- **Redis use by the API.** The API uses `REDIS_URL` for the login rate limits (WBS-2.3) and to add jobs (WBS-1.7). So the API service also needs Direct VPC egress to Valkey (section 7). If Valkey does not answer, the API permits the login and writes an error log (sessions note, section 3.4).
- **Cold start.** With minimum 0 instances, the first request after a quiet time waits for a new instance. For the demo and the load test (WBS-10.3), set minimum 1 instance. This has a small cost for the hours it runs.
- **Memory and concurrency.** Cloud Run has an in-memory file system, so temporary files use the memory of the instance. An upload has up to 32,000,000 bytes. With concurrency 20, 20 uploads at the same time need about 640 MB. This counts each upload once and does not count the Python process. So 1 GiB is probably enough. WBS-10.3 measures the real memory use in the load test. Two instances take 40 requests at the same time. NFR-08 asks for 20 users at the same time. The Cloud Run defaults are 512 MiB and concurrency 80. With them, 80 uploads could need 2.5 GB.
- **Database connections.** SQLAlchemy opens at most 15 connections for each process (pool 5, overflow 10; `backend/app/db/session.py` sets no pool size). Two API instances and the worker open at most 45. During a deployment, old and new instances can run at the same time, so the number can be higher for a short time. `db-f1-micro` has `max_connections = 25` (Cloud SQL flags page, memory about 0.5 GB). **Decision:** the tier is `db-g1-small`, with `max_connections = 50` (memory about 1.7 GB). WBS-9.2 also adds a setting for the pool size in `backend/app/db/session.py`: at most 6 connections for each process. During a deployment, up to 6 processes run (2 API instances and 1 worker, old and new). Then 6 × 6 = 36 connections, plus 1 for the migrations, stay under 50. PostgreSQL keeps some connections for itself (for example `superuser_reserved_connections`), so the margin is more than 10. The pool is enough only if the code keeps each connection for a short time. A request or a job must not keep its connection while it waits for the LLM or EVREN (question on issue #59, WBS-4.3 and WBS-4.4). A request can use more than one connection at the same time. FastAPI closes a dependency with `yield` only after a streaming response ends. So the session of the request stays open during the answer stream, and the stream opens more sessions. With no overflow, 6 such requests at the same time each keep one connection and wait for a second one. They all fail after 30 seconds (the pool time-out). The fix is in the code of the answer stream: close the session of the request before the stream starts (PR #126). WBS-10.3 checks the real number of connections under load, and also this case.

## 5. Worker

- A normal Cloud Run service gives CPU only while it handles a request. The worker has no requests, so it runs in a **worker pool**. A worker pool instance always has its CPU, and Google bills the whole time it runs.
- One instance runs 5 jobs at the same time (`WORKER_CONCURRENCY`, WBS-1.7). One instance is enough for the demo. A worker pool does not scale by itself. A team member can set more instances, and two workers never run the same job (WBS-1.7, `_claim`).
- The memory is 2 GiB. The worker parses PDFs of up to 32,000,000 bytes and compiles LaTeX. WBS-4.3 and WBS-5.3 measure the real use. The worker pool accepts from 512 MiB to 4 GiB with 1 vCPU.
- **Stop.** A new deployment stops the old instance. Cloud Run sends `SIGTERM`, and it stops the container 10 seconds later with `SIGKILL`. The worker does not handle `SIGTERM` yet (WBS-1.7). A job that a stop interrupts stays `running`. The sweeper then fails it with `internal_error` (after 2.5 minutes for a summary, quiz or processing job). Decision for WBS-9.2: on `SIGTERM`, the worker stops taking new jobs. A job that cannot end in 10 seconds still fails through the sweeper.

## 6. Database

- Cloud SQL for PostgreSQL 17, like the Docker setup and CI (`pgvector/pgvector:0.8.1-pg17`).
- Cloud SQL installs **pgvector 0.8.5** for PostgreSQL 13 and later (release note of 27.08.2026, section 13). The migrations use `CREATE EXTENSION vector` and HNSW indexes. The iterative index scan of pgvector 0.8 is available (rag.md, section 7.1).
- Cloud SQL installs new extension files in maintenance, but it does not update the extension in the database. After a pgvector update, run `ALTER EXTENSION vector UPDATE`.
- The API and the worker connect through the Cloud SQL connection of Cloud Run (a Unix socket). `DATABASE_URL` then has the form `postgresql+asyncpg://<user>:<password>@/chiron?host=/cloudsql/<project>:europe-west1:<instance>`. WBS-9.2 checks this form with asyncpg.
- WBS-9.2 runs `alembic upgrade head` on Cloud SQL early, not just before the demo.

## 7. Job queue

- The Valkey instance has **cluster mode disabled**. Then it has one shard, and "any Valkey or Redis client" works with it. The client of WBS-1.7 (`redis.asyncio.Redis`) is not a cluster client, so the code does not change. The mode cannot change after the creation of the instance.
- The worker uses `LPUSH`, `LPOS`, `BRPOP` and `LLEN` (WBS-1.7). `REDIS_URL` points to the primary endpoint of the instance (port 6379).
- The node type is `custom-pico` (1.25 GB). Custom node types exist only with cluster mode disabled. `shared-core-nano` costs a little more and has no SLA.
- Valkey has only a private address. It connects to the VPC network of the project with Private Service Connect. A service connection policy for the network, the region and the service class `gcp-memorystore` must exist first.
- The API service and the worker pool reach the VPC network with Direct VPC egress. The firewall must allow TCP port 6379, and the Google page also asks for the ports 11000 to 13047.
- WBS-9.2 sets this up. The Google pages do not show this exact Cloud Run to Valkey setup, so WBS-9.2 checks it with a first connection.
- PostgreSQL is the source of truth of the jobs (WBS-1.7). If Valkey loses its data, the sweeper adds the waiting jobs to the queue again. So the job queue needs no replica and no persistence.
- The login rate-limit counters (WBS-2.3) are only in Valkey. **Decision: no replica all the same.** This has two effects. A restart of Valkey deletes all counts of failed logins and all lockouts. While Valkey does not answer, the API permits each login without a rate limit (sessions note, section 3.4). A replica doubles the Valkey cost (section 10).

### 7.1 Fallback plan

Nothing is deployed yet, and the code freeze is on 25.12.2026. If the API or the worker cannot connect to Valkey by 20.12.2026, WBS-9.2 uses this fallback:

1. Create a Compute Engine VM (`e2-small`) in `europe-west1`, in the same VPC network. It has no public address.
2. Run Redis in a Docker container on the VM, like `infra/docker-compose.yml`.
3. Allow TCP port 6379 from the VPC network only.
4. Set `REDIS_URL` to the private address of the VM. The code does not change.
5. Delete the Valkey instance.

The team maintains the VM, so the fallback is only for the demo period. The price of `e2-small` in `europe-west1` is not checked yet. The free `e2-micro` VM exists only in three US regions.

## 8. Weekly planning trigger

PR #119 (WBS-6.1, question Q1) proposes the weekly planning job every Monday at 06:00 `Europe/Istanbul`, through Cloud Scheduler or the worker, and asks WBS-9.1 to confirm.

PR #117 (WBS-1.7, decision 4) proposed Cloud Scheduler. **Decision: option B, the worker** (Burak, review of PR #119, 14.12.2026). If a run is missed, the worker adds the job later.

| Option | How it works | For | Against |
|---|---|---|---|
| A. Cloud Scheduler | Cloud Scheduler starts a Cloud Run job every Monday at 06:00 `Europe/Istanbul`. The job runs a small command that adds the `weekly_planning` job to the database and the queue. | A clear schedule outside the code. No public endpoint (the contract allows no new one). Cloud Scheduler has 3 free jobs for each billing account. | One more Cloud Run job and its permissions in WBS-9.2. |
| B. The worker | In each sweep, the worker checks if a `weekly_planning` job exists since the last Monday 06:00 `Europe/Istanbul`. If none exists, it adds one. | No other GCP service. The worker pool always runs. | The schedule is in the code. With more than one worker instance, a unique rule in the database must stop a second job. |

Two workers can run at the same time during a deployment. So a unique rule in the database must stop a second `weekly_planning` job for the same week. WBS-6.3 builds the handler and the unique rule.

## 9. Environments and secrets

| Environment | Where | EVREN key | Data |
|---|---|---|---|
| Local | Docker Compose (`infra/docker-compose.yml`) and the dev servers | The key of each member | Mock data |
| CI | GitHub Actions with PostgreSQL and Redis services | None. The LLM calls are mocked (WBS-1.5). | Test data |
| Production | GCP, `europe-west1` | The key of Burak (rag.md, decision of 06.12.2026) | Mock data (NFR-05) |

There is no staging environment. It doubles the cost, and NFR-25 deploys `main` directly after the tests pass.

**Secrets** go to Secret Manager. Cloud Run gives them to the API and the worker as environment variables (NFR-02). They are never in the repository.

| Name | Secret | Content |
|---|---|---|
| `DATABASE_URL` | Yes | Contains the database password. |
| `EVREN_API_KEY` | Yes | The EVREN key of production. |
| `JWT_SECRET` | Yes | Signs the access tokens (HS256), at least 32 bytes. Without it, the API does not start. A new value ends all access tokens, so change it only on purpose (sessions note, section 4). Only the API needs it. |
| `EXTERNAL_API_KEY` | Yes | Only if the team adds an external fallback (gateway design, section 3.4). |
| `REDIS_URL` | No | The Valkey address. |
| `CORS_ORIGINS` | No | The origins of section 3. |
| `TRUSTED_PROXY_COUNT` | No | `1` in production (section 4). Only the API needs it. |
| `WORKER_CONCURRENCY`, `LOST_WORKER_MINUTES` | No | WBS-1.7. |
| `CHIRON_MONTHLY_TOKEN_LIMIT`, `CHIRON_DAILY_TOKEN_LIMIT`, `EVREN_DAILY_TOKEN_QUOTA` | No | WBS-8.3, `backend/gateway.toml`. |
| `GCS_BUCKET` | No | The bucket of the uploaded files (WBS-4.3, `sources.md` section 4). The API and the worker need it. |

**Deployment (WBS-9.2).** GitHub Actions deploys `main` after the CI jobs pass (NFR-25). GitHub signs in to GCP with Workload Identity Federation, not with a key file. The pipeline pushes the image to Artifact Registry, runs the migrations, and then deploys the API service and the worker pool.

## 10. Cost (risk R-01, NFR-19)

### 10.1 GCP

Estimates for one month. The GCP prices of `europe-west1` can be a little higher than the prices of `us-central1` in the sources.

| Part | Estimate for each month | Source |
|---|---|---|
| Cloud SQL `db-g1-small` and 10 GB SSD | about $27 | $0.035 for each hour, SSD $0.000232877 for each GiB-hour (Cloud SQL pricing page, `europe-west1`) |
| Worker pool, 1 vCPU, 2 GiB, always on | about $31 | $0.000011244 for each vCPU-second and $0.000001235 for each GiB-second, after the free tier of 384,204 vCPU-seconds and 728,744 GiB-seconds (Cloud Run pricing page). `europe-west1` has the Tier 1 prices, the same as `us-central1`. |
| Memorystore for Valkey, `custom-pico` | about $25 | $0.03388 for each hour (Valkey pricing page, `europe-west1`) |
| API service | about $0–3 | Cloud Run free tier for request-based billing (180,000 vCPU-seconds, 360,000 GiB-seconds, 2 million requests) |
| Cloud Storage, Artifact Registry, Secret Manager | under $2 | Estimate, not read from the price pages |
| **Total** | **about $83–88** | One month has about 730 hours. |

Two months cost about $175. The free trial ($300) covers this.

- The trial lasts 90 days from the creation of the account. Create the account just before the first deployment.
- A budget alert on the billing account at 50% and 90% of $300.
- After the final demo, delete the resources, so that no cost continues.

### 10.2 EVREN (NFR-19)

NFR-19 asks that the paid AI use stays under $20 for each month. EVREN does not take money. It uses credits (CR):

- Each account gets 100 CR at the start and 10 CR for each daily login. It also earns CR for contributions to the platform (at most 100 CR each day).
- A model takes CR for each 1 million tokens. On weekdays from 09:00 to 18:00 Turkish time, the price is 2 times higher.
- The daily quota of an account is 25,000,000 tokens. It resets at 03:00 Turkish time. A prompt token from the cache counts only 3% for the quota.

Prices on the EVREN page (CR for 1 million tokens, checked on 07.12.2026 during the peak time; the page does not say if the ×2 is in these numbers):

| Model | Use in Chiron | Input | Output |
|---|---|---|---|
| `deepseek-v4.1-flash` | Primary LLM (`backend/gateway.toml`) | 0.567 | 2.268 |
| `gemma-4-31b` | Secondary LLM | 0.378 | 1.285 |
| `qwen3-embedding-8b` | Embeddings (rag.md, section 6) | 0.037 | |
| `qwen3-reranker-8b` | Reranker (rag.md, section 7) | 0.189 | |

A rough estimate with assumed sizes: a question with 3,000 input tokens and 500 output tokens, and a reranker call of 6,000 tokens, costs about 0.004 CR. 1,000 questions cost about 4 CR. One source of 400,000 tokens costs about 0.015 CR to embed. A summary with 20,000 input and 3,000 output tokens costs about 0.02 CR.
So the EVREN use of Chiron is a few CR each month. The daily logins of the production account give much more. **Chiron pays no money for EVREN, so NFR-19 is met.** On 14.12.2026, the production account had 1,150 CR. Burak logs in each day until the demo. If the balance reaches 0, all AI functions stop. WBS-10.3 measures the real token numbers in the load test.

## 11. Answers to open points of other notes

| Open point | Note | Answer |
|---|---|---|
| Where bge-m3 runs | Architecture note, section 6 | On EVREN (`qwen3-embedding-8b`), team decision of 06.12.2026 |
| Redis on GCP | Architecture note, section 6 | Memorystore for Valkey (section 7) |
| One origin for the web application and the API | Access and privacy design, section 8 | The API service serves the web application (section 3) |
| Client IP address behind the Cloud Run front end | Access and privacy design, section 8 | The last address of `X-Forwarded-For` (section 4). WBS-9.2 checks it. |
| The value of `TRUSTED_PROXY_COUNT` | Sessions note, section 3.4 | `1` in production (section 4) |
| GCP region of the database and the files | Access and privacy design, section 8 | `europe-west1` |
| Where Cloud SQL runs and its pgvector version | Database design, section 6 | Cloud SQL for PostgreSQL 17 in `europe-west1`, pgvector 0.8.5 (section 6) |
| The pgvector version of Cloud SQL | rag.md, section 7.1 | pgvector 0.8.5, so the iterative index scan is available |
| The EVREN cost against NFR-19 | rag.md, section 12 | No money cost (section 10.2) |
| Worker hosting and the stop of the worker | PR #117 | Worker pool (section 5) |
| The weekly planning trigger | PR #119, question Q1 | The worker adds the job (section 8) |

## 12. Changes for other activities

| Change | Activity |
|---|---|
| `backend/gateway.toml`: `daily_quota_tokens` from 15,000,000 to 25,000,000, and `quota_reset` from `00:00` to `03:00`. Gateway design, sections 3.1 and 5.5: the same values, and the cost is in credits. | WBS-8.3, WBS-8.1 (Burak) |
| The LaTeX engine in the worker image. WBS-5.1 chose Tectonic (summary-quiz.md, question Q2). The image has Tectonic 0.17.0 (26 MB), the font DejaVu Sans with the Turkish letters, and the package cache of `backend/app/ai/templates/warmup.tex` (42 MB). CI installs the same file (#165). When `summary.tex.j2` uses a new package or font, add it to `warmup.tex`, because the worker compiles with `--only-cached`. | WBS-5.3 |
| The worker adds the weekly planning job, with a unique rule for each week (section 8) | WBS-6.1, WBS-6.3 |
| The Problem 404 handler applies only to paths under `/api`. Other paths return `index.html` (section 3). | WBS-9.2 |
| The open points in the architecture note, the access and privacy design and the database design point to this note. | Owners of these notes |

## 13. Sources

All web pages were checked on 07.12.2026, 11.12.2026 or 15.12.2026. Prices and limits can change.

| Source | What it supports |
|---|---|
| [EVREN, LLM Çıkarımı](https://evren.ssyz.org.tr/llm-inference) | Daily quota of 25,000,000 tokens and the reset at 03:00, 500,000 tokens for each minute, 32 parallel requests on the page (the account allows 8 requests at the same time for all models: `GET /v1/quota`, 21.12.2026, [OCR design](ocr.md) section 3.1), credit prices for each model, the ×2 price in peak hours, data stays in Turkey |
| [EVREN, Kredi Sistemi](https://evren.ssyz.org.tr/pricing) | 100 CR at the start, 10 CR for each daily login, the limit of 100 CR each day for contributions |
| [Cloud Run pricing](https://cloud.google.com/run/pricing) | Free tiers, prices of worker pools, `europe-west1` in Tier 1 (read on 11.12.2026) |
| [Cloud Run quotas and limits](https://docs.cloud.google.com/run/quotas) | 32 MiB for each HTTP/1 request |
| [Cloud Run request time-out](https://docs.cloud.google.com/run/docs/configuring/request-timeout) | Default 5 minutes, at most 60 minutes |
| [Cloud Run container runtime contract](https://docs.cloud.google.com/run/docs/container-contract) | Worker pools do not idle, do not scale by themselves and are billed while they run; `SIGTERM` 10 seconds before `SIGKILL`; Direct VPC egress for services and worker pools |
| [Memorystore for Valkey networking](https://docs.cloud.google.com/memorystore/docs/valkey/networking) | Private Service Connect with a service connection policy, port 6379, node ports 11000 to 13047 |
| [Memory limits for worker pools](https://docs.cloud.google.com/run/docs/configuring/workerpools/memory-limits) | 512 MiB to 4 GiB with 1 vCPU |
| [Cloud Run release notes](https://docs.cloud.google.com/run/docs/release-notes) | Worker pools are generally available |
| [Memorystore for Valkey pricing](https://cloud.google.com/memorystore/valkey/pricing) | Price of `custom-pico` and `shared-core-nano` in `europe-west1` (read on 11.12.2026) |
| [Valkey cluster mode enabled and disabled](https://docs.cloud.google.com/memorystore/docs/valkey/cluster-mode-enabled-and-disabled), [node specification](https://docs.cloud.google.com/memorystore/docs/valkey/instance-node-specification) and [connect to an instance](https://docs.cloud.google.com/memorystore/docs/valkey/connect-instance) | Cluster mode disabled works with any Redis client; custom node types only with cluster mode disabled; primary endpoint; firewall ports |
| [Cloud SQL pricing](https://cloud.google.com/sql/pricing) | Price of `db-g1-small` and SSD storage in `europe-west1` (read on 11.12.2026); shared-core types have no SLA |
| [Cloud SQL flags](https://docs.cloud.google.com/sql/docs/postgres/flags) | Default `max_connections`: 25 for about 0.5 GB of memory, 50 for about 1.7 GB (read on 15.12.2026) |
| [Cloud Run container contract](https://docs.cloud.google.com/run/docs/container-contract), [memory limits](https://docs.cloud.google.com/run/docs/configuring/services/memory-limits) and [concurrency](https://docs.cloud.google.com/run/docs/about-concurrency) | In-memory file system; default 512 MiB, 1 vCPU and concurrency 80 (read on 15.12.2026) |
| [Free Compute Engine VM](https://docs.cloud.google.com/free/docs/free-cloud-features) | The free `e2-micro` VM is only in `us-west1`, `us-central1` and `us-east1` |
| [Cloud SQL extensions](https://docs.cloud.google.com/sql/docs/postgres/extensions) and [Cloud SQL release notes](https://docs.cloud.google.com/sql/docs/postgres/release-notes) | pgvector 0.8.5, the update of an extension after maintenance |
| [Firebase Hosting with Cloud Run](https://firebase.google.com/docs/hosting/cloud-run) and [Firebase Hosting cache](https://firebase.google.com/docs/hosting/manage-cache) | Only the `__session` cookie, the 60-second limit |
| [Google Cloud free program](https://docs.cloud.google.com/free/docs/free-cloud-features) | The free tiers (the free e2-micro VM and 5 GB of Cloud Storage only in US regions) |
| [Cloud Scheduler pricing](https://cloud.google.com/scheduler/pricing) | 3 free jobs for each billing account |
| [Google Cloud blog, region in Türkiye](https://cloud.google.com/blog/products/infrastructure/new-google-cloud-region-coming-to-turkiye/) and press reports | The region in Turkey is planned for 2028–2029, not open now |
| [The perils of the "real" client IP](https://adam-p.ca/blog/2022/03/x-forwarded-for/) and issue reports of other projects on Cloud Run | Use the last address of `X-Forwarded-For`. Not a Google document. |

Claude Code (AI agent) found and read these pages and drafted this note. Berkay made the first four decisions of section 1. The team made the fifth decision.

## 14. Open points

| Point | Status | Decides in |
|---|---|---|
| The last address of `X-Forwarded-For` is the client, so `TRUSTED_PROXY_COUNT=1` is correct | From community sources | WBS-9.2 (test on the deployed service) |
| Worker pools and Memorystore for Valkey in `europe-west1` | Not checked in the console yet | WBS-9.2 |
| The real number of database connections under load | Section 4 | WBS-9.2, WBS-10.3 |
| The price of the fallback VM (`e2-small`, section 7.1) | Not checked | WBS-9.2 |
| The Cloud SQL connection (Unix socket) from a worker pool | Not checked. If a worker pool does not have it, the API and the worker use the private IP address of Cloud SQL through Direct VPC egress (section 7). | WBS-9.2 |
| The CI job that builds the Android APK from `main` (D-04) | Not part of this note. WBS-12.3 builds it. | WBS-12.3 |
| The worker on `SIGTERM` | Decided (section 5). Not built yet. | WBS-9.2 |
| Who creates the GCP account and holds the billing | The free trial needs a payment card for the account check | Team |
| The ×2 peak price in the EVREN numbers | The page does not say. It does not change the result of section 10.2. | Berkay, with the EVREN account page |


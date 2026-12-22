# Infrastructure (WBS-9.2)

This folder has the Docker setup of Chiron and the one-time setup of Google Cloud (GCP).
Read the [deployment design](../docs/design/deployment.md) first. The section numbers below are the sections of that note.

| File | Use |
|---|---|
| `docker-compose.yml` | PostgreSQL with pgvector and Redis for local runs and tests |
| `Dockerfile` | One image for the API, the worker and the migrations (section 2). Build it from the repository root. |
| `../.dockerignore` | The files that the image build does not use |

## Run the image locally

```sh
docker compose -f infra/docker-compose.yml up -d --wait
docker build -f infra/Dockerfile -t chiron .
export DB=postgresql+asyncpg://chiron:chiron@host.docker.internal:5432/chiron REDIS=redis://host.docker.internal:6379/0
docker run --rm -e DATABASE_URL=$DB chiron alembic upgrade head
docker run --rm -p 8080:8080 -e DATABASE_URL=$DB -e REDIS_URL=$REDIS -e JWT_SECRET=<32 bytes or more> chiron
docker run --rm -e DATABASE_URL=$DB -e REDIS_URL=$REDIS chiron python -m app.worker
```

The API listens on `$PORT` (8080). It serves the web application at `/` and the API at `/api/v1` (section 3).

## Settings of the image

| Variable | Default | Use |
|---|---|---|
| `PORT` | `8080` | Cloud Run sets it. |
| `CHIRON_WEB_DIR` | `/app/web` | The built web application. Without it, the API serves only `/api` and `/health`. |
| `DB_POOL_SIZE` | `6` | Database connections for each process, no overflow (section 4). |

The other variables and secrets are in section 9.

## One-time GCP setup

A person does these steps once. The AI agent does not create accounts or enter payment details.
Run the commands in **Cloud Shell** (the `>_` button in the console). It has `gcloud` and `docker`.
The commands of steps 1 to 10 were run for the first deployment on 17.12.2026. Correct this file when a command needs a change.

### 1. Account, project and budget (in the console)

1. Sign up for the free trial ($300, 90 days). Do **not** click "Activate full account" or "Upgrade". A free-trial account closes by itself at the end, and nothing is charged.
2. Create a project. Its ID is `<PROJECT>` below.
3. Billing > Budgets and alerts: a budget equal to the free credit, in the currency of the account (for example ₺15,203 for $300). Use a custom date range that ends on the last day of the trial. Untick both "Savings" boxes, because the credit otherwise hides the cost. Add alerts at 50%, 90% and 100% (section 10).
4. IAM: add Burak as a second Owner, so the deployment does not depend on one person.

### 2. Settings for the commands

```sh
export PROJECT=<PROJECT> REGION=europe-west1
gcloud config set project $PROJECT
gcloud services enable run.googleapis.com artifactregistry.googleapis.com sqladmin.googleapis.com \
  memorystore.googleapis.com networkconnectivity.googleapis.com serviceconsumermanagement.googleapis.com \
  compute.googleapis.com secretmanager.googleapis.com iamcredentials.googleapis.com sts.googleapis.com
```

### 3. Artifact Registry

```sh
gcloud artifacts repositories create chiron --repository-format=docker --location=$REGION
```

Each deployment adds an image. In the console, add a cleanup policy that keeps the 5 newest images (the free tier is 0.5 GB).

### 4. Cloud SQL (section 6, about 10 minutes)

```sh
gcloud sql instances create chiron-db --database-version=POSTGRES_17 --tier=db-g1-small \
  --edition=enterprise --region=$REGION --storage-type=SSD --storage-size=10
gcloud sql databases create chiron --instance=chiron-db
gcloud sql users create chiron --instance=chiron-db --password=<DB_PASSWORD>
```

The password goes into the URL of `DATABASE_URL` (step 6). Use only letters and numbers in it, for example `openssl rand -hex 24`. Otherwise URL-encode it in step 6.

Cloud SQL has pgvector 0.8.5 for PostgreSQL 17. The migration `CREATE EXTENSION vector` needs a user with the role `cloudsqlsuperuser`. Users made with `gcloud sql users create` have it.

### 5. Valkey (section 7). Deadline for a working connection: 20.12.2026

```sh
gcloud network-connectivity service-connection-policies create chiron-valkey \
  --network=default --region=$REGION --service-class=gcp-memorystore --psc-connection-limit=2 \
  --subnets=https://www.googleapis.com/compute/v1/projects/$PROJECT/regions/$REGION/subnetworks/default
gcloud memorystore instances create chiron-queue --location=$REGION \
  --endpoints="[{\"connections\": [{\"pscAutoConnection\": {\"network\": \"projects/$PROJECT/global/networks/default\", \"projectId\": \"$PROJECT\"}}]}]" \
  --shard-count=1 --replica-count=0 --node-type=custom-pico --mode=cluster-disabled
gcloud memorystore instances describe chiron-queue --location=$REGION
```

- In the output, find the connection with `connectionType: CONNECTION_TYPE_PRIMARY`. Then `REDIS_URL=redis://<ipAddress>:6379/0`.
- If the output shows transit encryption or IAM authentication turned on, tell the team: the code uses a plain `redis://` connection.
- The default network has the rule `default-allow-internal`, which allows the ports 6379 and 11000-13047. If that rule is missing, add a rule for them.
- If this step or the connection fails, use the fallback of section 7.1.

### 6. Bucket and secrets

```sh
gcloud storage buckets create gs://$PROJECT-sources --location=$REGION \
  --uniform-bucket-level-access --public-access-prevention
printf '%s' 'postgresql+asyncpg://chiron:<DB_PASSWORD>@/chiron?host=/cloudsql/'$PROJECT':europe-west1:chiron-db' \
  | gcloud secrets create DATABASE_URL --data-file=-
openssl rand -base64 48 | tr -d '\n' | gcloud secrets create JWT_SECRET --data-file=-
printf '%s' '<EVREN key of production>' | gcloud secrets create EVREN_API_KEY --data-file=-
```

Burak enters the EVREN key himself. Do not send it in a chat.

### 7. Runtime service account

```sh
gcloud iam service-accounts create chiron-run
export RUN_SA=chiron-run@$PROJECT.iam.gserviceaccount.com
for role in roles/cloudsql.client roles/secretmanager.secretAccessor; do
  gcloud projects add-iam-policy-binding $PROJECT --member=serviceAccount:$RUN_SA --role=$role
done
gcloud storage buckets add-iam-policy-binding gs://$PROJECT-sources \
  --member=serviceAccount:$RUN_SA --role=roles/storage.objectAdmin
```

### 8. The three Cloud Run resources

Build and push the image once from Cloud Shell, so all three start with the real image. A sample image does not work: the worker pool needs Python.
Use the branch `main` after the merge of WBS-9.2. Before the merge, use `feat/wbs-9-2-docker-gcp`.
The deploy job of CI later changes only the image, and the other settings stay (section 9).

```sh
git clone --depth 1 --branch main https://github.com/Bur8300/Chiron.git && cd Chiron
export IMAGE=$REGION-docker.pkg.dev/$PROJECT/chiron/chiron:setup
gcloud auth configure-docker $REGION-docker.pkg.dev --quiet
docker build -f infra/Dockerfile -t $IMAGE . && docker push $IMAGE

export SQL=$PROJECT:$REGION:chiron-db
export REDIS_URL=redis://<Valkey address>:6379/0

gcloud run jobs create chiron-migrate --image=$IMAGE --region=$REGION --service-account=$RUN_SA \
  --command=alembic --args=upgrade,head --set-cloudsql-instances=$SQL \
  --set-secrets=DATABASE_URL=DATABASE_URL:latest --max-retries=0
gcloud run jobs execute chiron-migrate --region=$REGION --wait

gcloud run deploy chiron-api --image=$IMAGE --region=$REGION --service-account=$RUN_SA \
  --cpu=1 --memory=1Gi --concurrency=20 --min-instances=0 --max-instances=2 --allow-unauthenticated \
  --add-cloudsql-instances=$SQL --network=default --subnet=default --vpc-egress=private-ranges-only \
  --set-secrets=DATABASE_URL=DATABASE_URL:latest,EVREN_API_KEY=EVREN_API_KEY:latest,JWT_SECRET=JWT_SECRET:latest \
  --set-env-vars="^@^REDIS_URL=$REDIS_URL@GCS_BUCKET=$PROJECT-sources@TRUSTED_PROXY_COUNT=1@RAG_TOP_K=8@RAG_RERANK_THRESHOLD=0.1@CORS_ORIGINS=capacitor://localhost,https://localhost"

gcloud run worker-pools deploy chiron-worker --image=$IMAGE --region=$REGION --service-account=$RUN_SA \
  --cpu=1 --memory=2Gi --instances=1 --command=python --args=-m,app.worker \
  --add-cloudsql-instances=$SQL --network=default --subnet=default --vpc-egress=private-ranges-only \
  --set-secrets=DATABASE_URL=DATABASE_URL:latest,EVREN_API_KEY=EVREN_API_KEY:latest \
  --set-env-vars=REDIS_URL=$REDIS_URL,GCS_BUCKET=$PROJECT-sources,WORKER_CONCURRENCY=5
```

The `^@^` at the start of `--set-env-vars` makes `@` the separator, because `CORS_ORIGINS` contains a comma.

The API and the worker need the same `GCS_BUCKET` (the bucket of step 6). Without it, the API writes the files to the disk of its own container, and the worker cannot read them.

`gcloud run jobs deploy --image` keeps the other settings of the job (secrets, Cloud SQL). The deploy job of CI depends on it. The first deployment from CI on 17.12.2026 showed this.

### 9. Deployment from GitHub (Workload Identity Federation)

From the README of `google-github-actions/auth`. The provider accepts only the repository `Bur8300/Chiron`.

```sh
gcloud iam service-accounts create chiron-deploy
export DEPLOY_SA=chiron-deploy@$PROJECT.iam.gserviceaccount.com
# roles/run.developer runs the migration job and deploys the worker pool (CI, 17.12.2026).
for role in roles/artifactregistry.writer roles/run.developer; do
  gcloud projects add-iam-policy-binding $PROJECT --member=serviceAccount:$DEPLOY_SA --role=$role
done
gcloud iam service-accounts add-iam-policy-binding $RUN_SA \
  --member=serviceAccount:$DEPLOY_SA --role=roles/iam.serviceAccountUser

gcloud iam workload-identity-pools create github --location=global --display-name="GitHub Actions"
gcloud iam workload-identity-pools providers create-oidc chiron --location=global \
  --workload-identity-pool=github --display-name="Bur8300/Chiron" \
  --issuer-uri="https://token.actions.githubusercontent.com" \
  --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository" \
  --attribute-condition="assertion.repository == 'Bur8300/Chiron'"
export POOL=$(gcloud iam workload-identity-pools describe github --location=global --format="value(name)")
gcloud iam service-accounts add-iam-policy-binding $DEPLOY_SA --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/$POOL/attribute.repository/Bur8300/Chiron"
gcloud iam workload-identity-pools providers describe chiron --location=global \
  --workload-identity-pool=github --format="value(name)"
```

The last command prints the value of `GCP_WIF_PROVIDER`. A new binding can take up to 5 minutes.

### 10. GitHub repository variables

In GitHub: Settings > Secrets and variables > Actions > Variables. Only an admin of the repository (Burak) can open this page. They are not secrets:

| Variable | Value |
|---|---|
| `GCP_PROJECT_ID` | `<PROJECT>` |
| `GCP_WIF_PROVIDER` | The output of the last command of step 9 |
| `GCP_DEPLOY_SERVICE_ACCOUNT` | `chiron-deploy@<PROJECT>.iam.gserviceaccount.com` |

When `GCP_PROJECT_ID` exists, the `deploy` job of `.github/workflows/ci.yml` runs after each merge into `main`. To deploy the current `main` at once, open its last CI run in the Actions tab and click "Re-run all jobs".

### 11. Portal setup import

The setup import writes the portal data (users, classes, courses, assignments and grades) to the database (WBS-3.3, FR-12). Without it, no user can log in. Run it after the first migration. A second run adds only new records, so it is safe to run again.

The job also prints one activation code for each administrator who is not active (#183). Give each code to its administrator. The administrator then creates the codes of the teachers and students. A later run gives new codes to the administrators who are still not active, and their old codes stop working.

```sh
export PROJECT=$(gcloud config get-value project) REGION=europe-west1
export SQL=$PROJECT:$REGION:chiron-db RUN_SA=chiron-run@$PROJECT.iam.gserviceaccount.com
# The image that the API runs now. CI tags each image with the commit, not with "latest".
export IMAGE=$(gcloud run services describe chiron-api --region=$REGION \
  --format='value(spec.template.spec.containers[0].image)')
gcloud run jobs deploy chiron-setup --image=$IMAGE --region=$REGION --service-account=$RUN_SA \
  --command=python --args=-m,app.services.portal.setup --set-cloudsql-instances=$SQL \
  --set-secrets=DATABASE_URL=DATABASE_URL:latest --max-retries=0 --execute-now --wait
```

Read the codes in the output of the job:

```sh
gcloud logging read 'resource.type=cloud_run_job AND resource.labels.job_name=chiron-setup' \
  --freshness=1h --order=asc --format='value(textPayload)'
```

The codes stay in Cloud Logging, so activate the administrator accounts soon after the job. A used code has no value.

`jobs deploy` creates the job or updates it to the current image, so use the same commands for a later run. The CI deploy job does not run this job. The image must contain the import (WBS-3.3), so run it after the merge.

## Checks after the first deployment

These are open points of the deployment design (section 14):

- `GET /health`, `/` and `/giris` on the service address. `/api/v1/unknown` returns a Problem 404.
- The worker and the API connect to Valkey (section 7). Deadline 20.12.2026.
- The worker pool connects to Cloud SQL through the Unix socket. If not, use the private IP address (section 14).
- Send a request with a false `X-Forwarded-For` and check the address that the API logs (`TRUSTED_PROXY_COUNT=1`, section 4).
- A new deployment stops the old worker with `SIGTERM`, and the log shows no new job after the stop (section 5).

After the final demo, delete the project, so that no cost continues (section 10).

# End-to-end tests (WBS-10.5)

These tests use the web application in a browser on the whole system. The API, the worker, PostgreSQL and Redis are real. The API and the worker run from the production image (`infra/Dockerfile`).

Only EVREN is a fake (`fake_evren.py`). The real EVREN can refuse a request with `429`, so a test would sometimes fail without an error in Chiron. The AI evaluation (WBS-10.2) checks the real models.

## Flows

| Test in `main-flows.e2e.ts` | Use cases |
|---|---|
| The administrator activates the account and imports the portal | UC-01, UC-02 |
| The student uploads a PDF, asks questions, downloads a summary and solves a quiz | UC-01, UC-03 to UC-07 |
| The student sees the weekly plan of the worker | UC-08, UC-12 |
| The teacher sees the results and the token usage of the student | UC-09 |
| The administrator changes the teacher of the student, and only the new teacher has access | UC-02, UC-09 |

## Run the tests

You need Docker and Node.js. Run these commands from the repository root:

```sh
docker build -f infra/Dockerfile -t chiron .
cd frontend
npm ci
npx playwright install chromium
npm run test:e2e
```

- Build the image again after a change of the application. The tests use the image and not your files.
- To use another image, set `CHIRON_IMAGE`. To use another port than 8091, set `E2E_PORT`.
- The tests start their own containers (`chiron-e2e`) and remove them at the end. They do not change your development database.
- After a run, `results/containers.log` has the logs of the API, the worker and the fake EVREN. After a failure, `results/playwright/` has a trace and a screenshot.

CI runs the tests in the `image` job.

## Not in these tests

- **Pages that are not built:** the source upload and the plan note of the teacher, the one-time codes, the ticks of the plan steps (#195) and the conversations (#192). The test gets the one-time codes from the API. Add each flow in the PR of its page.
- **The native application:** see the [phone check](../../docs/testing/native-app-check.md).
- **Phone screens:** `tests/mobile/browser/` checks them with a mocked API.

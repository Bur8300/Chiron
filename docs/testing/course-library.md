# Course and source validation

Abdullah Faruk Özbek owns this draft for WBS-10.6.
It records local checks for the [course and source integration](../design/course-library.md).
Human review and deployed acceptance are pending.

## Reproduce the checks

Use a disposable PostgreSQL database with pgvector and a Redis instance.
Set DATABASE_URL and REDIS_URL for the test process.
Run the following command from the backend folder.

```sh
python -m pytest -q ../tests/backend/db/test_sources_api.py ../tests/backend/test_openapi_contract.py ../tests/backend/db/test_source_processing.py
```

Run these commands from the frontend folder with Chromium available.

```sh
npm test
npm run typecheck:tests
npm run lint
npm run build
npm run api:check
npm run test:browser
```

## Local evidence

| Scope | Check | Result |
|---|---|---|
| FR-10 | [API tests](../../tests/backend/db/test_sources_api.py) check class access, roles, empty assignments and curriculum order. | The selected backend suites passed 73 tests. |
| UC-03 and UC-04 | [Component tests](../../tests/frontend/Courses.test.tsx) check course selection, file limits, processing, failure, deletion and a lost upload response. | The frontend suite passed 56 tests. |
| FR-13, FR-15 to FR-17 | [Browser tests](../../tests/frontend/browser/foundation.browser.ts) check the multipart request, a long name at 360 px, status changes, the download name and course selection. | Chrome passed the upload and course selection checks with simulated API responses. |

The browser runs used temporary local ports. The browser fixtures use synthetic student data.
Automated layout and accessibility checks covered 360, 768 and 1440 px.
The API tests used a test identity. They checked the API and worker separately from the browser.

## Pending demo checks

1. Sign in with a mock portal student on the deployed system.
2. Compare courses, units and topics with the portal fixture.
3. Upload a readable PDF. Wait for the deployed worker to finish.
4. Download the PDF and compare it with the original.
5. Upload a scan without readable text. Check the failure reason.
6. Delete a source. Reload the page and check that the source stays absent.
7. Check that new answers, summaries and quizzes exclude the deleted source when those flows are available.

## Router integration draft, 19 December 2026

The course tests returned 404 without the course router on main at `4a08459`.
Both tests passed on the adjusted [#154](https://github.com/Bur8300/Chiron/pull/154) branch.
A three-way file comparison with main kept both the dashboard and course registrations.
Ruff check and format passed on both versions of the application entry point.

A disposable copy of main included this change and the pending [#69](https://github.com/Bur8300/Chiron/issues/69) reassignment tests.
All 92 selected tests passed with PostgreSQL 17, pgvector and Redis 8.12.
The selection covered the source API, source processing, dashboard API, dashboard calculations,
reassignment and OpenAPI contract. This run used synthetic data. Deployment remains pending.

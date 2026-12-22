# Dashboard page validation

Abdullah Faruk Özbek owns this local validation draft for WBS-7.3, issue #71.
It covers [the dashboard pages](../design/dashboard-pages.md) for UC-09 and UC-10.
Human review and deployment checks are pending.

## Reproduce the checks

From the frontend folder, use the locked dependencies and Chrome or Chromium.

```sh
npm test
npm run typecheck:tests
npm run lint
npm run build
npm run api:check
npm run test:browser
```

From the backend folder, use a disposable PostgreSQL database with pgvector and Redis.
Set DATABASE_URL and REDIS_URL for the test process.

```sh
python -m pytest -q ../tests/backend/db/test_dashboard_api.py ../tests/backend/test_openapi_contract.py ../tests/backend/test_dashboard.py
```

## Local evidence

- The frontend suite passed 56 tests. Type checking, lint, build and API client checks passed.
- The [component tests](../../tests/frontend/Dashboard.test.tsx) checked teacher subject scope, class and subject filters, missing grades, zero usage, date validation, detail denial and retry.
- The [Chrome tests](../../tests/frontend/browser/dashboard.browser.ts) used synthetic students at 360 and 1360 pixels. The first run found a keyboard focus failure on return to the student list. Both role tests passed after the fix. The checks covered overflow and automated WCAG A and AA checks.
- The selected backend suites passed 36 tests. They include the [dashboard API tests](../../tests/backend/db/test_dashboard_api.py) for assignment boundaries, topic rates and token totals.

The browser used simulated responses. The API tests ran separately.

## Pending acceptance

1. Sign in as a mock teacher and compare the subject and assigned students with the portal.
2. Sign in as a mock administrator. Check all subjects and then filter by class and subject.
3. Compare one day of usage with the recorded token and request totals for Istanbul time.
4. Check that a student outside the assignment does not appear or open in detail.

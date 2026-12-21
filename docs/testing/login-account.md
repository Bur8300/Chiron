# Login and account validation

| Field | Value |
|---|---|
| Activity | WBS-2.4 and the frontend part of #43 |
| Owner | Abdullah Faruk Özbek |
| Date | 9 December 2026 |
| Status | The team merged [PR #122](https://github.com/Bur8300/Chiron/pull/122). The #43 validation update is a draft based on e82ae53. |
| Branch | `feat/wbs-2-4-login-account`, based on `a42931d` |
| Sources | [Design note](../design/login-account.md), `contracts/openapi.yaml`, root and frontend `AGENTS.md` |
| Environment | Node 24.19.0, npm 11.17.0, Linux, local Google Chrome for Playwright |

## Test-first evidence

The new `tests/frontend/App.test.tsx` initially had 19 failing tests against the existing preview-only application.
The implementation then passed those tests.
Additional regressions cover unavailable refresh, expired session, unknown role, password paste, weak-password feedback and duplicate submission.
All test files are under the root `tests/frontend/` folder.
Fixtures use synthetic portal IDs and names. They contain no real student data.

## Checks

| Command from `frontend/` | Result |
|---|---|
| `npm test` | 48 tests passed in four files. |
| `npm run lint` | Passed with zero warnings. |
| `npm run typecheck:tests` | Passed. |
| `npm run build` | Passed. |
| `npm run api:check` | Passed. Generated files match the contract. |
| `git diff --check` | Passed. |
| `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/google-chrome npm run test:browser` | Eight tests passed. |

The project requests Node 22 in `.nvmrc`. This local run used Node 24; it does not claim a Node 22 result.
Browser checks cover all current routes at 360, 768 and 1440 px, automated WCAG A/AA checks, keyboard navigation, Escape, skip links, enlarged text, login, account, logout, reload and browser history.
A repeat browser run caught low contrast during the disabled-to-enabled button color transition.
The draft removes that color transition. It keeps the pressed-state movement and reduced-motion support.
The screenshot test saves login, activation, account and workspace layouts under `tests/frontend/browser-results/`.
These generated results are ignored by Git. Account screenshots use mocked API data.

## Follow-up on 16 December 2026

Hasan approved the original PR head `09a16b3`. These local changes need separate review.
A regression test reproduced the failed recovery after a startup 503 and rejected login.
Before the fix, the client sent only one refresh request even after the user selected `Tekrar dene`.
The new 360 px browser test also caught an enabled retry button during a pending login.
The updated client allows a manual retry after rejection and still blocks recovery after logout.

All 50 unit and component tests and all nine browser tests passed with synthetic data.
Lint, test type checks, build and API drift checks passed on the PR branch.
Port 4173 was in use. A temporary copy of the Playwright configuration used port 4187.
These checks use mocked API responses. See the integrated run below for the backend from #123 and #124.

## Preview retirement (#43)

The local validation draft uses the application at `e82ae53` and the new browser regression test.
The earlier results above describe the original PR.

1. Build the web app. Serve the output through FastAPI with `CHIRON_WEB_DIR`.
2. Use isolated PostgreSQL and Redis instances. Apply migrations and run the mock portal setup.
3. Open the old student, teacher and administrator links in Chrome. All three returned to login.
4. Activate a mock student and open the administrator account page. The app denied access.
   The refresh cookie had the HttpOnly flag. Its value changed on session restoration.
5. Log out, go back and sign in again. Logout removed the cookie. Back returned to login.
   The student could sign in again.

This local run used real API responses and mock identities. It did not use the cloud deployment.
The [browser suite](../../tests/frontend/browser/foundation.browser.ts) separately uses synthetic API responses.
It checks all three preview paths, wrong-role visits through browser history and logout.
Run `npm run test:browser` from `frontend/`.

The [dashboard](../../tests/backend/db/test_dashboard_api.py) and
[reassignment](../../tests/backend/db/test_dashboard_reassignment.py) suites passed all 10 local tests.
They check assigned students and changes to access after reassignment.
The [backend CI job](https://github.com/Bur8300/Chiron/actions/runs/50884273660/job/157063640670)
ran the [role matrix](../../tests/backend/db/test_authorization.py) and
[session tests](../../tests/backend/db/test_auth_api.py), including concurrent refresh and logout.
The full backend job reported 1,178 passes and six skips.

This check does not cover the later one-time code flow, cloud routing, rate limits or manual accessibility acceptance.

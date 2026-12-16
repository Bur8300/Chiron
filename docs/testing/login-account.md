# Login and account validation

| Field | Value |
|---|---|
| Activity | WBS-2.4 and the frontend part of #43 |
| Owner | Abdullah Faruk Özbek |
| Date | 9 December 2026 |
| Status | Hasan approved the 9 December draft on 16 December 2026. The local recovery fix needs review and backend acceptance. |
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
These checks use mocked API responses. The backend from #123 and #124 still needs integration testing.

## Pending acceptance

- Run with the repository's Node 22 environment and CI after publication.
- Test the merged #55 backend with the frontend. Check imported-account activation, login and invalid credentials.
- Verify real HttpOnly cookie rotation and server revocation, including a refresh in flight during logout.
- Verify wrong-role and unassigned-student API requests are denied by the backend.
- Test server 429 responses and real deployment routing for `/api/v1` and SPA deep links.
- Complete the manual assistive-technology and deployment accessibility checks.
- Implement and verify the remaining administrator account operations mapped to WBS-2.4. The personal account page does not implement FR-08 or FR-09.
- Review the follow-up before publication. Faruk must confirm his personal AI-reading checklist in the PR.

These results establish frontend behavior against mocked contract responses.
They do not prove backend security, complete #43 or #56, or satisfy the full course acceptance on their own.

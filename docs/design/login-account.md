# Login and account pages

| Field | Value |
|---|---|
| Activity | WBS-2.4, T-02, D-01, D-03; WBS-1.6 preview handoff |
| Issues | [#56](https://github.com/Bur8300/Chiron/issues/56), [#43](https://github.com/Bur8300/Chiron/issues/43) |
| Owner | Abdullah Faruk Özbek |
| Reviewer | Hasan Yalçın Arıkanoğlu |
| Date | 9 December 2026 |
| Status | Hasan approved the 9 December draft on 16 December 2026. The local recovery fix needs review and backend acceptance. |
| Dependencies | The API client from PR #109; backend authentication in [#55](https://github.com/Bur8300/Chiron/issues/55) |

## Sources and scope

Inputs: `docs/RequirementsSpec.md`, `docs/ProjectPlan.md`, `contracts/openapi.yaml`, `frontend/AGENTS.md`, the frontend foundation and API client design notes.
The contract at base commit `a42931d` defines the endpoints and password rules.
UI/UX Pro Max supplied form, focus and error-summary guidance.
The draft keeps the existing Chiron colors, components and responsive navigation.

The draft implements login, imported-account activation, a read-only personal account page and logout for all three roles.
It removes the public role-preview shortcuts.
Study pages and administrator assignment, import and account-deletion pages remain placeholders.
Those administrator operations are separate from the personal `/hesabim` page.
Requirements Specification maps FR-08 and FR-09 to WBS-2.4 as well. This draft does not satisfy those requirements or complete all WBS-2.4 acceptance.
Do not close #56 on the strength of these mocked auth tests alone.
The issue due date remains 6 December 2026. This draft does not change that date.

## Requirement traceability

| Requirement | Implementation | Evidence / limit |
|---|---|---|
| FR-02 | Activate an existing portal account with a new password. There is no public registration endpoint. | Confirmation and contract password validation; server weak-password feedback. Real imported-account acceptance needs #55. FR-02 changed on 20.12.2026: activation also needs a single-use code, and a password reset is new. The page has the code field (#183). The password reset page comes with #193. |
| FR-03 | Login with portal ID and Chiron password. Resolve the role with `GET /api/v1/me`. | Tests cover student, teacher and administrator homes. |
| FR-04 | Remove local account state immediately on logout. Revoke the refresh cookie through the logout endpoint. | Tests cover logout, failure, retry and browser history. Real cookie revocation remains unverified. |
| FR-05 | Use one generic invalid-login message. Do not display server error details. | Component tests. Activation failures also avoid account enumeration. |
| FR-06 | Guard workspace routes with the verified session and role. Unknown roles fail closed. | Direct URL and wrong-role tests. API authorization is still mandatory. |
| NFR-11 | Use Turkish interface text in `src/i18n/tr.ts`. | UI and browser checks. |
| NFR-12, NFR-13 | Preserve role navigation, page titles and layouts from 360 px. | Browser checks at 360, 768 and 1440 px. |
| NFR-15 | Labels, password-manager support, error summary, focus, keyboard menu and skip link. | Automated axe and keyboard checks. Manual assistive-technology acceptance remains pending. |

FR-07 assignment enforcement belongs on the API. A hidden link does not enforce student-data access.

## Routes and account data

| Route | Access |
|---|---|
| `/giris` | Public login. An authenticated user continues to their role home. |
| `/hesap-etkinlestir` | Public activation form for imported accounts. |
| `/hesabim` | Any authenticated role. |
| `/ogrenci/*` | Student only; known routes from `src/app/routes.ts`. |
| `/ogretmen/*` | Teacher only; known routes from `src/app/routes.ts`. |
| `/yonetici/*` | Administrator only; known routes from `src/app/routes.ts`. |
| `/onizleme/*` | Retired. Redirect to login; never render preview workspace content. |

The account page shows full name, portal ID and role from `/me`.
It also shows the subject when the teacher response includes one.
It does not invent profile fields or profile-edit endpoints.
The server role `administrator` maps to the existing frontend role key `admin`.

## Session and failure behavior

The application owns one web API client.
The access token stays in the client closure. No token or role is written to local or session storage.
The client sends `credentials: include`. The browser handles the HttpOnly refresh cookie.
On load, refresh the session and then read `/me`. Do not show protected content before both succeed.
A refresh 401 means no valid session. A network error or other failed refresh response offers recovery.
The initial effect supports React StrictMode without a second cookie rotation.

The existing transport retries a protected 401 once after a shared refresh.
A terminal 401 clears the displayed session and returns to login.
A generation counter and request cancellation discard stale profile responses.
Logout clears the token and account before the server call finishes.
The transport waits for a pending login or refresh before it revokes the cookie.
If revocation fails, keep the user signed out locally and offer a logout retry.
Block a new login until that retry succeeds. Explain that reloading before successful revocation can restore the cookie session.

Login and activation prevent duplicate submission.
Activation checks the contract's 8–128-character range, password confirmation and password inequality with the portal ID.
The server checks common passwords.
A 429 reads `Retry-After` as seconds or an HTTP date. The form waits until that time.
Without a usable header, show a generic rate-limit message. Do not invent a fixed delay.

Use an error summary with links to invalid fields. Focus the summary after a failed submission.
Keep inline errors associated with their inputs. Allow paste and password managers.
Do not display arbitrary server detail text, credentials or tokens.

## Session recovery after a rejected login

On 16 December, Hasan approved PR #122 at `09a16b3` and reported a recovery issue.
If startup refresh fails with a service error, the user can still try to sign in.
A rejected sign-in must not trigger an automatic refresh with the previous cookie.
The explicit `Tekrar dene` action can check that cookie again after the request ends.
A successful refresh must load the profile before the workspace opens.
An explicit logout blocks both kinds of recovery until a new sign-in succeeds.
This follow-up needs review.

## Integration and review gates

The frontend calls `/api/v1` on its own origin.
The development or production reverse proxy must route that prefix to the backend.
Its SPA fallback must not return HTML for API requests.
There is no production mock login or bypass in the application.
Only tests replace API responses with synthetic fixtures.

Backend issue #55 is closed. PRs #123 and #124 are now on main.
Before acceptance, test the integrated application with imported mock portal accounts, real cookie rotation and real API role/assignment checks.
Keep #43 open until both frontend and API checks pass together.
Keep #56 open until the remaining WBS-2.4 scope, review and merge requirements are met.
Faruk approved the shown draft for commit, push and PR publication on 9 December 2026.
The personal AI-reading checklist remains for Faruk to confirm in the PR.
Hasan must review the PR before merge. No release is part of this task.

See [validation evidence](../testing/login-account.md).

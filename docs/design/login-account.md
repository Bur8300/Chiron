# Login and account pages

| Field | Value |
|---|---|
| Activity | WBS-2.4, T-02, D-01, D-03; WBS-1.6 preview handoff |
| Issues | [#56](https://github.com/Bur8300/Chiron/issues/56), [#43](https://github.com/Bur8300/Chiron/issues/43) |
| Owner | Abdullah Faruk Özbek |
| Reviewer | Hasan Yalçın Arıkanoğlu |
| Date | 9 December 2026 |
| Status | The team merged [PR #122](https://github.com/Bur8300/Chiron/pull/122). The #43 validation update is a draft based on e82ae53. |
| Dependencies | The API client from PR #109; backend authentication in [#55](https://github.com/Bur8300/Chiron/issues/55) |

## Sources and scope

Inputs: `docs/RequirementsSpec.md`, `docs/ProjectPlan.md`, `contracts/openapi.yaml`, `frontend/AGENTS.md`, the frontend foundation and API client design notes.
The contract at base commit `a42931d` defines the endpoints and password rules.
UI/UX Pro Max supplied form, focus and error-summary guidance.
The draft keeps the existing Chiron colors, components and responsive navigation.

The draft implements login, imported-account activation, a read-only personal account page and logout for all three roles.
It removes the public role-preview shortcuts.
The administrator uses a separate page for assignments, portal imports and account deletion (PR #159).
The personal account page does not grant administrator permissions.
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
The team merged this recovery fix in PR #122.

## Integration and review gates

The frontend calls `/api/v1` on its own origin.
The development or production reverse proxy must route that prefix to the backend.
Its SPA fallback must not return HTML for API requests.
There is no production mock login or bypass in the application.
Only tests replace API responses with synthetic fixtures.

## Preview retirement (WBS-1.6, #43)

[App.tsx](../../frontend/src/App.tsx) replaces every old `/onizleme/*` URL with `/giris`.
The login page has no role shortcuts. Protected routes wait for session restoration.
The session gate checks the role on each visit, including browser history navigation.
The API independently checks the current role and the assignment of the requested student.
Logout clears local access and asks the server to revoke the session.
See the [browser and API evidence](../testing/login-account.md#preview-retirement-43).

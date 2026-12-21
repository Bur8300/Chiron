# Sessions and Role Checks (WBS-2.3, part 1)

| Field | Details |
|---|---|
| WBS activity | WBS-2.3 Authentication and role-based access (task T-02, issue #55) |
| Owner | Burak Emre Polat |
| Reviewer | Metin Furkan Amarat |
| Depends on | [Access and privacy design](access-privacy.md), [API contract](../../contracts/openapi.yaml), [database design](database.md) |
| Status | Draft, 14.12.2026. The code and the tests are in the same PR. |

This note says how the API builds the sessions of the access and privacy design.
It does not repeat the decisions of that design. It adds only what is missing for the code.
Items marked **Proposal** are new. The review decides them.

## 1. Goal

An imported user activates the account, logs in, stays logged in and logs out.
The API knows the user and the role on every call.
The login pages (PR #122) and the job endpoints then work with real users.

Requirements: FR-02 to FR-06, FR-40, NFR-01 to NFR-03.

**In this part:** `activateAccount`, `login`, `refreshTokens`, `logout`, `getMe`, role checks, the course check, rate limits and CORS.

**Not in this part:**

| Work | Where |
|---|---|
| Assignments and account deletion (FR-08, FR-09) | WBS-2.3, part 2, in a separate PR |
| Portal import (FR-12) and the grade read at login (FR-11) | WBS-3.3 |
| `getMyTokenUsage` (FR-37) | Not planned in a PR yet |
| Full authorization matrix tests | WBS-2.2 |

The endpoints of the contract do not change. Only the text of `refreshTokens` about reuse detection changes.

The code is in `backend/app/services/auth/`, `backend/app/api/auth.py`, `backend/app/api/me.py` and `backend/app/api/deps.py`.

## 2. Approaches

| Approach | Result |
|---|---|
| Own code for the contract flow, with PyJWT and argon2-cffi | **Chosen.** It follows the contract and the decisions of WBS-2.1. It adds two small libraries. |
| A ready authentication package, for example fastapi-users | Refused. It uses registration with an e-mail address. Activation with a portal ID and the token families stay our own code. |
| An external identity service | Refused. It changes the contract and PR #122. User data leaves Chiron. |

## 3. Behavior

### 3.1 Activation and login

- Activation needs the portal ID and a valid single-use activation code (FR-02, #183). A portal ID alone is not accepted. An unknown portal ID, a wrong, used or expired code and an active account get the same error (FR-05).
- Activation sets the password only if the account has no password. One transaction sets the password and marks the code as used. Two requests at the same time cannot both activate the account.
- A password reset (`POST /auth/reset-password`) needs a reset code and an active account. It changes the password, ends all sessions of the user and logs the user in. All failures give the same error (FR-05).
- A new session starts only if the password is still the one that the API checked. A login with the old password during a reset gets `login_failed`.
- For an unknown portal ID, the API checks the code against a fixed hash. The answer then takes about the same time.
- Login returns `login_failed` for an unknown portal ID, a wrong password and an account that is not active (FR-05).
- For an unknown or inactive account, the API checks the password against a fixed hash. The answer then takes about the same time.
- **Proposal:** Argon2id uses 19 MiB of memory, 2 iterations and 1 thread. This is the minimum in the OWASP Password Storage Cheat Sheet. It keeps the memory of a Cloud Run instance low when a class logs in together.
- **Proposal:** the API changes a password to Unicode NFC before it counts the characters or makes the hash. Different devices can send the same Turkish letter in two forms.

### 3.2 Refresh and logout

- The API locks the user row during a refresh and a logout. Refreshes and logouts of one user run one after the other. A logout then also ends a session that a refresh makes at the same time.
- A token from the cookie gives a new cookie. A token from the body gives a new token in the body. If both are present, the API uses the body.
- A refresh with no token returns `401`. A logout with no token returns `204`.
- A login deletes the expired tokens of the user.

**Proposal: 10 seconds of tolerance for a used token.**
Reuse detection (access and privacy design, section 3.4) has a problem in normal use.
All tabs of a browser share one cookie. Two tabs can refresh at the same time with the same token.
A page reload during a refresh has the same result, because the browser can lose the new cookie.
Without a tolerance, the API reads this as a stolen token and logs the user out on all devices.

The rule is:

| Used token | Result |
|---|---|
| Revoked less than 10 seconds ago, and its family still has an active token | A new token in the same family |
| Revoked 10 seconds ago or more, and its family still has an active token | `401`. The API revokes all tokens of the user. |
| Its family has no active token | `401`. The API changes nothing. |

A logout revokes the whole family, so a used token never works after a logout.
The last row is for a device that lost its session before, for example after a logout.
Without it, each old device ends the new sessions of the user again.

The tolerance has a cost. A thief who uses a copy less than 10 seconds after the real refresh gets a session that the API does not detect. A logout on the real device ends this session too.

### 3.3 Checks on each call

- `get_current_user` checks the signature and the expiry of the access token. Then it reads the user from the database. A deleted user gets `401`.
- `require_role(...)` returns `403 forbidden` for a wrong role. It reads the role from the database, not from the token.
- `get_own_course` returns the course only if the student is enrolled through the class. Otherwise it returns `404`. WBS-4.3 and WBS-4.4 use it.
- After a logout, the access token works until it expires, at most 15 minutes (architecture note, section 3). The clients delete it at logout.

### 3.4 Rate limits

- The rules are in the access and privacy design, section 4.
- The API counts an attempt before it checks the password. Parallel requests cannot pass the limit.
- The Redis key has a hash of the portal ID, not the portal ID.
- A request with a weak password (`weak_password`) does not count for the portal ID.
- **Proposal:** if Redis does not answer, the API permits the login and writes an error log. Otherwise a Redis failure locks out all users.
- The API reads `X-Forwarded-For` only when `TRUSTED_PROXY_COUNT` is more than 0. It takes the entry that the trusted proxy added. The default is 0. WBS-9.1 sets the value.

## 4. Configuration

| Variable | Use | If it is missing |
|---|---|---|
| `JWT_SECRET` | Signs the access token (HS256). At least 32 bytes. | The API does not start. |
| `CORS_ORIGINS` | Allowed origins, with a comma between them | No other origin is allowed. |
| `TRUSTED_PROXY_COUNT` | Number of trusted proxies before the API | 0 |

CORS exposes the `Retry-After` header. Without this, the mobile applications cannot read it.

## 5. Database

Migration `0004` adds `refresh_tokens.family_id` (UUID, not null, with an index).
An existing token becomes its own family.
Part 2 adds the table `storage_deletions` ([assignments note](assignments.md), section 3).

## 6. Common passwords

The list has two sources:

- the 10,000 most common passwords of the SecLists project (MIT license). The API keeps only those with 8 or more characters, because shorter passwords are refused before.
- a short list of common Turkish passwords that the team writes.

The check ignores upper and lower case.

## 7. Tests

The tests are in `tests/backend/`. The team writes them before the code.

- Activation: success, unknown ID, missing, wrong, used or expired code (#183), active account, two activations at the same time, weak passwords.
- One-time codes and password reset (#183): who can create a code, codes for a class, a new code, the end of all sessions, the codes of the setup import.
- Login: the same answer for a wrong ID, a wrong password and an inactive account.
- Web and mobile: the cookie attributes, and no refresh token in the body for `client: web`.
- Refresh: rotation, expiry, two refreshes at the same time, reuse after 10 seconds.
- Logout: only one device, and no refresh after it.
- Access token: wrong signature, expired, `alg: none`, deleted user, changed role.
- Rate limits: the sixth attempt, the reset after a login, the IP limit, no Redis.
- Role and course checks.

## 8. Known limits

| Limit | Status |
|---|---|
| The web application has no page yet for a password reset and for the creation of codes. | #193 adds the reset page. #195 adds the creation of codes for teachers and administrators. Until then, only the API can do this. |
| A test with the real login pages needs users in the database. | WBS-3.3 imports them. |

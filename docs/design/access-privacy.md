# Access and Privacy Design (WBS-2.1)

| Field | Details |
|---|---|
| WBS activity | WBS-2.1 Access and privacy design (task T-02, issue #20) |
| Owner | Burak Emre Polat |
| Reviewer | Metin Furkan Amarat |
| Used by | WBS-2.2 authorization tests (Berkay), WBS-2.3 authentication and role-based access (Burak), WBS-2.4 account pages (Faruk), WBS-9.1 deployment design (Berkay), WBS-12.x mobile application |
| Status | Draft, 21.11.2026 |

This note describes how Chiron controls access and how it handles personal data (KVKK).
It builds on the [architecture note](architecture.md), the [API contract](../../contracts/openapi.yaml), the [portal data design](portal-data.md) and the database design (`database.md`, PR #48).

Requirements: FR-02 to FR-09, FR-17, FR-40, FR-42 to FR-45, NFR-01 to NFR-07.
Items marked **Proposal** are not decided yet. The review of this PR decides them.

## 1. Decisions

| Decision | Section | Who |
|---|---|---|
| Passwords have 8 to 128 characters. No other character rules. The API refuses a common password and a password that is the same as the portal ID. | 2 | Burak, 21.11.2026 |
| The web application keeps the access token in memory and the refresh token in an `HttpOnly` cookie. The mobile applications keep the refresh token in secure storage. | 3 | Burak, 21.11.2026 |
| A refresh token is valid for 30 days. Each refresh gives a new token (rotation). | 3 | Burak, 21.11.2026 |
| If a revoked refresh token of an active session is used again after 10 seconds, the API revokes all refresh tokens of the user (reuse detection). | 3 | Burak, 21.11.2026 (proposal by Metin), changed 14.12.2026 |
| Activation needs the portal ID and a single-use activation code. A password reset needs a single-use reset code. A teacher or administrator issues the codes. A code is valid for 14 days, and the database keeps only its hash. Activation with only a portal ID is not accepted. | 2.1 | Team, 20.12.2026 (#183) |
| Login and activate have a rate limit for each portal ID and for each IP address. | 4 | Burak, 21.11.2026 (proposal by Metin) |
| CORS allows only a fixed list of origins. | 5 | Burak, 21.11.2026 |
| An account deletion deletes the database rows at once. A background job deletes the files. | 7.4 | Burak, 21.11.2026 |
| The deletion of a teacher also deletes the shared sources and the quiz assignments of the teacher. The deletion dialog tells the administrator this before the deletion. | 7.4 | Burak, 21.12.2026 (#215, decision 4) |
| "A class" in a share or an assignment of a teacher means the assigned students of the teacher in this class. The access follows the current assignment. | 6.2 | Burak, 22.12.2026 (#229) |
| A teacher has the source limits of a student: 32 MB per file and 20 sources per course. A shared source does not count for the student. | 6.2 | Burak, 22.12.2026 (#229) |
| Teachers cannot ask Chiron questions in v1.0.0. The team can add this later. | 6.2 | Burak, 21.12.2026 (#215, decision 2) |
| A later import adds a deleted user again as a new account. Chiron keeps no list of deleted users. | 7.4 | Burak, 16.11.2026 (database design) |

## 2. Passwords (FR-02, FR-03, NFR-01)

- **Length:** 8 to 128 characters. The API counts Unicode characters, so Turkish letters count as one character.
- **No composition rules.** Chiron does not ask for upper case letters, digits or symbols. NIST SP 800-63B does not recommend these rules. They make users choose passwords that are easy to guess.
- **Refused passwords** (`422 weak_password`):
  - a password from a list of common passwords,
  - a password that is the same as the portal ID (case is not important).
- **Hash:** Argon2id with a random salt for each password (NFR-01). The database keeps only the hash (`users.password_hash`).
- **Proposal:** the list of common passwords is the 10,000 most common passwords of the SecLists project, with common Turkish passwords added. The file is in the backend code (WBS-2.3).

### 2.1 Activation and reset codes (FR-02, FR-05, NFR-04)

The code is in `backend/app/services/auth/codes.py` (#183).

- A code has 8 characters (`XXXX-XXXX`). It does not use `0`, `O`, `1`, `I` or `L`. A user can type it in lower case, with spaces or without the hyphen.
- A code works one time and for 14 days. A new code makes the previous unused code invalid.
- The API shows the code one time, when it creates the code. The database keeps only the hash. The hash is Argon2id, as for a password, because a fast hash of a short code is easy to break.
- A teacher creates codes only for assigned students. An administrator creates codes only for the students and teachers of the own group (FR-07).
- A request for a class or a list of users gives codes only to users in the scope who can use them: activation codes for accounts that are not active, and reset codes for active accounts. The API leaves out the other users without an error.
- A request for one user has the same rule. If the user cannot use the code, the API answers `409` with `account_already_active` or `account_not_active`, so the teacher knows the reason.
- The setup import prints an activation code for each administrator who is not active. It does not write the codes to the log of the application. On Cloud Run, the output of the job is in Cloud Logging (`infra/README.md`, step 11).
- A password reset ends all sessions of the user on all devices.
- The API gives the same error for an unknown portal ID and for a wrong, used or expired code (FR-05).

## 3. Sessions and tokens (FR-03, FR-04, FR-40)

### 3.1 Tokens

| Token | Content | Lifetime | Where the server keeps it |
|---|---|---|---|
| Access token | JWT with the user ID (`sub`), the role and the expiry time | 15 minutes | Not kept. The API checks the signature. |
| Refresh token | Random value (256 bits) | 30 days | `refresh_tokens.token_hash` (SHA-256 of the value) |

- The API signs the access token with a secret key. The key comes from an environment variable or a GCP secret (NFR-02).
- The role in the access token is only for the client. The API reads the role and the assignments from the database on every call (NFR-03).

### 3.2 Web application

1. The web application sends `client: web` to `POST /auth/login` or `POST /auth/activate`.
2. The API returns the access token in the body. It puts the refresh token in the `chiron_refresh` cookie:
   `HttpOnly; Secure; SameSite=Strict; Path=/api/v1/auth; Max-Age=2592000` (30 days).
3. The web application keeps the access token only in memory (a JavaScript variable). It never writes a token to `localStorage` or `sessionStorage`.
4. When the access token expires, or when the page loads again, the web application sends `POST /auth/refresh` with no body. The browser sends the cookie.
5. `POST /auth/logout` revokes the refresh token and deletes the cookie.

JavaScript cannot read an `HttpOnly` cookie. An XSS attack cannot steal the refresh token.

**Same origin is necessary.** The web application and the API must have the same origin (for example `https://chiron.example/` and `https://chiron.example/api/v1/`). Browsers block cookies between two different `*.run.app` addresses, because each address is a different site. WBS-9.1 must serve the frontend and the API from one origin (for example with a load balancer or with the backend serving the frontend files).

**CSRF.** `SameSite=Strict` stops the browser from sending the cookie with requests from other sites. The cookie path is only `/api/v1/auth`, so the cookie never goes to other endpoints. All other endpoints use the access token in the `Authorization` header, which the browser does not send by itself.

### 3.3 Mobile applications

1. The application sends `client: mobile` (the default).
2. The API returns both tokens in the body.
3. The application keeps the refresh token in the secure storage of the phone (Keychain on iOS, Keystore on Android) and the access token in memory (FR-40).
4. The application sends the refresh token in the body of `POST /auth/refresh` and `POST /auth/logout`.
5. On logout, the application deletes the refresh token from secure storage (FR-40).

### 3.4 Rotation and reuse detection

- Each refresh revokes the old refresh token and gives a new one. The new token belongs to the same **token family** as the old one.
- A login or an activation starts a new token family.
- If a revoked refresh token is used again and its family is still active, someone else probably has a copy. The API then revokes **all** refresh tokens of the user and returns `401`. All devices of the user must log in again.
- Logout revokes only the token family of that device.

Two tabs of one browser can refresh with the same token at the same time. So the API has a tolerance of 10 seconds for a used token (decision by Burak, 14.12.2026). The [sessions note](sessions.md), section 3.2, gives the rule.

**Database change (WBS-2.3):** migration `0004` adds the column `refresh_tokens.family_id`.

## 4. Rate limits (FR-03, FR-05)

| Limit | Key | Rule | Applies to |
|---|---|---|---|
| Portal ID | The portal ID in the request | After 5 failed attempts in 15 minutes, the API refuses all attempts for this portal ID for 15 minutes. A successful login resets the count. | `POST /auth/login`, `POST /auth/activate`, `POST /auth/reset-password` |
| IP address | The IP address of the client | At most 20 attempts in 1 minute, failed or successful | `POST /auth/login`, `POST /auth/activate`, `POST /auth/reset-password` |

- Redis keeps the counters. They expire by themselves.
- When a limit is reached, the API returns `429 too_many_attempts` with a `Retry-After` header.
- The API counts an unknown portal ID like a known one. The answer does not tell which portal IDs exist (FR-05).
- The IP limit is high because all students of a class can use the same IP address at school.
- **Known risk (accepted):** the lock is for the portal ID, not for the person who tries. Classmates know the portal IDs of each other. A person can block the login of another student for 15 minutes with 5 wrong passwords, and can do this again every 15 minutes (for example just before an exam). The mobile applications and the web application keep a logged-in user logged in (section 3), so the lock stops only new logins. A longer lock would make the risk worse. Other solutions are an increasing delay after each failed attempt instead of a lock, or a lock only for new devices or IP addresses. The risk stays an open point (section 8).
- On Cloud Run, the API takes the client IP address from the `X-Forwarded-For` header that Google's front end adds. WBS-9.1 must confirm this.

## 5. CORS

- The web application uses the same origin as the API, so it does not need CORS.
- CORS allows only these origins:

| Origin | Client |
|---|---|
| `capacitor://localhost` | iOS application |
| `https://localhost` | Android application |
| `http://localhost:5173` | Web development server (development only) |

- The list comes from the `CORS_ORIGINS` environment variable. The production configuration does not have the development origin.
- `allow_credentials` is off. The mobile applications send the access token in the `Authorization` header, not in a cookie.
- **Proposal:** the web development server sends API calls through the Vite proxy. Then the development setup has the same origin like production, and the cookie works.

## 6. Access control (FR-06, FR-07, FR-08, NFR-03)

### 6.1 Rules

- The API checks the access token on every call, except the public operations: `/health`, activate, password reset, login, refresh and logout.
- The API then checks the role (`x-roles` in the contract). A wrong role gets `403 forbidden`.
- The API then checks the data (`x-access` in the contract):
  - `self`: only the data of the logged-in user.
  - `own`: only resources that the logged-in student owns. For a course: the student is enrolled in the course.
  - `assigned`: only students, teachers and data in the assignment group of the user.
  - `none`: no data check.
- The client hides pages that the role cannot use (FR-06). This is not an access control. The API always checks.
- **Proposal:** for a resource of another user (for example `GET /sources/{id}` of another student), the API returns `404`, not `403`. This does not tell which IDs exist. The contract already does this for `source_ids` (`source_not_found`).

### 6.2 Access matrix

| Data | Student | Teacher | Administrator |
|---|---|---|---|
| Own account (`/me`, token usage, logout) | Yes | Yes (no token usage) | Yes (no token usage) |
| Courses, units, topics, own grades | Own courses | No | No |
| Sources, files, passages | Own sources. Sources that a teacher shared with the student: select them and open cited passages, but no change, deletion or download (FR-42). | Own sources only. Share them with a class or with assigned students, own subject only (FR-42). | No |
| Questions | Own | No (#215, decision 2) | No |
| Summaries, quizzes, jobs | Own, and the ones that a teacher assigned to the student | Own. Assign them to a class or to assigned students, own subject only (FR-43). | Own import jobs |
| Results of assigned quizzes | Own | Only quizzes that the teacher assigned (FR-44) | Only the average score of each assigned student (FR-50) |
| Study plan | Own | No. Add a note for assigned students, own subject only (FR-45). | No |
| Per-topic success rates of students | No | Assigned students, own subject only | Assigned students, all subjects |
| Token usage of students | No | Assigned students: own subject, and the overall monthly quota percentage. The anonymous school average of the own subject only when at least 15 students have data. | Assigned students, all courses. The anonymous school average only when at least 15 students have data. |
| Activation and reset codes | No | Create for assigned students | Create for students and teachers of own group |
| Assignments | No | No | Own group: move students to teachers and to administrators, move teachers to administrators |
| Portal import | No | No | Yes |
| Delete an account | No | No | Students and teachers of own group. Not administrators. |

- **Nobody** sees the uploaded files, the questions or the answers of another user, with two exceptions:
  - A student can select a source that a teacher shared with the student and open its cited passages (FR-42).
  - A teacher sees the results of a quiz that the teacher assigned (FR-44). The quizzes that a student makes for self-study stay private.
- For all other data, teachers and administrators see only success rates, average scores of assigned quizzes (FR-50) and token totals.
- "Assigned students" of a teacher come from `student_teachers`. "Assigned students" of an administrator come from `student_administrators` (architecture note, section 4.1).
- **Shares with a class (FR-42, FR-43):** the students are the assigned students of the teacher in this class, not the full class. The API checks the assignment at each read, not only when the teacher shares. When a student moves to another teacher, the student can no longer select the shared sources or download the shared summaries of the old teacher. The old teacher no longer sees the quiz results of the student (FR-07).
  **Proposal** for #185: the student keeps the quizzes that the old teacher assigned, because each copy belongs to the student.

WBS-2.2 writes one authorization test for each row and each role, including access to another user's data.

## 7. Personal data (KVKK, NFR-04 to NFR-07)

### 7.1 Data that Chiron keeps

| Data | Purpose | Requirements | Kept until |
|---|---|---|---|
| Portal ID, first name, last name, role, class | Login and showing the user | FR-02, FR-03, FR-10 | Account deletion |
| Password hash, activation time | Login | FR-02, FR-03, NFR-01 | Account deletion |
| Activation and reset code hashes (#183) | Activation and password reset | FR-02 | Account deletion |
| Refresh token hashes | Sessions | FR-04, FR-40 | Expiry (30 days); account deletion. A revoked token also stays until its expiry, because the reuse detection (section 3.4) needs it. Until WBS-2.3 adds a daily job for expired tokens (section 9), the login deletes the expired tokens of the same user. |
| Assignments | Access control and dashboards | FR-07, FR-08 | Account deletion |
| Grades and the time of the last grade read | Success rates and study plans | FR-11, FR-27 | Replaced at each grade read; account deletion |
| Uploaded files, passages and embeddings | Answers, summaries and quizzes | FR-13 to FR-18 | Source deletion or account deletion |
| Questions and answers | Question history | FR-20 | Account deletion. A source deletion deletes the citations of the source. |
| Summaries, quizzes, quiz answers and scores | Study material | FR-21 to FR-24 | Account deletion |
| Study plans | Weekly plan | FR-29, FR-30 | Account deletion |
| Shared sources and quiz assignments of a teacher | Material and quizzes for the students | FR-42 to FR-44 | Source deletion (shared source); deletion of the teacher account |
| Notes of a teacher in a study plan | Guidance for the student | FR-45 | Deletion of the student account or of the teacher account |
| Token usage records | Dashboards and the monthly limit | FR-34, FR-35, FR-37 | Account deletion |

Chiron does not keep e-mail addresses, national ID numbers, birth dates or phone numbers. The portal data does not have them (portal data design, section 3.2).

### 7.2 Data that goes to AI providers

The AI providers receive the question, the passages of the selected sources and the source text for summaries, quizzes and study steps.

- **Proposal:** the gateway sends no name, portal ID or user ID to a provider. It records the token usage for the student inside Chiron (FR-35).
- Uploaded files can have personal data in them. The student chooses what to upload.
- Chiron sends the AI requests to EVREN, an LLM platform of the Presidency of Defence Industries of Turkey (Savunma Sanayii Başkanlığı, SSB). The [gateway design](gateway.md), section 3, gives the details.
- The team expects that EVREN runs the models in Turkey. Then the data does not leave Turkey. No written source confirms this yet. The team must confirm it before Chiron uses real student data. Until then, Chiron uses only the mock portal data.
- Chiron uses only providers that do not use API data for training. This rule applies to EVREN and to an external fallback (gateway design, section 3.2).
- An external fallback is outside Turkey, so the data leaves Turkey. The team decides the KVKK basis for this before it adds an external fallback (gateway design, section 3.4).

### 7.3 Logs

- **Proposal:** the logs do not have passwords, tokens, file contents, questions or answers. They have user IDs, endpoints, status codes and times.
- The access log of the API server (uvicorn) and the request log of Cloud Run also have the client IP address. An IP address can be personal data (KVKK). Chiron keeps no IP address in the database.
- `tests/security/test_logs.py` checks the logs of the authentication flows and the account deletion (WBS-10.3).

### 7.4 Deletion (FR-09, FR-17, NFR-06)

- **Account deletion:**
  1. The API deletes the user in one transaction. The database deletes all rows of the user (`ON DELETE CASCADE`, database design section 3). The user cannot log in after this.
  2. In the same transaction, the API writes the storage keys of the user's files to the table `storage_deletions`. The table has no link to the user.
  3. A job deletes the files from Cloud Storage (WBS-4.3). If it fails, the keys stay, and the next run tries again.
  4. The API returns `204` after step 2. The contract does not change.
- **Deletion of a teacher (#215, decision 4):** the same steps. They also delete data that students use:
  - the sources that the teacher shared, with their files and passages,
  - the quiz assignments of the teacher and their results for the teacher,
  - the summaries that the teacher shared and the notes of the teacher in study plans. The schema of #200 deletes them with the teacher (`ON DELETE CASCADE`).

  The deletion dialog (`UI-09`, #195) must name the shared sources and the quiz assignments before the administrator confirms.
  The accounts of the students stay. Their answers, summaries and quiz copies also stay, but they lose the citations of the deleted sources. The quiz copies no longer count as assigned quizzes.
  **Proposal** for #185: a quiz copy does not use the job of the teacher. The deletion of the teacher deletes the jobs of the teacher, and the deletion of a job deletes its quizzes (`quizzes.job_id`). For example, each copy gets a job of the student.
- **Source deletion (FR-17):** the same steps for one source.
- **Database change (WBS-2.3):** migration `0005` adds the table `storage_deletions`. It replaces the plan of a job with the keys (decision by Burak, 14.12.2026; [assignments note](assignments.md), section 3).
- **Later imports:** a later import adds a deleted user again as a new account that is not active (database design, section 1).

### 7.5 Development and test data

- Only the mock portal data. No real student data (NFR-05).
- Tests use made-up files without personal data.

## 8. Open points

| Point | Status | Decides in |
|---|---|---|
| Account takeover at activation. With only the portal ID, a person who knows the portal ID of another user can activate that account first and see the grades of that user. A single-use activation code stops this (section 2.1). | **Closed, 20.12.2026.** The team does not accept activation with only a portal ID. FR-02 is changed. | #183 |
| A person can lock the login of another student with wrong passwords (section 4) | Accepted risk. Alternatives: increasing delay, or a lock only for new devices or IP addresses. | Team |
| A teacher or administrator who creates a reset code can use it and log in as this user. The user notices it, because the old password and all sessions stop working. The database keeps who created the code (`activation_codes.created_by`). | Known limit of codes without e-mail or phone (NFR-04) | Team |
| An active administrator who forgot the password. No other user can create a code for an administrator. | Open. The setup import gives codes only to administrators who are not active. | Team |
| The list of common passwords | Proposal in section 2 | Review, WBS-2.3 |
| `404` or `403` for a resource of another user | Proposal in section 6.1 | Review |
| One origin for the web application and the API | Needed for the cookie (section 3.2) | WBS-9.1 (Berkay) |
| Client IP address behind the Cloud Run front end | Needed for the IP limit (section 4) | WBS-9.1 (Berkay) |
| Where EVREN runs the models, and its data terms | Needed for KVKK (section 7.2). Open point in the gateway design, section 8. | Burak, with a written source |
| GCP region of the database and the files | Not set | WBS-9.1 (Berkay) |

## 9. Changes for other activities

| Change | Activity |
|---|---|
| Contract: `client` field, `chiron_refresh` cookie, `429` on login and activate, password length (this PR) | WBS-1.1 (done here) |
| Migrations: `refresh_tokens.family_id`, table `storage_deletions` | WBS-2.3 |
| Job that deletes the files of `storage_deletions` | WBS-4.3 |
| Daily job that deletes expired refresh tokens (section 7.1; finding F-1 of `docs/testing/security-privacy.md`) | WBS-2.3 |
| Authorization tests for the matrix in section 6.2 | WBS-2.2 |
| Web application: tokens in memory, `client: web`, refresh on page load, Vite proxy | WBS-1.6, WBS-2.4 |
| Mobile applications: secure storage, `client: mobile` | WBS-12.3 |
| One origin, client IP address, region | WBS-9.1 |
| Providers that do not train on API data | WBS-8.1 |

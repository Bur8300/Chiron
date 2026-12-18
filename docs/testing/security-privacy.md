# Security, privacy and performance tests

| Field | Value |
|---|---|
| Activity | WBS-10.3; issue #89 |
| Owner / reviewer | Burak Emre Polat / Metin Furkan Amarat |
| Date / status | Part 1 on 18 December 2026, updated on 19 December 2026 after the review of Metin. Parts 2 and 3 wait for other activities (see section 5). |
| Requirements | NFR-01, NFR-04, NFR-05, NFR-06 (part 1); NFR-07 (part 2); NFR-08, NFR-09, NFR-10 (part 3) |
| Inputs | `docs/RequirementsSpec.md` section 3.2, [access and privacy design](../design/access-privacy.md) sections 2 and 7 |
| Base | Main `4a08459` (with WBS-4.3, PR #138) |
| Environment | macOS, Python 3.12, PostgreSQL 17 with pgvector and Redis 7 from `infra/docker-compose.yml` |

## 1. Scope

The Requirements Specification gives WBS-10.3 the checks of NFR-01 and NFR-04 to NFR-10.
This PR has part 1: the checks that need no other open activity.

| Part | Requirements | Needs | Status |
|---|---|---|---|
| 1 | NFR-01, NFR-04, NFR-05, NFR-06 | Main | Done in this PR |
| 2 | NFR-07 prompt injection | WBS-4.4 question answering (PR #126), WBS-5.3 summaries (PR #148) | Waits |
| 3 | NFR-08, NFR-09, NFR-10 load test | WBS-9.2 deployment on GCP | Waits |

The tests are in `tests/security/`. pytest runs them together with the backend tests:

```sh
cd backend
uv run pytest ../tests/security
```

`tests/security/conftest.py` uses the test database, Redis and the provider guard of `tests/backend`.
No test sends a request to an AI provider.

## 2. Results of part 1

All tests use the mock portal data. Each database test runs on a new empty database with all migrations.

| Requirement | Test file | What the tests check | Result |
|---|---|---|---|
| NFR-01 | `test_password_storage.py` | After activation, login, refresh and a failed login, no text column has the password. The hash is Argon2id with the parameters of the design (m=19456, t=2, p=1). Two accounts with the same password have different salts. No refresh token is stored in plain text. Only `users.password_hash` keeps a password. | 5 passed |
| NFR-04 | `test_personal_data.py` | The columns of `users` are the columns of section 7.1. No table has a column for an e-mail address, a national ID number, a birth date, a phone number, an address or a gender. | 2 passed |
| NFR-05 | `test_personal_data.py` | The mock portal says that its data is fake. Mock users have only the 5 listed fields and only made-up portal IDs (`OGR-`, `OGT-`, `YON-` and 4 digits). No file of the mock portal or of `tests/` has a valid national ID number, an e-mail address outside the example domains or a Turkish mobile phone number. | 5 passed |
| NFR-04 (logs) | `test_logs.py` | Activation, login, refresh, a wrong password of an active account, a logout and an account deletion write no password, no token, no name, no portal ID and no question to the logs. The test also reuses a rotated refresh token after the tolerance of 10 seconds: the API returns `401` and ends all sessions of the user. A failed database query does not list the values of the query (`hide_parameters`). | 3 passed |
| NFR-06 | `test_account_deletion.py` | The test data has a row of the student in each of the 20 tables of student data. After the deletion, all these rows are gone, and the rows of another student stay the same. No value of the student (ID, portal ID, last name, file name, question) is left. The storage keys of all files of the student are in `storage_deletions`. The deleted account cannot log in, refresh or use its access token. | 5 passed |
| NFR-06 | `test_account_deletion.py` | The worker (`cleanup_once` of WBS-4.3) deletes the files of the deleted student from the storage and keeps the files of another student. | 1 passed |

Full run on this branch after the merge of main `4a08459` (`uv run pytest --cov` in `backend/`, with `tests/backend` and `tests/security`): 668 passed, 5 skipped, 42 expected failures. Coverage 96.69%. The skipped tests are not part of this PR: 4 authorization cases of teachers and 1 test that needs the real books on a local machine.

### Check of the tests

A test that cannot fail checks nothing. So each check was broken on purpose, and the tests were run again:

| Change on purpose | Failed tests |
|---|---|
| `hash_password` returns the plain password | 4 tests of NFR-01 |
| The account deletion does not record the keys of the summary PDFs | The storage key test of NFR-06 |
| An e-mail address in a test file | The file scan of NFR-05 |
| The login writes the password to a log | The log test of the authentication flows |
| `hide_parameters=False` for the database engine | The log test of the database error |
| The reuse tolerance of refresh tokens is 1 day | The log test of the authentication flows (the reused token gets `200`) |

After each change, the code was restored.

Two tests protect the tests for the future:

- `test_the_test_data_covers_every_table` fails when a migration adds a table. The author then puts the table in one of the lists of the test file, so the deletion test covers it.
- `test_the_users_table_keeps_only_the_listed_data` fails when a migration adds a column to `users`. The author then updates section 7.1 of the access and privacy design.

## 3. Review of the stored data (NFR-04)

The check of NFR-04 is a "review of the stored data against the access and privacy design".
The table compares the schema on main (migrations 0001 to 0007) with section 7.1 of the design.

| Data in section 7.1 | Tables | Matches the design | Note |
|---|---|---|---|
| Portal ID, first name, last name, role, class | `users` | Yes | `subject_id` is the subject of a teacher, not personal data of a student. |
| Password hash, activation time | `users` | Yes | Tested in section 2 (NFR-01). |
| Refresh token hashes | `refresh_tokens` | Partly | See finding F-1. |
| Assignments | `student_teachers`, `student_administrators`, `teacher_administrators`, `teaching_assignments` | Yes | |
| Grades and the time of the last grade read | `grades`, `users.grades_read_at`, `study_plans.grades_read_at` | Yes | |
| Uploaded files, passages and embeddings | `sources`, `passages`, `source_toc_entries`, files in the storage | Yes | The cleanup loop of the worker deletes the files (WBS-4.3). Tested in section 2. |
| Questions and answers | `questions`, `question_sources`, `question_citations` | Yes | |
| Summaries, quizzes, quiz answers and scores | `summaries`, `summary_sources`, `quizzes`, `quiz_sources`, `quiz_questions`, `quiz_options`, `quiz_answers` | Yes | |
| Study plans | `study_plans`, `study_plan_items`, `study_plan_steps` | Yes | |
| Token usage records | `token_usage` | Yes | No prompt or answer text. Only counts, provider, model and cost. |
| Not in section 7.1 | `jobs` | Yes | Job status and a Turkish error message. No personal data other than the user ID. Deleted with the account. |
| Not in section 7.1 | `storage_deletions` | Yes | Storage keys only. No link to the user (section 7.4). |

Chiron keeps no e-mail address, national ID number, birth date or phone number. The test of section 2 checks this for all tables.

### Findings

| ID | Finding | Risk | Proposal |
|---|---|---|---|
| F-1 | Section 7.1 proposed a daily job that deletes expired **and revoked** refresh tokens. Revoked tokens must stay until their expiry, because the reuse detection (section 3.4) needs them. Expired tokens are deleted only at the next login of the same user. | Low. The table keeps only hashes. A revoked or expired token cannot start a session. | Done in this PR: section 7.1 now says that revoked tokens stay until expiry. Open: a daily job of the worker deletes expired tokens (WBS-2.3, separate PR). Section 9 of the design lists it. |
| F-2 | Section 7.3 says that the logs have no passwords, tokens, file contents, questions or answers. Only `test_gateway_privacy.py` checked this, for the gateway. | Low. The current log calls write only IDs, types and counts. | Done in this PR: `test_logs.py` checks the authentication flows, the account deletion and the database errors. Part 2 adds the questions, the answers and the file contents. |
| F-3 | `hide_parameters` removes the list of query values from a database error. The text of the database driver can still have one value, for example `invalid input for query argument $1: '...'`. The worker writes the traceback of a failed job to the log. | Low. Such an error means a bug in the code, and the value is one parameter of one query. | Accept for v1.0. If the team wants more, the worker can log only the type of a database error. |
| F-4 | The access log of uvicorn and the request log of Cloud Run have the client IP address. Section 7.3 did not list it. An IP address can be personal data (KVKK). | Low. Chiron keeps no IP address in the database. | Done in this PR: section 7.3 lists the client IP address. |

## 4. Not covered

- **Real Cloud Storage.** The file test uses the local storage. The deletion code of `GcsStorage` is tested in WBS-4.3.
- **Production database.** The tests use a new test database. They do not read the data on GCP.
- **Content of uploaded files.** A student can upload a file with personal data in it (section 7.2). Chiron does not scan the files.

## 5. Next parts

| Part | Plan | Blocked by |
|---|---|---|
| 2: NFR-07 | Prepared PDFs with instructions in the text. The tests check that the answer and the summary do not follow them and do not show data of other users. The fake LLM provider of the tests returns a fixed answer, so the tests check the prompt and the output handling, not a real model. A run with the real model is part of WBS-10.2. | PR #126, PR #148 |
| 3: NFR-08 to NFR-10 | A load test with 20 users at the same time on the deployed system. The tool is not decided yet. | WBS-9.2 deployment |

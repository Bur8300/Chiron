# Frontend API client validation

| Field | Value |
|---|---|
| Activity | WBS-1.6, T-01, D-03; issue #18 |
| Owner / reviewer | Abdullah Faruk Özbek / Hasan Yalçın Arıkanoğlu |
| Date / status | Updated 2 December 2026. Faruk approved publication. Hasan review pending. |
| Inputs | `contracts/openapi.yaml`, `frontend/AGENTS.md`, team feedback supplied by Faruk |
| Base | Main `0a87a05`; merged cookie authentication design (#49) |
| Environment | Linux, Node 24.19.0 and Node 22.23.5, npm 11.17.0 |

## Test-first record

The new API and stream tests first failed because the implementation modules did not exist.
After implementation, test type checking found an incorrect summary fixture. The fixture now follows the generated response type.
A later test reproduced logout racing with a pending login: logout reached the server before login finished.
The adapter now waits for the pending login before it revokes the session cookie. That regression test passes.

All requests use mocked responses. No test uses real student data or a live backend.

## Commands and results

Run the npm commands from `frontend/` unless stated otherwise.

| Check | Recorded result |
|---|---|
| `npm ci` | Passed from the updated root lockfile, including the generator workspace. |
| `npm run api:generate` | Passed. Generated the contract types and public-operation list. |
| `npm run api:check` | Passed with the restored contract and generated files. |
| Repeat generation | Both generated files were byte-identical before and after another generation. |
| `npm test` | 29 tests passed across 4 files: 20 new API/stream tests and 9 existing tests. |
| `npm run typecheck:tests` | Passed, including negative contract type examples. |
| `npm run lint` | Passed on this branch. |
| Strict lint command below | Passed with warnings treated as errors. |
| `npm run build` | Passed. TypeScript compilation and Vite production build completed. |
| `git diff --check` | Passed. |

The strict lint command runs from the repository root:

```sh
node frontend/node_modules/oxlint/bin/oxlint --deny-warnings -c frontend/.oxlintrc.json frontend tests/frontend
```

The 2 December update includes PR #50's strict npm lint script. Both frontend code and root frontend tests passed with warnings treated as errors.

The repository's `.nvmrc` selects Node 22.
The 26 November `api:check`, 29 tests, test type check, npm lint and production build also passed on Node 22.23.5. The 2 December update was checked on Node 24.19.0.
The temporary Node 22 runtime came from the npm `node` package. It did not change the system runtime or project dependencies.

## Coverage

| Area | Evidence |
|---|---|
| Web login and activation | Requests send `client: web`; protected requests use the memory token; public requests omit bearer authorization. |
| Cookie refresh | Requests include credentials. Refresh has no JSON body. A protected 401 has at most one replay. |
| Refresh failure and concurrency | Failed refresh returns the original error. Concurrent and late 401 responses share the rotation. A second 401 does not loop. |
| Session changes | Logout waits for pending refresh or login. Earlier requests cannot replay in a later session. |
| Cancellation and failures | Cancellation during refresh prevents replay. Another request sharing that refresh still succeeds. Network errors and 403 responses do not refresh. Activation preserves 429 and `Retry-After`. |
| Origin | An external base URL override is rejected before a transport call. |
| Upload | Multipart boundaries, file name and contents survive one 401 replay. |
| Download | PDF data is returned as a blob. File errors retain their JSON Problem body. |
| SSE | Native POST fetch reads delta, citations and no-answer completion. A pre-stream 401 refreshes and replays the question body. A later stream error does not repeat generation. The parser handles split Turkish UTF-8, CRLF, comments and multi-line data. |
| Stream failure and cleanup | Problem events, malformed data, wrong content type and early EOF fail. Early iterator exit cancels and releases the body. |
| Contract types | Unknown paths, missing path parameters, missing summary sources and a mobile override of a web helper are rejected by TypeScript. |

Tests are in `tests/frontend/api.test.ts`, `answer-stream.test.ts` and `api.typecheck.ts`.

## Drift fault injection

The checks changed the local contract temporarily and restored its exact original bytes in a `finally` block.
No contract change remains in the draft.

1. Change the health response constant from `ok` to `drift_probe`. `api:check` exits 1 and reports stale `schema.d.ts`.
2. Change the health operation from public to bearer authentication. `api:check` exits 1 and reports stale `public-operations.ts`.
3. Restore the contract. `api:check` exits 0.
4. Generate again. SHA-256 comparisons confirm byte-identical output for both files.

The first attempt at step 2 changed text in the contract description instead of the operation. It returned 0 and did not exercise the intended condition.
The corrected check targeted the operation's indented `security` field and produced the failure recorded above.

## Limits and handoff

These checks do not prove real cookie attributes, backend authorization, RAG correctness or end-to-end authentication.
Browser session behavior was not tested in this run.
No page imports the adapter yet. Routing, layout and accessibility are unchanged, so browser UI checks were not rerun.
Cross-tab refresh coordination, logout cancellation of displayed streams and account-page integration remain pending.
Mobile secure storage is outside this web client.

PR #49 is merged. On 2 December, the branch was updated from main `0a87a05` with merge commit `9844f11` after Faruk authorized publication.
`npm ci`, all 29 tests, test type checking, strict lint, build, `generate:api` and `api:check` passed again on Node 24.19.0 with npm 11.17.0.
`generate:api` is the command requested in #18. `api:generate` remains an alias.
The initial dependency audit reported one moderate issue in the generator's `yaml` 2.8.1 dependency. The draft updates it to 2.9.1. npm reported zero vulnerabilities after the update.
After that update, `api:check`, all 29 tests, test type checking, strict lint and the production build passed again.
No frontend page or route changed in this update, so browser checks were not rerun.
Berkay owns the CI generation-and-diff addition under #17. This draft does not change CI.
Burak reopened #18 on 26 November. No issue completion or grade is claimed.

See the [design and usage note](../design/api-client.md) for implementation decisions and requirement traceability.
Codex wrote the code, tests and notes. Faruk received the draft summary and documentation links, then explicitly authorized commit, push and PR publication on 2 December.
Hasan's review is pending. This record does not claim that a teammate has verified each AI-drafted line.

## Main integration on 7 December

Hasan approved revision `5f6cec5` on 6 December. Faruk completed his personal reading checklist and requested the PR merge on 7 December.
Main `46170b8` introduced a script conflict in `frontend/package.json`. The resolution keeps both the API generation scripts and main's `test:coverage` command. The lockfile merged without a conflict.
The client types were regenerated from the updated contract. The generated diff reflects the 32 MB upload limit and the no-answer embedding/reranking description. No client runtime code changed.
`npm ci`, `generate:api`, `api:check`, `test:coverage`, `typecheck:tests`, `lint` and `build` passed. All 29 tests passed. Coverage reported 88.23% statements and 94.56% lines. npm reported zero vulnerabilities.
This update does not claim a new review from Hasan. GitHub CI and merge eligibility must be checked on the updated commit before merge.

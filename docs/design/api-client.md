# Frontend API client

| Field | Value |
|---|---|
| Activity | WBS-1.6, T-01, D-03; issue #18 |
| Owner / reviewer | Abdullah Faruk Özbek / Hasan Yalçın Arıkanoğlu |
| Date / status | Updated 2 December 2026. Implementation draft. Teammate review pending. |
| Contract | `contracts/openapi.yaml` from main at `46170b8`, including merged PR #49 and the 6 December RAG decisions |
| Dependency | Authentication implementation (#55) and page integration (#56 and #43) remain separate work. |

## Scope and decisions

The client follows the OpenAPI 3.1 contract and the web session design in `access-privacy.md`.
Faruk supplied the team feedback that accepts `openapi-typescript`, `openapi-fetch` and `src/api/generated/`.
The feedback asks for native SSE reading, blobs, multipart uploads, cookie credentials and one refresh retry.
Burak reopened #18 on 26 November 2026 and confirmed the remaining client scope.
This draft addresses that scope. The issue remains open until the work is reviewed and merged.

`openapi-typescript` generates types for every contract operation.
`openapi-fetch` uses those types for JSON requests and responses.
`createWebApi` is the application adapter. It adds an in-memory session and file and stream helpers.
No page imports the adapter yet. Public previews still collect no credentials and show no student data.
Authentication page integration and preview protection remain in #43 and WBS-2.4.
This note supports the formal Design Spec. It is not a course submission or release.

## Generation and CI handoff

Run these commands from `frontend/`:

```sh
npm ci
npm run generate:api
npm run api:check
```

The generator reads the local contract. It writes `src/api/generated/schema.d.ts` and `public-operations.ts`.
`generate:api` is the team-agreed command. `api:generate` remains an alias for existing instructions.
The second file lists public method/path pairs from the contract's security fields.
Do not edit either generated file. Commit the regenerated files with a contract change.
The generator maps `string` with `contentMediaType: application/octet-stream` to `Blob`.
The upload serializer then sends the file as multipart data.
The generated folder is excluded from oxlint. TypeScript still checks it and its consumers.

The app uses TypeScript 7.0.2. Generator 7.13.0 declares a TypeScript 5 peer dependency.
The `tools/api-generator` npm workspace has its own pinned TypeScript 5.9.3 development dependency.
The root lockfile covers the workspace. `npm ci` installs both compiler versions without a peer override.
Generation uses the workspace compiler API. App and test checks keep the app compiler.

Berkay owns the CI addition under #17. This draft does not edit the workflow.
After the generated files are committed, his proposed check can use:

```sh
npm run generate:api
git diff --exit-code -- src/api/generated/
```

`npm run api:check` also detects a missing or stale generated file without rewriting it.
Run `npm run typecheck:tests` to check the contract's negative type examples.
The draft includes main's strict lint script from #50. Warnings fail the check.

## Web requests and sessions

Create one `createWebApi()` instance for the browser application.
It defaults to the page origin. `baseUrl`, when supplied, must be an origin without a path.
Paths already contain `/api/v1`. Do not add that prefix to `baseUrl`.
The web deployment must serve the API and frontend from the same origin, as #49 requires.
Tests inject a mock fetch function. No test contacts a real backend or school portal.

Use `login` or `activate` for account entry. `activate` also needs the `activation_code`. These helpers always send `client: web`.
They store the access token only in the adapter closure. They do not read or write browser storage.
Use `refresh()` on page reload to restore the session through the browser-managed cookie.
Requests use `credentials: include`. JavaScript does not read or write `chiron_refresh`.
Use the session helpers instead of calling auth paths through the raw `client` property.

The shared fetch transport adds the bearer token only to protected operations.
A protected 401 can trigger one cookie refresh and one replay of the original request body.
Concurrent requests in this instance share the refresh. A late 401 can use the already refreshed token.
Login, activation, refresh and logout never trigger an automatic refresh.
A second 401 is returned to the caller. A 403, 429 or network failure does not cause a retry.
The adapter blocks an overridden external origin and disallows redirects.

Logout clears local access immediately. It waits for an in-flight login or refresh before revoking the cookie.
Responses from an earlier session cannot restore access or replay requests as a new user.
Only one login or activation can run at a time. The page must disable duplicate submissions.
A failed logout still leaves local access cleared. The page must report that server logout failed and allow a retry.
Cross-tab cookie rotation coordination and browser integration remain acceptance work for the auth owner and account pages.
The mobile secure-storage flow is outside this web adapter.

## Integration example

Create the instance once in the application integration layer. Do not create it on each React render.
The following example shows session restoration and a typed request. The current preview pages do not call it.

```ts
import { createWebApi } from './api/client'

const api = createWebApi()
async function loadCourses() {
  if (!await api.refresh()) return { needsLogin: true as const }
  const { data, error, response } = await api.client.GET('/api/v1/courses')
  return { data, error, status: response.status }
}
```

Account-page integration must handle a failed restoration, network failure and loading state.
The example is a usage guide, not a completed account flow.

## Files, streams, errors and loading

| Call | Behavior |
|---|---|
| `api.client.GET/POST/...` | Contract-typed paths, parameters, bodies and JSON responses. |
| `api.uploadSource(courseId, file, signal)` | A `bodySerializer` creates `FormData`. The browser sets the multipart boundary. |
| `api.downloadSummary(id, signal)` | Uses `parseAs: blob` for a summary PDF. |
| `api.downloadSource(id, signal)` | Uses `parseAs: blob` for the original source. |
| `api.askQuestion(courseId, body, signal)` | Uses native POST fetch and a stream reader, with the same auth transport. |

JSON and file calls return the library's `{ data, error, response }` result.
Check `response.ok`. On failure, keep the `Problem` code, Turkish detail and response headers such as `Retry-After`.
Network and cancellation errors reject the promise. An aborted request does not replay after refresh.
Cancelling one request does not cancel a refresh needed by another request.

The answer iterator yields `answer.delta`, `answer.citations` and `answer.done` events.
It handles split UTF-8 characters, LF/CRLF lines, comments and multi-line data.
An `error` event throws `ApiError` with its `Problem` body.
An HTTP failure, invalid content type, invalid event or stream ending before `answer.done` fails the operation.
The reader cancels and releases the body on completion, error or early iterator exit.
It never reconnects or repeats an AI generation after streaming begins.
Event-envelope checks are limited validation. Generated TypeScript types do not validate every response field at runtime.

The calling page owns loading state. Set it before the request and clear it in `finally`.
Use an `AbortController` when leaving a page or replacing a request.
For an answer, keep loading active until `answer.done` or an error, not just until response headers arrive.
Cancel active streams and clear displayed data on logout when the page integration is built.
Do not insert server text as HTML.

## Requirement traceability and limits

| Requirement | Client contribution | Acceptance limit |
|---|---|---|
| NFR-26 | One generated contract type set for API requests. | Real backend and mobile integration remain pending. |
| FR-03, FR-04 | In-memory access token, cookie refresh, bounded retry and logout ordering. | Mock transport checks do not prove backend authentication or cookie attributes. |
| FR-06, FR-07, NFR-03 | Preserve authorization errors and prevent retry across a session change. | Server role and assignment checks remain mandatory. |
| FR-13, FR-16 | Multipart transfer and the accepted processing response. | Upload limits and processing are server responsibilities. |
| FR-18, FR-19, NFR-09 | Read streamed answer events, including no-answer completion. | No RAG correctness or response-time claim. |
| FR-21 | Download PDF data as a blob. | PDF rendering and download UI remain pending. |

See [validation](../testing/api-client.md) for actual checks and remaining work.
The implementation follows the official [client API](https://openapi-ts.dev/openapi-fetch/api) and [generator API](https://openapi-ts.dev/node).
Codex drafted the implementation, tests and notes. Faruk must read the draft before publication. Hasan's review is pending.

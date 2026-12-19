# Review evidence, December 2026

Abdullah Faruk Özbek · WBS-10.1 · [#86](https://github.com/Bur8300/Chiron/issues/86)

The first part of this Codex-assisted record covers the three repeat review requests from Hasan on 16 December at 18:43 in Istanbul.
Faruk authorized the three approvals. The links below point to the submitted reviews.
The project asks for a response within 24 hours.

## Findings and follow-up

| Original review | Failure case | Updated design | Evidence |
|---|---|---|---|
| [#119](https://github.com/Bur8300/Chiron/pull/119#pullrequestreview-6261191827) | A Tuesday login could change the grade date shown on Monday's plan. | Save the date on the plan. Keep the user's current read date separate. | `81f6aae`, section 5 and PLN-09. The [#129](https://github.com/Bur8300/Chiron/pull/129) contract adds the nullable snapshot. |
| [#120](https://github.com/Bur8300/Chiron/pull/120#pullrequestreview-6261192995) | A late refresh could restore a signed-out account. | Invalidate the session generation before logout. Ignore late writes, retries and navigation. | `dc22681`, M1 and MOB-04. |
| [#120](https://github.com/Bur8300/Chiron/pull/120#pullrequestreview-6261192995) | A dropped upload response could invite a duplicate upload. | Treat the outcome as unknown. Refresh the course source list before offering a retry. | `dc22681`, M2 and MOB-06. |
| [#121](https://github.com/Bur8300/Chiron/pull/121#pullrequestreview-6261194416) | A job could retry with only one of two original sources after deletion. | Check all original sources or invalidate affected jobs on deletion. | `3f8e9a6`, section 1.2 and SUM-04. |
| [#121](https://github.com/Bur8300/Chiron/pull/121#pullrequestreview-6261194416) | The pre-submission question could lose its topic and options. | Keep all four required question fields. Restrict each option to its ID and text. | `3f8e9a6`, section 4.3 and the QuizQuestion and QuizOption schemas. |

## Verification

Run `python -m pytest -q ../tests/backend/test_openapi_contract.py` from each PR's backend environment.
The three heads passed 13, 14 and 14 tests respectively. Ruff check and format checks passed on the test file for each head.
GitHub reported successful backend and frontend checks on all three heads.
These are contract tests. They do not exercise the production planner, phone storage, model output or PDF compilation.

A pairwise Git merge simulation found overlapping additions at the end of `tests/backend/test_openapi_contract.py`.
The pairs tested were #119 with #120, #119 with #121, #120 with #121 and #119 with #129.
When the first PR lands, update the remaining branches. Keep each independent test block and rerun the contract suite.

For a combined check, I exported #129 at `ad298d9` to a temporary directory.
I verified that each of the four test files started with the same file from main at `374bd23`.
I kept the #129 additions and appended the independent test blocks from #119, #120 and #121 once each.
With the locked #129 dependencies, all 18 contract tests passed. Ruff check and format checks also passed.
This was a local simulation. The PR branches are unchanged.

## Submitted reviews

### [#119 approval](https://github.com/Bur8300/Chiron/pull/119#pullrequestreview-6377659683)

I rechecked the grade snapshot in 81f6aae against #129. PLN-09 now covers a Tuesday login after Monday's portal outage. The two-phase save keeps default steps available if the gateway fails. My previous request is resolved. The worker concurrency limit still needs measurement during implementation. All 13 contract tests passed.

### [#120 approval](https://github.com/Bur8300/Chiron/pull/120#pullrequestreview-6377660593)

I rechecked dc22681. M1 and MOB-04 now prevent a late refresh from restoring a signed-out session. M2 and MOB-06 now reconcile a lost upload response before another upload. Both review requests are resolved. One small cross-reference in M3 still points to M1 step 5. Logout is now step 6. Please keep the token needed for server revocation available only to the logout operation during a retry. All 14 contract tests passed.

### [#121 approval](https://github.com/Bur8300/Chiron/pull/121#pullrequestreview-6377661336)

I rechecked 3f8e9a6. SUM-04 covers deletion of one of two sources, and section 4.3 matches both quiz schemas. Both review requests are resolved. Section 7 Q2 selects Tectonic, but [#131's Dockerfile](https://github.com/Bur8300/Chiron/blob/a1e9f0a8/infra/Dockerfile#L9) still says the engine is pending. Please track the binary, cached bundle and Turkish font as WBS-9.2 work before testing offline PDF generation. All 14 contract tests passed.

## Implementation reviews, 16 to 19 December

Faruk owns this WBS-10.1 update. Codex prepared this draft for human review.
The table uses GitHub review requests and submitted reviews. Times are UTC.
Each row starts a new 24-hour interval. The times come from GitHub review events.

| PR | Request | Response | Elapsed | Decision |
|---|---|---|---|---|
| #137 | 16 Dec 19:46:33 | 17 Dec 12:04:44 | 16:18:11 | [Request changes](https://github.com/Bur8300/Chiron/pull/137#pullrequestreview-6390865948) |
| #137 | 17 Dec 15:22:08 | 18 Dec 10:41:56 | 19:19:48 | [Request changes](https://github.com/Bur8300/Chiron/pull/137#pullrequestreview-6408971826) |
| #137 | 18 Dec 17:49:29 | 18 Dec 18:19:29 | 0:30:00 | [Approve](https://github.com/Bur8300/Chiron/pull/137#pullrequestreview-6415877145) |
| #153 | 18 Dec 17:49:31 | 18 Dec 18:19:30 | 0:29:59 | [Request changes](https://github.com/Bur8300/Chiron/pull/153#pullrequestreview-6415877364) |
| #153 | 18 Dec 18:45:39 | 19 Dec 11:26:17 | 16:40:38 | [Approve](https://github.com/Bur8300/Chiron/pull/153#pullrequestreview-6423217965) |
| #161 | 18 Dec 20:09:58 | 19 Dec 11:26:18 | 15:16:20 | [Request changes](https://github.com/Bur8300/Chiron/pull/161#pullrequestreview-6423218030) |
| [#161](https://github.com/Bur8300/Chiron/pull/161) | 19 Dec 14:38:52 | 19 Dec 16:48:31 | 2:09:39 | [Request changes](https://github.com/Bur8300/Chiron/pull/161#pullrequestreview-6424963606) |
| [#167](https://github.com/Bur8300/Chiron/pull/167) | 19 Dec 14:38:54 | 19 Dec 16:48:32 | 2:09:38 | [Approve](https://github.com/Bur8300/Chiron/pull/167#pullrequestreview-6424963661) |

All eight submitted responses in this table took less than 24 hours.

### Findings for the AI usage report

- **#137, dashboard.** The last calendar date overflowed. Numeric dates and timestamps passed date validation. The next review found an underflow at the first calendar date. All eight dashboard API tests passed on `24d3cb0`.
- **#153, planner.** Concurrent schedulers could enqueue two jobs. An empty grade snapshot left old grades in storage. Later students had too little time for AI calls. English instructions passed the Turkish check. The follow-up at `104aad0` passed 29 planner tests with PostgreSQL and Redis.
- **#161, quiz.** A deleted source produced a null citation. The original contract required an object. At `74ede47`, the field remains required and accepts null. The client type matches. The quiz and contract suites passed 62 tests with PostgreSQL and Redis. The earlier dashboard router conflict is fixed. The current base of [#148](https://github.com/Bur8300/Chiron/pull/148) at `b6b17c7` adds the study plan router. Resolve both the import and registration in `backend/app/main.py`. Keep both study plans and quizzes.
  In a disposable copy, keeping both routers exposed 19 failures in `tests/backend/test_quiz_validation.py`.
  The PDF fixture did not supply the new `PromptPassage.heading` argument. With `heading=None`, all 69 quiz, contract and study plan API tests passed. This change is local to the test copy.
- **#167, portability.** At `86db694`, seven edits in three documents match the proposed NFR-16 target in [mobile design](../design/mobile.md). No conflicting platform target remains in those three documents. This review checks consistency. It does not establish device support or replace the team decision.

The tests used synthetic data. The review did not call a live model.

# Demo checks on 24 December 2026

Abdullah Faruk Özbek owns [#94](https://github.com/Bur8300/Chiron/issues/94) (WBS-10.5, T-10).
Codex prepared this draft for human review. The baseline is main at `52a2fb9`, after #246 and #247.
This is a rehearsal. Repeat the checks on the release used for the demo.

## Evidence from main

| Check | Result | Scope |
|---|---|---|
| [System tests](https://github.com/Bur8300/Chiron/actions/runs/51580453723/job/159420962979) | 5 passed | Account activation and import, student study flow, weekly plan, teacher dashboard and access after reassignment |
| [Browser tests](https://github.com/Bur8300/Chiron/actions/runs/51580453723/job/159420963019) | 38 passed | Includes the teacher upload and plan note controls and the student step checkbox. These checks use mock responses. |
| [Phone browser tests](https://github.com/Bur8300/Chiron/actions/runs/51580453723/job/159420962901) | 26 passed | Android and iPhone browser profiles with mock responses |

## Local check of FR-47

On 24 December, all five local scenarios passed with the new FR-47 assertions on top of `52a2fb9`.
The first run checked the box before the API response. The revised test waits for the updated state after each click.
The repeat run on `a9a79d3` passed all five scenarios and 150 frontend tests. Type checks and lint passed.

The [student plan test](../../tests/e2e/main-flows.e2e.ts) uses a mock student and the plan from the worker.
It checks that the student can mark a step, reload the page, undo the change and reload again.
The [test setup](../../tests/e2e/README.md) runs the API, worker, PostgreSQL and Redis. It substitutes a test service for EVREN.

## Before the demo

- Use separate mock accounts. Keep one-time codes and credentials out of the report.
- Check that a teacher can share a source and save a note. Sign in as the assigned student and verify both changes.
- Rehearse the question, citation, summary and quiz flow with live EVREN.
- Record [physical device checks](native-app-check.md) and [student feedback](usability-check.md) separately.

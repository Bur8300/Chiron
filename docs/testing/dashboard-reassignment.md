# Dashboard access after reassignment

**Owner:** Abdullah Faruk Özbek. **Activity:** WBS-7.1, T-07, [#69](https://github.com/Bur8300/Chiron/issues/69).
**Status:** Codex draft for human review, 19 December 2026.

## Test design

The [access matrix](../design/access-privacy.md#62-access-matrix) defines who can read each result.
The [assignment rules](../design/assignments.md#2-rules) define which relationship changes.
The [contract](../../contracts/openapi.yaml) defines the assignment and dashboard operations.
See [Requirements Analysis](../RequirementsAnalysis.md) for FR-07, FR-08, FR-32 to FR-34 and NFR-03.

The [tests](../../tests/backend/db/test_dashboard_reassignment.py) use a synthetic class with two students.
Both students keep their class. The administrator changes one assignment through the API.
Each staff member uses the same access token before and after the change.

| Change | Expected result on the next request |
|---|---|
| Change the chemistry teacher | The new teacher sees only the transferred student and only chemistry (7/10 = 70%). The class teacher keeps the other student. |
| Change the administrator | The new administrator sees the transferred student in chemistry and maths (9/10 = 90%). The previous administrator keeps the other student. |
| Both cases | The maths teacher keeps both students and sees only maths. The list and detail agree for the transferred student. The previous staff member gets the same 404 body as for an unknown student. |

The usage report for 10 November follows each assignment.
The transferred student has one request with 8 prompt tokens and 5 completion tokens.
The other student has no requests. The tests compare the complete list of totals and counts.

## Verification

Use a disposable PostgreSQL database with pgvector. Set DATABASE_URL for the test role.
The role must be able to create test databases. Run from the backend directory.

```sh
uv run pytest -q ../tests/backend/db/test_dashboard_reassignment.py
uv run ruff check ../tests/backend/db/test_dashboard_reassignment.py
uv run ruff format --check ../tests/backend/db/test_dashboard_reassignment.py
```

### Results on 19 December 2026

Main at `858846d` includes [the dashboard API](https://github.com/Bur8300/Chiron/pull/137).
The earlier route failure on `e78b427` no longer occurs.
The two reassignment cases passed with the existing dashboard tests.
The run used PostgreSQL 17 with pgvector 0.8.1 and Redis 8.12 in disposable containers.
Ruff reported no lint or format issues in the new test.

```sh
uv run pytest -q ../tests/backend/db/test_dashboard*.py ../tests/backend/test_dashboard*.py
```

Result: 19 passed. This is an API check. It does not test browser caches or concurrent assignment changes.

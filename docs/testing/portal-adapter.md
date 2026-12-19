# Portal adapter contract tests

**Activity:** WBS-3.2, T-03, D-05, [#22](https://github.com/Bur8300/Chiron/issues/22).
**Owner:** Abdullah Faruk Özbek. **Reviewer:** Hasan Yalçın Arıkanoğlu.
**Status:** Draft for review, 18 December 2026. Codex drafted the tests and this note.

## Scope and dependency

The [portal design](../design/portal-data.md) defines the records in section 3 and the six reads in section 5.
The [requirements](../RequirementsSpec.md) define account import, course data and grade access.
The [test plan in the project schedule](../ProjectPlan.md) calls for tests first.
The plan dated 2 December preceded the implementation. The executable tests followed the interface in
[Berkay's PR #135](https://github.com/Bur8300/Chiron/pull/135) for #57.
PR #135 merged into main. On 18 December, all 39 portal tests passed on main at `c19c985` with the 7 contract cases included.
Ruff passed both checks on the contract file.

The [contract tests](../../tests/backend/test_portal_adapter_contract.py) call the public interface.
Only the two pytest fixtures construct the mock. To test another adapter, replace those fixtures.
Supply a stable synthetic school with populated classes, assignments, curriculum and grades.
Provide a second instance that simulates an outage. Never use live school data.

| Requirement | What the tests check |
|---|---|
| FR-02, FR-07, FR-08, FR-12 | Check field types, roles, class membership and unique assignment keys. Check each teacher and administrator reference. A student's teacher can differ from the class teacher. |
| FR-10 | Follow curriculum links from courses to content. Check positive positions and reject repeated positions under the same parent. |
| FR-11, FR-27 | Match each assessment to its class, teacher and course. Check the topic, score range and unique grade key. Compare each student's records with the class records by key. Preserve missing grades. Check the empty result for students without a class. |
| UC-01 E3, UC-12 A1 | Expect `PortalUnavailableError` from every read during an outage, even for unknown IDs. |

The three data checks run on both snapshots. The outage check runs once.
The tests use no fixed student ID, record count or top-level list order.
The mock implementation tests in #135 cover specific counts, changes between snapshots and example scores.
The contract tests check consistency across reads. They cannot detect a record omitted consistently from all reads.

## Verification on 16 December

I exported #135 at `9c4218e` to a temporary directory and added only the new test file.
The Python 3.12 environment used the same backend lock file.
Run these commands from `backend/` with that revision and its locked dependencies.

| Command | Result |
|---|---|
| `python -m pytest -q ../tests/backend/test_portal_adapter_contract.py` | 7 passed |
| `python -m pytest -q ../tests/backend/test_portal*.py` | 39 passed, including the 7 contract cases |
| `python -m pytest -q ../tests/backend --tb=short` | 216 passed, 183 skipped, 22 warnings. The local run had no database or Redis services. |
| `ruff check ../tests/backend/test_portal_adapter_contract.py` | Passed |
| `ruff format --check ../tests/backend/test_portal_adapter_contract.py` | Passed |

I changed one student response at a time in temporary test processes.
I substituted a different student ID, inserted a zero for an absent grade, repeated a grade and returned points as text.
Each change failed the student consistency test on both snapshots.
These were simulated faults. The unchanged adapter passed.

## Remaining service checks

The adapter only reads data. The import service must preserve local assignments on later imports (FR-12).
The grade service must update the last read time on success and keep the old grades and time on failure (FR-11).
These tests do not exercise persistence, authorization, a live portal or a full database run.
Keep #22 open until the team reviews and merges the tests.

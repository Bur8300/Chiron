# Weekly study plan test cases

Abdullah Faruk Özbek owns this draft for [#79](https://github.com/Bur8300/Chiron/issues/79), WBS-6.2, T-06.
Codex prepared it on 18 December 2026. Human review is pending.

The [planner design](../design/study-planner.md) defines the rules and test cases.
The [portal design](../design/portal-data.md) describes the mock grades.
The [requirements](../RequirementsSpec.md) define FR-11 and FR-27 through FR-31.
The [contract](../../contracts/openapi.yaml) defines the current plan response.

## Check the example grades by hand

The [input tests](../../tests/backend/test_study_planner.py) read the mock adapter.
These checks establish the inputs for the worker. They do not run the planner.

| Case | Calculation | Expected plan effect |
|---|---|---|
| PLN-01 | OGR-1001 scores (7 + 11) / (15 + 25) = 45%, 14 / 25 = 56% and (11 + 17) / 40 = 70%. The last class mean is 1327.5 / 15 = 88.5%. | Put Mol Kavramı first for 2 hours. Give Kimyasal Tepkimelerde Hesaplamalar 1 hour. Give Kimyanın Temel Kanunları 1 hour under the class rule. |
| PLN-02 | OGR-1004 scores 8 / 30 and 14 / 40. | Put the 4-hour probability topic before the 3-hour circuits topic. These are two items from the plan. |
| PLN-03 to PLN-05 | OGR-1007 scores exactly 60%. OGR-1027 scores 70% with a mean of 87.5% across only 4 students. OGR-1012 scores 36 / 40 without the missed quiz. OGR-1013 has no grade in KIM10-U2-T1. | Exclude these topics. A missing grade adds no points to the denominator. |
| PLN-08 | The correction changes OGR-1016 from (7 + 12) / 40 to (7 + 20) / 40. The new gap is below 15 points. | Remove the 2-hour KIM10-U1-T1 item from the next plan. |

## Check the weekly job with a small class

The [database tests](../../tests/backend/db/test_study_planner_job.py) use a separate synthetic class.
The portal and gateway fail in the worker case. Use stored grades and the two Turkish default steps in design section 4.2.
Check the saved plan after each of two runs in the same week (PLN-09 to PLN-11).

| S1 topic | Calculation | Hours and reason in order |
|---|---|---|
| H | 2700 / 10000 = 27% | 4, below threshold |
| G | 3500 / 10000 = 35% | 3, below threshold |
| A | (4000 + 2750) / (10000 + 5000) = 45%. The class mean is 81%. | 2, below threshold. This rule takes priority over the class rule. Store a null class average (PLN-14). |
| B | 5999 / 10000 = 59.99% | 1, below threshold |
| D | (70 + 4 × 88.75) / 5 = 85%. The gap is 15 points. | 1, below class average. Store 85%. |

Exclude C at 60%. Exclude E with a mean of 84.99% and a gap of 14.99 points.
Exclude F with only four grades. Exclude I because S1 has no grade.
S2 through S5 have no weak topics. S6 has no grades (PLN-06 and PLN-07).
All five empty plans must have zero items.

The API checks cover staff access and a missing plan (PLN-12 and PLN-13).
The snapshot check changes the user grade date directly to simulate a later login.
It checks the saved date and the API response separately. It does not exercise login or the scheduler.

## Verification

Base commit `c19c985` includes the mock adapter and migration 0007.
Run these checks from the backend with PostgreSQL 17, pgvector and a disposable test database.

```sh
python -m pytest -q ../tests/backend/test_study_planner.py ../tests/backend/db/test_study_planner_job.py -rxX
ruff check . ../tests/backend
ruff format --check . ../tests/backend
```

On 18 December, 10 tests passed and 5 had expected failures. Both Ruff checks passed.
With `--runxfail`, the same five tests failed. The worker has no weekly handler.
The four API calls returned the generic 404 response.
[WBS-6.3](https://github.com/Bur8300/Chiron/issues/80) must supply the handler and route.
The checks run automatically when the worker and API register them.
Remove the temporary expected failure conditions at integration.
Verify the mock adapter and gateway injection points then.
No plan generation or API acceptance result is available yet.

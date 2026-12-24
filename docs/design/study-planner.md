# Weekly Study Planner Design (WBS-6.1)

| Field | Details |
|---|---|
| WBS activity | WBS-6.1 Study plan design (task T-06, deliverables D-01, D-02, D-03, issues #67, #68) |
| Owner | Hasan Yalçın Arıkanoğlu |
| Reviewer | Abdullah Faruk Özbek |
| Used by | WBS-6.2 planner tests (Faruk, [#79](https://github.com/Bur8300/Chiron/issues/79)), WBS-6.3 planner service (Hasan), WBS-6.4 study plan page (Faruk) |
| Status | Draft, 16.12.2026 (updated after Faruk, Burak and Berkay review) |

**Sources:**

- [Project Plan v1.1](../ProjectPlan.md): T-06, WBS-6.1 to WBS-6.4.
- [Requirements Specification](../RequirementsSpec.md) and Requirements Analysis (PR #107): FR-11, FR-27 to FR-31, FR-35, FR-37, NFR-11, NFR-18, UC-08, UC-12, SC-04, UI-07.
- [Portal Data Design](portal-data.md) (PR #42): grade model and Section 7 planner test cases.
- [Database Design](database.md) (PR #48, PR #129) and `backend/app/db/models.py`: `assessments`, `assessment_topics`, `grades`, `study_plans` (`grades_read_at`), `study_plan_items`, `study_plan_steps`, `jobs`, `users`.
- [LLM Gateway Design](gateway.md) (PR #53, implemented in PR #118): `complete()` entry point, `purpose="study_plan"`, monthly token limit and fallback rules.
- [Deployment Design](deployment.md) (PR #128): worker-triggered weekly run (§8) and database connection pool limits (§4).
- [API Contract](../../contracts/openapi.yaml): `GET /api/v1/study-plans/current` (`StudyPlan`, `StudyPlanItem`, `StudyStep`).

**Dependencies and limits:**

- Dependencies `WBS-3.1` (portal data), `WBS-1.7` (worker, PR #117), `WBS-8.3` (LLM gateway, PR #118), and `WBS-9.1` (deployment design, PR #128) are merged.
- Implementation (`WBS-6.3`) depends on `WBS-3.3` (portal adapter) and PR #129 (`study_plans.grades_read_at` migration `0007` and contract update).
- Burak verified the Section 2.2 SQL query on PostgreSQL against the mock portal data (`36` pairs `< 60%`, `6` pairs by the class rule, `21` students with weak topics, matching `portal-data.md` §7). Full planner service and worker tests run in `WBS-6.2`/`WBS-6.3`.
- Portal `contents` (videos/documents in `portal-data.md` and `database.md` open points) are out of scope for v1 because no functional requirement uses them yet.

---

## 1. Overview and weekly lifecycle (FR-30, UC-12)

The background worker checks whether the current week already has a `weekly_planning` job (`jobs.type = 'weekly_planning'`, `jobs.user_id = NULL`) at or after **Monday 06:00 Europe/Istanbul** and creates one if missing (decided with Burak and Berkay; `deployment.md` §8 — the worker starts the run, not Cloud Scheduler, so a missed run still starts later).

```mermaid
flowchart TD
    S["Monday 06:00 Europe/Istanbul: worker creates weekly_planning job"] --> P["Refresh grades from portal adapter (FR-11)"]
    P -->|"Portal reachable"| G1["Upsert grades and update users.grades_read_at"]
    P -->|"Portal unreachable (UC-12 A1)"| G2["Keep stored grades and existing users.grades_read_at"]
    G1 --> Q["Run SQL aggregation per student and class (Section 2)"]
    G2 --> Q
    Q --> C{"Student has any grades?"}
    C -->|"No"| N1["Save study_plans(status='no_grades', grades_read_at, items=[])"]
    C -->|"Yes"| W{"Any weak topic (FR-28)?"}
    W -->|"No"| N2["Save study_plans(status='no_weak_topics', grades_read_at, items=[])"]
    W -->|"Yes"| H["Phase 1: assign hours (1-4), sort (Section 3), save ready plan with default steps"]
    H --> AI["Phase 2: generate Turkish steps in parallel via gateway.complete(purpose='study_plan', 90s)"]
    AI -->|"Success"| UP["Replace default steps with AI steps"]
    AI -->|"Limit reached or providers fail (UC-12 E1)"| KEEP["Keep saved default steps (Section 4.2)"]
```

- **Two-phase save for the 30-minute worker limit (`LOST_WORKER_MINUTES`):** the worker marks a `weekly_planning` job failed after 30 minutes (`backend/app/worker/runner.py`). To prevent losing plans on larger student batches, **Phase 1** computes and commits every student's plan (`study_plans` with its `grades_read_at` snapshot, `study_plan_items`, and deterministic Turkish default steps from Section 4.2) in fast per-student database transactions first. **Phase 2** then calls the LLM gateway in parallel across students with weak topics and replaces each student's default steps with AI-generated steps as responses arrive.
- **New accounts after portal import:** after an administrator runs a portal import (`FR-12`), also generate a current-week plan for every student who does not yet have a `study_plans` row for the current `week_start`, so newly imported students do not wait until the next Monday.
- **Idempotency:** `study_plans` has a unique constraint on `(student_id, week_start)` where `week_start` is the Monday `date` of the current week in `Europe/Istanbul`. Re-running the weekly job for the same `week_start` replaces the student's existing plan for that week in one database transaction rather than creating duplicate rows.
- **Retry of a failed run:** if the `weekly_planning` job of the week failed, the worker puts the same job back in the queue, up to 3 attempts. Before each write of grades or plans, the worker locks the job and checks that its attempt still runs. So a worker that was stuck cannot replace the grades or the plans of a newer attempt.
- **No silent loss on single-student failure:** each student is updated in an independent transaction. A single student's AI failure leaves their Phase 1 default steps in place and never blocks other students' plans.

---

## 2. Success-rate and class-average SQL queries (FR-27, FR-28)

### 2.1 Formula

For a student `s` and a topic `t`, the student's per-topic success rate sums earned points and maximum points across all assessments where the student has a grade row in that topic:

$$\text{success\_rate}(s, t) = 100 \times \frac{\sum_{a} \text{grades.points}(a, t, s)}{\sum_{a} \text{assessment\_topics.max\_points}(a, t)}$$

- **Absent assessments:** if a student has no row in `grades` for a specific assessment `a` (for example `OGR-1012` in `FIZ10-10A-KS1`), that assessment is excluded from both numerator and denominator.
- **Ungraded topics:** if a student has no grade rows at all for a topic `t`, the student has no success rate in `t` and `t` cannot be marked weak (`portal-data.md` section 7.1).
- **Class average and count:** for a class `c` and topic `t`, `graded_students` is the count of active students in `users` with `role = 'student'` and `class_id = c` who have a success rate in `t`. `class_average` is the arithmetic mean of those students' `success_rate` values (including the student, matching `portal-data.md` section 7.4).
- **Rounding:** keep full precision in SQL/Decimal for threshold checks, and store `success_rate` and `class_average` as `NUMERIC(5, 2)` (`ROUND(..., 2)`) in `study_plan_items`.

### 2.2 PostgreSQL query

```sql
WITH student_topic_rates AS (
    SELECT
        u.id AS student_id,
        u.class_id,
        g.topic_id,
        c.id AS course_id,
        t.portal_topic_id,
        t.name AS topic_name,
        (100.0 * SUM(g.points)::numeric / SUM(atp.max_points)::numeric) AS success_rate
    FROM grades g
    JOIN users u
      ON u.id = g.student_id
    JOIN assessment_topics atp
      ON atp.assessment_id = g.assessment_id
     AND atp.topic_id = g.topic_id
    JOIN topics t
      ON t.id = g.topic_id
    JOIN units un
      ON un.id = t.unit_id
    JOIN courses c
      ON c.id = un.course_id
    WHERE u.role = 'student'
    GROUP BY u.id, u.class_id, g.topic_id, c.id, t.portal_topic_id, t.name
),
class_topic_stats AS (
    SELECT
        class_id,
        topic_id,
        COUNT(*) AS graded_students,
        AVG(success_rate) AS class_average
    FROM student_topic_rates
    WHERE class_id IS NOT NULL
    GROUP BY class_id, topic_id
)
SELECT
    str.student_id,
    str.course_id,
    str.topic_id,
    str.portal_topic_id,
    str.topic_name,
    str.success_rate AS success_rate,
    COALESCE(cts.graded_students, 0) AS graded_students,
    cts.class_average AS class_average
FROM student_topic_rates str
LEFT JOIN class_topic_stats cts
  ON cts.class_id = str.class_id
 AND cts.topic_id = str.topic_id
ORDER BY str.student_id, str.portal_topic_id;
```

- The query returns full-precision `numeric` values (`success_rate` and `class_average`) so Section 3 threshold and gap checks do not round early; round to 2 decimal places (`NUMERIC(5, 2)`) only when saving `study_plan_items`.
- Students with `role = 'student'` who do not appear in `student_topic_rates` get `study_plans.status = 'no_grades'` (`UC-08 E1`).
- Students with `class_id IS NULL` (such as `OGR-1032` in `term_update.json`) have `graded_students = 0` and `class_average = NULL`, so only the `< 60%` rule can apply if they have grades.

---

## 3. Weak-topic selection and study hours (FR-28, FR-29, FR-31)

### 3.1 Weak-topic rule and precedence

Evaluate each `(student_id, topic_id)` row from Section 2.2 in order:

1. **Threshold rule (`below_threshold`):** if `success_rate < 60.00`, mark the topic weak with `reason = 'below_threshold'`.
   - Following `contracts/openapi.yaml` (`StudyPlanItem.class_average`: *"Only when the class rule applies (FR-31). Otherwise `null`"*), store `class_average = NULL` when `reason = 'below_threshold'`.
   - If a topic satisfies both `< 60.00` and the 15-point class gap, `below_threshold` takes precedence so the student receives the full severity-based hours (1 to 4 hours) rather than only 1 hour.
2. **Class-average rule (`below_class_average`):** otherwise (`success_rate >= 60.00`), if `graded_students >= 5` and `(class_average - success_rate) >= 15.00`, mark the topic weak with `reason = 'below_class_average'` and store `class_average` rounded to 2 decimals.
3. **Not weak:** otherwise, exclude the topic from the plan.

If a student has grades but zero weak topics, store `study_plans.status = 'no_weak_topics'` with no `study_plan_items` (`UC-08 A1`).

### 3.2 Study hours per weak topic

Continuous half-open bands avoid gaps for fractional success rates (for example `39.50%` or `59.99%`):

| Reason | Condition | `hours` |
|---|---|---:|
| `below_threshold` | `success_rate < 30.00` | 4 |
| `below_threshold` | `30.00 <= success_rate < 40.00` | 3 |
| `below_threshold` | `40.00 <= success_rate < 50.00` | 2 |
| `below_threshold` | `50.00 <= success_rate < 60.00` | 1 |
| `below_class_average` | `success_rate >= 60.00` and gap `>= 15.00` (`graded_students >= 5`) | 1 |

### 3.3 Deterministic item ordering (`study_plan_items.position`)

Sort weak topics for a student from most urgent to least urgent, assigning `position = 1, 2, ...`:

1. `hours` descending (4 hours first)
2. `reason` (`below_threshold` before `below_class_average`)
3. `success_rate` ascending (lowest rate first)
4. `portal_topic_id` ascending (stable tie-breaker)

---

## 4. Study step generation and fallback (FR-29, UC-12 E1)

### 4.1 LLM gateway call

For a student with at least one weak topic, the planner calls the LLM gateway once per student (`docs/design/gateway.md` section 2):

- **Entry point:** `complete(student_id=student.id, purpose="study_plan", messages=messages, deadline=now + 90s, job_id=weekly_job.id)` — one request can use all 90 seconds (gateway.md, section 8.5). After a time-out of the first model, no time is left for the second model, and the student keeps the default steps. After a quick error, the second model still runs (`gateway.md` §4.2).
- **Parallelism and DB connections:** Phase 2 runs multiple students concurrently with bounded parallelism (Proposal: up to 5 students at a time) so batches finish well under `LOST_WORKER_MINUTES` (30 minutes). Do not hold a database session open while awaiting `complete()` (`deployment.md` §4); open a short transaction only to replace the student's `study_plan_steps` after the LLM response validates.
- **Inputs in prompt:** course name, topic name, `reason`, `success_rate`, `class_average` (only if `below_class_average`), and `hours` for each weak topic. Do not send student name, portal ID or other students' grades (KVKK minimization, NFR-04).
- **Output format:** strict JSON mapping each `topic_id` to an array of **two Turkish steps** matching `StudyStep.kind`:
  1. `position = 1`, `kind = "review_topic"`: short actionable Turkish instruction to review notes/summary for that topic.
  2. `position = 2`, `kind = "practice_questions"`: short actionable Turkish instruction to solve a quiz or practice questions for that topic.
- **Validation:** reject empty text, non-Turkish/control characters, unknown `kind`, missing `topic_id`, or text longer than 240 characters.

### 4.2 Default steps fallback (`UC-12 E1`)

Use deterministic Turkish default steps whenever any of these happen:

- the student has reached the monthly token limit (`FR-37`),
- all LLM gateway providers fail or time out (`UC-11 E2`), or
- the LLM response fails JSON or schema validation.

Default steps per weak topic (`hours` = $h$, `topic_name` = $T$):

1. `kind = "review_topic"`: `"{T} konusunun ders notlarını ve özetini tekrar et ({h} saatlik planın ilk bölümü)."`
2. `kind = "practice_questions"`: `"{T} konusu için kaynaklarından kısa sınav oluşturup alıştırma sorularını çöz."`

Every student with weak topics therefore still receives a valid `status = 'ready'` plan on Monday morning even during a full AI outage.

---

## 5. API response and portal-down date handling (UC-08, UC-12 A1)

- `GET /api/v1/study-plans/current` returns the logged-in student's row in `study_plans` for the current Monday `week_start` (ordered by `study_plan_items.position` and `study_plan_steps.position`).
- If the weekly run has not created a row yet for that student and week, the API returns `404` with `Problem.code = "plan_not_created"` (`contracts/openapi.yaml`).
- **Immutable grade date snapshot (`UC-12 A1`, `UI-07`):** when the portal is unreachable during the Monday run, stored grades stay in place and `users.grades_read_at` keeps the timestamp of the last successful read. During plan creation, the planner copies `users.grades_read_at` into the immutable **`study_plans.grades_read_at`** column (PR #129, migration `0007`), and `GET /api/v1/study-plans/current` returns `StudyPlan.grades_read_at`. A later Tuesday login refreshes `users.grades_read_at` under `FR-11` without changing Monday's saved `study_plans.grades_read_at`, so `UI-07` always shows the exact grade date used to build that plan.

---

## 6. Verification and test-first matrix (WBS-6.2, WBS-6.3)

The contract test in `tests/backend/test_openapi_contract.py` (`test_study_plan_contract_matches_planner_design`) verifies the endpoint role, access check and schema constraints.
The [sample tests](../../tests/backend/test_study_planner.py) check the grade inputs before WBS-6.3.
The [database tests](../../tests/backend/db/test_study_planner_job.py) check the weekly worker and the current plan API.
See the [hand calculations and pending checks](../testing/study-planner.md) for WBS-6.2.
The table below defines the target cases.

| Test ID | Requirement | Input / Mock case | Expected result |
|---|---|---|---|
| PLN-01 | FR-27, FR-28, FR-29 | `OGR-1001` Elif (`portal-data.md` 7.1) | 3 items: `Mol Kavramı` (`45.0%`, `below_threshold`, 2h), `Kimyasal Tepkimelerde Hesaplamalar` (`56.0%`, `below_threshold`, 1h), `Kimyanın Temel Kanunları` (`70.0%`, `below_class_average`, `class_average=88.5`, 1h) |
| PLN-02 | FR-29 | `OGR-1004` Yusuf (`35.0%`, `26.7%`) | `Elektrik Devreleri` 3h, `Basit Olayların Olasılıkları` 4h; 4h item ordered before 3h item |
| PLN-03 | FR-28 boundary | `OGR-1007` Nisa (`60.0%`) + synthetic `59.99%` | `60.0%` is **not** weak; `59.99%` is weak (`below_threshold`, 1h) |
| PLN-04 | FR-28 class rule | `OGR-1027` Arda (`70.0%` vs `87.5%`, 4 graded) + synthetic 5 graded | 4 graded → **not** weak; 5 graded with `15.0` gap → weak (`below_class_average`, 1h); `14.99` gap → **not** weak |
| PLN-05 | FR-28 absent/ungraded | `OGR-1012` (1 absent quiz), `OGR-1013` (no grade in topic) | Absent quiz excluded from denominator; ungraded topic never marked weak |
| PLN-06 | UC-08 A1 | `OGR-1011` Alp (all topics strong) | `status = "no_weak_topics"`, `items = []` |
| PLN-07 | UC-08 E1 | New student with no grades (`OGR-1031`, `OGR-1032`) | `status = "no_grades"`, `items = []` |
| PLN-08 | FR-11, FR-30 | `OGR-1016` Deniz before and after `term_update.json` | Before: `Kimyanın Temel Kanunları` weak (2h); after corrected grade (`67.5%`): no longer weak |
| PLN-09 | UC-12 A1, FR-11 | Mock portal raises outage error on Monday run, then Tuesday login refreshes grades | Monday plan uses stored grades and snapshots old `study_plans.grades_read_at`; Tuesday login updates `users.grades_read_at` while Monday's saved `study_plans.grades_read_at` stays unchanged |
| PLN-10 | UC-12 E1, FR-37 | Mock gateway fails or student over token limit | Plan still saved with `status = "ready"` and deterministic Turkish default steps (`review_topic` + `practice_questions`) |
| PLN-11 | FR-30 idempotency | Weekly job runs twice for same `week_start` | Exactly one `study_plans` row per student for that week; items/steps cleanly replaced |
| PLN-12 | NFR-03 | Teacher or admin calls `GET /api/v1/study-plans/current` | `403 Forbidden` |
| PLN-13 | UC-08, Contract | Student calls `GET /api/v1/study-plans/current` before the first weekly run | `404 Not Found` with `code = "plan_not_created"` |
| PLN-14 | FR-28, FR-29, FR-31 | Topic satisfies both `< 60%` and `≥ 15` below class average (≥ 5 graded) | `below_threshold` takes precedence: full severity-based `hours` (1–4h) and `class_average = null` |

---

## 7. Decisions and open questions

- **Q1 (Decided — Burak / Berkay, PR #128):** Run every Monday at **06:00 Europe/Istanbul**, triggered by the worker itself (checking whether this week already has a planning job, not Cloud Scheduler; `deployment.md` §8).
- **Q2 (Decided — Burak / Faruk, PR #129):** Add immutable `study_plans.grades_read_at` (migration `0007`) and return `StudyPlan.grades_read_at` in `contracts/openapi.yaml` so `UI-07` always shows the exact grade date used to build that plan.
- **Q3 (Confirmed — Faruk):** `UI-07` renders `class_average` only when it is non-null (`below_class_average` items), matching `contracts/openapi.yaml` and `FR-31`.
- **Q4 (Proposal — Hasan / Burak, WBS-6.3):** Confirm the Phase 2 concurrency cap (5 parallel students per worker) during `WBS-6.3` / `WBS-10.3` testing.

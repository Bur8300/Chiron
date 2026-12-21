# Teacher and Administrator Dashboard Design (WBS-7.2)

| Field | Details |
|---|---|
| WBS activity | WBS-7.2 Dashboard API (task T-07, deliverables D-01, D-03, issue #70) |
| Owner | Hasan Yalçın Arıkanoğlu |
| Reviewer | Abdullah Faruk Özbek |
| Used by | WBS-7.1 dashboard tests (Faruk), WBS-7.3 dashboard pages (Faruk), WBS-11.5 Design Specification (Burak) |
| Status | Implemented on `feat/wbs-7-2-dashboard-api`, 16.12.2026 |

**Sources:**

- [Requirements Specification](../RequirementsSpec.md) and [Requirements Analysis](../RequirementsAnalysis.md): FR-07, FR-27, FR-32, FR-33, FR-34, NFR-03, UC-09, UC-10, UI-08.
- [Access and Privacy Design](access-privacy.md) (§6.1): `x-roles`, `x-access: assigned`, and `404` for students outside the caller's assignment group.
- [Database Design](database.md) and `backend/app/db/models.py`: `users`, `classes`, `subjects`, `courses`, `units`, `topics`, `assessments`, `assessment_topics`, `grades`, `student_teachers`, `student_administrators`, `token_usage`.
- [API Contract](../../contracts/openapi.yaml): `listDashboardStudents`, `getDashboardStudent`, `getDashboardTokenUsage` (`StudentRef`, `StudentPerformance`, `StudentTokenUsage`).

---

## 1. Endpoints and Access Rules (`FR-07`, `NFR-03`)

All four endpoints live in `backend/app/api/dashboard.py` under `/api/v1/dashboard` and require `require_role("teacher", "administrator")`:

| Operation | Path | Allowed roles | Student scope | Subject scope |
|---|---|---|---|---|
| `listDashboardStudents` | `GET /api/v1/dashboard/students` | `teacher`, `administrator` | Assigned students only | Teacher: own `subject_id`; Admin: all subjects (optional `subject_id` filter) |
| `getDashboardStudent` | `GET /api/v1/dashboard/students/{student_id}` | `teacher`, `administrator` | Single assigned student | Teacher: own `subject_id`; Admin: all subjects |
| `getDashboardTokenUsage` | `GET /api/v1/dashboard/token-usage` | `teacher`, `administrator` | Assigned students only | Whole student AI usage (`token_usage` is per student, `FR-34`) |
| `getDashboardTokenAnalytics` | `GET /api/v1/dashboard/token-analytics` | `teacher`, `administrator` | Assigned students only (section 3.1) | Teacher: courses of own `subject_id`; Admin: all courses |

- **Students and unauthenticated callers:** missing/invalid Bearer token returns `401 unauthorized`; a student calling any dashboard endpoint returns `403 forbidden`.
- **Teacher assignment scope (`FR-07`, `FR-32`):** distinct students with a row in `student_teachers` where `student_teachers.teacher_id = teacher.id` and the course belongs to `teacher.subject_id`. Topics and success rates are strictly filtered to `courses.subject_id = teacher.subject_id`. If a teacher explicitly passes a `subject_id` query parameter different from their own `subject_id`, the API returns `403 forbidden`.
- **Administrator assignment scope (`FR-07`, `FR-33`):** students with a row in `student_administrators` where `student_administrators.administrator_id = admin.id`, across all subjects (optionally narrowed by `subject_id` and/or `class_id`).
- **Unassigned or unknown `student_id` (`UC-09 E1`, `access-privacy.md` §6.1):** `getDashboardStudent` returns `404 not_found` both when `student_id` does not exist and when the student belongs to another teacher or administrator, matching `backend/app/api/admin.py` so the API does not reveal which UUIDs exist.
- **Empty group (`UC-09 A1`):** a teacher or administrator with no assigned students (or no matches for `class_id`) receives `200 []`.

---

## 2. Per-Topic Success Rates (`FR-27`, `FR-32`, `FR-33`)

For each assigned student `s` and graded topic `t`, the service computes the weighted success rate matching `portal-data.md` §3.5 and `study-planner.md` §2.1:

$$\text{success\_rate}(s, t) = \text{round}\left(100 \times \frac{\sum_{a} \text{grades.points}(a, t, s)}{\sum_{a} \text{assessment\_topics.max\_points}(a, t)},\ 2\right)$$

- **Absent assessments:** assessments without a `grades` row for student `s` are excluded from both numerator and denominator.
- **Ungraded topics and students:** topics with no grades for student `s` are omitted from `topics`; an assigned student with no grades still appears in the list with `topics: []`.
- **No class assigned:** if `users.class_id IS NULL`, `StudentRef.class_name` is `""` (matching `assignments.py`).
- **Deterministic ordering:** students are ordered by `(first_name, last_name, id)`. Within each student, topics are ordered by `(subject.name, course.portal_course_id, unit.position, topic.position, topic.id)`.

### 2.1 Trend and assigned quizzes (#189)

- **Trend:** the API compares the rate of the last assessment of a topic with the rate of the assessment before it. The order is `(assessments.date, assessments.id)`.
  - A change of 5 points or more is `up` or `down`. A smaller change is `flat` (decision of Berkay, 21.12.2026).
  - A topic with only one assessment has no `trend` field.
- **`assigned_quiz_average`:** the average `quizzes.score` of the submitted quizzes that a teacher assigned (`quiz_attempts`). A teacher sees only the assignments of the own subject. The value is `null` when the student has no submitted assigned quiz. The own quizzes of the student do not count.

---

## 3. Token Usage Period Aggregation (`FR-34`, `UC-10 A1`)

- `from` and `to` are required `YYYY-MM-DD` calendar dates interpreted in `Europe/Istanbul` (matching `app/ai/gateway/usage.py`).
- Both endpoints are inclusive: rows with `start <= token_usage.created_at < end` count, where `start = from 00:00:00 Europe/Istanbul` and `end = (to + 1 day) 00:00:00 Europe/Istanbul`.
- If `from` or `to` is not a valid `YYYY-MM-DD` calendar date, or `from > to`, the API returns `422 validation_error` (`Problem`).
- `total_tokens = SUM(prompt_tokens + completion_tokens)` and `request_count = COUNT(token_usage.id)`.
- Every assigned student matching the optional `class_id` filter is returned even when they made zero AI requests in the period (`total_tokens: 0, request_count: 0`, `UC-10 A1`).


### 3.1 Course-level token analytics (`UI-10`, #189)

The team decided on 20.12.2026 that the anonymous school average and the CSV export are necessary.

- `GET /api/v1/dashboard/token-analytics` gives the usage for a period, for each course, each class, each student and each day (`Europe/Istanbul`).
- The gateway records the course of each request in `token_usage.course_id`. A study plan has no course. The report shows usage without a course as "Derse bağlı değil".
- **Teacher (`FR-07`):** the report has only the rows of the courses of the own subject. A `role` filter or a `course_id` of another subject gives `403 forbidden`.
- **Administrator:** the report has all courses of the assigned students. With `role=teacher`, the report has the teachers who teach at least one assigned student (decision of Berkay, 21.12.2026). Teachers have no class, so the API ignores `class_id` with `role=teacher`.
- **`monthly_quota_percent`:** all usage of the student in the current calendar month, divided by the monthly limit. A teacher also sees this overall value, without the details of other subjects. With `role=teacher` the value is the usage of the teacher, because a teacher has the same monthly limit as a student (#215, decision 3).
- **Averages:** the total divided by the students with usage. Values have 2 decimals.
- **For the UI-10 charts and table** (design package of Burak, 21.12.2026):
  - `by_purpose` gives the tokens and requests of each purpose with usage, in the order of the purpose enum.
  - Each day of `daily_series` has `by_course`: the tokens of each course on that day, in the order of `by_course`.
  - `top_course_name` of a student is the course with the most tokens in the period. With equal tokens, the first course in `by_course` wins. Usage without a course does not count. A student without usage in a course gets `null`.
- **Anonymous school average:** all students of the school, with the same period, course and purpose filters. A teacher gets the average of the own subject. The API returns it only when at least 15 students have usage. With 14 students it returns `null`. Teachers and administrators both get it (decision of Berkay, 21.12.2026). With `role=teacher` it is `null`.
- **CSV:** `format=csv` or `Accept: text/csv`. One row for each student, with the same filters and access rules as the JSON report. The file starts with a UTF-8 byte order mark, so spreadsheet programs show the Turkish letters.
- **Teacher requests:** `teacher_quiz` and `teacher_summary` rows are recorded under the teacher. The gateway checks the limits of the teacher before them (`gateway.md` section 5.2).
- `GET /api/v1/dashboard/token-usage` stays as it is.

---

## 4. Implementation Structure and Tests

- **Service:** `backend/app/services/dashboard.py` — read-only queries (`list_student_performances`, `get_student_performance`, `list_token_usage`, `token_analytics`) plus pure helpers (`date_range_window`, `compute_success_rate`).
- **Router:** `backend/app/api/dashboard.py` — thin Pydantic response models (`StudentRef`, `TopicPerformance`, `StudentPerformance`, `StudentTokenUsage`) registered in `backend/app/main.py`.
- **Tests:**
  - `tests/backend/test_dashboard.py` — contract verification, pure date-window/rate unit tests, and FastAPI role/validation/error tests.
  - `tests/backend/db/test_dashboard_api.py` — PostgreSQL integration tests for teacher/admin assignment isolation, subject/class filters, weighted success rates, `404` on unassigned students, inclusive `Europe/Istanbul` token-usage boundaries, and zero-usage periods.
  - `tests/backend/db/test_dashboard_trends.py` — trends (the 5-point limit) and the assigned-quiz average.
  - `tests/backend/db/test_token_analytics_api.py` — the token analytics report: `FR-07` for teachers, filters, `role=teacher`, the 14 and 15 student limit and the CSV export.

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

All three endpoints live in `backend/app/api/dashboard.py` under `/api/v1/dashboard` and require `require_role("teacher", "administrator")`:

| Operation | Path | Allowed roles | Student scope | Subject scope |
|---|---|---|---|---|
| `listDashboardStudents` | `GET /api/v1/dashboard/students` | `teacher`, `administrator` | Assigned students only | Teacher: own `subject_id`; Admin: all subjects (optional `subject_id` filter) |
| `getDashboardStudent` | `GET /api/v1/dashboard/students/{student_id}` | `teacher`, `administrator` | Single assigned student | Teacher: own `subject_id`; Admin: all subjects |
| `getDashboardTokenUsage` | `GET /api/v1/dashboard/token-usage` | `teacher`, `administrator` | Assigned students only | Whole student AI usage (`token_usage` is per student, `FR-34`) |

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

---

## 3. Token Usage Period Aggregation (`FR-34`, `UC-10 A1`)

- `from` and `to` are required `YYYY-MM-DD` calendar dates interpreted in `Europe/Istanbul` (matching `app/ai/gateway/usage.py`).
- Both endpoints are inclusive: rows with `start <= token_usage.created_at < end` count, where `start = from 00:00:00 Europe/Istanbul` and `end = (to + 1 day) 00:00:00 Europe/Istanbul`.
- If `from` or `to` is not a valid `YYYY-MM-DD` calendar date, or `from > to`, the API returns `422 validation_error` (`Problem`).
- `total_tokens = SUM(prompt_tokens + completion_tokens)` and `request_count = COUNT(token_usage.id)`.
- Every assigned student matching the optional `class_id` filter is returned even when they made zero AI requests in the period (`total_tokens: 0, request_count: 0`, `UC-10 A1`).


### 3.1 Course-level token analytics (`UI-10`, planned, #189)

The team decided on 20.12.2026 that the anonymous school average and the CSV export are necessary.

- `GET /api/v1/dashboard/token-analytics` gives the usage for a period, for each course and for each day.
- A teacher sees the breakdown for the own subject and the overall monthly quota percentage of each assigned student. The teacher does not see the details of other subjects (`FR-07`).
- An administrator sees all courses of the assigned students.
- Teachers and administrators see the anonymous school average (Product Owner decision, 20.12.2026). The API returns it only when at least 15 students have data. With 14 students it returns no average.
  The average is one anonymous number for the whole school. It is not split by subject or by student, so a teacher does not see the details of other subjects (`FR-07`).
- The CSV export uses the same filters and access rules as the JSON report.
- `GET /api/v1/dashboard/token-usage` stays as it is.

---

## 4. Implementation Structure and Tests

- **Service:** `backend/app/services/dashboard.py` — read-only queries (`list_student_performances`, `get_student_performance`, `list_token_usage`) plus pure helpers (`date_range_window`, `compute_success_rate`).
- **Router:** `backend/app/api/dashboard.py` — thin Pydantic response models (`StudentRef`, `TopicPerformance`, `StudentPerformance`, `StudentTokenUsage`) registered in `backend/app/main.py`.
- **Tests:**
  - `tests/backend/test_dashboard.py` — contract verification, pure date-window/rate unit tests, and FastAPI role/validation/error tests.
  - `tests/backend/db/test_dashboard_api.py` — PostgreSQL integration tests for teacher/admin assignment isolation, subject/class filters, weighted success rates, `404` on unassigned students, inclusive `Europe/Istanbul` token-usage boundaries, and zero-usage periods.

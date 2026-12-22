# Database Design (WBS-1.2)

| Field | Details |
|---|---|
| WBS activity | WBS-1.2 Database design and migrations (task T-01, issue #13) |
| Owner | Burak Emre Polat |
| Reviewer | Metin Furkan Amarat |
| Status | Draft, 16.11.2026 |

This note describes the PostgreSQL schema of Chiron.
The models are in `backend/app/db/models.py`. The migrations are in `backend/alembic/versions/`:

- `0001_initial_schema.py` creates the first schema (WBS-1.2).
- `0002_rag_passages_and_toc.py` adds `passages.is_short` and the table `source_toc_entries` for the [processing and retrieval design](rag.md) (WBS-4.1).
- `0003_source_limit_32_mb.py` changes the size limit of a source to 32,000,000 bytes (team decision, 06.12.2026).
- `0004_refresh_token_family.py` adds `refresh_tokens.family_id` for the [sessions](sessions.md) (WBS-2.3).
- `0005_storage_deletions.py` adds the table `storage_deletions` for the [account deletion](assignments.md) (WBS-2.3).
- `0006_teacher_has_subject.py` adds the rule that each teacher has a subject (WBS-2.3).
- `0007_study_plan_grades_date.py` adds `study_plans.grades_read_at` (WBS-6.1).

Sources: Requirements Specification v1.0, Project Plan v1.1 (WBS-1.2), the [architecture note](architecture.md), the [API contract](../../contracts/openapi.yaml), the [portal data design](portal-data.md) and the [processing and retrieval design](rag.md) (sections 4, 5, 7.2 and 11).

## 1. Decisions

| Decision | Reason | Who |
|---|---|---|
| PostgreSQL 17 with pgvector. One database for all data and the embeddings. | Charter and Project Plan. | Charter |
| SQLAlchemy 2 with the async API (`asyncpg`). Alembic for migrations. | FastAPI, the answer stream and LiteLLM are async. | Burak, 16.11.2026 |
| Chiron tables use UUID primary keys. Portal records keep the portal ID in a unique `portal_*_id` column. | The API contract uses UUIDs. Imports match records by the portal ID. | API contract |
| Enumerations are text columns with a `CHECK` constraint, not PostgreSQL enum types. | A new value needs only a new constraint, not an `ALTER TYPE`. | Burak |
| The names of unique constraints and indexes have the table name and all columns, for example `uq_study_plans_student_id_week_start`. | Two constraints that start with the same column get different names. Each name tells what it checks. | Review by Metin |
| Chiron stores each grade row, not only the success rate. | The success rate is a query and stays correct after a corrected grade. Answers question 7 of the portal data design. | Burak |
| Each student and each teacher has exactly one administrator. | The mock data and UC-02 use this model. Answers question 2 of the portal data design. | Burak, 16.11.2026 |
| A later import adds a deleted user again as a new account that is not active. Chiron keeps no list of deleted users. | No trace of a deleted user stays (NFR-06). Answers question 5 of the portal data design. | Burak, 16.11.2026 |
| A teacher and a student have separate administrator assignments. Moving a teacher does not move the students. | UC-02 A3 of the Requirements Specification. | Requirements Specification |
| The size limit of a source is 32 MB, defined as 32,000,000 bytes. The old limit was 20 MiB (20,971,520 bytes). | The MEB books are larger than 20 MB. 32,000,000 bytes stays under the Cloud Run request limit of 32 MiB. The contract (`Source.size_bytes`) gives the same limit. A test checks this. | Team decision, 06.12.2026 (rag.md, section 11) |
| The embedding model is `qwen3-embedding-8b` on EVREN with 1024 dimensions. `vector(1024)` does not change. | bge-m3 is too slow on a CPU. EVREN has no bge-m3 (rag.md, section 6). | Team decision, 06.12.2026 (rag.md, section 11) |
| Chiron adds the account fields that the portal does not give: `password_hash`, `activated_at`, `grades_read_at`. | FR-02, FR-11, UC-01 E3. Answers question 6 of the portal data design. | Burak |

## 2. Tables

```mermaid
erDiagram
    subjects ||--o{ courses : ""
    courses ||--|{ units : ""
    units ||--|{ topics : ""
    classes ||--o{ users : "student in"
    users ||--o{ teaching_assignments : "teacher"
    courses ||--o{ teaching_assignments : ""
    classes ||--o{ teaching_assignments : ""
    users ||--o{ student_teachers : "student / teacher"
    users ||--o| teacher_administrators : "teacher / admin"
    users ||--o| student_administrators : "student / admin"
    assessments ||--|{ assessment_topics : ""
    assessment_topics ||--o{ grades : ""
    users ||--o{ grades : "student"
    users ||--o{ sources : "student"
    sources ||--o{ passages : ""
    sources ||--o{ source_toc_entries : ""
    users ||--o{ questions : "student"
    questions ||--o{ question_citations : ""
    passages ||--o{ question_citations : ""
    users ||--o{ summaries : "student"
    users ||--o{ quizzes : "student"
    quizzes ||--|{ quiz_questions : ""
    quiz_questions ||--|{ quiz_options : ""
    quiz_questions ||--o| quiz_answers : ""
    users ||--o{ study_plans : "student"
    study_plans ||--o{ study_plan_items : ""
    study_plan_items ||--|{ study_plan_steps : ""
    users ||--o{ token_usage : "student"
    users ||--o{ jobs : ""
    users ||--o{ refresh_tokens : ""
```

### 2.1 Portal data (FR-07, FR-08, FR-10 to FR-12, FR-27)

| Table | Content | Key rules |
|---|---|---|
| `subjects` | Subjects, for example Kimya | Unique name |
| `classes` | Classes, for example 10-A | Unique `portal_class_id` |
| `users` | All accounts of all roles | Unique `portal_id`. `password_hash` is set only with `activated_at`. Each teacher has a `subject_id`, and only teachers have it. Only students have `class_id`. |
| `courses`, `units`, `topics` | Curriculum | Unique portal IDs. Unique `position` in the parent. |
| `teaching_assignments` | The teacher of a course in a class. A student takes the courses of the class. | Key: course and class |
| `student_teachers` | The teacher of a student in a course. Administrators change it (FR-08). | Key: student and course. One teacher for each course. |
| `teacher_administrators` | The administrator of a teacher | Key: teacher. One administrator. |
| `student_administrators` | The administrator of a student | Key: student. One administrator. |
| `assessments`, `assessment_topics` | Quizzes and exams, with the maximum points of each topic | `max_points > 0` |
| `grades` | Points of a student in a topic of an assessment | The topic must be a topic of the assessment. `points >= 0`. |

### 2.2 Sessions and jobs (FR-01, FR-03, FR-04, FR-40)

| Table | Content | Key rules |
|---|---|---|
| `refresh_tokens` | Hash of each refresh token, its family, its expiry and its revocation time | Unique hash. All tokens of one login have the same `family_id`. Logout sets `revoked_at` for the family. |
| `storage_deletions` | Keys of the files to delete from Cloud Storage | Key: storage key. No link to a user. |
| `jobs` | Background jobs and their status | Status: `waiting`, `running`, `done`, `failed`. `user_id` is null for the weekly planning run. |

### 2.3 Sources and answers (FR-13 to FR-20)

| Table | Content | Key rules |
|---|---|---|
| `sources` | Uploaded files of a student in a course. The file is in Cloud Storage (`storage_key`). | `size_bytes` up to 32,000,000 bytes. Format: `pdf`, `docx`, `pptx`. Status: `processing`, `ready`, `failed`. |
| `passages` | Chunks of a source with page, slide or heading, and the embedding | `vector(1024)` with an HNSW index (cosine distance). `is_short` is true for a passage under the minimum size (footnotes, notes, references). The default is false. |
| `source_toc_entries` | The table of contents of a PDF with more than 50 pages. One row for each entry. | Unique `position` in the source. `level` starts at 1 (1 = unit, 2 = section). `page` is the PDF page index from 1, not the printed page number. |
| `questions` | Question history with the answer | Index on student, course and time for the history page |
| `question_sources`, `question_citations` | The selected sources and the citations of an answer | |

### 2.4 Summaries and quizzes (FR-21 to FR-25)

| Table | Content | Key rules |
|---|---|---|
| `summaries`, `summary_sources` | Summary jobs and the PDF in Cloud Storage | |
| `quizzes`, `quiz_sources` | Quiz jobs, submission time and score | Score from 0 to 100 |
| `quiz_questions`, `quiz_options` | Questions with topic and citation, and their options | One correct option for each question (partial unique index) |
| `quiz_answers` | The option that the student chose | One answer for each question |

A summary does not use passages with `is_short = true`. A normal question searches all passages ([processing and retrieval design](rag.md), section 7).
A question about a specific part and the summary PDF job search only the passages on the pages of the matching table of contents entries (section 7.2). An entry stores only its first page. Section 4, step 5 gives the rule for its last page.

The score of each topic (FR-24) comes from `quiz_answers` with a query. Chiron does not store it again.

### 2.5 Study plans (FR-27 to FR-31)

| Table | Content | Key rules |
|---|---|---|
| `study_plans` | The plan of a student for a week | One plan for each student and week. Status: `ready`, `no_weak_topics`, `no_grades`. `grades_read_at` is the date of the grades. |
| `study_plan_items` | A weak topic with the reason, the success rate, the class average and the hours | Hours from 1 to 4. Reason: `below_threshold` or `below_class_average`. |
| `study_plan_steps` | The steps of a topic | Kind: `review_topic` or `practice_questions` |

The plan keeps the success rate and the class average of the planning run. Later grade changes do not change the plan of the week (FR-30 note).
The planning run copies `users.grades_read_at` to the plan (UC-12 A1). A later login reads the grades again and changes the date of the user, but not the date of the plan.

### 2.6 AI usage (FR-34, FR-35, FR-37)

| Table | Content | Key rules |
|---|---|---|
| `token_usage` | One row for each AI request of a student: purpose, provider, model, tokens, cost | Index on student and time for the dashboards and the monthly limit |

## 3. Deleting data (FR-09, FR-17, NFR-06)

- **A user is deleted.** The database deletes all rows of the user with `ON DELETE CASCADE`: sources, passages, table of contents entries, questions, summaries, quizzes, study plans, grades, token usage, refresh tokens, jobs and assignments. The test `test_deleting_a_user_deletes_the_personal_data` checks this.
- **An administrator is deleted.** The database refuses the deletion while teachers or students are assigned to the administrator (`ON DELETE RESTRICT` on `teacher_administrators.administrator_id` and `student_administrators.administrator_id`). First move the teachers and the students to another administrator. Then each teacher and each student always has one administrator (section 1). The API does not let an administrator delete an administrator account (`deleteUser` in the contract), so only a person who manages the school setup can do this. The test `test_administrator_with_assignments_cannot_be_deleted` checks this.
- **A teacher is deleted.** The students stay. Their `student_teachers` rows are deleted, so they have no teacher in that course. In `teaching_assignments` and `assessments`, the teacher becomes null. The sources, the shares, the quiz assignments, the shared summaries and the study plan notes of the teacher are deleted ([access and privacy design](access-privacy.md), section 7.4).
- **A source is deleted.** Its passages, its table of contents entries, its citations and its links to summaries and quizzes are deleted. A quiz question keeps its text, but its citation becomes null.
- **Files in Cloud Storage.** The database does not delete files. The service that deletes a user or a source writes the keys (`storage_key`, `pdf_storage_key`) to `storage_deletions` in the same transaction. A job of WBS-4.3 deletes the files ([assignments note](assignments.md), section 3). WBS-2.3 and WBS-4.3 must test this.

## 4. Rules that the database does not check

The application must check these rules. The tests of the services must cover them.

| Rule | Requirement | Checked in |
|---|---|---|
| A course has at most 20 sources of a student, and at most 20 sources of a teacher | FR-13, FR-42 | Upload service (WBS-4.3) |
| The user in `student_teachers.teacher_id` is a teacher, and teaches the subject of the course. The same for the other assignment tables and their roles. | FR-07, FR-08 | Assignment service (WBS-2.3) |
| `grades.points` is not more than `max_points` | FR-27 | Portal import (WBS-3.3) |
| A quiz has 5 to 10 questions | FR-22 | Quiz service (WBS-5.4) |
| A student submits a quiz only one time | Contract | Quiz service (WBS-5.5) |
| Only a PDF with more than 50 pages has `source_toc_entries` rows. A DOCX or a PPTX has no rows. | rag.md, section 4 | Processing worker (WBS-4.3) |
| `passages.is_short` is true only for a passage under the minimum size. The minimum size is not decided yet (rag.md, section 12). | rag.md, section 5 | Processing worker (WBS-4.3) |
| `source_toc_entries.page` is not more than the number of pages of the PDF | rag.md, section 4 | Processing worker (WBS-4.3) |

## 5. Local database and tests

1. Start the database: `docker compose -f infra/docker-compose.yml up -d`.
2. Set the URL: `export DATABASE_URL=postgresql+asyncpg://chiron:chiron@localhost:5432/chiron`.
3. Run the migrations: `cd backend && uv run alembic upgrade head`.
4. Run the tests: `uv run pytest`.

The database tests in `tests/backend/db/` create an empty database for each test and drop it after the test. Without `DATABASE_URL`, pytest skips them.
They check that:

- the migration creates all tables and pgvector, and the downgrade removes them,
- the models and the migrations are the same (no autogenerate difference),
- each constraint rejects wrong data, and the error comes from the expected constraint,
- deleting a user deletes the personal data, and deleting a teacher keeps the students.

**For CI (WBS-1.4, Berkay):** add a `pgvector/pgvector:0.8.1-pg17` service container and set `DATABASE_URL`. Otherwise CI skips the database tests.

To change the schema: change `models.py`, run `uv run alembic revision --autogenerate -m "<change>"`, read the generated file and fix it, and add a test.

## 6. Open points

| Point | Proposal in this draft | Decides in |
|---|---|---|
| The `contents` list of the portal data (videos, documents) | Not in the schema. No requirement uses it yet. | WBS-6.1 (study plan steps) |
| When does Chiron read the curriculum? | The schema supports both answers. | Portal data design, question 4 |
| An answer keeps its text after a source is deleted, but its citations to that source are deleted | Keep the answer | Review |
| Where Cloud SQL runs and which pgvector version it has | PostgreSQL 17 | WBS-9.1 (Berkay) |
| An index on `passages (source_id, page)` for the summary search (rag.md, section 7.2) | No index. The index `uq_passages_source_id_position` starts with `source_id`, so the search finds the passages of a source with it. One source has at most 32,000,000 bytes, so the filter on `page` reads few rows. An index makes each passage insert slower in the processing job. | WBS-4.3 (Metin). Check the query plan with `EXPLAIN`. If it is slow, add the index in a new migration. |

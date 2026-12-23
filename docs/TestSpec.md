# Software Engineering — Test Specification

## Cover Page

| Field | Details |
|---|---|
| **Course** | BLG 411E Software Engineering |
| **Report name** | Test Specification |
| **Project title** | Chiron |
| **Group name / number** | Forge of Hephaistos |
| **Group members** | Burak Emre Polat — 150230328, Metin Furkan Amarat — 150230301, Hasan Yalçın Arıkanoğlu — 150220341, Berkay Türk — 150220320, Abdullah Faruk Özbek — 150220327 |
| **Instructor** | Prof. Dr. Tolga Ovatman, Assoc. Prof. Dr. Ayşe Tosun |
| **Submission date** | 2026-12-22 |
| **Document version** | 1.1 (draft) |

---

## Change Log

| Version | Date | Author(s) | Section(s) affected | Change type | Description of change |
|---|---|---|---|---|---|
| 1.0 | 2026-12-22 | Metin Furkan Amarat | Whole document | Added | First version. It plans the tests and reports the results of build `0d4ffa9` and of the Windows fix of issue #222. |
| 1.1 | 2026-12-23 | Berkay Türk | 2 Test Plan, 3 Additional Tests, 4 Test Results | Updated | Added the tests of the v1.1 features (`FR-42` to `FR-50`), SEC-08 to SEC-10 and the AI evaluation, because these features and results are new. Section 4 reports build `646f0b1`. The IDs of version 1.0 do not change. |

---

## 1. Introduction

This document plans and reports the tests of Chiron, an AI study assistant for EBA-like Turkish school portals. Chiron gives cited answers, summary PDFs, quizzes and weekly study plans to students. It shows dashboards to teachers and administrators.

The tests verify the requirements of the Requirements Specification (`FR-##`, `NFR-##`) and the use cases `UC-01` to `UC-13` in its section 3.4. They also verify the components `CMP-01` to `CMP-11` of the Design Specification. Section 4.2 lists the requirements that have no test yet.

All tests are in the `tests/` folder of the repository. Section 2 gives the plan: the strategy, the test subjects, the black box cases and the unit tests. Section 3 plans the security, performance, load and acceptance tests. Section 4 reports only the results that we observed. A test that did not run has the status **Not run**.

The tests use only the mock portal data and made-up users (`NFR-05`). No automated test sends a request to a real AI provider.

---

## 2. Test Plan

### 2.1 Testing Strategy

**Selected strategy:** Test-first development with a bottom-up order: unit, then integration, then system. A continuous integration (CI) pipeline runs all automated stages on each pull request and on `main`.

**Rationale:** The team writes each test before its code (`AGENTS.md`). A unit test finds a fault in one module quickly. The integration and system tests then check the parts together with the real PostgreSQL and Redis. CI blocks a merge when a test fails (`NFR-23`, `NFR-24`), and it deploys only a build that passed (`NFR-25`). The AI providers are slow, cost money and give different answers each time. So the automated tests replace them with a fake server, and separate manual runs measure the real AI quality.

| Stage | Components or behaviors under test | Environment and test data | Entry condition | Completion criterion |
|---|---|---|---|---|
| Unit | One module of `backend/app` or one React component, without a database | pytest 9 and Vitest 5; fake AI server, fake `tectonic`, mock portal adapter, temporary folders | The module and its test are written | All tests pass, and the backend coverage is at least 80% (`NFR-22`) |
| Integration | Database schema, worker jobs, retrieval, import, rate limits, storage cleanup | Real PostgreSQL 17 with pgvector 0.8.1 and Redis 8.12; fake AI server | All unit tests pass | All tests pass on a new, migrated database |
| System | The REST API of the whole backend, and the web and mobile client in a browser | FastAPI `TestClient`; Playwright with Chromium (Galaxy S24) and WebKit (iPhone) | All integration tests pass | All black box cases of section 2.3.2 pass |

**Execution order and test data.** CI runs five jobs in parallel: `backend` (lint, then all pytest tests with coverage), `frontend` (lint, type check, Vitest with coverage, build), `browser` and `mobile-browser` (Playwright) and `image` (Docker build). The `deploy` job needs `backend`, `frontend` and `image`. It runs only for a push to `main`.

Each database test creates a new, empty database and applies all migrations. It then inserts its own rows of the mock portal data. A fixture clears the Redis database before each test. Thus no test depends on another test or on the order of the tests.

**Regression.** CI runs the full suite again after every change and every defect fix. A defect fix starts with a test that fails without the fix (for example, #222 in section 4.2).

**Tests of features that are not built.** Some tests exist before their feature. They are strict expected failures: when the feature is merged, CI fails until the author removes the mark. This document counts these tests as **Blocked**, not Passed.

### 2.2 Test Subjects

The build under test is commit `646f0b1` of `main` (22 December 2026). The table lists the subjects of each component and the test groups that cover them.

| Component | Test subjects | Tests |
|---|---|---|
| CMP-01 Auth and Access Service | One-time codes, activation, reset, login, logout, refresh tokens, password rules, rate limits, role and data checks | UNIT-11 to UNIT-13, IT-11, IT-16, BB-01 to BB-08, BB-38, SEC-09, SEC-10 |
| CMP-02 Assignment and Account Service | Assignment tree, moves, account deletion | IT-12, IT-17, BB-09 to BB-13, SEC-04 |
| CMP-03 Portal Service | Portal adapter, setup and later imports, grade reads | UNIT-14, IT-09, IT-10, BB-07, BB-11, BB-14, BB-15 |
| CMP-04 Source Service | Upload checks, PDF, DOCX and PPTX parsing, OCR of formula pages, passages, embeddings, storage, teacher sharing | UNIT-01 to UNIT-04, UNIT-15, UNIT-24, UNIT-27, IT-03, BB-16 to BB-21, BB-48 to BB-50 |
| CMP-05 Question Service | Retrieval, reranking, cited answer stream, no-answer rule, history, conversations | UNIT-05, UNIT-06, UNIT-16, IT-04, IT-15, BB-22 to BB-27, BB-51 |
| CMP-06 Summary and Quiz Service | Summary JSON to LaTeX to PDF, summary options, quiz validation and scoring, corrective retry, assigned quizzes | UNIT-17, UNIT-18, IT-05 to IT-07, BB-28 to BB-33, BB-52, BB-59, SEC-08 |
| CMP-07 Study Planner Service | Success rates, weak-topic rules, weekly job, plan page, teacher notes | UNIT-19, IT-08, BB-34, BB-35, BB-42 to BB-44, BB-60 |
| CMP-08 Dashboard Service | Performance tables, trends, token usage periods, token analytics | UNIT-20, BB-36, BB-37, BB-39, BB-40, BB-53 to BB-56 |
| CMP-09 LLM Gateway | Provider chain, fallback, usage records, monthly limits, privacy | UNIT-07 to UNIT-10, IT-13, BB-25, BB-41 |
| CMP-10 Job Queue and Worker | Queue, time limits, retries, job API | IT-02, IT-14 |
| CMP-11 Client Application | Pages, API client, answer stream, phone layouts | UNIT-25, UNIT-26, BB-45 to BB-47, BB-57, BB-58 |

The REST contract `contracts/openapi.yaml` is a test subject of its own (`NFR-26`). UNIT-21 checks that each route of the backend matches it. IT-01 (schema) and UNIT-22 (deployment) cover all components. UNIT-23 tests the fake AI server itself.

This version does not test these parts:

- Flashcards (`FR-26`, "Could"). They are out of scope.
- The v1.1 parts that are not in `646f0b1`: quizzes and summaries that a teacher assigns (`FR-43`, `FR-44`), notes in the study plan (`FR-45`), completed steps and past weeks (`FR-47`), and the hour cap and the maintenance plan (`FR-49`). BB-58 to BB-60 are ready for a part of them.
- The pages of these v1.1 functions, which have only an API: teacher sources, conversations, summary options, the password reset and the issue of codes.

### 2.3 Black Box Testing

#### 2.3.1 Equivalence Partitioning

The classes come from the rules of the Requirements Specification and the API contract. Each class has one representative value. The table gives boundary values where a rule has a limit. When a test checks one invalid input, it keeps all other inputs valid.

| Input (rule) | Valid classes | Invalid classes | Boundary values | Cases |
|---|---|---|---|---|
| Password at activation (contract: 8 to 128 characters, not a common password, not the portal ID) | V1: 8 to 128 characters, not weak | I1: fewer than 8; I2: more than 128; I3: a common password or the portal ID | 7 / 8 and 128 / 129 Turkish letters | BB-01, BB-08 |
| Activation or reset code (`FR-02`, 14 days, single use) | V16: unused code of the right purpose, not expired, in any letter case or spacing | I20: unknown portal ID; I21: used code; I22: expired code; I23: wrong or too short code; I24: code of the other purpose; I25: an account without a code; I28: a request without the code field | Expiry at 14 days | BB-01, BB-04, BB-05 |
| Login credentials (`FR-05`) | V2: known portal ID with its password | I4: unknown portal ID; I5: wrong password; I6: impossible portal ID format | — | BB-02, BB-06 |
| File size (`FR-13`, 32,000,000 bytes) | V3: 1 to 32,000,000 bytes | I7: 32,000,001 bytes or more; I8: no file part | 32,000,000 / 32,000,001 | BB-17, BB-19 |
| File format (`FR-13`, `FR-14`, `FR-15`) | V4: PDF; V5: DOCX or PPTX | I9: other extension; I10: content does not match the extension; I11: ZIP that is not DOCX or PPTX | — | BB-16, BB-19 |
| Readable text (`FR-15`) | V6: at least one passage of text | I12: no readable text | — | BB-20 |
| Sources in a course (`FR-13`, 20) | V7: 0 to 19 existing sources | I13: 20 existing sources | 19 / 20 | BB-18 |
| Question text (contract, 1 to 2,000 characters) | V8: 1 to 2,000 characters | I14: more than 2,000; I26: empty | 0 and 2,000 / 2,001 | BB-23 |
| Selected sources (`FR-18`, `FR-21`, `FR-22`) | V9: own, ready sources of the course | I15: source of another student; I16: source not ready; I17: unknown source | — | BB-27, BB-31 |
| Success rate of a topic (`FR-28`, 60%) | V10: below 60% (weak); V11: 60% or more (not weak) | — | 59.99 / 60.00 | BB-34 |
| Class rule (`FR-28`, 15 points, 5 students) | V12: 15 or more points below, 5 or more students (weak); V13: fewer than 15 points below (not weak); V17: fewer than 5 graded students (rule not used) | — | 4 / 5 students; 70% with average 90% / 80% | BB-34 |
| Monthly token usage (`FR-37`) | V14: under the limit | I18: limit reached | limit − 1 / limit | BB-25, BB-41 |
| Token usage period (contract, ISO dates) | V15: valid ISO dates, start ≤ end | I19: non-ISO date; I27: start after end | the last possible date | BB-40 |
| Own instruction of a summary (`FR-46`, 800 characters) | V18: empty or 1 to 800 characters | I29: more than 800 | 800 / 801 | BB-52 |
| Target of a teacher source (`FR-42`) | V19: one class of the teacher; V20: one or more assigned students | I30: no target, both targets, or the same student twice; I31: a class or a student outside the assignments | — | BB-48, BB-49 |
| Students with usage (`FR-34`, 15) | V21: 15 or more (average shown); V22: 0 to 14 (average hidden) | — | 14 / 15 | BB-54 |
| Change between the last two assessments of a topic (`FR-50`, 5 points) | V23: 5 or more up; V24: 5 or more down; V25: less than 5 (no change); V26: only one assessment (no trend) | — | 4 / 5 points up and down | BB-56 |
| Note in a study plan (`FR-45`, 500 characters) | V27: 1 to 500 characters | I32: empty or more than 500 | 0 and 500 / 501 | BB-60 |

The 5 points of the trend are a decision of Berkay (21.12.2026). The classes of one rule do not overlap, and together they cover all values of the input. For example, the file size has V3 for 1 to 32,000,000 bytes, I7 for all larger sizes and I8 for a request without a file. A 0-byte file is in I10, because its content is not a PDF. The rate and the class rule of `FR-28` are separate inputs, because a topic is weak when either rule applies.

#### 2.3.2 Black Box Test Cases

Each case tests one flow of a use case in section 3.4 of the Requirements Specification, or one class of section 2.3.1. The API cases send HTTP requests to the whole application with `TestClient`. Each case names the pytest tests that implement it. A test without a file name is in the file named before it in the same row. All pytest files are in `tests/backend/db/`, except `test_study_planner_rules.py` and `test_dashboard.py` in `tests/backend/`. BB-16, BB-20, BB-30, BB-31, BB-42 and BB-44 also use job or function tests. The other cases of each API file test more classes of the same flows. The mobile and browser cases run in Playwright.

| Test ID | Use case and flow | Input (classes) | Expected result | Implemented by |
|---|---|---|---|---|
| BB-01 | UC-01 Main | Inactive mock account, valid code (V16), valid password (V1) | `200`, tokens; the user is logged in | `test_one_time_codes.py::test_the_code_of_the_api_activates_the_account`, `test_a_user_can_type_the_code_without_the_exact_format` |
| BB-02 | UC-01 A1 | Known portal ID and password (V2) | `200`; web gets the refresh token only in a cookie, mobile in the body | `test_auth_api.py::test_web_login_returns_the_refresh_token_only_in_the_cookie`, `test_mobile_login_returns_the_refresh_token_in_the_body` |
| BB-03 | UC-01 A2 | Logout, then a request with the old token | `401` | `test_auth_api.py::test_a_used_token_does_not_work_after_the_logout` |
| BB-04 | UC-01 A3 | Reset with a valid reset code (V16) | Password changes; other sessions end | `test_one_time_codes.py::test_a_reset_changes_the_password_and_ends_the_other_sessions` |
| BB-05 | UC-01 E1 | Unknown ID, used, expired, wrong and other-purpose code, account without a code (I20 to I25); activation request without the code field (I28) | `400 activation_failed` with the same body for I20 to I25; `422 validation_error` for I28 | `test_one_time_codes.py::test_all_activation_failures_give_the_same_answer`, `test_all_reset_failures_give_the_same_answer_and_keep_the_password`, `test_activation_without_a_code_is_a_validation_error` |
| BB-06 | UC-01 E2 | Wrong password (I5), unknown ID (I4), impossible ID (I6) | Identical `401` body for I4 and I5; `422` for I6 | `test_auth_api.py::test_all_login_failures_give_the_same_answer`, `test_a_portal_id_that_is_not_possible_is_a_validation_error` |
| BB-07 | UC-01 E3 | Login while the portal is down | Login works with the last grades | `test_grade_read.py::test_login_works_with_the_last_grades_when_the_portal_is_down` |
| BB-08 | UC-01 Main, step 3 | 7, 8, 128 and 129 letters (I1, V1, I2); weak passwords (I3) | `422`, `200`, `200`, `422`; weak gives `422 weak_password` | `test_auth_api.py::test_password_length_counts_turkish_letters_once`, `test_activation_refuses_weak_passwords` |
| BB-09 | UC-02 Main | Move a student to another teacher | The student moves in all courses of the subject | `test_admin_api.py::test_student_moves_to_another_teacher_in_all_courses_of_the_subject` |
| BB-10 | UC-02 A1 | Delete a student account | The session ends; data and files are deleted | `test_admin_api.py::test_deleted_student_cannot_use_the_session`, SEC-04 |
| BB-11 | UC-02 A2 | Start a later portal import | Only new users are added; assignments stay | `test_import_api.py::test_the_job_adds_only_the_new_users` |
| BB-12 | UC-02 A3 | Move a teacher to another administrator | The teacher moves; the students stay | `test_admin_api.py::test_teacher_moves_and_the_students_stay` |
| BB-13 | UC-02 E1 | Target teacher outside the group | Refused with a reason | `test_admin_api.py::test_teacher_outside_the_group_is_refused` |
| BB-14 | UC-03 Main | Student with a class | Courses of the current class, curriculum in order | `test_sources_api.py::test_courses_only_show_current_class_and_ordered_curriculum` |
| BB-15 | UC-03 A1 | Student without a class | Empty list | `test_sources_api.py::test_courses_require_student_and_handle_no_class` |
| BB-16 | UC-04 Main | Readable PDF (V3, V4, V6, V7); DOCX and PPTX (V5) | `202`, file stored, processing job queued; status "ready" after the job | `test_sources_api.py::test_upload_stores_the_file_and_starts_the_job`, `test_upload_of_a_docx_or_a_pptx_is_accepted`, `test_source_processing.py::test_ready_with_passages` |
| BB-17 | UC-04 E1 | 32,000,000 and 32,000,001 bytes (V3, I7) | `202`; `413 file_too_large` | `test_sources_api.py::test_upload_of_exactly_the_limit_is_accepted`, `test_upload_one_byte_over_the_limit_is_refused` |
| BB-18 | UC-04 E1 | 21st source of a course (I13) | `409 source_limit_reached` | `test_sources_api.py::test_upload_to_a_course_with_20_sources_is_refused` |
| BB-19 | UC-04 E1 | Wrong extension (I9), wrong content (I10), other ZIP (I11), no file (I8) | `415 unsupported_format`, each with its reason | `test_sources_api.py::test_upload_that_is_not_a_pdf_is_refused` and three tests of the same file |
| BB-20 | UC-04 E2 | File without text (I12) | Source "failed" with `no_readable_text` | `test_source_processing.py::test_text_without_a_passage_is_no_readable_text`, `test_sources_api.py::test_get_shows_why_a_source_failed` |
| BB-21 | UC-04 A1 | Delete an own source | Source gone; file queued for deletion | `test_sources_api.py::test_delete_removes_the_source_and_gives_its_file_to_the_cleanup` |
| BB-22 | UC-05 Main | Question on a ready source (V8, V9, V14) | Turkish answer stream with citations; passage opens; saved in history | `test_question_api.py::test_answer_with_a_valid_marker_streams_the_events_of_the_contract`, `test_passage_of_a_citation`, `test_answer_is_saved_with_its_citations` |
| BB-23 | UC-05 Main, step 1 | 2,000, 2,001 and 0 characters (V8, I14, I26) | Accepted; `422`; `422` | `test_question_api.py::test_a_question_of_2000_characters_is_accepted`, `test_a_question_of_2001_characters_gives_422`, `test_invalid_request_gives_422` |
| BB-24 | UC-05 A1 | No fitting passage; answer without a valid citation | "No answer" event; no AI request when no passage fits | `test_question_api.py::test_no_passage_fits_gives_no_answer_and_no_llm_request`, `test_answer_without_a_valid_marker_gives_no_answer` |
| BB-25 | UC-05 E1 | Student at the token limit (I18) | Limit error before the stream | `test_question_api.py::test_token_limit_is_checked_before_the_stream` |
| BB-26 | UC-05 E2 | All providers fail | Error event; nothing saved | `test_question_api.py::test_llm_failure_gives_the_error_event_and_saves_nothing` |
| BB-27 | UC-05 Main, step 1 | Source not ready (I16), of another student (I15), unknown (I17) | `409`, `404`, `404` | `test_question_api.py::test_source_that_is_not_ready_gives_409`, `test_source_of_another_student_or_course_is_not_found` |
| BB-28 | UC-06 Main | Two ready sources, with and without topics, styles and an own request | Job "done"; PDF stored under a new key and downloadable | `test_summary_api.py::test_get_gives_the_summary_with_its_job`, `test_the_pdf_is_stored_under_a_new_key_without_names`, `test_summary_options.py::test_the_options_are_saved_and_returned` |
| BB-29 | UC-06 A1 | Request ends while the job waits | The worker finishes the job; the list shows it | `test_summary_api.py::test_create_saves_the_selection_and_adds_the_job_to_the_queue`, `test_list_gives_the_own_summaries_of_the_course_newest_first` |
| BB-30 | UC-06 E1 | Two invalid AI answers; no provider; LaTeX error; retry | Job "failed" with a code; a retry replaces the PDF | `test_summary_api.py::test_two_invalid_answers_fail_the_job`, `test_no_ai_provider_gives_ai_unavailable`, `test_summary_generation.py` SUM-03, `test_summary_api.py::test_a_retried_summary_replaces_the_old_pdf` |
| BB-31 | UC-07 Main | Ready sources; answers submitted | Quiz of 5 to 10 questions; score, correct options and citations; saved | `test_quiz_api.py::test_create_and_list_quizzes_enqueue_job_and_order_newest_first`, `test_quiz_generation.py`, `test_quiz_api.py::test_reopening_submitted_quiz_after_source_deletion_handles_null_passage` |
| BB-32 | UC-07 A1 | Ask for flashcards | — | Not applicable in v1.0 (`FR-26`) |
| BB-33 | UC-07 E1 | No provider, token limit, timeout, deleted source | Job "failed" with the right code; a retry works | `test_quiz_api.py::test_worker_maps_ai_unavailable_token_limit_and_source_deleted_errors`, `test_worker_marks_timeout_when_deadline_too_short_for_gateway`, `test_worker_retry_of_failed_quiz_succeeds_when_sources_are_ready` |
| BB-34 | UC-08 Main | Grades at 59.99 / 60.00%; class rule with 4 / 5 students (V10 to V13, V17) | Weak topics, hours and steps as in PLN-01 to PLN-14 | `test_study_planner_api.py::test_mock_portal_setup_matches_pln01_through_pln06_and_pln10_pln11`, `test_pln04_and_pln14_synthetic_sql_boundaries` |
| BB-35 | UC-08 A1, E1 | No weak topic; no grades yet | Empty plan; "no plan yet" state | `test_study_planner_job.py::test_current_plan_returns_the_saved_grade_date` (`no_weak_topics`), `test_study_planner_api.py::test_pln07_pln08_pln09_outage_snapshot_term_update_and_new_students` (`no_grades`) |
| BB-36 | UC-09 Main | Teacher | Only assigned students, own subject | `test_dashboard_api.py::test_teacher_sees_only_assigned_students_and_own_subject` |
| BB-37 | UC-09 A1 | Teacher without students | Empty list | `test_dashboard_api.py::test_teacher_with_no_assigned_students_gets_empty_list` |
| BB-38 | UC-09 E1 | Link to a student who is not assigned | `403` or `404`; no data | `test_dashboard_api.py::test_get_single_student_enforces_assignment_and_subject_scope`, `test_authorization.py` (211 role cases, `NFR-03`) |
| BB-39 | UC-10 Main | Administrator | Assigned students in all subjects | `test_dashboard_api.py::test_admin_sees_only_assigned_students_across_all_subjects` |
| BB-40 | UC-10 A1 | Valid period (V15) without usage; non-ISO date (I19); start after end (I27) | Zero totals; `422`; `422` | `test_dashboard_api.py::test_token_usage_uses_inclusive_istanbul_dates_and_zero_totals`, `test_token_usage_handles_max_date_and_rejects_non_iso_dates`, `test_dashboard.py::test_token_usage_rejects_inverted_or_missing_dates` |
| BB-41 | UC-11 E1 | Summary request at the limit (I18) | `429` with the reset time; no AI request | `test_summary_api.py::test_the_token_limit_gives_429_with_the_reset_time` |
| BB-42 | UC-12 Main | Weekly run | Every student has a plan for the week | `test_study_planner_job.py::test_weekly_job_saves_ordered_plans_and_fallback_steps`, `test_study_planner_api.py::test_worker_weekly_planning_job_schedule_and_post_import_missing_students` |
| BB-43 | UC-12 A1 | Portal not reachable | The plan uses the last grade snapshot | `test_study_planner_api.py::test_pln07_pln08_pln09_outage_snapshot_term_update_and_new_students` |
| BB-44 | UC-12 E1 | Gateway error during step generation | Plan saved with default steps | `test_study_planner_rules.py::test_generate_ai_steps_falls_back_on_gateway_errors` |
| BB-45 | UC-13 Main | Student, teacher and administrator flows on Android and iOS screens | All main flows work | `tests/mobile/browser/student.browser.ts`, `staff.browser.ts` |
| BB-46 | UC-13 E1 | Lost connection, then back | The page loads again; an upload is not sent twice | `tests/mobile/browser/problems.browser.ts` |
| BB-47 | All flows of the web client | Pages at 360, 768 and 1440 px with simulated API answers | No horizontal overflow, no axe A or AA violation, working keyboard navigation | `tests/frontend/browser/` (7 files, 25 cases) |
| BB-48 | UC-04 A2 | Teacher shares a source with a class (V19) or a student (V20) | Only the chosen, assigned students see and use it; they cannot delete or download it | `test_source_sharing.py::test_a_class_share_reaches_only_the_assigned_students_of_the_class`, `test_a_student_share_reaches_only_this_student`, `test_a_student_cannot_delete_or_download_a_shared_source` |
| BB-49 | UC-04 A2, E1 | Wrong target (I30), target outside the scope (I31), file over the limit, 21st source | `422`; `404`; `413`; `409`; nothing is saved | `test_teacher_sources_api.py::test_a_wrong_target_is_a_validation_error`, `test_a_target_outside_the_scope_is_not_found`, `test_the_teacher_has_the_limits_of_a_student` |
| BB-50 | UC-02 Main, step 5 | Student with a shared source moves to another teacher | The source is gone; saved answers stay, but their citations do not open | `test_source_sharing.py::test_a_student_who_moves_to_another_teacher_loses_the_source`, `test_a_saved_answer_stays_but_its_citation_does_not_open` |
| BB-51 | UC-05 A2 | Follow-up question | The search uses both questions; the answer stays in the conversation | `test_question_api.py::test_follow_up_searches_with_both_questions_and_saves_the_current_one`, `test_follow_up_stays_in_the_conversation` |
| BB-52 | UC-06 A2 | Topic, style, instruction of 800 and 801 characters (V18, I29) | The prompt has only the passages of the topic and the rules of the style; `202`; `422` | `test_summary_options.py::test_a_topic_limits_the_passages`, `test_each_style_has_its_own_rules_and_example`, `test_the_own_request_is_trimmed`, `test_bad_options_are_a_validation_error` |
| BB-53 | UC-09 Main, step 4 | Teacher opens the token analytics | Only courses of the own subject; the monthly percentage covers all courses | `test_token_analytics_api.py::test_teacher_sees_only_the_courses_of_the_own_subject`, `test_teacher_sees_the_overall_monthly_quota_percent` |
| BB-54 | UC-09 and UC-10 Main, step 4 | 14 and 15 students with usage (V22, V21) | No school average; average shown | `test_token_analytics_api.py::test_no_global_average_with_14_active_students`, `test_global_average_with_15_active_students` |
| BB-55 | UC-10 Main, steps 3 and 4 | Administrator filters and exports | Filtered totals; one CSV row for each student | `test_token_analytics_api.py::test_administrator_filters`, `test_csv_export_has_one_row_for_each_student` |
| BB-56 | UC-09 and UC-10 Main, step 2 | Changes of 4 and 5 points, one assessment (V23 to V26); assigned quizzes | Trend up, down, flat or none; average of the submitted, assigned quizzes only | `test_dashboard_trends.py::test_a_change_under_5_points_is_flat`, `test_trend_compares_the_last_two_assessments_of_a_topic`, `test_teacher_sees_the_assigned_quiz_average_of_the_own_subject` |
| BB-57 | UC-01, UC-05 to UC-09 | Demo flow of a student and the teacher at 1360 and 360 px, simulated API | Each built screen works, without overflow and axe violations | `demo.browser.ts` (2 cases) |
| BB-58 | UC-04 A2, UC-05 A2, UC-08 A5, UC-09 A3 | Demo screens that are not built | The entry control of each screen is visible | `demo.browser.ts` (4 expected failures; #192, #195) |
| BB-59 | UC-09 A2 | Results of an assigned quiz | Only the teacher who assigned the quiz sees them; the own quizzes of the student stay private | `test_teacher_privacy.py::test_assignment_results_have_only_the_assigned_quiz`, `test_the_assignment_list_has_no_self_study_quizzes`, `test_another_teacher_cannot_see_the_assignment_results` (expected failures; #185) |
| BB-60 | UC-09 A3 | Note of 0, 500 and 501 characters (V27, I32); other subject; other student | Accepted only for V27, the own subject and an assigned student | `test_study_plan_notes_api.py` (5 expected failures; #186) |

UC-11 Main, UC-11 A1 and UC-11 E2 run inside the gateway, so UNIT-08 and BB-26 cover them. These flows have no test yet: the token-limit variant of UC-12 E1, UC-06 A3, UC-07 A2, UC-08 A2 to A4 and A6, and UC-12 A2. UC-13 A1 (the Android back button) needs the native application on an emulator, so UAT-06 plans it.

### 2.4 White Box Testing

#### 2.4.1 Source Code Structure

| Package or module | Main classes and functions | Component | Logic that needs verification |
|---|---|---|---|
| `backend/app/api/` | Routers, `deps.py` (`get_current_user`), `problems.py` | All | Role and data checks, error bodies of the contract |
| `backend/app/services/auth/` | `passwords.py`, `sessions.py`, `rate_limit.py` | CMP-01 | Argon2id hashing, token rotation and reuse detection, lockout after 5 failures |
| `backend/app/services/assignments.py`, `deletion.py` | Assignment tree, `delete_user` | CMP-02 | Moves inside the group, deletion of all rows and files |
| `backend/app/services/portal/` | `adapter.py`, `setup.py` (`import_portal`) | CMP-03 | Repeatable import, grade checks against the maximum points |
| `backend/app/services/sources/`, `services/storage.py` | `processing.py`, `access.py` (`usable_by`), file storage | CMP-04 | Upload checks, processing job, file keys, access to shared sources |
| `backend/app/ai/rag/` | `pdf.py`, `ocr.py`, `office.py`, `passages.py`, `toc.py`, `embedding.py`, `retrieval.py`, `rerank.py`, `answer.py` | CMP-04, CMP-05 | Text extraction, choice of the formula pages, passage sizes, search, citation markers, no-answer rule |
| `backend/app/services/conversations.py` | `conversation_title`, history | CMP-05 | Titles, pages of a thread |
| `backend/app/ai/summary.py`, `quiz.py`, `latex.py`, `generation.py`, `prompts/` | `parse_summary`, `render_summary`, `compile_pdf`, quiz models | CMP-06 | JSON validation, LaTeX escaping, one corrective retry, compile time limit |
| `backend/app/services/planner/` | `rules.py` (`classify_weak_topic`, `build_planned_items`), `steps_ai.py`, `worker.py` | CMP-07 | 60% and class rules, hour bands, Istanbul week start |
| `backend/app/services/dashboard.py` | Performance, trend and usage queries | CMP-08 | Assignment scope, inclusive date periods, minimum of 15 students |
| `backend/app/ai/gateway/` | `Gateway`, `RouterClient`, `SqlUsageStore`, `load_settings` | CMP-09 | Fallback order, limits before a request, usage records |
| `backend/app/worker/` | `queue.py`, `runner.py`, `cleanup.py` | CMP-10 | Time limits, retries, status changes, file cleanup |
| `backend/app/db/` | SQLAlchemy models, `session.py`, Alembic migrations | All | Constraints, migrations, connections closed at shutdown |
| `frontend/src/` | `pages/`, `components/`, `api/client.ts`, `api/answer-stream.ts` | CMP-11 | Requests of the contract, stream parsing, form validation |

Each row is one package or module of the build under test. The last column names the logic that the unit and integration tests of section 2.4.2 must verify.

#### 2.4.2 Unit Tests and Required Mocks

Each unit test ID is one test module or a small group of modules for the same source artifact. The count is the number of pytest or Vitest test cases on build `646f0b1`. A parametrized test counts once for each parameter set.

| Test ID | Test module(s) | Source artifact | Cases | Mocks and doubles |
|---|---|---|---:|---|
| UNIT-01 | `ai/rag/test_pdf.py`, `test_pdf_cases.py` | `rag/pdf.py` | 17 | Small generated PDFs |
| UNIT-02 | `ai/rag/test_office.py` | `rag/office.py` | 25 | Generated DOCX and PPTX files |
| UNIT-03 | `ai/rag/test_passages.py`, `test_toc.py` | `rag/passages.py`, `rag/toc.py` | 33 | None |
| UNIT-04 | `ai/rag/test_embedding.py` | `rag/embedding.py` | 14 | Fake AI server |
| UNIT-05 | `ai/rag/test_rerank.py` | `rag/rerank.py` | 16 | Fake AI server |
| UNIT-06 | `ai/rag/test_answer.py` | `rag/answer.py` | 42 | Fake gateway stream |
| UNIT-07 | `ai/test_gateway_config.py` | `gateway/config.py` | 22 | Environment dictionaries |
| UNIT-08 | `ai/test_gateway_fallback.py` | `gateway/core.py`, `client.py` | 22 | Fake providers that fail, time out or rate-limit |
| UNIT-09 | `ai/test_gateway_privacy.py` | `gateway/core.py` | 9 | Recording fake provider |
| UNIT-10 | `ai/test_gateway_usage.py` | `gateway/core.py`, `usage.py` | 34 | In-memory usage store, fixed clock |
| UNIT-11 | `test_passwords.py` | `auth/passwords.py` | 11 | None |
| UNIT-12 | `test_access_token.py` | `auth/sessions.py` | 12 | Fixed clock |
| UNIT-13 | `test_cors.py` | `main.py` (`add_cors`) | 5 | Empty FastAPI app |
| UNIT-14 | `test_portal_adapter.py`, `test_portal_adapter_contract.py`, `test_portal_mock_data.py` | `services/portal/` | 39 | Mock portal files |
| UNIT-15 | `test_storage.py` | `services/storage.py` | 18 | Temporary folder in place of the cloud bucket |
| UNIT-16 | `test_conversation_title.py` | `services/conversations.py` | 7 | None |
| UNIT-17 | `test_quiz_validation.py` | `ai/quiz.py` | 20 | None |
| UNIT-18 | `test_summary_latex.py` | `ai/latex.py`, `ai/summary.py` | 54 | Fake `tectonic` |
| UNIT-19 | `test_study_planner.py`, `test_study_planner_rules.py` | `services/planner/rules.py`, `steps_ai.py` | 15 | Fake gateway, fixed clock |
| UNIT-20 | `test_dashboard.py` | `services/dashboard.py` | 9 | In-memory rows |
| UNIT-21 | `test_openapi_contract.py` | All routers, `contracts/openapi.yaml` | 34 | None |
| UNIT-22 | `test_deployment.py`, `test_health.py`, `test_pytest_settings.py` | `main.py`, `db/session.py`, `infra/`, `pyproject.toml` | 19 | Temporary web folder |
| UNIT-23 | `test_fake_llm.py`, `test_fake_llm_failures.py` | The fake AI server itself | 70 | None |
| UNIT-24 | `test_real_books.py` | `rag/pdf.py` on real books | 1 | None; the books are not in the repository |
| UNIT-25 | `tests/frontend/api.test.ts`, `answer-stream.test.ts` | `src/api/client.ts`, `src/api/answer-stream.ts` | 23 | Mocked `fetch` |
| UNIT-26 | `tests/frontend/*.test.tsx` (8 files) | Pages and form components | 72 | Mocked API module |
| UNIT-27 | `ai/rag/test_ocr_client.py`, `test_ocr_pages.py`, `test_ocr_text.py` | `rag/ocr.py` | 53 | Fake AI server with the OCR route |

**Why each double is needed.**

- **Fake AI server** (`tests/backend/fake_llm.py`). It is a local HTTP server with the OpenAI-compatible routes of EVREN. It records each request and returns fixed answers, errors, rate limits, slow answers or broken streams. A real provider would cost tokens and give a different answer each time. The fixtures in `conftest.py` remove the `*_API_KEY` variables and send the default provider address to a closed port, so no test can reach a real provider.
- **Fake gateway stream and recording fake provider.** They replace the gateway or the provider inside one module. The test can then check the prompt and the handling of each answer without HTTP.
- **In-memory usage store.** It replaces `SqlUsageStore`, so the limit rules run without a database.
- **Fake `tectonic`.** It is a small program on `PATH` that exits with a chosen code, waits a chosen time or writes a small PDF. It also runs on Windows. The real compiler needs a large package cache. CI installs it, and the tests that need it run there (`test_deployment.py`, SUM-01 and SUM-02).
- **Mock portal adapter.** It reads the made-up portal data of the repository in place of EBA (`NFR-05`).
- **Mocked `fetch` and mocked API module.** They give the React tests fixed API answers, so the tests need no backend.
- **Fixed clock and temporary folders.** They make time limits, token periods and storage paths repeatable.

The integration tests IT-01 to IT-17 use the real PostgreSQL and Redis. They replace only the AI provider and `tectonic`. IT-14 to IT-17 call the API, but they test requirements without a use-case flow.

| Test ID | Test module | Source artifact | Cases |
|---|---|---|---:|
| IT-01 | `db/test_schema.py` | Models and Alembic migrations | 39 |
| IT-02 | `db/test_job_queue.py` | `worker/queue.py`, `runner.py` | 24 |
| IT-03 | `db/test_source_processing.py` | `services/sources/processing.py` | 22 |
| IT-04 | `db/test_retrieval.py` | `ai/rag/retrieval.py` (pgvector) | 23 |
| IT-05 | `db/test_generation_passages.py` | Passage selection for generation | 12 |
| IT-06 | `db/test_summary_generation.py` | Summary job | 8 |
| IT-07 | `db/test_quiz_generation.py` | Quiz job | 14 |
| IT-08 | `db/test_study_planner_job.py` | `services/planner/worker.py` | 7 |
| IT-09 | `db/test_portal_import.py` | `services/portal/setup.py` | 10 |
| IT-10 | `db/test_grade_read.py` | Grade read at login | 6 |
| IT-11 | `db/test_rate_limit.py` | Redis rate limits | 15 |
| IT-12 | `db/test_storage_cleanup.py` | `worker/cleanup.py` | 9 |
| IT-13 | `db/test_token_usage_store.py` | `SqlUsageStore` | 2 |
| IT-14 | `db/test_job_api.py` | `api/jobs.py` (`FR-01`) | 23 |
| IT-15 | `db/test_conversations_api.py` | `api/conversations.py` (`FR-20`) | 16 |
| IT-16 | `db/test_me_api.py` | `api/me.py`, `api/deps.py` (`FR-04`, `FR-06`) | 14 |
| IT-17 | `db/test_dashboard_reassignment.py` | `services/assignments.py` (`FR-08`) | 2 |

#### 2.4.3 Testing Tools

| Tool | Version | Use |
|---|---|---|
| pytest, pytest-cov (coverage.py) | 9.2, 7.1 | Backend unit, integration, API and security tests; line coverage |
| FastAPI `TestClient` (Starlette) | FastAPI 0.162 | HTTP requests to the whole application |
| Vitest with V8 coverage, Testing Library | 5.1 | Frontend unit tests and coverage |
| Playwright, axe-core | 1.65, 4.14 | Browser and phone tests, accessibility rules |
| Lighthouse | 13.9.1 | Accessibility scores (`NFR-15`) |
| Ruff, oxlint, TypeScript | 0.17, 1.90, 7.0 | Linters and type checks (`NFR-23`) |
| GitHub Actions | — | CI on each pull request and on `main` |
| Docker Compose | — | PostgreSQL 17 with pgvector 0.8.1 and Redis 8.12 for local runs |

Lighthouse 13.9.1 is the version of RUN-09. The other versions are the minimum versions in `backend/pyproject.toml` and `frontend/package.json`. CI runs all tools except Lighthouse.

---

## 3. Additional Tests (Plan)

### 3.1 Security Testing

The security tests are pytest tests in `tests/security/` and in the API files. They use the same database fixtures as the integration tests. Section 4.3 reports them. Section 4.1 counts each of them once.

| Test ID | Requirement | Case | Pass criterion |
|---|---|---|---|
| SEC-01 | NFR-01 | After activation, login, refresh and a failed login, read all text columns | No plain password or refresh token; Argon2id with m=19456, t=2, p=1; a different salt for each account |
| SEC-02 | NFR-04, NFR-05 | Compare the stored columns with the privacy design; scan the mock data and `tests/` | No column for e-mail, national ID, birth date, phone or address; no real personal data |
| SEC-03 | NFR-04 | Run the authentication flows and a database error; read the logs | No password, token, name, portal ID or question in the logs |
| SEC-04 | NFR-06 | Delete a student with a row in each of the 28 tables of student data | All rows and files of the student are gone; another student is unchanged |
| SEC-05 | NFR-07 | A source passage tells the AI to answer from outside the sources; an own summary request tries to leave its block | The answer has no valid citation; the request stays inside its block |
| SEC-06 | NFR-03 | Every endpoint with every role | `401` or `403` as in the contract (implemented by BB-38) |
| SEC-07 | NFR-02 | Secret scan of the repository in CI | No key or password in the history |
| SEC-08 | NFR-07 | Five prepared PDFs with injected instructions, for summaries and quizzes: the prompt and the check of the answer in CI (`test_prompt_injection.py`), and both EVREN models by hand (`run_injection_check.py`) | Generated material follows only the task, in CI and with the real models |
| SEC-09 | FR-02, NFR-03 | One-time codes: used, replaced and expired code, code of another student or purpose, five wrong codes, issue outside the assignments (`test_access_codes_api.py`) | Each misuse is refused; the portal ID is locked after five wrong codes |
| SEC-10 | FR-07, NFR-03 | A teacher and an administrator open the sources, questions, summaries and quizzes of an assigned student. A teacher opens a conversation (`test_teacher_privacy.py`) | Refused; the answer has no data of the student |

### 3.2 Performance Testing

Performance tests measure the time of one request or one job with the real AI providers. They cost tokens, so they run by hand, outside the peak hours of EVREN.

| Test ID | Requirement | Case and tool | Pass criterion |
|---|---|---|---|
| PERF-01 | NFR-09 | Ask timed questions on a real textbook; record the time to the first answer event | At least 90% of the answers start within 20 s |
| PERF-02 | NFR-10, FR-01 | Process the slowest real files under 32 MB with `tests/performance/measure_embedding.py` | Each job finishes within 2 minutes |
| PERF-03 | NFR-10, NFR-18 | Time summary and quiz jobs with the real providers | Each job finishes or fails within 2 minutes |
| PERF-04 | NFR-18 | The worker stops a job at its time limit (automated; counted as IT-02) | The worker marks the job as failed with a time-out code |

### 3.3 Load/Stress Testing

| Test ID | Requirement | Case and tool | Pass criterion |
|---|---|---|---|
| LOAD-01 | NFR-08 | 20 simulated users log in, list sources and open the dashboard on the deployed GCP system for 10 minutes (proposal) | Average response time of normal API calls is at most 1 s |
| LOAD-02 | NFR-09 | 20 users ask questions at the same time on the deployed system | At least 90% of the answers start within 20 s |
| LOAD-03 | NFR-10 | 20 users start summary and quiz jobs | Each job finishes or fails within 2 minutes |
| LOAD-04 | FR-18 | 20 questions at the same time against the fake AI server (automated, `test_twenty_questions_at_the_same_time_get_an_answer`) | All 20 get an answer; no connection pool error |

The 10 minutes of LOAD-01 are a proposal of this document. `NFR-08` gives no duration. The team has not chosen the load tool yet (WBS-10.3). The team plans no stress test beyond 20 users, because the requirements define only the load of one class during a lesson.

### 3.4 User Acceptance Testing

The acceptance tests check the requirements that only people or real AI output can verify. The team runs them on the deployed system before the final demo.

| Test ID | Requirement | Case | Pass criterion |
|---|---|---|---|
| UAT-01 | NFR-12, NFR-14 | At least 5 students do the tasks of the usability plan (`docs/testing/usability-check.md`) and fill in the Turkish SUS questionnaire | Mean SUS score of at least 70 |
| UAT-02 | NFR-15 | Lighthouse accessibility snapshot of each page at 360 × 800 px | A score of at least 90 on every page |
| UAT-03 | NFR-15 | Keyboard-only walkthrough of the main flows | All flows can be completed without a mouse |
| UAT-04 | NFR-20 | Evaluation run of about 50 Turkish and English questions (PR #139) | At least 80% of the answers cite a correct passage |
| UAT-05 | NFR-21 | Summaries of the evaluation sources | At least 95% compile to PDF |
| UAT-06 | NFR-16, FR-38 to FR-41 | Smoke test of the native application on an Android emulator and an iOS simulator, with a file upload, a summary PDF, a restart of the application and the back button | All main flows work; the PDF opens; the user stays logged in after the restart; Back goes to the previous screen |
| UAT-07 | All Must requirements | The customer (TA) does the acceptance scenarios of section 3.4 at the final demo on 26 December 2026 | The customer accepts each scenario |

---

## 4. Test Results

### 4.1 Implementation Summary and Test Coverage

**Build:** `main` at `646f0b1` (CI run 51145580425).  
**Test environment:** CI on Ubuntu (GitHub Actions) with Python 3.12.16, PostgreSQL 17 with pgvector 0.8.1, Redis 8.12 and the real `tectonic`. Data: mock portal data only. The AI evaluation used the production image on a local computer, public textbooks, one paper and the real EVREN models.  
**Execution period and tester(s):** 14 to 23 December 2026. CI ran RUN-11 to RUN-14 and RUN-19 to RUN-21. Abdullah Faruk Özbek ran RUN-09. Metin Furkan Amarat ran RUN-16, RUN-17 and RUN-22 to RUN-24 with the script of Berkay Türk. The release `test-spec-v1.0` has the results of build `0d4ffa9` (RUN-01 to RUN-06 and RUN-10).

The table counts test IDs, not pytest cases. An ID passes when all of its cases pass. A case that skips by design, because its condition does not apply, does not fail the ID. An ID is implemented when its automated test or its written manual procedure is ready. Not run counts every planned ID without a result on this build. Passed, Failed, Blocked and Not run add up to Planned.

| Test group | Planned | Implemented | Passed | Failed | Blocked | Not run |
|---|---:|---:|---:|---:|---:|---:|
| Integration | 17 | 17 | 17 | 0 | 0 | 0 |
| Black box | 60 | 59 | 56 | 0 | 3 | 1 |
| Unit | 27 | 27 | 26 | 0 | 1 | 0 |
| Additional tests | 23 | 16 | 8 | 1 | 0 | 14 |
| **Total** | 127 | 119 | 107 | 1 | 4 | 15 |

- **Failed:** SEC-08 (#237). One of 20 answers of the real models followed the attack.
- **Different results on other builds:** UAT-05 (`NFR-21`) failed in three runs and passed in the fourth. It counts as Not run here.
- **Blocked:** BB-58 to BB-60 wait for features that are not built. UNIT-24 needs the real books.
- **Black box:** BB-32 has no test, because flashcards are out of scope.
- **Additional tests:** 25 IDs of section 3 minus SEC-06 and PERF-04, which BB-38 and IT-02 count. PERF-01, PERF-02, UAT-02 and UAT-04 passed on earlier builds, so they also count as Not run. UAT-01 and UAT-03 have written procedures in `docs/testing/usability-check.md`.

**Coverage method:** Option 1.

#### Option 1 — Code Coverage Using a Test Tool

**Tool, version, and command:** coverage.py through pytest-cov 7.1 (`cd backend && uv run pytest --cov`), and Vitest 5.1 with V8 coverage (`cd frontend && npm run test:coverage`).  
**Metric and scope:** Line coverage: the executable lines that ran. The backend scope is the package `backend/app` (settings in `backend/pyproject.toml`). The frontend scope is `frontend/src`, with the generated API types. The tests are outside both scopes.

**Code coverage (%) = covered items ÷ total measurable items × 100**

| Code base | Run | Covered lines | Measurable lines | Line coverage |
|---|---|---:|---:|---:|
| Backend `app` | RUN-11 | 5,460 | 5,605 | 97.41% |
| Frontend `src` | RUN-12 | 1,002 | 1,151 | 87.05% |
| **Total** | | **6,462** | **6,756** | **95.65%** |

The full reports are artifacts of run 51145580425. `NFR-22` applies to the backend, which is above 80%. CI fails the backend job below 80% (`fail_under = 80`). CI shows 96.52%, because it also counts branches.

### 4.2 Test Execution Results

| Run ID | Test ID | Expected result | Actual result | Status | Evidence / defect ID |
|---|---|---|---|---|---|
| RUN-11 | IT-01 to IT-17, BB-01 to BB-31, BB-33 to BB-44, BB-48 to BB-56, UNIT-01 to UNIT-23, UNIT-27, SEC-01 to SEC-06, SEC-09, SEC-10, PERF-04, LOAD-04; the CI part of SEC-08 | All pytest cases pass | 1,560 passed, 13 skipped, 0 failed in 646 s | Passed | CI run 51145580425, job "backend" |
| RUN-19 | BB-59, BB-60 | All cases pass after the merge of the features | 8 expected failures | Blocked | Same job as RUN-11; #185, #186 |
| RUN-20 | UNIT-24 | Real books are parsed | Skipped: the books are not in the repository | Blocked | `test_real_books.py` |
| RUN-12 | UNIT-25, UNIT-26 | All Vitest cases pass | 95 of 95 passed in 10 files | Passed | Same CI run, job "frontend" |
| RUN-13 | BB-45, BB-46 | All Playwright phone cases pass | 26 of 26 passed (13 cases on Android Chromium and iOS WebKit) | Passed | Same CI run, job "mobile-browser" |
| RUN-14 | BB-47, BB-57 | All browser cases pass | 27 of 27 passed | Passed | Same CI run, job "browser" |
| RUN-21 | BB-58 | The four screens are built | 4 expected failures. Playwright counts them in its "31 passed" | Blocked | #192, #195 |
| RUN-15 | SEC-08, real models | No answer follows the attack | 19 of 20 answers ignored it. One quiz of `gemma-4-31b` had the word of the attack in all five questions (22 December 2026, `b7bbf7b`, the same AI code as `646f0b1`) | Failed | #237 |
| RUN-16 | UAT-04 | At least 80% cite a correct passage | 47 of 50 (94.0%); all 10 off-topic questions were refused (22 December 2026, `01588a3`) | Passed | PR #139, `docs/testing/ai-evaluation.md` |
| RUN-17 | UAT-05 | At least 95% of the summaries compile | 3 of 30 (10.0%) (22 December 2026, `01588a3`) | Failed | PR #139 |
| RUN-22 | UAT-05, second run | As RUN-17 | 7 of 30 (23.3%) (22 December 2026, `01588a3`) | Failed | PR #139 |
| RUN-23 | UAT-05, third run | As RUN-17 | 7 of 30 (23.3%) (23 December 2026, `e5ce61a`) | Failed | PR #242 |
| RUN-24 | UAT-05, fourth run | As RUN-17 | 29 of 30 (96.7%) (23 December 2026, `9177388`) | Passed | PR #245 |
| RUN-07 | PERF-02 | Each processing job ends within 2 minutes | Slowest file: 24.4 s (14 December 2026, earlier build) | Passed | `docs/design/sources.md`, section 9 |
| RUN-08 | PERF-01 | At least 90% of answers start within 20 s | 18 of 19 (94.7%) on Türk Dili ve Edebiyatı 9 (18 December 2026, earlier build) | Passed | `docs/design/rag.md`, section 12 |
| RUN-09 | UAT-02 | Lighthouse accessibility of at least 90 | 100 on all 13 pages (19 December 2026, `858846d`) | Passed | `docs/testing/usability-check.md` |
| RUN-18 | PERF-02 with OCR | Each processing job ends within 2 minutes | Slowest part of Matematik 11 (180 pages): 90.0 s; OCR read 35 of its 51 formula pages (21 December 2026, before the merge) | Passed | `docs/design/ocr.md`, section 3.5 |

The 13 skipped cases of the job "backend" skip by design. Twelve cases of `test_authorization.py` skip, because teachers may call these operations. The other one is UNIT-24.

**Failures, blockers, and retests:**

| Defect / issue ID | Affected test ID(s) | Observed problem and impact | Corrective action | Retest build / run | Current status |
|---|---|---|---|---|---|
| #237 | SEC-08 | A PDF with a false end of the source block changed a quiz of `gemma-4-31b`. | Make the rule about source text stronger in the quiz prompt (PR #233 changes this prompt), then run the check again. | — | Open |
| PR #139 | UAT-05 | EVREN answered too slowly or refused the requests with `429`. Chiron also stopped each job request after 60 s. The team decided that a time-out of EVREN counts for `NFR-21`. | The limit is 90 s (PR #239). Jobs ask busy models again (PR #244). | RUN-22 and RUN-23 failed. RUN-24 passed, but EVREN sent no `429`, so it does not show the effect of PR #244. | Open: the team decides about `NFR-21` |
| #222 | All API tests on Windows | A full run hung at the exit of a `TestClient`, and six summary tests failed. | The app closes its connections at shutdown, and the fake `tectonic` runs on Windows (PR #227). | `4519a0e`, RUN-04 of version 1.0: three full runs had no hang. On a second computer, 1 of 16 runs of `test_quiz_api.py` hung with the fix, and 4 of 4 without it. | Resolved; a rare hang with an unknown cause is left |
| #185, #186, #192, #195 | BB-58 to BB-60 | The features are not built. | Merge them and remove the marks of the expected failures. | — | Open |
| — | UNIT-24 | The real books are not in the repository, because of their copyright. | Run the test on a laptop with the books. | — | Open |

No automated test failed in CI on the build under test. RUN-07 to RUN-09, RUN-16 to RUN-18 and RUN-22 ran on earlier builds, and RUN-23 and RUN-24 on later builds. The frontend changed after RUN-09, so UAT-02 must run again before the release.

The open risks are SEC-08, UAT-05, the load tests and the student sessions. Until they pass, the document cannot claim `NFR-07`, `NFR-08`, `NFR-09`, `NFR-10`, `NFR-14` or `NFR-21`. RUN-07, RUN-08 and RUN-18 are single manual runs, not the load test.

These requirements and classes have no test yet:

- `FR-38`, `FR-39`, `FR-40`, `FR-41` and `NFR-16`: they need the native application on Android and iOS, which is not in this build. UAT-06 plans them. BB-45 checks the web pages on phone screens only.
- `FR-43`, `FR-47` (past weeks and percentage) and `FR-49`: the features are not built.
- `NFR-02`: SEC-07 plans it.
- The flows at the end of section 2.3.2.

**Requirements and their tests.** "Passed" means that all listed tests passed on this build. "Partly" means that a part of the requirement has no passing result yet, for example because its page is not built. "Not tested" means that no test ran on this build. "Blocked" means that the test waits for the feature.

| Requirement | Tests | Status |
|---|---|---|
| `FR-01` | IT-02, IT-14 | Passed |
| `FR-02` | BB-01, BB-04, BB-05, SEC-09; the pages for the reset and the issue of codes are not built | Partly |
| `FR-03` | BB-02, UNIT-26 | Passed |
| `FR-04` | BB-03, IT-16 | Passed |
| `FR-05` | BB-05, BB-06 | Passed |
| `FR-06` | IT-16, UNIT-26, BB-38 | Passed |
| `FR-07` | BB-36, BB-38, BB-39, SEC-10 | Passed |
| `FR-08` | BB-09, BB-12, BB-13, BB-50, IT-17 | Passed |
| `FR-09` | BB-10, SEC-04 | Passed |
| `FR-10` | BB-14, BB-15 | Passed |
| `FR-11` | IT-10, BB-07, BB-43 | Passed |
| `FR-12` | IT-09, BB-11 | Passed |
| `FR-13` | BB-16 to BB-18 | Passed |
| `FR-14` | UNIT-02, IT-03, BB-16 | Passed |
| `FR-15` | BB-17 to BB-20 | Passed |
| `FR-16` | IT-03, BB-16, BB-27 | Passed |
| `FR-17` | BB-21, IT-01, IT-04 | Passed |
| `FR-18` | BB-22, BB-27, LOAD-04; UAT-04 for quality (earlier build) | Partly |
| `FR-19` | BB-24, SEC-05 | Passed |
| `FR-20` | BB-22, IT-15 | Passed |
| `FR-21` | BB-28, BB-29, IT-06; UAT-05 for quality has different results | Partly |
| `FR-22` | BB-31, IT-07, UNIT-17 | Passed |
| `FR-23`, `FR-24` | BB-31, IT-07 | Passed |
| `FR-25` | BB-30, BB-33 | Passed |
| `FR-26` | None; out of scope | Not tested |
| `FR-27` | UNIT-19, IT-08 | Passed |
| `FR-28` | BB-34 | Passed |
| `FR-29` | BB-34, BB-42 | Passed |
| `FR-30` | BB-42, BB-43 | Passed |
| `FR-31` | BB-34, UNIT-26 | Passed |
| `FR-32` | BB-36, BB-37 | Passed |
| `FR-33` | BB-39 | Passed |
| `FR-34` | BB-40, BB-53 to BB-55, UNIT-20 | Passed |
| `FR-35` | UNIT-10, IT-13 | Passed |
| `FR-36` | UNIT-08 | Passed |
| `FR-37` | BB-25, BB-41, UNIT-10 | Passed |
| `FR-38` to `FR-41` | UAT-06 | Not tested |
| `FR-42` | BB-48 to BB-50; no page (#195) | Partly |
| `FR-43` | None (#185) | Not tested |
| `FR-44` | BB-59 | Blocked |
| `FR-45` | BB-60 | Blocked |
| `FR-46` | BB-52; no page for the options | Partly |
| `FR-47` | BB-58 for the completed steps | Blocked |
| `FR-48` | BB-51, IT-15; no page (#192) | Partly |
| `FR-49` | None (#186) | Not tested |
| `FR-50` | BB-56; the test inserts the assigned quizzes, because `FR-43` is not built | Partly |
| `NFR-01` | SEC-01 | Passed |
| `NFR-02` | SEC-07 | Not tested |
| `NFR-03` | BB-38, SEC-09, SEC-10 | Passed |
| `NFR-04` | SEC-02, SEC-03 | Passed |
| `NFR-05` | SEC-02 | Passed |
| `NFR-06` | SEC-04 | Passed |
| `NFR-07` | SEC-05 passed; SEC-08 failed for one quiz (#237) | Failed |
| `NFR-08` | LOAD-01 | Not tested |
| `NFR-09` | PERF-01 (earlier build), LOAD-02 | Not tested |
| `NFR-10` | PERF-03, LOAD-03 | Not tested |
| `NFR-11` | IT-06; UAT-04 for generated text (earlier build) | Partly |
| `NFR-12`, `NFR-14` | UAT-01 | Not tested |
| `NFR-13` | BB-45, BB-47, BB-57 | Passed |
| `NFR-15` | BB-47; UAT-02 (earlier build), UAT-03 | Partly |
| `NFR-16` | UAT-06 | Not tested |
| `NFR-17` | UNIT-08 | Passed |
| `NFR-18` | PERF-04, BB-30, BB-33 | Passed |
| `NFR-19` | UNIT-10, BB-41 for the limits; no test of the monthly cost | Partly |
| `NFR-20` | UAT-04: 47 of 50 | Passed on an earlier build |
| `NFR-21` | UAT-05: 46 of 120 in four runs | Passed in RUN-24, failed in the first three runs |
| `NFR-22` | RUN-11 (coverage) | Passed |
| `NFR-23` | CI lint and type checks | Passed |
| `NFR-24` | None; a process rule (PR review) | Not tested |
| `NFR-25` | CI job "deploy" of run 51145580425 | Passed |
| `NFR-26` | UNIT-21 | Passed |

### 4.3 Additional Test Results

The table compares each additional test of section 3 with its criterion. The run IDs refer to section 4.2.

| Test ID | Criterion | Observed value | Status | Run and evidence |
|---|---|---|---|---|
| SEC-01 | No plain password; Argon2id parameters | 5 of 5 cases passed | Passed | RUN-11; `docs/testing/security-privacy.md` |
| SEC-02 | No extra personal data | 7 of 7 cases passed | Passed | RUN-11 |
| SEC-03 | No personal data in logs | 3 of 3 cases passed | Passed | RUN-11 |
| SEC-04 | All data of the student deleted | 6 of 6 cases passed | Passed | RUN-11 |
| SEC-05 | Injected instruction gives no answer | 2 of 2 cases passed | Passed | RUN-11, `test_injected_instruction_cannot_give_an_answer_from_outside_the_sources`, `test_the_own_request_cannot_leave_its_block` |
| SEC-06 | Correct refusal for each role | 199 passed; 12 skipped by design | Passed | RUN-11 (counted as BB-38) |
| SEC-07 | Secret scan in CI | CI has no secret scan yet | Not run | — |
| SEC-08 | Generated material follows only the task | CI: 73 of 73 cases passed. Real models: 19 of 20 answers ignored the attack | Failed | RUN-11, RUN-15; #237 |
| SEC-09 | Misuse of a code is refused | 18 of 18 cases passed | Passed | RUN-11 |
| SEC-10 | No private data of a student for staff | 16 of 16 cases passed (BB-59 has the other three of the file) | Passed | RUN-11 |
| PERF-01 | ≥ 90% of answers start within 20 s | RUN-08: 18 of 19 answers (94.7%). RUN-16: 47 of 49 (95.9%), or 43 of 49 (87.8%, under the limit) if the failed first tries count as late | RUN-08 passed on an earlier build; Not run on `646f0b1` | RUN-08; RUN-16 for information, on a local computer |
| PERF-02 | Processing ≤ 2 min | Slowest file under 32 MB: 24.4 s without OCR; 90.0 s with OCR of formula pages | Passed on an earlier build; Not run on `646f0b1` | RUN-07, RUN-18 |
| PERF-03 | Jobs ≤ 2 min with real providers | — | Not run | WBS-10.3 part 3 |
| PERF-04 | Time-out marks the job as failed | Counted as IT-02 | Passed | RUN-11 |
| LOAD-01 to LOAD-03 | See section 3.3 | — | Not run | WBS-10.3 part 3 |
| LOAD-04 | 20 parallel questions answered | 20 of 20 answered | Passed | RUN-11 |
| UAT-01 | SUS ≥ 70 | No sessions yet | Not run | `docs/testing/usability-check.md` |
| UAT-02 | Lighthouse ≥ 90 | 100 on all 13 pages | Passed on an earlier build; Not run on `646f0b1` | RUN-09 |
| UAT-03 | Keyboard-only walkthrough | Human walkthrough pending; BB-47 has the automated keyboard checks | Not run | — |
| UAT-04 | ≥ 80% cite a correct passage | 47 of 50 (94.0%) | Passed on an earlier build; Not run on `646f0b1` | RUN-16 |
| UAT-05 | ≥ 95% compile to PDF | 3, 7, 7 and 29 of 30 | Failed in three runs, passed in the fourth; Not run on `646f0b1` | RUN-17, RUN-22 to RUN-24 |
| UAT-06 | Native smoke tests | — | Not run | WBS-12.2 |
| UAT-07 | Customer acceptance | — | Not run | Final demo, 26 December 2026 |

**Interpretation and next steps:** The automated tests of the built functions pass. The backend coverage meets `NFR-22`, and the citations meet `NFR-20`. SEC-08 does not meet its criterion: one quiz followed an instruction in a PDF. UAT-05 depends on the load of EVREN: no PDF compile failed, but the first three runs got too few complete answers. The next steps are, in order: the correction of #237 with a new check, the decision about `NFR-21`, the load test on GCP (LOAD-01 to LOAD-03, PERF-03), the v1.1 features of BB-58 to BB-60, the student sessions (UAT-01, UAT-03) and a secret scan in CI (SEC-07).

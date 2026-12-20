# Software Engineering — Design Specification

## Cover Page

| Field | Details |
|---|---|
| **Course** | BLG 411E Software Engineering |
| **Report name** | Design Specification |
| **Project title** | Chiron |
| **Group name / number** | Forge of Hephaistos |
| **Group members** | Burak Emre Polat — 150230328, Metin Furkan Amarat — 150230301, Hasan Yalçın Arıkanoğlu — 150220341, Berkay Türk — 150220320, Abdullah Faruk Özbek — 150220327 |
| **Instructor** | Prof. Dr. Tolga Ovatman, Assoc. Prof. Dr. Ayşe Tosun |
| **Submission date** | 2026-12-20 |
| **Document version** | 1.1 |

---

## Change Log

| Version | Date | Author(s) | Section(s) affected | Change type | Description of change |
|---|---|---|---|---|---|
| 1.0 | 2026-12-20 | Burak Emre Polat, Metin Furkan Amarat | Whole document | Added | First version. |
| 1.1 | 2026-12-20 | Burak Emre Polat, Metin Furkan Amarat | 1, 2.1, 2.2, 3.1, 3.2, 3.3 | Updated | Added one-time codes (CMP-01), `dots-ocr` and teacher source sharing (CMP-04), conversations (CMP-05), scoped summaries and teacher assignments (CMP-06), planner v2 and teacher notes (CMP-07), trends and token analytics (CMP-08), teacher billing (CMP-09) and the `docs/DESIGN.md` workspace (CMP-11). |

---

## 1. Introduction

Chiron is an AI study assistant for EBA-like Turkish school portals. Students get cited answers, summary PDFs, quizzes and weekly study plans from their sources. Teachers share sources, assign quizzes and summaries, add notes to weekly plans, and follow student results and AI usage. Administrators manage accounts, assignments, performance and course-level AI token analytics.

This document tells how we build the requirements of the Requirements Analysis. Section 2 gives the architecture and the components. Section 3 gives the classes, the sequence of each use case and the data flows. All requirement, use case, task and deliverable IDs stay the same. The component IDs (`CMP-##`) are new.

The design notes in `docs/design/` have more detail. This document names the note for each topic.

We use three status words:

- **Built:** the code and its tests are in `main`.
- **Designed:** a design note exists in `main` or in a PR, but the code is not complete in `main`.
- **Planned:** there is no design note yet.

---

## 2. System Architecture

### 2.1 System Architecture Diagram

```mermaid
flowchart TB
    USR["Student, teacher, administrator"]
    subgraph System["Chiron"]
        APP["Client application<br/>web, Android, iOS"]
        API["API process<br/>FastAPI"]
        RED[("Redis")]
        WRK["Worker process"]
        DB[("PostgreSQL<br/>with pgvector")]
        FIL[("Cloud Storage")]
    end
    POR["School portal<br/>mock EBA data"]
    AI["AI provider<br/>EVREN"]
    USR -->|"uses"| APP
    APP <-->|"REST, answer stream"| API
    API -->|"job IDs, login attempts"| RED
    RED -->|"job IDs"| WRK
    API <-->|"SQL"| DB
    WRK <-->|"SQL"| DB
    API <-->|"files"| FIL
    WRK <-->|"files"| FIL
    POR -->|"grades at login"| API
    POR -->|"accounts, curriculum, grades"| WRK
    API <-->|"questions, answers"| AI
    WRK <-->|"prompts, texts, vectors"| AI
```

#### Internal Components

| Part | Technology | Responsibility |
|---|---|---|
| Client application | React, TypeScript, Vite; Capacitor for Android and iOS | Turkish pages for the three roles. One code base for web and mobile. |
| API process | Python, FastAPI | All endpoints. Checks the token, the role and the data access on every call. Streams the answers. |
| Worker process | Same code base as the API | Long tasks: source processing, summaries, quizzes, imports and weekly plans. |
| PostgreSQL | PostgreSQL 17 with pgvector | All data, also the passage vectors. It is the only source of truth. |
| Redis | Redis 8 | IDs of waiting jobs and counters of login attempts. A loss of this data does not lose user data. |
| Cloud Storage | Google Cloud Storage | Uploaded files and summary PDFs. |

#### External Components

| Part | Data to Chiron | Data from Chiron | Limits |
|---|---|---|---|
| School portal (UT-04) | Accounts, assignments, curriculum, grades | None. Chiron only reads. | We use a mock adapter with made-up data (NFR-05). A real adapter can replace it. |
| EVREN (UT-05) | Answers, vectors, token counts | Prompts with passages, questions, texts to embed. Chiron adds no name, portal ID or user ID. | 25 million tokens for each day, for all models together, also embeddings and the reranker. The user agreement allows model training with the data, so we send no real student data. |

**System architecture notes:**

The client communicates only with the API via REST/JSON and SSE streaming for answers. Long tasks are stored as PostgreSQL jobs with job IDs queued in Redis; the worker runs jobs asynchronously so AI work never blocks the API (FR-01). Both processes access PostgreSQL, Cloud Storage and EVREN directly (API handles questions and login grade reads; worker handles uploads, summaries, quizzes, imports and weekly plans).

All components run on Google Cloud in `europe-west1` (Belgium; see `design/deployment.md`):
- **Client:** Served by the API service (same origin for refresh cookies); mobile apps wrap the same pages in Capacitor.
- **API:** Cloud Run (1 vCPU, 1 GiB, max 20 concurrent requests, 0–2 instances, max 6 DB connections).
- **Worker:** Cloud Run worker pool (1 instance, 2 GiB, 5 concurrent jobs, max 6 DB connections).
- **Data:** Cloud SQL PostgreSQL 17 (`db-g1-small`, pgvector 0.8.5), private Memorystore for Valkey (Redis 8), private Cloud Storage bucket.
- **Deploy:** Single Docker image; GitHub Actions runs migrations then deploys API and worker after checks pass (NFR-25). Real student data requires a KVKK review for Belgium storage.

**Architectural decisions:** Layered client-server (`app/api` → `app/services`, `app/ai` → `app/db`).

| Decision | Alternative | Reason | Requirements |
|---|---|---|---|
| One backend code base with two processes | Microservices | A team of five can build and test one code base. The worker can still grow alone. | FR-01, NFR-18 |
| REST API with a written contract first (OpenAPI) | Endpoints first, contract later | The web and the mobile application use one contract. Tests compare the code with it. | NFR-26 |
| PostgreSQL with pgvector | A separate vector database | One transaction deletes a source and its vectors. There is one system less to run. | FR-17, NFR-06 |
| Redis has only job IDs, PostgreSQL has the jobs | Jobs only in Redis | A Redis failure does not lose a job. The worker finds waiting jobs again. | FR-01, NFR-18 |
| Own sessions: JWT for 15 minutes, rotated refresh token, and one-time activation/reset codes | External identity service | Users activate an account or reset a password with a portal ID and a 14-day one-time code issued by a teacher or administrator (or setup import for initial administrators). No e-mail or phone number is stored (NFR-04). | FR-02 to FR-04, NFR-01 |
| All prompts go through one gateway | Each service calls the provider | Fallback, token records and limits are in one place. | FR-35 to FR-37, NFR-17 |
| Capacitor for the mobile applications | Native applications | The mobile applications use the pages of the web application. | FR-38, NFR-16 |

**Token limits (19.12.2026):** 5,000,000 tokens/month and 700,000 tokens/day per student, resetting at 03:00 TR time (EVREN quota reset). Thirty students use at most 21M/day (84% of EVREN's 25M daily quota), leaving margin for embeddings, development and weekly plans (`design/gateway.md` §5.3).

**Known limits:** Access tokens stay valid up to 15 minutes after logout. Both LLM models run on EVREN (an EVREN outage pauses AI features only). The secondary model can exceed NFR-09's 20-second start target; large multi-page PDF jobs require tuning `JOB_REQUEST_TIMEOUT` (75–85s inside the 120s limit) and passage budgets.

### 2.2 Component (Package) Diagram

```mermaid
flowchart TB
    APP["CMP-11<br/>Client Application"]
    ENT["API entry point<br/>app/api"]
    subgraph People["Accounts and school data"]
        AUTH["CMP-01<br/>Auth and Access"]
        ASG["CMP-02<br/>Assignment and Account"]
        POR["CMP-03<br/>Portal"]
        DSH["CMP-08<br/>Dashboard"]
    end
    subgraph Study["Study functions"]
        SRC["CMP-04<br/>Source"]
        QST["CMP-05<br/>Question"]
        SUM["CMP-06<br/>Summary and Quiz"]
        PLN["CMP-07<br/>Study Planner"]
    end
    JOB["CMP-10<br/>Job Queue and Worker"]
    GTW["CMP-09<br/>LLM Gateway"]
    EBA["School portal"]
    AI["EVREN"]
    APP -->|"REST"| ENT
    ENT -->|"calls"| People
    ENT -->|"calls"| Study
    JOB -->|"runs jobs of"| Study
    JOB -->|"runs imports"| POR
    AUTH -->|"grades at login"| POR
    PLN -->|"grades"| POR
    QST & SUM & PLN -->|"prompts"| GTW
    GTW --> AI
    SRC & QST -->|"embeddings"| AI
    POR --> EBA
```

**Component notes:** `app/api` validates requests via CMP-01 and calls one service. CMP-10 runs the same services in the worker. Coupling stays low: services never call `app/api`, only CMP-09 calls the LLM, and only CMP-03 knows the portal. All backend components use PostgreSQL; CMP-01 and CMP-10 use Redis; CMP-04 and CMP-06 use Cloud Storage.

#### Component and Service Responsibilities

| Component ID | Component | Responsibility | Input | Output | Requirements | Status | Source |
|---|---|---|---|---|---|---|---|
| CMP-01 | Auth and Access Service | Activation and password reset with 14-day one-time codes (single/bulk), login, sessions, rate limits, role and data checks | Portal ID, one-time code, password, tokens | Token pair, one-time code(s), user, `401` or `403` | FR-02 to FR-07 | Core Built; one-time codes Planned (contract/schema in PR #200) | `design/sessions.md` |
| CMP-02 | Assignment and Account Service | Assignments of a group, account deletion | Changes of an administrator | Assignment tree, files to delete | FR-08, FR-09 | Built | `design/assignments.md` |
| CMP-03 | Portal Service | Reads the portal through an adapter, imports accounts and grades | Portal records | Accounts, curriculum, grades | FR-10 to FR-12 | Built | `design/portal-data.md` |
| CMP-04 | Source Service | Upload, parsing (with selective EVREN `dots-ocr` and `pypdf` fallback), passages, embedding, teacher source sharing, deletion | PDF, DOCX or PPTX file | Passages, shared sources, source status | FR-13 to FR-17 | Built for PDF, DOCX and PPTX (PR #170); `dots-ocr` and `source_shares` Planned (schema in PR #200) | `design/rag.md`, `design/sources.md` |
| CMP-05 | Question Service | Multi-turn conversations, search (`prev + current` query), citations, "no answer", history | Question, conversation ID, selected sources | Cited answer stream, conversation list | FR-18 to FR-20 | Core Built; conversations Planned (contract/schema in PR #200) | `design/rag.md` |
| CMP-06 | Summary and Quiz Service | Scoped summary PDFs (`topic_ids`, 3 styles, 800-char custom prompt, JSON→LaTeX), Bloom-rubric quizzes with Pydantic retry, teacher quiz/summary assignments | Selected sources, scope, prompt, quiz answers | PDF, quiz, assignment results, score | FR-21 to FR-25; FR-26 is not in v1.0 | Core Built (PR #148, #161); v1.1 scope, Bloom retry and teacher assignments Planned (PR #200) | `design/summary-quiz.md` |
| CMP-07 | Study Planner Service | Success rates, weak topics, weekly hour cap (default 10h) and deferred backlog, maintenance mode, step completion, past-week adherence feedback, teacher notes | Grades, past adherence, weekly cap, teacher notes | Weekly plan, history, adherence rate | FR-27 to FR-31 | Core Built; v2 planner and teacher notes Planned (contract/schema in PR #200) | `design/study-planner.md` |
| CMP-08 | Dashboard Service | 3-tier performance (official portal rates with `↑/↓/→` trends, separate assigned-quiz scores) and course-level AI token analytics (`UI-10`, global ≥15 avg, CSV) | Filters, period, role | Performance tables, analytics series, CSV | FR-32 to FR-34 | Core Built (PR #157); trends and `UI-10` analytics Planned (contract/schema in PR #200) | `design/dashboard.md` |
| CMP-09 | LLM Gateway | Model fallback, per-course token records (`course_id`), student limits and separate teacher AI billing | Prompt, actor, course, purpose | Answer, token record | FR-35 to FR-37 | Core Built; `course_id`, teacher billing and timeout tuning Planned (schema in PR #200) | `design/gateway.md` |
| CMP-10 | Job Queue and Worker | Runs and watches background jobs | Job ID | Job status | FR-01, FR-25 | Built | Code in `app/worker`; `design/deployment.md` section 5 |
| CMP-11 | Client Application | Turkish interface (`docs/DESIGN.md` warm editorial workspace, KaTeX, 3-pane `UI-04`, `UI-10` analytics, teacher mentor flows) on web, Android and iOS | User actions | Pages, API requests | FR-06, FR-38 to FR-41 | Base web Built (PR #160); mobile Designed (`design/mobile.md`); v1.1 UI refresh Planned | `docs/DESIGN.md`, `design/frontend-foundation.md`, `design/mobile.md` |

---

## 3. Low Level Design

### 3.1 Class Diagrams

The backend uses Python modules with functions, and classes only for data and for parts that we replace in tests. A diagram shows such a module as a class with the stereotype `<<module>>`. `+` is public and `-` is private. `T?` is a value that can be empty. The diagrams show the important attributes only. `design/database.md` has all tables.

#### 3.1.1 CMP-01 — Auth and Access Service

```mermaid
classDiagram
    class AuthApi {
        <<module>>
        +activate(body: ActivateRequest) TokenPair
        +login(body: LoginRequest) TokenPair
        +refresh(body: RefreshRequest?, cookie: str?) TokenPair
        +logout(body: RefreshRequest?, cookie: str?) None
    }
    class Deps {
        <<module>>
        +get_current_user(credentials) User
        +require_role(roles: str) User
        +get_own_course(course_id: UUID, user: User) Course
    }
    class Passwords {
        <<module>>
        +is_weak(password: str, portal_id: str) bool
        +hash_password(password: str) str
        +verify_password(password: str, hash: str?) bool
    }
    class RateLimit {
        <<module>>
        +check_ip(ip: str) None
        +count_attempt(portal_id: str) None
        +reset(portal_id: str) None
    }
    class Sessions {
        <<module>>
        +create_access_token(user: User) str
        +read_access_token(token: str) UUID?
        +start(session, user: User) str
        +rotate(session, token: str) UserAndToken?
        +revoke_family(session, token: str) None
    }
    class User {
        +id: UUID
        +portal_id: str
        +role: str
        +class_id: UUID?
        +subject_id: UUID?
        +password_hash: str?
        +activated_at: datetime?
    }
    class RefreshToken {
        +id: UUID
        +family_id: UUID
        +token_hash: str
        +expires_at: datetime
        +revoked_at: datetime?
    }
    AuthApi ..> RateLimit
    AuthApi ..> Passwords
    AuthApi ..> Sessions
    Deps ..> Sessions
    Deps ..> User
    Sessions ..> RefreshToken
    User "1" --> "0..*" RefreshToken
```

`AuthApi` exposes public auth endpoints; `Passwords` uses Argon2id and blocks common passwords; `RateLimit` tracks attempts in Redis; `Sessions` signs 15-min JWTs and stores SHA-256 refresh hashes grouped by `family_id`. `Deps` verifies role from PostgreSQL on every request (NFR-03). Status: Core Built (`design/sessions.md`).

**One-time activation/reset codes (Planned, 20.12.2026):** `ActivationCodes` issues single-use 8-char codes (`XXXX-XXXX`, 14-day TTL, hashed as `activation_codes.code_hash`, `purpose: activation | password_reset`) via single/bulk teacher or admin endpoints (initial admin codes printed by `setup import`). New codes invalidate prior unused codes; `POST /auth/activate` and `POST /auth/reset-password` return generic errors (FR-05).

#### 3.1.2 CMP-02 — Assignment and Account Service

```mermaid
classDiagram
    class AdminApi {
        <<module>>
        +get_assignments(admin: User) AssignmentTree
        +set_student_teacher(student_id: UUID, body: TeacherBody) None
        +set_teacher_administrator(teacher_id: UUID, body: AdministratorBody) None
        +set_student_administrator(student_id: UUID, body: AdministratorBody) None
        +delete_user(user_id: UUID) None
    }
    class Assignments {
        <<module>>
        +has_student(admin: User, student_id: UUID) bool
        +has_teacher(admin: User, teacher_id: UUID) bool
        +get_tree(admin: User) dict
        +set_teacher(student_id: UUID, teacher_id: UUID) bool
        +move_teacher(admin: User, teacher_id: UUID, target_id: UUID) bool
        +move_student(admin: User, student_id: UUID, target_id: UUID) bool
    }
    class Deletion {
        <<module>>
        +record_files(storage_keys: str[]) None
        +delete_user(user_id: UUID) None
    }
    class User {
        +id: UUID
        +role: str
    }
    class StudentTeacher {
        +student_id: UUID
        +course_id: UUID
        +teacher_id: UUID
    }
    class StudentAdministrator {
        +student_id: UUID
        +administrator_id: UUID
    }
    class TeacherAdministrator {
        +teacher_id: UUID
        +administrator_id: UUID
    }
    class StorageDeletion {
        +storage_key: str
        +created_at: datetime
    }
    AdminApi ..> Assignments
    AdminApi ..> Deletion
    Assignments ..> StudentTeacher
    Assignments ..> StudentAdministrator
    Assignments ..> TeacherAdministrator
    Deletion ..> StorageDeletion
    Deletion ..> User
    User "1" --> "0..*" StudentTeacher : student
    User "1" --> "0..1" StudentAdministrator : student
    User "1" --> "0..1" TeacherAdministrator : teacher
```

The three assignment tables are independent, so moving a teacher keeps students in place (UC-02 A3). `Deletion` deletes a user atomically and queues Cloud Storage keys in `StorageDeletion` for CMP-04 cleanup. Status: Built (`design/assignments.md`).

#### 3.1.3 CMP-03 — Portal Service

```mermaid
classDiagram
    class PortalAdapter {
        <<interface>>
        +get_school() SchoolInfo
        +list_users() User[]
        +list_assignments() Assignments
        +get_curriculum() Curriculum
        +get_student_grades(student_id: str) Grades
        +get_class_grades(class_id: str) Grades
    }
    class MockPortal {
        +snapshot: str
        +unavailable: bool
    }
    class PortalUnavailableError
    class Setup {
        <<module>>
        +import_portal(session, portal: PortalAdapter) int
        +read_student_grades(session, student: User) None
        +run_import_job(job: Job, deadline: datetime?) None
        +get_portal() PortalAdapter
    }
    class Course {
        +id: UUID
        +portal_course_id: str
        +name: str
        +subject_id: UUID
        +grade_level: int
    }
    class Unit {
        +position: int
        +name: str
    }
    class Topic {
        +position: int
        +name: str
    }
    class Assessment {
        +portal_assessment_id: str
        +class_id: UUID
        +title: str
        +type: str
        +date: date
    }
    class AssessmentTopic {
        +topic_id: UUID
        +max_points: int
    }
    class Grade {
        +student_id: UUID
        +topic_id: UUID
        +points: int
    }
    PortalAdapter <|.. MockPortal
    PortalAdapter ..> PortalUnavailableError
    Setup ..> PortalAdapter
    Setup ..> Course
    Setup ..> Assessment
    Setup ..> Grade
    Course "1" *-- "0..*" Unit
    Unit "1" *-- "0..*" Topic
    Course "1" *-- "0..*" Assessment
    Assessment "1" *-- "1..*" AssessmentTopic
    AssessmentTopic "1" *-- "0..*" Grade
```

`PortalAdapter` isolates Chiron from the school portal (`MockPortal` reads mock JSON, NFR-05). `import_portal` writes accounts, assignments and curriculum in one transaction; later imports add only new records without overwriting admin assignment edits (FR-08). `read_student_grades` refreshes grades at login/activation (keeping stored grades if unreachable, UC-01 E3). Status: Built (PR #143, PR #144; `design/portal-data.md`).

#### 3.1.4 CMP-04 — Source Service

```mermaid
classDiagram
    class SourcesApi {
        <<module>>
        +upload_source(course: Course, user: User, request: Request) Source
        +list_sources(course: Course, user: User) Source[]
        +get_source(source: Source) Source
        +delete_source(source_id: UUID, user: User) None
        +download_source_file(source: Source) bytes
    }
    class SourceJob {
        <<module>>
        +process_source(job: Job, deadline: datetime) None
    }
    class PdfParser {
        <<module>>
        +parse_pdf(data: bytes, deadline: datetime) ParsedPdf
    }
    class DocxParser {
        <<module>>
        +parse_docx(data: bytes, deadline: datetime) ParsedDocx
    }
    class PptxParser {
        <<module>>
        +parse_pptx(data: bytes, deadline: datetime) ParsedPptx
    }
    class PassageSplitter {
        <<module>>
        +make_passages(parts: TextPart[]) PassageDraft[]
    }
    class TocFinder {
        <<module>>
        +find_toc(parsed: ParsedPdf) TocEntry[]
    }
    class Embedder {
        <<module>>
        +embed_texts(texts: str[], deadline: datetime?) Vector[]
    }
    class Cleanup {
        <<module>>
        +cleanup_once(storage: Storage) int
        +cleanup_forever(storage: Storage) None
    }
    class Storage {
        <<interface>>
        +write(key: str, data: bytes) None
        +read(key: str) bytes
        +delete(key: str) None
    }
    class LocalStorage
    class GcsStorage
    class Source {
        +id: UUID
        +student_id: UUID
        +course_id: UUID
        +file_name: str
        +format: str
        +size_bytes: int
        +storage_key: str
        +status: str
        +failure_code: str?
        +job_id: UUID?
    }
    class Passage {
        +id: UUID
        +position: int
        +text: str
        +page: int?
        +slide: int?
        +heading: str?
        +is_short: bool
        +embedding: Vector?
    }
    class SourceTocEntry {
        +position: int
        +level: int
        +title: str
        +page: int
    }
    class StorageDeletion {
        +storage_key: str
        +created_at: datetime
    }
    SourcesApi ..> Storage
    SourcesApi ..> Source
    SourcesApi ..> StorageDeletion
    SourceJob ..> Storage
    SourceJob ..> PdfParser
    SourceJob ..> DocxParser
    SourceJob ..> PptxParser
    SourceJob ..> PassageSplitter
    SourceJob ..> TocFinder
    SourceJob ..> Embedder
    SourceJob ..> Source
    Cleanup ..> Storage
    Cleanup ..> StorageDeletion
    Storage <|.. LocalStorage
    Storage <|.. GcsStorage
    Source "1" *-- "0..*" Passage
    Source "1" *-- "0..*" SourceTocEntry
```

`SourcesApi` validates and stores files (`GcsStorage` in prod, `LocalStorage` in tests); `SourceJob` parses (PDF via `pypdf`, DOCX via `python-docx`, PPTX via `python-pptx`; FR-14 in PR #170, validating both extension and archive structure and rejecting encrypted or mismatched files with `415`), splits into ≤512-token passages with page/heading/slide location, extracts PDF ToC (>50 pages), embeds via EVREN directly, and saves atomically. `Cleanup` deletes `StorageDeletion` entries older than 45 minutes every 5 minutes. Status: Built (PDF in PR #138, DOCX/PPTX in PR #170; `design/sources.md`, `design/rag.md`).

**Selective `dots-ocr` & teacher sharing (Planned, 20.12.2026):** On formula-heavy PDF pages (~20%), `PdfParser` selectively calls EVREN's free `dots-ocr` with a short per-page timeout and `pypdf` fallback, avoiding local OCR RAM overhead. Teachers share course sources via `source_shares` (embedded once, read-only selectable by assigned class or students; student sources stay private).

#### 3.1.5 CMP-05 — Question Service

```mermaid
classDiagram
    class QuestionsApi {
        <<module>>
        +ask_question(request: QuestionRequest, course: Course, user: User) EventStream
        +list_questions(course: Course, user: User, limit: int, cursor: str?) QuestionPage
    }
    class PassagesApi {
        <<module>>
        +get_passage(passage_id: UUID, user: User) Passage
    }
    class Retriever {
        -embed: Embed
        -rerank: Rerank
        -settings: RetrievalSettings?
        +find(student_id: UUID, source_ids: UUID[], question: str) RetrievedPassage[]
        -nearest(student_id: UUID, source_ids: UUID[], vector: Vector, k: int) RetrievedPassage[]
    }
    class RetrievalSettings {
        +top_k: int
        +rerank_threshold: float
    }
    class Reranker {
        <<module>>
        +rerank(query: str, documents: str[], deadline: datetime) float[]
    }
    class Answer {
        <<module>>
        +build_messages(question: str, passages: RetrievedPassage[]) dict[]
        +citations(cited: int[], passages: RetrievedPassage[]) Citation[]
    }
    class MarkerFilter {
        +has_answer: bool
        +cited: int[]
        +feed(part: str) str
        +finish() str
    }
    class RetrievedPassage {
        +passage_id: UUID
        +source_id: UUID
        +source_file_name: str
        +text: str
        +page: int?
        +slide: int?
        +heading: str?
    }
    class Question {
        +id: UUID
        +student_id: UUID
        +course_id: UUID
        +question: str
        +answer: str
        +has_answer: bool
        +created_at: datetime
    }
    class QuestionSource {
        +source_id: UUID
    }
    class QuestionCitation {
        +marker: int
        +passage_id: UUID
    }
    QuestionsApi ..> Retriever
    QuestionsApi ..> Answer
    QuestionsApi ..> MarkerFilter
    QuestionsApi ..> Question
    Retriever --> RetrievalSettings
    Retriever ..> Reranker
    Retriever ..> RetrievedPassage
    Answer ..> RetrievedPassage
    Question "1" *-- "0..*" QuestionSource
    Question "1" *-- "0..*" QuestionCitation
```

`Retriever` embeds the query (Qwen3 instruction prefix), fetches nearest `top_k = 8` passages (100 HNSW candidates) from selected ready sources, and filters via `Reranker` (`rerank_threshold = 0.1`). `build_messages` escapes passages (NFR-07); `MarkerFilter` withholds text until the first valid `[n]` citation (FR-19). LLM calls use CMP-09; embeddings/reranking call EVREN directly. Status: Core Built (`design/rag.md` §7–9).

**Multi-turn conversations (Planned, 20.12.2026):** `conversations` (`ON DELETE CASCADE`) groups per-course chat threads with list/rename/delete endpoints and optional `conversation_id` on `POST /courses/{id}/questions`. `build_messages` includes the last 3–5 turns and `Retriever` combines `previous + current` question for follow-up search without an extra LLM call.

#### 3.1.6 CMP-06 — Summary and Quiz Service

```mermaid
classDiagram
    class SummaryJob {
        <<module>>
        +run_summary(job: Job, deadline: datetime) None
        -select_passages(sources: Source[], budget_tokens: int) Passage[]
        -validate_summary(text: str) SummaryContent
        -render_latex(content: SummaryContent) str
        -compile_pdf(tex: str, timeout: float) bytes
    }
    class QuizJob {
        <<module>>
        +run_quiz(job: Job, deadline: datetime) None
        -validate_questions(text: str, topics: dict, passages: dict) QuestionDraft[]
        +score(quiz: Quiz, answers: Answer[]) QuizResult
    }
    class SummaryContent {
        +title: str
        +overview: str
        +sections: Section[]
        +review_questions: str[]
    }
    class Summary {
        +id: UUID
        +student_id: UUID
        +course_id: UUID
        +job_id: UUID
        +pdf_storage_key: str?
    }
    class Quiz {
        +id: UUID
        +student_id: UUID
        +submitted_at: datetime?
        +score: decimal?
    }
    class QuizQuestion {
        +id: UUID
        +position: int
        +text: str
        +topic_id: UUID
        +passage_id: UUID?
    }
    class QuizOption {
        +id: UUID
        +position: int
        +text: str
        +is_correct: bool
    }
    class QuizAnswer {
        +question_id: UUID
        +option_id: UUID?
    }
    SummaryJob ..> SummaryContent
    SummaryJob ..> Summary
    QuizJob ..> Quiz
    Quiz "1" *-- "5..10" QuizQuestion
    QuizQuestion "1" *-- "4" QuizOption
    QuizQuestion "1" --> "0..1" QuizAnswer
```

Both jobs run in the worker (CMP-10) and have 2 minutes. They read at most 12,000 tokens of passages, without short passages, in the order of the units. A DOCX has no units, so its passages are grouped by heading. The passages of a PPTX keep the order of the slides. If a source has fewer than 3 passages without the short ones, the jobs also read its short passages. They send one request to the gateway (CMP-09).

The model returns JSON, never LaTeX. `SummaryJob` escapes each text and fills a fixed template. Tectonic compiles it without network and without shell commands. So a text in a source cannot run a command (NFR-07). `QuizJob` keeps a question only if its topic and its passage exist. It needs 5 to 10 questions, each with 4 options and 1 correct option. Status: Core Built (PR #148, #161; `design/summary-quiz.md`).

**Scoped summaries, Bloom-rubric quizzes and teacher assignments (Planned, 20.12.2026).**
- **Summaries (`POST /courses/{id}/summaries`):** Accepts optional `topic_ids` (narrowing retrieval to selected curriculum topics), `style` (`quick_review`, `detailed`, `exam_prep`) and `custom_prompt` (up to 800 characters, treated as untrusted user guidance under NFR-07; no `page_range`). Curated Turkish few-shot examples in `backend/app/ai/prompts/` guide JSON output (LaTeX template and few-shot prompt require Product Owner approval before merge).
- **Quizzes & Bloom difficulty:** Quiz prompts define observable Bloom's Taxonomy levels (`easy`, `medium`, `hard`) with compact few-shot JSON examples, LiteLLM `response_format` and Pydantic v2 validation with up to 1–2 error-feedback retries (no DSPy). Self-study quizzes default to mixed difficulty; teachers select a difficulty profile.
- **Teacher quiz and summary assignments (`customer-requests`):** Teachers generate quizzes and summaries from their own sources, preview the quiz before publishing (removing unwanted questions or regenerating the quiz — single-question regeneration is deferred past v1.0.0), set an optional `due_at`, and assign to their class or selected assigned students (`quiz_assignments`, `quiz_attempts`, `summary_shares`). Teachers see results only for quizzes they assigned; student self-study quizzes remain private. Assigned quiz scores stay separate from official portal grades.

#### 3.1.7 CMP-07 — Study Planner Service

```mermaid
classDiagram
    class Planner {
        <<module>>
        +run_weekly_planning(job_id: UUID?, deadline: datetime?) UUID[]
        +generate_plans_for_missing_students() UUID[]
        -read_rates(session) TopicRate[]
        -weak_topics(rates: TopicRate[]) WeakTopic[]
        -hours(rate: decimal, reason: str) int
        -default_steps(topic: WeakTopic) Step[]
        -write_ai_steps(student_id: UUID, topics: WeakTopic[]) None
    }
    class TopicRate {
        +student_id: UUID
        +topic_id: UUID
        +success_rate: decimal
        +class_average: decimal?
        +graded_students: int
    }
    class StudyPlan {
        +id: UUID
        +student_id: UUID
        +week_start: date
        +status: str
        +grades_read_at: datetime?
    }
    class StudyPlanItem {
        +position: int
        +topic_id: UUID
        +reason: str
        +success_rate: decimal
        +class_average: decimal?
        +hours: int
    }
    class StudyPlanStep {
        +position: int
        +kind: str
        +text: str
    }
    Planner ..> TopicRate
    Planner ..> StudyPlan
    StudyPlan "1" *-- "0..*" StudyPlanItem
    StudyPlanItem "1" *-- "2" StudyPlanStep
```

`read_rates` is one SQL query. It gives the success rate of each student in each topic and the average of the class. `weak_topics` applies the rules of FR-28. Below 60% comes first; otherwise 15 points under the class average, with at least 5 graded students. `hours` gives 1 to 4 hours (FR-29).

The run has two phases. Phase 1 saves a plan with default steps for every student. Phase 2 asks the gateway for the steps of 5 students at the same time and replaces the default steps. So all students have a plan, also when the AI fails (UC-12 E1). The plan keeps the date of its grades (`grades_read_at`). Portal import calls `generate_plans_for_missing_students` so newly imported students receive a plan for the current week. Status: Core Built (PR #153, page in PR #156); v2 planner and teacher notes Planned (contract/schema in PR #200). Note: `design/study-planner.md`.

**Weekly hour cap, maintenance mode, adherence history and teacher notes (Planned, 20.12.2026).**
- **Weekly hour cap & deferred backlog:** Each student has a configurable weekly hour budget (default 10 hours, `PUT /me/study-preferences`). When weak topics exceed the cap, `Planner` ranks topics by severity and subject balance, places top items in the active week, and marks the rest `is_deferred = true`.
- **Maintenance mode:** Students with no weak topics receive a light 2–3 hour reinforcement plan (`plan_mode = maintenance`) targeting their two relatively lowest topics (hard practice) and spaced repetition of their oldest assessed topic. Mock portal `contents` links are not attached to plans.
- **Checklist & adherence feedback:** Students mark steps complete (`PATCH /study-plans/steps/{id}`) and view past weeks with completion percentages (`GET /study-plans`). Monday runs read previous-week adherence to prioritize unfinished weak topics and suggest smaller steps or lighter caps after consecutive low-adherence weeks.
- **Teacher notes (`study_plan_notes`, `customer-requests`):** Teachers add guidance notes to an assigned student's weekly plan only for topics in their own subject (FR-07).

#### 3.1.8 CMP-08 — Dashboard Service

```mermaid
classDiagram
    class DashboardApi {
        <<module>>
        +list_dashboard_students(staff: User, subject_id: UUID?, class_id: UUID?) StudentPerformance[]
        +get_dashboard_student(staff: User, student_id: UUID) StudentPerformance
        +get_dashboard_token_usage(staff: User, from: date, to: date, class_id: UUID?) StudentTokenUsage[]
    }
    class Dashboard {
        <<module>>
        +list_student_performances(staff: User, subject_id: UUID?, class_id: UUID?) StudentPerformance[]
        +get_student_performance(staff: User, student_id: UUID) StudentPerformance?
        +list_token_usage(staff: User, from_date: date, to_date: date, class_id: UUID?) StudentTokenUsage[]
        +compute_success_rate(earned: int, maximum: int) float
        +date_range_window(from_date: date, to_date: date) datetime[]
        -assigned_students_query(staff: User) Query
    }
    class StudentRef {
        +id: UUID
        +full_name: str
        +class_name: str
    }
    class StudentPerformance {
        +student: StudentRef
        +topics: TopicPerformance[]
    }
    class TopicPerformance {
        +topic: Topic
        +subject: Subject
        +success_rate: float
    }
    class StudentTokenUsage {
        +student: StudentRef
        +total_tokens: int
        +request_count: int
    }
    class StudentTeacher
    class StudentAdministrator
    class Grade
    class TokenUsage
    DashboardApi ..> Dashboard
    Dashboard ..> StudentTeacher
    Dashboard ..> StudentAdministrator
    Dashboard ..> Grade
    Dashboard ..> TokenUsage
    Dashboard ..> StudentPerformance
    Dashboard ..> StudentTokenUsage
    StudentPerformance "1" *-- "1" StudentRef
    StudentPerformance "1" *-- "0..*" TopicPerformance
    StudentTokenUsage "1" *-- "1" StudentRef
```

The service only reads data. Every query starts with `assigned_students_query`. For a teacher, it gives the students in `StudentTeacher` for the subject of the teacher. For an administrator, it gives the students in `StudentAdministrator`. So no query can return a student of another person (FR-07, NFR-03).

The success rate of a topic is the sum of the points divided by the sum of the maximum points, in percent (FR-27). An assessment without a grade of the student does not count. A topic without grades is not in the list. A student without grades is in the list with no topics.

The token usage is the sum of the prompt and completion tokens in the period (FR-34). Both dates are included, in Turkish time. A student with no requests has 0. Status: Core Built (PR #157); trends and `UI-10` analytics Planned (contract/schema in PR #200). Note: `design/dashboard.md`.

**3-tier performance trends and course-level AI token analytics (Planned, 20.12.2026).**
- **Performance trends & assigned quizzes (`UI-08`):** Official portal success rates keep the FR-27 formula, gain a recent-assessment trend indicator (`up | down | flat`), and appear alongside a separate assigned-quiz score column (self-study quizzes remain private).
- **Independent AI Token Analytics (`UI-10`, `GET /dashboard/token-analytics`):** `token_usage` records nullable `course_id` (`null` for `study_plan`). The analytics endpoint supports date range, class, course, student, purpose and (for administrators) role filters, returning daily time series, class averages, an anonymous school/global average only when at least 15 students have data, and CSV export. Teachers see their own subject breakdown plus each assigned student's overall monthly quota percentage without seeing other subjects' details (FR-07).

#### 3.1.9 CMP-09 — LLM Gateway

```mermaid
classDiagram
    class Gateway {
        +settings: GatewaySettings
        -client: ProviderClient
        -store: UsageStore
        +stream(student_id: UUID, purpose: str, messages: dict[], deadline: datetime) AsyncIterator
        +complete(student_id: UUID, purpose: str, messages: dict[], deadline: datetime, job_id: UUID?) Answer
        -check_limits(student_id: UUID) None
        -run_chain(purpose: str, budget, attempt) ModelAndResult
        -record(student_id: UUID, purpose: str, model: ModelConfig) None
    }
    class ProviderClient {
        <<interface>>
        +complete(model: ModelConfig, messages: dict[], timeout: float) Completion
        +stream(model: ModelConfig, messages: dict[], timeout: float) AsyncIterator
    }
    class RouterClient {
        +complete(model: ModelConfig, messages: dict[], timeout: float) Completion
        +stream(model: ModelConfig, messages: dict[], timeout: float) AsyncIterator
    }
    class UsageStore {
        <<interface>>
        +student_tokens_since(student_id: UUID, since: datetime) int
        +provider_tokens_since(provider: str, since: datetime) int
        +record(row: UsageRecord) None
    }
    class SqlUsageStore {
        +student_tokens_since(student_id: UUID, since: datetime) int
        +provider_tokens_since(provider: str, since: datetime) int
        +record(row: UsageRecord) None
    }
    class GatewaySettings {
        +models: ModelConfig[]
        +monthly_token_limit: int
        +daily_token_limit: int
        +evren_daily_quota: int
    }
    class ModelConfig {
        +role: str
        +provider: str
        +model: str
        +family: str
        +tier: str
    }
    class GatewayError {
        +code: str
    }
    class AiUnavailable
    class TokenLimitReached {
        +resets_at: datetime
    }
    class ProviderBadRequest
    Gateway --> ProviderClient
    Gateway --> UsageStore
    Gateway --> GatewaySettings
    GatewaySettings "1" *-- "1..*" ModelConfig
    ProviderClient <|.. RouterClient
    UsageStore <|.. SqlUsageStore
    GatewayError <|-- AiUnavailable
    GatewayError <|-- TokenLimitReached
    GatewayError <|-- ProviderBadRequest
    Gateway ..> GatewayError : raises
```

`stream` answers a question in parts. `complete` gives the full text for a job. Both use the same steps: check the limits, try the models in order, record the tokens. `ModelConfig` comes from `gateway.toml`, so a change of a model needs no code change.

`ProviderClient` and `UsageStore` are interfaces. `RouterClient` uses LiteLLM, and `SqlUsageStore` uses PostgreSQL. The tests give the gateway other classes, so they send no real request. Status: Core Built; `course_id`, teacher billing and timeout tuning Planned (schema in PR #200). Note: `design/gateway.md`.

**Gateway updates (Planned, 20.12.2026).** `UsageRecord` includes nullable `course_id` and records teacher AI generation (`teacher_quiz`, `teacher_summary`) under the teacher so teacher actions never consume student quotas. Because live Cloud Run tests on 6–11 page MEB PDFs hit the 45-second per-request timeout twice (90s → `ai_unavailable`), the EVREN spike evaluates raising `JOB_REQUEST_TIMEOUT` (to 75–85s within the 120s job limit) and tightening the passage token budget (4,000–6,000 tokens).

#### 3.1.10 CMP-10 — Job Queue and Worker

```mermaid
classDiagram
    class JobsApi {
        <<module>>
        +get_job(job_id: UUID, user: User) Job
        +retry_job(job_id: UUID, user: User) Job
    }
    class Queue {
        <<module>>
        +connect() Redis
        +enqueue(redis: Redis, job_id: UUID) bool
    }
    class Runner {
        <<module>>
        +HANDLERS: dict
        +work(redis: Redis, stop: Event) None
        +run_job(job_id: UUID) None
        +sweep(redis: Redis) None
        -claim(job_id: UUID) Job?
        -finish(job: Job, error: JobError?) None
    }
    class Handler {
        <<interface>>
        +call(job: Job, deadline: datetime?) None
    }
    class JobError {
        +code: str
        +message: str
    }
    class Job {
        +id: UUID
        +user_id: UUID?
        +type: str
        +status: str
        +error_code: str?
        +error_message: str?
        +attempts: int
        +started_at: datetime?
        +finished_at: datetime?
        +updated_at: datetime
    }
    JobsApi ..> Queue
    JobsApi ..> Job
    Runner ..> Queue
    Runner ..> Job
    Runner o-- "0..*" Handler
    Handler ..> JobError
    Runner ..> JobError
```

A service saves a `Job` in PostgreSQL and enqueues only its ID in Redis. `Runner` claims jobs atomically (5 concurrent jobs), dispatches to registered `Handler`s, enforces the 2-minute limit (NFR-18), and runs `sweep` every 30s to fail crashed jobs and re-queue stale `waiting` jobs (>1 min). `JobsApi` restricts visibility to owners and allows retry on failed summary/quiz jobs (FR-25). Status: Built (`design/deployment.md` §5).

#### 3.1.11 CMP-11 — Client Application

The React client uses one session across pages. The diagram groups functions and pages by responsibility.
The web session follows [PR #122](https://github.com/Bur8300/Chiron/pull/122).
The web pages of the three roles are built. The native storage shows the target design.

```mermaid
classDiagram
    class Session {
        +restore()
        +authenticate()
        +logout()
    }
    class WebApi {
        +login()
        +activate()
        +refresh()
        +logout()
        +askQuestion()
    }
    class StudentPages {
        Courses
        Sources
        Questions
        Summaries
        Quizzes
        StudyPlan
    }
    class TeacherPages {
        AssignedStudents
        TopicResults
        TokenUsage
    }
    class AdministratorPages {
        StudentDashboard
        Assignments
        Accounts
    }
    class MobileTokenStorage {
        +read()
        +replace()
        +clear()
    }
    AppShell --> Session : checks role
    AppShell --> StudentPages
    AppShell --> TeacherPages
    AppShell --> AdministratorPages
    Session --> WebApi : web authentication
    Session --> MobileTokenStorage : mobile only
    WebApi --> GeneratedClient : HTTP requests
    WebApi --> AnswerStream : reads events
```

The session loads the profile from `GET /api/v1/me` before it opens a workspace.
The shell selects the pages for that role. The API checks access to each record.
The [web client](design/api-client.md) keeps the access token in memory.
The browser sends the HTTP-only refresh cookie. Concurrent requests share one refresh.
The client reads question responses as server-sent events. It does not replay an interrupted answer.

The [mobile client](design/mobile.md) uses protected storage backed by Keychain or Keystore.
It replaces the refresh token after rotation. Logout invalidates the session before pending requests finish.
A late response cannot sign the user back in.

**Design system and workspace updates (Planned, 20.12.2026).** All web and mobile screens will follow `docs/DESIGN.md` (warm editorial academic palette, unified bordered cards, semantic `<header>` navigation, Markdown + KaTeX math rendering). Key UI additions include the 3-pane `UI-04` Q&A workspace (conversations, teacher/student sources, inline clickable `[1]` citation drawer, monthly quota bar), `UI-05` scoped summary controls, `UI-07` interactive checklist and teacher note callout, `UI-08/09` teacher mentor and bulk activation-code modals, and the independent `UI-10` AI Token Analytics page with `Recharts` visualizations and CSV export.

### 3.2 Sequence or Collaboration Diagrams

#### 3.2.1 Use Case Design Coverage Matrix

| Use case ID | Use case name | Related functional requirement ID(s) | Participating component ID(s) | Diagram reference |
|---|---|---|---|---|
| UC-01 | Activate account and log in | FR-02 to FR-06, FR-11 | CMP-01, CMP-03, CMP-11 | Section 3.2.2 |
| UC-02 | Manage assignments and accounts | FR-08, FR-09, FR-12 | CMP-01, CMP-02, CMP-03, CMP-10, CMP-11 | Section 3.2.3 |
| UC-03 | Browse courses and topics | FR-10 | CMP-01, CMP-03, CMP-11 | Section 3.2.4 |
| UC-04 | Upload a source | FR-01, FR-13 to FR-17 | CMP-01, CMP-04, CMP-10, CMP-11 | Section 3.2.5 |
| UC-05 | Ask a question about my sources | FR-18 to FR-20 | CMP-01, CMP-05, CMP-09, CMP-11 | Section 3.2.6 |
| UC-06 | Get a summary PDF | FR-01, FR-21, FR-25 | CMP-01, CMP-06, CMP-09, CMP-10, CMP-11 | Section 3.2.7 |
| UC-07 | Take a quiz | FR-22 to FR-26 | CMP-01, CMP-06, CMP-09, CMP-10, CMP-11 | Section 3.2.8 |
| UC-08 | Follow my weekly study plan | FR-27 to FR-29, FR-31 | CMP-01, CMP-07, CMP-11 | Section 3.2.9 |
| UC-09 | Monitor my students | FR-07, FR-32, FR-34 | CMP-01, CMP-08, CMP-11 | Section 3.2.10 |
| UC-10 | Monitor students across subjects | FR-07, FR-33, FR-34 | CMP-01, CMP-08, CMP-11 | Section 3.2.11 |
| UC-11 | Answer an AI request within the limits | FR-35 to FR-37 | CMP-09 | Section 3.2.12 |
| UC-12 | Create the weekly study plans | FR-11, FR-27 to FR-30 | CMP-03, CMP-07, CMP-09, CMP-10 | Section 3.2.13 |
| UC-13 | Use Chiron on the phone | FR-38 to FR-41 | CMP-01, CMP-04, CMP-06, CMP-11 | Section 3.2.14 |

FR-26 (flashcards) is a "Could" requirement and an optional flow of UC-07. It is not in v1.0. If the team builds it later, it belongs to CMP-06.

#### 3.2.2 UC-01 — Activate account and log in

| Field | Description |
|---|---|
| **Use case ID** | UC-01 |
| **Use case name** | Activate account and log in |
| **Related Project Plan task(s)** | T-02, T-03 |
| **Related functional requirement(s)** | FR-02 to FR-06, FR-11 |
| **Actor(s)** | UT-01, UT-02, UT-03; UT-04 (secondary) |
| **Participating components** | CMP-01, CMP-03, CMP-11 |
| **Pre-condition(s)** | Account imported (FR-12). |
| **Post-condition(s)** | Only the role's pages are available. |

**Sequence diagram:**

Activation and login:

```mermaid
sequenceDiagram
    actor U as User
    participant C as Client (CMP-11)
    participant A as AuthApi
    participant R as RateLimit
    participant P as Passwords
    participant S as Sessions
    participant D as PostgreSQL
    U->>C: Portal ID and password
    C->>A: POST /auth/activate or /auth/login
    A->>R: check_ip, count_attempt
    alt Too many attempts
        R-->>A: TooManyAttempts
        A-->>C: 429 with Retry-After
    else First use (activate)
        A->>P: is_weak, hash_password
        A->>D: Set the password if the account has none
        alt Unknown ID or active account
            A-->>C: 400 activation_failed
        else Account is now active
            A->>S: start(user)
            S->>D: Save the token hash
            A-->>C: Access token and refresh token
        end
    else Returning user (login)
        A->>D: Find the user
        A->>P: verify_password
        alt Wrong ID or wrong password
            A-->>C: 401 login_failed
        else Correct
            A->>S: start(user)
            S->>D: Save the token hash
            A-->>C: Access token and refresh token
        end
    end
    C->>A: GET /me
    A-->>C: User with role
    C-->>U: Start page of the role
```

Refresh and logout:

```mermaid
sequenceDiagram
    participant C as Client (CMP-11)
    participant A as AuthApi
    participant S as Sessions
    participant D as PostgreSQL
    C->>A: POST /auth/refresh
    A->>S: rotate(token)
    S->>D: Lock the user, read the token
    alt Token is valid
        S->>D: Revoke it, add a new token to the family
        A-->>C: New access token and refresh token
    else Used less than 10 seconds ago, session active
        S->>D: Add a new token to the family
        A-->>C: New access token and refresh token
    else Used before that, session active
        S->>D: Revoke all tokens of the user
        A-->>C: 401 unauthorized
    else Unknown, expired or ended session
        A-->>C: 401 unauthorized
    end
    C->>A: POST /auth/logout
    A->>S: revoke_family(token)
    S->>D: Revoke all tokens of this device
    A-->>C: 204
```

**Main success flow:**

1. Client sends portal ID and password (plus a 14-day one-time code for activation/reset, Planned).
2. `RateLimit` counts the attempt.
3. Activation sets the Argon2id password; login checks the hash.
4. `Sessions` starts a token family (`HttpOnly` cookie on web, body on mobile).
5. Client calls `/me`, CMP-03 reads student grades, and the role's start page opens.

**Alternative / exception flows:**

- **A1** returning login.
- **A2** logout revokes only this device's family.
- **A3** password reset via one-time code (Planned).
- **E1/E2** generic `401` (FR-05).
- **E3** portal unreachable keeps stored grades.
- **Rate limit** 5 fails/15m per ID, 20/min per IP (bypassed if Redis fails).
- **Refresh reuse** (>10s) revokes all user sessions.

#### 3.2.3 UC-02 — Manage assignments and accounts

| Field | Description |
|---|---|
| **Use case ID** | UC-02 |
| **Use case name** | Manage assignments and accounts |
| **Related Project Plan task(s)** | T-02, T-03 |
| **Related functional requirement(s)** | FR-08, FR-09, FR-12 |
| **Actor(s)** | UT-03 |
| **Participating components** | CMP-01, CMP-02, CMP-03, CMP-10, CMP-11 |
| **Pre-condition(s)** | Assignments imported. |
| **Post-condition(s)** | Assignments and dashboards updated. |

**Sequence diagram:**

```mermaid
sequenceDiagram
    actor U as Administrator
    participant C as Client (CMP-11)
    participant A as AdminApi
    participant G as Assignments
    participant X as Deletion
    participant D as PostgreSQL
    U->>C: Open the assignments page
    C->>A: GET /admin/assignments
    A->>G: get_tree(admin)
    G->>D: Read the group of the administrator
    A-->>C: Teachers, students, students without a teacher
    U->>C: Move a student to another teacher
    C->>A: PUT /admin/students/{id}/teacher
    A->>G: has_student, has_teacher
    alt Student is not in the group
        A-->>C: 404 not_found
    else Teacher is not in the group
        A-->>C: 409 teacher_not_in_group
    else Both are in the group
        A->>G: set_teacher
        G->>D: Change all courses of the subject
        A-->>C: 204
    end
    U->>C: Delete an account and confirm
    C->>A: DELETE /admin/users/{id}
    alt Administrator account
        A-->>C: 403 forbidden
    else Person is not in the group
        A-->>C: 404 not_found
    else Student or teacher of the group
        A->>X: delete_user
        X->>D: Lock the jobs, the user and the files
        X->>D: Save the file keys, delete the user
        A-->>C: 204
    end
```

**Main success flow:**

1. `get_tree` returns only the administrator's group.
2. Moving a student locks and checks both student and teacher in the group, then `set_teacher` updates all courses of the subject.
3. Client refreshes the list.

**Alternative / exception flows:**

- **A1** account deletion saves file keys to `storage_deletions` and deletes the user in one transaction (deleting a teacher keeps students).
- **A2** `POST /admin/imports` adds only new accounts.
- **A3** moving a teacher or student to another administrator updates one row.
- **A4** single/bulk 14-day activation or reset code generation (Planned).
- **E1** teacher outside group returns `409 teacher_not_in_group`.
- Outside-group target returns `404`.

#### 3.2.4 UC-03 — Browse courses and topics

| Field | Description |
|---|---|
| **Use case ID** | UC-03 |
| **Use case name** | Browse courses and topics |
| **Related Project Plan task(s)** | T-03 |
| **Related functional requirement(s)** | FR-10 |
| **Actor(s)** | UT-01 |
| **Participating components** | CMP-01, CMP-03, CMP-11 |
| **Pre-condition(s)** | Student logged in. |
| **Post-condition(s)** | Portal courses, units, topics and sources shown. |

**Sequence diagram:**

```mermaid
sequenceDiagram
    actor U as Student
    participant C as Client (CMP-11)
    participant X as Access check (CMP-01)
    participant A as CoursesApi
    participant S as SourcesApi (CMP-04)
    participant D as PostgreSQL
    U->>C: Open the courses page
    C->>X: GET /courses
    X->>A: list_courses(user)
    A->>D: Read the courses of the class of the student
    A-->>C: 200 with the list
    alt List is empty
        C-->>U: No courses yet, contact the administrator
    else List has courses
        C-->>U: Courses with name and class
        U->>C: Open a course, the first one is open at the start
        C->>X: GET /courses/{id}
        X->>D: get_own_course
        alt Not a course of the student
            X-->>C: 404 not_found
            C-->>U: Error message
        else Course of the student
            X->>A: get_course(course)
            A->>D: Read the units and topics in order
            A-->>C: 200 with units and topics
            C->>S: GET /courses/{id}/sources
            S->>D: Read the sources of the student in this course
            S-->>C: 200 with the sources
            C-->>U: Units, topics and sources
        end
    end
```

**Main success flow:**

1. API reads the student's class courses from PostgreSQL (works offline from portal; Built, PR #154).
2. Client opens the first course, checks enrollment via CMP-01, and loads ordered units, topics and sources.

**Alternative / exception flows:**

- **A1** no courses returns empty list with administrator contact hint.
- Another class's course returns `404`.
- Teacher/admin receives `403`.

#### 3.2.5 UC-04 — Upload a source (critical)

| Field | Description |
|---|---|
| **Use case ID** | UC-04 |
| **Use case name** | Upload a source |
| **Related Project Plan task(s)** | T-04, T-01 |
| **Related functional requirement(s)** | FR-01, FR-13 to FR-17 |
| **Actor(s)** | UT-01; UT-06 (secondary) |
| **Participating components** | CMP-01, CMP-04, CMP-10, CMP-11 |
| **Pre-condition(s)** | Course open. |
| **Post-condition(s)** | Source is ready and selectable. |

**Sequence diagram:**

Upload:

```mermaid
sequenceDiagram
    actor U as Student
    participant C as Client (CMP-11)
    participant A as SourcesApi
    participant D as PostgreSQL
    participant F as Storage
    participant Q as Queue (CMP-10)
    U->>C: Select a file
    C->>A: POST /courses/{id}/sources
    A->>D: get_own_course (CMP-01)
    alt Not a course of the student
        A-->>C: 404 not_found
    else File is larger than 32,000,000 bytes
        A-->>C: 413 file_too_large
    else Extension or content is not PDF, DOCX or PPTX
        A-->>C: 415 unsupported_format
    else Course has 20 sources
        A-->>C: 409 source_limit_reached
    else File is accepted
        A->>D: Save the new key in storage_deletions
        A->>F: write(key, data)
        alt Storage does not answer
            A-->>C: 503 storage_unavailable
        else File is stored
            A->>D: Add the source and the job, remove the key from storage_deletions
            A->>Q: enqueue(job_id)
            A-->>C: 202 with status processing
        end
    end
    C-->>U: Processing, or the reason of the error
```

Processing:

```mermaid
sequenceDiagram
    actor U as Student
    participant C as Client (CMP-11)
    participant A as SourcesApi
    participant W as Worker (CMP-10)
    participant J as SourceJob
    participant F as Storage
    participant E as EVREN
    participant D as PostgreSQL
    W->>J: process_source(job, deadline)
    J->>D: Read the source of the job
    J->>F: read(key)
    J->>J: Parse by format, make_passages, find_toc (only PDF)
    alt File is broken, encrypted or has no readable text
        J-->>W: JobError with the code
        W->>D: Set the job and the source to failed
    else Text was found
        J->>E: embed_texts, 32 passages in one request
        alt EVREN does not answer
            J-->>W: JobError ai_unavailable
            W->>D: Set the job and the source to failed
        else Vectors are complete
            J->>D: Save passages and table of contents, set the source to ready
            J-->>W: Done
            W->>D: Set the job to done
        end
    end
    loop Until the source is ready or failed
        C->>A: GET /sources/{id}
        A-->>C: Status, failure code and message
    end
    C-->>U: Ready, or failed with the reason
```

**Main success flow:**

1. API checks course, size, format and 20-source cap, writes a recovery key to `storage_deletions`, uploads to Cloud Storage, then atomically creates the source and job and enqueues (`202`).
2. Worker parses (with selective EVREN `dots-ocr` and `pypdf` fallback, Planned), extracts PDF ToC, embeds via EVREN, saves passages and sets `ready`.

**Alternative / exception flows:**

- **A1** source deletion removes passages/citations and queues file cleanup while keeping answer history.
- **A2** teacher upload shares source via `source_shares` (Planned).
- **E1** `413/415/409` with Turkish message.
- **E2** `no_readable_text`, `unreadable_file`, `encrypted_file`.
- Storage error `503`.
- EVREN retries twice then `ai_unavailable`.
- More than 2 min fails with `timeout`.

#### 3.2.6 UC-05 — Ask a question about my sources (critical)

| Field | Description |
|---|---|
| **Use case ID** | UC-05 |
| **Use case name** | Ask a question about my sources |
| **Related Project Plan task(s)** | T-04, T-08 |
| **Related functional requirement(s)** | FR-18 to FR-20 |
| **Actor(s)** | UT-01; UT-05 (secondary) |
| **Participating components** | CMP-01, CMP-05, CMP-09, CMP-11 |
| **Pre-condition(s)** | Ready source exists. |
| **Post-condition(s)** | Cited answer saved in conversation history. |

**Sequence diagram:**

```mermaid
sequenceDiagram
    actor U as Student
    participant C as Client (CMP-11)
    participant A as QuestionsApi
    participant R as Retriever
    participant E as EVREN
    participant D as PostgreSQL
    participant G as Gateway (CMP-09)
    participant M as MarkerFilter
    U->>C: Select sources and ask
    C->>A: POST /courses/{id}/questions
    A->>D: Check the course and the sources
    alt Source is unknown
        A-->>C: 404 source_not_found
    else Source is not ready
        A-->>C: 409 source_not_ready
    else Sources are ready
        A->>D: Commit, the connection goes back to the pool
        A->>G: check_limits(student_id)
        alt Token limit is reached
            A-->>C: 429 token_limit_reached with resets_at
        else Request is accepted
            A-->>C: Start of the event stream
            A->>R: find(student_id, source_ids, question)
            R->>E: Embed the question
            R->>D: Read the nearest top_k passages
            R->>E: rerank(question, passages)
            R-->>A: Passages that fit, best first
            alt No passage fits
                A->>D: Save the question without an answer
                A-->>C: answer.done, has_answer false
            else Passages fit
                A->>G: stream(prompt with numbered passages)
                loop Each part of the answer
                    G-->>A: Text part
                    A->>M: feed(part)
                    M-->>A: Checked text, empty before the first valid marker
                    A-->>C: answer.delta
                end
                alt Valid citation found
                    A-->>C: answer.citations
                    A->>D: Save the question, answer and citations
                    A-->>C: answer.done, has_answer true
                else No valid citation or CEVAP_YOK
                    A->>D: Save the question without an answer
                    A-->>C: answer.done, has_answer false
                end
            end
            opt EVREN or the gateway fails
                A-->>C: error event, nothing is saved
            end
        end
    end
    C-->>U: Answer with citations, or a message
    U->>C: Click a citation
    C->>A: GET /passages/{id} (PassagesApi)
    A-->>C: Text and location of the passage
```

**Main success flow:**

1. API verifies ready sources (own or teacher-shared), releases DB connection, checks token limits, and starts SSE streaming (90% start within 20s, NFR-09, issue #158).
2. `Retriever` embeds (combining `previous + current` in multi-turn conversations, Planned), retrieves via pgvector, and reranks.
3. Gateway streams numbered citations filtered by `MarkerFilter`, saves the answer, and clicking `[n]` opens the passage drawer.

**Alternative / exception flows:**

- **A1** no fitting passage or `CEVAP_YOK` / missing valid marker returns `has_answer: false` without hallucinating (NFR-07).
- **E1** `429 token_limit_reached` with `resets_at`.
- **E2** fallback then `ai_unavailable` event.
- Invalid/unready source returns `404`/`409`.

#### 3.2.7 UC-06 — Get a summary PDF

| Field | Description |
|---|---|
| **Use case ID** | UC-06 |
| **Use case name** | Get a summary PDF |
| **Related Project Plan task(s)** | T-05, T-01 |
| **Related functional requirement(s)** | FR-01, FR-21, FR-25 |
| **Actor(s)** | UT-01; UT-05, UT-06 (secondary) |
| **Participating components** | CMP-01, CMP-06, CMP-09, CMP-10, CMP-11 |
| **Pre-condition(s)** | Ready source exists. |
| **Post-condition(s)** | Summary PDF saved in the course. |

**Sequence diagram:**

```mermaid
sequenceDiagram
    actor U as Student
    participant C as Client (CMP-11)
    participant A as API
    participant D as PostgreSQL
    participant W as Worker (CMP-10)
    participant J as SummaryJob
    participant G as Gateway (CMP-09)
    participant T as Tectonic
    participant F as Cloud Storage
    U->>C: Ask for a summary of selected sources
    C->>A: POST /courses/{id}/summaries
    A->>D: Check sources ready and token limit, add job (waiting)
    A-->>C: 202 with the job
    W->>J: run_summary(job, deadline)
    J->>D: Read passages (at most 12,000 tokens)
    J->>G: complete(purpose = summary)
    G-->>J: JSON
    J->>J: Check JSON, escape texts, fill template
    J->>T: Compile (no network, no shell, 20 s)
    alt PDF ready in 2 minutes
        J->>F: Store PDF
        J->>D: pdf_storage_key, job done
    else Invalid JSON, compile error, AI not available or 2 minutes over
        J->>D: Job failed with code and Turkish message
    end
    loop Until done or failed
        C->>A: GET /jobs/{id}
    end
    U->>C: Open the PDF
    C->>A: GET /summaries/{id}/pdf
    A->>F: Read PDF
    A-->>C: application/pdf
```

**Main success flow:**

1. Student (or teacher for shared summaries) selects sources, optional `topic_ids`, `style` and `custom_prompt` (≤800 chars; Planned).
2. API checks sources and token limit and returns `202`.
3. Worker calls gateway for structured Turkish JSON, escapes text into the fixed LaTeX template, compiles via Tectonic (no network/shell), stores the PDF and marks `done`.

**Alternative / exception flows:**

- **A1** job continues if user leaves.
- **E1** `invalid_ai_output`, `pdf_compile_failed`, `ai_unavailable` or >2 min `timeout` fails with Turkish message and `POST /jobs/{id}/retry` (FR-25).
- **Limit reached** returns `429` before queuing.

#### 3.2.8 UC-07 — Take a quiz

| Field | Description |
|---|---|
| **Use case ID** | UC-07 |
| **Use case name** | Take a quiz |
| **Related Project Plan task(s)** | T-05, T-01 |
| **Related functional requirement(s)** | FR-22 to FR-26 |
| **Actor(s)** | UT-01; UT-05, UT-06 (secondary) |
| **Participating components** | CMP-01, CMP-06, CMP-09, CMP-10, CMP-11 |
| **Pre-condition(s)** | Ready source exists. |
| **Post-condition(s)** | Quiz answers, score and citations saved. |

**Sequence diagram:**

```mermaid
sequenceDiagram
    actor U as Student
    participant C as Client (CMP-11)
    participant A as API
    participant D as PostgreSQL
    participant J as QuizJob (in the worker)
    participant G as Gateway (CMP-09)
    U->>C: Ask for a quiz of selected sources
    C->>A: POST /courses/{id}/quizzes
    A->>D: Check sources and token limit, add job
    A-->>C: 202 with the job
    J->>D: Read passages and topics of the course
    J->>G: complete(purpose = quiz)
    G-->>J: JSON questions
    J->>J: Keep questions with a real topic, passage and 4 options
    alt 5 to 10 valid questions
        J->>D: Save questions and options, job done
    else Fewer than 5
        J->>D: Job failed (invalid_ai_output)
    end
    C->>A: GET /quizzes/{id}
    A-->>C: Questions without the correct options
    U->>C: Answer and submit
    C->>A: POST /quizzes/{id}/submission
    alt First submission
        A->>D: Save answers, score and time in one transaction
        A-->>C: Score, correct options, citations, topic scores
    else Already submitted
        A-->>C: 409 quiz_already_submitted
    end
```

**Main success flow:**

1. API queues quiz job (`202`).
2. Worker requests 5–10 Bloom-rubric JSON questions (with Pydantic validation retry, Planned), validates topics/passages and shuffles 4 options.
3. API hides correct options until `POST /quizzes/{id}/submission`, then saves answers/score atomically and returns correct options, citations and topic scores (FR-23, FR-24).

**Alternative / exception flows:**

- **A1** flashcards (FR-26) deferred.
- **A2** teacher preview (remove question / regenerate quiz) and class/student assignment (`due_at`, Planned).
- **E1** <5 valid questions, `ai_unavailable` or >2 min fails with retry (FR-25).
- Repeat submit returns `409`.
- Unanswered counts wrong.
- Deleted source clears citation while keeping question text.

#### 3.2.9 UC-08 — Follow my weekly study plan (critical)

| Field | Description |
|---|---|
| **Use case ID** | UC-08 |
| **Use case name** | Follow my weekly study plan |
| **Related Project Plan task(s)** | T-06 |
| **Related functional requirement(s)** | FR-27 to FR-29, FR-31 |
| **Actor(s)** | UT-01 |
| **Participating components** | CMP-01, CMP-07, CMP-11 |
| **Pre-condition(s)** | Current week's plan exists (UC-12). |
| **Post-condition(s)** | Hours, steps, adherence and teacher notes shown. |

**Sequence diagram:**

```mermaid
sequenceDiagram
    actor U as Student
    participant C as Client (CMP-11)
    participant A as API
    participant D as PostgreSQL
    U->>C: Open the weekly plan
    C->>A: GET /study-plans/current
    A->>D: Plan of this week (Monday in Europe/Istanbul)
    alt No plan yet
        A-->>C: 404 plan_not_created
    else Plan exists
        D-->>A: Plan, items, steps
        A-->>C: StudyPlan with grades_read_at
        alt Status ready
            C-->>U: Topics with rate, class average if used, hours and steps
        else Status no_weak_topics
            C-->>U: No weak topic, a suggestion to take a quiz
        else Status no_grades
            C-->>U: The plan comes with the first grades
        end
    end
```

**Main success flow:**

1. API reads the stored Monday plan (fast, no recompute) and returns weak topics with success rates, class average (class rule only), hours, steps, `grades_read_at`, deferred backlog and teacher notes (Planned).
2. Students check off steps (`PATCH`), view past weeks (`GET /study-plans`) and adjust weekly hour cap (Planned).

**Alternative / exception flows:**

- **A1** no weak topics receives a 2–3h `maintenance` reinforcement plan (Planned; built v1 shows `no_weak_topics`).
- **E1** `no_grades`.
- Missing plan returns `404 plan_not_created` until `generate_plans_for_missing_students` runs.

#### 3.2.10 UC-09 — Monitor my students

| Field | Description |
|---|---|
| **Use case ID** | UC-09 |
| **Use case name** | Monitor my students |
| **Related Project Plan task(s)** | T-07, T-02 |
| **Related functional requirement(s)** | FR-07, FR-32, FR-34 |
| **Actor(s)** | UT-02 |
| **Participating components** | CMP-01, CMP-08, CMP-11 |
| **Pre-condition(s)** | Teacher has assigned students. |
| **Post-condition(s)** | Only assigned students in teacher's subject shown. |

**Sequence diagram:**

```mermaid
sequenceDiagram
    actor U as Teacher
    participant C as Client (CMP-11)
    participant X as Access check (CMP-01)
    participant A as DashboardApi
    participant S as Dashboard
    participant D as PostgreSQL
    U->>C: Open the dashboard
    C->>X: GET /dashboard/students
    X->>D: Read the user and the role
    X->>A: list_dashboard_students(staff)
    A->>S: list_student_performances
    S->>D: Read the assigned students in the subject
    alt No assigned students
        A-->>C: 200 with an empty list
        C-->>U: No students yet, contact the administrator
    else Students found
        S->>D: Sum the points of each student and topic
        A-->>C: 200 with the success rates
        C-->>U: Students with topic success rates
    end
    Note over C: The first period is the current month
    U->>C: Choose a period
    C->>X: GET /dashboard/token-usage with from and to
    X->>A: get_dashboard_token_usage(staff)
    alt Period is not valid
        A-->>C: 422 validation_error
        C-->>U: Error message
    else Period is valid
        A->>S: list_token_usage
        S->>D: Sum the tokens of the assigned students
        A-->>C: 200 with tokens and requests
        C-->>U: Token usage of each student
    end
    U->>C: Open one student
    C->>X: GET /dashboard/students/{id}
    X->>A: get_dashboard_student(staff)
    A->>S: get_student_performance
    S->>D: Read the student, only if assigned
    alt Student is not assigned
        A-->>C: 404 not_found
        C-->>U: This student is not available
    else Student is assigned
        A-->>C: 200 with the success rates
        C-->>U: Details of the student
    end
```

**Main success flow:**

1. CMP-01 verifies role.
2. `Dashboard` returns only assigned students in the teacher's subject with official topic rates, trend indicators (`↑/↓/→`) and separate assigned-quiz scores (Planned).
3. On `UI-10`, the teacher views own-subject token analytics plus each student's overall monthly quota % (Planned).
4. Teacher can also add subject study-plan notes and generate student activation codes (Planned).

**Alternative / exception flows:**

- **A1** no assigned students returns empty list.
- **E1** unassigned student returns `404`.
- Other subject or student role returns `403`.
- Invalid date range returns `422`.
- Ungraded students show "no data" rather than `0%`.

#### 3.2.11 UC-10 — Monitor students across subjects

| Field | Description |
|---|---|
| **Use case ID** | UC-10 |
| **Use case name** | Monitor students across subjects |
| **Related Project Plan task(s)** | T-07, T-02 |
| **Related functional requirement(s)** | FR-07, FR-33, FR-34 |
| **Actor(s)** | UT-03 |
| **Participating components** | CMP-01, CMP-08, CMP-11 |
| **Pre-condition(s)** | Administrator has assigned students. |
| **Post-condition(s)** | Assigned students' results and analytics shown. |

**Sequence diagram:**

This use case has the same requests and checks as UC-09. The diagram shows only the differences.

```mermaid
sequenceDiagram
    actor U as Administrator
    participant C as Client (CMP-11)
    participant A as DashboardApi
    participant S as Dashboard
    participant D as PostgreSQL
    U->>C: Open the dashboard
    C->>A: GET /dashboard/students
    A->>S: list_student_performances
    S->>D: Read the students of the administrator
    S->>D: Sum the points in all subjects
    A-->>C: 200 with the success rates
    C-->>U: Students with the topics of all subjects
    U->>C: Choose a subject and a class
    C-->>U: Only the rows that fit
    U->>C: Choose a period
    C->>A: GET /dashboard/token-usage with from and to
    A->>S: list_token_usage
    S->>D: Sum the tokens of the students
    alt No AI requests in the period
        A-->>C: 200, each student has 0 tokens
        C-->>U: Zero usage
    else Requests found
        A-->>C: 200 with tokens and requests
        C-->>U: Token usage of each student
    end
```

**Main success flow:**

1. Same checks as UC-09, scoped to `StudentAdministrator` across all subjects.
2. Administrator filters performance by subject and class, and uses `UI-10` AI Token Analytics with date, class, course, student, purpose and role filters, anonymous school average (≥15 students) and CSV export (Planned).

**Alternative / exception flows:**

- **A1** no requests in period shows `0` tokens.
- Unassigned student returns `404`.
- Empty filter match shows Turkish message.

#### 3.2.12 UC-11 — Answer an AI request within the limits

| Field | Description |
|---|---|
| **Use case ID** | UC-11 |
| **Use case name** | Answer an AI request within the limits |
| **Related Project Plan task(s)** | T-08 |
| **Related functional requirement(s)** | FR-35 to FR-37 |
| **Actor(s)** | UT-01, UT-06; UT-05 (secondary) |
| **Participating components** | CMP-09 |
| **Pre-condition(s)** | Service sent an AI request. |
| **Post-condition(s)** | Answered or refused; tokens recorded with `course_id`. |

**Sequence diagram:**

```mermaid
sequenceDiagram
    participant V as Service (CMP-05, 06 or 07)
    participant G as Gateway
    participant T as UsageStore
    participant P as ProviderClient
    participant E as EVREN
    V->>G: stream or complete (student, purpose, messages, deadline)
    G->>T: student_tokens_since (month, day)
    alt Limit reached
        G-->>V: TokenLimitReached (resets_at)
    else Under both limits
        G->>T: provider_tokens_since (day)
        loop Primary model, then secondary model
            G->>P: Request with a time limit
            P->>E: Prompt
            alt Answer
                E-->>P: Text and token counts
                P-->>G: Answer
                Note over G: Stop the loop
            else 429, 5xx or connection error
                P-->>G: Error
                Note over G: Wait 1 second, try one more time, then next model
            else Time limit or wrong key
                P-->>G: Error
                Note over G: Next model at once
            end
        end
        alt One model answered
            G->>T: record (student, purpose, model, tokens)
            G-->>V: Answer
        else No model answered
            G-->>V: AiUnavailable
        end
    end
```

**Main success flow:**

1. Gateway checks student monthly (5M) and daily (700K) limits (teacher calls skip student quota), calls the primary EVREN model, records real tokens with `course_id` (FR-35) and returns the full or streamed answer.

**Alternative / exception flows:**

- **A1** failure/timeout falls back to secondary model (8s question first-token / 30s total; job per-request timeout tuned via EVREN spike from 45s toward 75–85s within 120s deadline).
- **E1** limit reached returns `TokenLimitReached` with `resets_at` (FR-37).
- **E2** all models fail returns `AiUnavailable`.
- `400` does not retry.
- Mid-stream drop records used tokens without fallback.
- EVREN 25M daily cap halts calls until 03:00 TR reset.

#### 3.2.13 UC-12 — Create the weekly study plans

| Field | Description |
|---|---|
| **Use case ID** | UC-12 |
| **Use case name** | Create the weekly study plans |
| **Related Project Plan task(s)** | T-06, T-03, T-08 |
| **Related functional requirement(s)** | FR-11, FR-27 to FR-30 |
| **Actor(s)** | UT-06; UT-04, UT-05 (secondary) |
| **Participating components** | CMP-03, CMP-07, CMP-09, CMP-10 |
| **Pre-condition(s)** | New week starts (Monday 06:00). |
| **Post-condition(s)** | Every student has this week's plan. |

**Sequence diagram:**

```mermaid
sequenceDiagram
    participant W as Worker (CMP-10)
    participant P as Planner (CMP-07)
    participant R as Portal Service (CMP-03)
    participant D as PostgreSQL
    participant G as Gateway (CMP-09)
    W->>D: Monday 06:00: a planning job for this week exists?
    alt No job yet
        W->>D: Add weekly_planning job
    end
    W->>P: run_weekly_planning(job_id, deadline)
    P->>R: get_class_grades for each class
    alt Portal answers
        R-->>P: Grades
        P->>D: Save grades, grades_read_at
    else PortalUnavailableError
        Note over P: Keep the stored grades and their date
    end
    P->>D: read_rates (one query)
    loop Phase 1, each student
        P->>D: Save plan with hours and default steps
    end
    par Phase 2, 5 students at the same time
        P->>G: complete(purpose = study_plan, 90 s)
        alt Valid steps
            P->>D: Replace the default steps
        else Limit reached, AI not available or invalid steps
            Note over P: Keep the default steps
        end
    end
```

**Main success flow:**

1. Worker checks every 30s after Monday 06:00 and enqueues one weekly job (unique per week).
2. Planner reads class grades (FR-11), runs one SQL rate/average query (FR-27–29), applies weekly hour cap, prior-week adherence and `maintenance` mode (Planned), saves default-step plans in Phase 1, then replaces steps via gateway in batches of 5 students in Phase 2.

**Alternative / exception flows:**

- **A1** portal unreachable keeps stored grades (`grades_read_at`).
- **E1** AI failure keeps default steps per student.
- Crashed worker is swept after 30 minutes while Phase 1 plans stay intact.

#### 3.2.14 UC-13 — Use Chiron on the phone

| Field | Description |
|---|---|
| **Use case ID** | UC-13 |
| **Use case name** | Use Chiron on the phone |
| **Related Project Plan task(s)** | T-12 |
| **Related functional requirement(s)** | FR-38 to FR-41 |
| **Actor(s)** | UT-01, UT-02, UT-03 |
| **Participating components** | CMP-01, CMP-04, CMP-06, CMP-11 |
| **Pre-condition(s)** | Android 10+ (WebView Chrome 111+) or iOS 16.4+ (NFR-16). |
| **Post-condition(s)** | Same account and data as web. |

**Sequence diagram:**

The mobile application uses the same pages and the same API as the web application. The diagram shows only the differences. Status: Designed (`design/mobile.md`).

```mermaid
sequenceDiagram
    actor U as User
    participant C as Mobile app (CMP-11)
    participant K as Secure storage
    participant A as API (CMP-01, CMP-04, CMP-06)
    participant P as Phone (file picker, PDF viewer)
    U->>C: Open the app
    C->>K: Read the refresh token
    alt No internet connection
        C-->>U: Offline message, the token stays
    else Token found
        C->>A: POST /auth/refresh with the token
        alt Token is valid
            A-->>C: 200 with a new token pair
            C->>K: Replace the refresh token
            C-->>U: Start page of the role
        else Token is not valid
            A-->>C: 401 unauthorized
            C->>K: Delete the token
            C-->>U: Login page
        end
    else No token
        C-->>U: Login page (UC-01)
        U->>C: Portal ID and password
        C->>A: POST /auth/login with client mobile
        A-->>C: 200 with the token pair
        C->>K: Save the refresh token
        C-->>U: Start page of the role
    end
    U->>C: Add a source
    C->>P: Open the file picker
    P-->>C: PDF, DOCX or PPTX file
    C->>A: POST /courses/{id}/sources (UC-04)
    A-->>C: 202 with status processing
    U->>C: Open a summary
    C->>A: GET /summaries/{id}/pdf with the access token
    A-->>C: PDF file
    C->>P: Save the file and open the viewer
    P-->>U: Summary PDF
```

**Main success flow:**

1. App reads the refresh token from Keychain/Keystore, rotates it in the request body (`client: mobile`), keeps access token in memory, uses native file picker for PDF/DOCX/PPTX upload (UC-04), and downloads summary PDFs locally before opening the phone viewer.

**Alternative / exception flows:**

- **A1** Android back closes dialogs/menus or navigates back (never reopens protected pages after logout).
- **E1** offline shows retry and keeps token.
- Upload disconnect refreshes source list.
- Cancelled picker shows no error.
- Logout clears token and local PDFs.

### 3.3 Data Flow Diagram

The diagrams extend the Requirements Analysis, section 5.3. The last part of this section lists the changes.

#### 3.3.1 Level 0 — Context Diagram

```mermaid
flowchart LR
    Stu[Student]
    Tea[Teacher]
    Adm[Administrator]
    P0(("0 Chiron"))
    Portal[School portal]
    AI[AI providers]
    Stu -- "login, activation/reset code, files, conversations, scoped requests, quiz answers, step checks, hour cap" --> P0
    P0 -- "session, courses, source status, cited answers, PDFs, quiz results, plans, history, teacher notes" --> Stu
    Tea -- "login, code requests, shared sources, quiz/summary assignments, study plan notes, period, filters" --> P0
    P0 -- "session, one-time codes, success rates, trends, assignment results, course token analytics, CSV" --> Tea
    Adm -- "login, code requests, assignment changes, deletions, import request, filters" --> P0
    P0 -- "session, one-time codes, import status, success rates, trends, course token analytics, CSV" --> Adm
    Portal -- "accounts, assignments, curriculum, grades" --> P0
    P0 -- "prompts, texts to embed, formula pages (dots-ocr)" --> AI
    AI -- "text, vectors, OCR text, token counts" --> P0
```

**Diagram notes:** Chiron is one system boundary containing the API, worker, databases and file storage. Only anonymized prompts and texts to embed leave Chiron to EVREN (no names, portal IDs or user IDs); Chiron never writes back to the school portal.

#### 3.3.2 Level 1 — Main System Processes

The Level 1 diagram has two parts, so that it is easy to read. The processes and the data stores have the same numbers in both parts. An arrow with two heads has the flows of both directions.

Part A — accounts, school data, sources and reports:

```mermaid
flowchart TB
    Adm[Administrator]
    Tea[Teacher]
    Stu[Student]
    Portal[School portal]
    AI[AI provider]
    P1("1 Manage accounts and access")
    P2("2 Import portal data")
    P3("3 Manage courses and sources")
    P7("7 Report results and usage")
    D1[("D1 Users and assignments")]
    D2[("D2 Curriculum and grades")]
    D3[("D3 Sources and passages")]
    D7[("D7 Token usage")]
    D8[("D8 Files")]
    Stu & Tea & Adm <-- "login, one-time codes, session" --> P1
    Tea & Adm -- "issue activation/reset codes" --> P1
    Adm -- "assignment changes, deletions" --> P1
    P1 <-- "accounts, assignments, code hashes" --> D1
    P1 -- "files to delete" --> D8
    P1 -- "student login" --> P2
    Adm <-- "import request, import status" --> P2
    Portal -- "accounts, assignments, curriculum, grades" --> P2
    P2 -- "accounts, assignments" --> D1
    P2 -- "curriculum, grades" --> D2
    Stu & Tea <-- "files, shared sources, courses, source status" --> P3
    D2 -- curriculum --> P3
    P3 <-- "sources, source shares, passages" --> D3
    P3 <-- "source files" --> D8
    P3 <-- "texts to embed, formula pages (dots-ocr), vectors" --> AI
    D1 -- assignments --> P7
    D2 -- grades --> P7
    D7 -- "course/student usage" --> P7
    Tea & Adm <-- "period, filters, success rates, trends, UI-10 analytics, CSV" --> P7
```

Part B — functions that use the AI provider:

```mermaid
flowchart TB
    Stu[Student]
    Tea[Teacher]
    Portal[School portal]
    AI[AI provider]
    P4("4 Answer questions")
    P5("5 Generate summaries and quizzes")
    P6("6 Plan study weeks")
    D1[("D1 Users and assignments")]
    D2[("D2 Curriculum and grades")]
    D3[("D3 Sources and passages")]
    D4[("D4 Conversations and questions")]
    D5[("D5 Summaries, quizzes and assignments")]
    D6[("D6 Study plans and notes")]
    D7[("D7 Token usage")]
    D8[("D8 Files")]
    Stu <-- "conversations, questions, cited answers" --> P4
    Stu <-- "scoped requests, quiz answers, PDFs, quiz results" --> P5
    Tea <-- "teacher quiz/summary drafts, publish, assignment results" --> P5
    Stu <-- "hour cap, step checks, weekly plan, history" --> P6
    Tea -- "subject study plan notes" --> P6
    Portal -- grades --> P6
    D3 -- "own and shared passages" --> P4 & P5
    P4 <-- "conversations, questions, answers" --> D4
    P5 <-- "summaries, quizzes, assignments" --> D5
    P5 <-- "summary PDFs" --> D8
    P6 <-- grades --> D2
    P6 <-- "classes, hour cap" --> D1
    P6 <-- "plans, adherence, notes" --> D6
    P4 & P5 & P6 <-- "prompts, text, token counts" --> AI
    P4 <-- "texts to embed, vectors" --> AI
    P4 & P5 & P6 <-- "course_id, actor tokens" --> D7
```

| Process ID | Process name | Input data flows | Output data flows | Related data store(s) | Related FR / UC ID(s) |
|---|---|---|---|---|---|
| 1 | Manage accounts and access | Login, one-time codes, code requests, assignment changes, deletions | Session, one-time codes, files to delete | D1, D8 | FR-02 to FR-09 / UC-01, UC-02 |
| 2 | Import portal data | Import request, portal records | Import status, accounts, curriculum, grades | D1, D2 | FR-10 to FR-12 / UC-01 to UC-03 |
| 3 | Manage courses and sources | Files, shared sources, curriculum, vectors, OCR text | Courses, source status, texts to embed, formula pages | D2, D3, D8 | FR-10, FR-13 to FR-17 / UC-03, UC-04 |
| 4 | Answer questions | Conversations, questions, passages, vectors, AI text | Cited answers, prompts, texts to embed | D3, D4, D7 | FR-18 to FR-20, FR-35 to FR-37 / UC-05, UC-11 |
| 5 | Generate summaries and quizzes | Scoped requests, teacher drafts, quiz answers, passages, AI text | PDFs, quiz results, assignment results, prompts | D3, D5, D7, D8 | FR-21 to FR-25 / UC-06, UC-07, UC-11 |
| 6 | Plan study weeks | Grades, classes, hour cap, step checks, teacher notes, AI text | Plan, history, prompts | D1, D2, D6, D7 | FR-27 to FR-31 / UC-08, UC-12 |
| 7 | Report results and usage | Period, filters, assignments, grades, usage | Success rates, trends, token analytics, CSV | D1, D2, D7 | FR-32 to FR-34 / UC-09, UC-10 |

**Diagram notes:** D8 is Cloud Storage (Process 1 queues deletions via `storage_deletions`). All flows balance with Level 0.

#### 3.3.3 Level 2 — Plan Study Weeks

| Field | Description |
|---|---|
| **Parent process ID and name** | 6 — Plan study weeks |
| **Related Project Plan subtask** | T-06 / WBS-6.1, WBS-6.3 |
| **Related use case(s)** | UC-08, UC-12 |
| **Related functional requirement(s)** | FR-11, FR-27 to FR-31 |
| **Reason for decomposition** | The plan is the main request of the customer. Its rules must be easy to explain. |

```mermaid
flowchart TB
    Portal[School portal]
    AI[AI providers]
    Stu[Student]
    Tea[Teacher]
    D1[("D1 Users and assignments")]
    D2[("D2 Curriculum and grades")]
    D6[("D6 Study plans and notes")]
    D7[("D7 Token usage")]
    S1("6.1 Read latest grades")
    S2("6.2 Compute rates and class averages")
    S3("6.3 Mark weak topics / maintenance")
    S4("6.4 Rank, cap hours & defer backlog")
    S5("6.5 Write study steps")
    S6("6.6 Save plan")
    S7("6.7 Show plan, checklist & history")
    S8("6.8 Add teacher note")
    Portal -- grades --> S1
    S1 -- grades --> D2
    D2 -- grades --> S2
    D1 -- classes --> S2
    S2 -- "rates, averages" --> S3
    D6 -- "past-week adherence" --> S3 & S4
    D1 -- "weekly hour cap" --> S4
    S3 -- "weak or maintenance topics" --> S4
    S4 -- "capped hours, deferred backlog" --> S6
    S6 -- "plans with default steps" --> D6
    D6 -- "active topics, hours" --> S5
    S5 -- prompts --> AI
    AI -- "text, token counts" --> S5
    S5 <-- tokens --> D7
    S5 -- "AI steps" --> D6
    Tea -- "subject study plan notes" --> S8
    S8 -- notes --> D6
    S7 <-- "plans, notes, history, step checks" --> D6
    S7 -- "hour cap" --> D1
    S7 <-- "plan, step checks, hour cap" --> Stu
```

| Subprocess ID | Subprocess name | Input data | Output data | Purpose |
|---|---|---|---|---|
| 6.1 | Read latest grades | Portal grades | Stored grades | Use the newest results. Keep the old grades if the portal does not answer. |
| 6.2 | Compute rates and class averages | Grades, classes | Rates, averages | One success rate for each student and topic (FR-27) |
| 6.3 | Mark weak topics / maintenance | Rates, averages, past-week adherence | Weak or maintenance topics | Rules of FR-28; maintenance mode if no topic is weak |
| 6.4 | Rank, cap hours and defer backlog | Weak or maintenance topics, adherence, hour cap | Capped hours, deferred backlog | 1 to 4 hours for each topic (FR-29), within the weekly cap |
| 6.6 | Save plan | Capped hours, deferred backlog | Plans with default steps | One plan for each student and week (FR-30). Every student has a plan before the AI runs. |
| 6.5 | Write study steps | Active topics, hours, AI text | AI steps, prompts, tokens | Replace the default steps. If the AI gives none, the default steps stay. |
| 6.7 | Show plan, checklist and history | Plans, notes, history, step checks, hour cap | Plan of the week, step checks, hour cap | UC-08 |
| 6.8 | Add teacher note | Subject study plan notes | Notes | A teacher guides an assigned student (UC-09) |

**Diagram notes:** Subprocesses 6.1–6.4 compute rates, weak topics and hours deterministically (keeping stored grades if the portal is down). Subprocess 6.6 saves default-step plans before 6.5 replaces steps via AI, guaranteeing every student has a plan within 30 minutes even if AI fails. Flows balance with Level 1 Process 6.

#### DFD Updates from Requirements Analysis

| Diagram / process affected | Change from Requirements Analysis | Reason for change | Related requirement or design component |
|---|---|---|---|
| Level 0; Level 1, processes 3 and 4 | Added: texts to embed go to the AI provider, and vectors come back | The embedding model runs on EVREN, not in Chiron | FR-16, FR-18 / CMP-04, CMP-05 |
| Level 1 | The diagram has two parts. The numbers stay the same. | One diagram was too large to read | All components |
| Level 1, data store D8 | Added: files, with flows to processes 1, 3 and 5 | Files are in Cloud Storage, not in the database. An account deletion also deletes the files. | FR-09, FR-13, FR-17, FR-21 / CMP-02, CMP-04, CMP-06 |
| Level 1, process 6; Level 2, subprocess 6.2 | Added: classes from D1 | The class average needs the class of each student | FR-27, FR-28 / CMP-07 |
| Level 2, subprocesses 6.5 and 6.6 | Changed order: the plan is saved with default steps first, and the AI steps replace them later | All students have a plan when the AI fails, and the run ends inside 30 minutes | FR-29, FR-30 / CMP-07 |
| Level 0; Level 1, processes 1, 3–7 | Added one-time activation/reset codes, teacher source sharing (`source_shares`) and selective `dots-ocr`, multi-turn conversations, scoped summaries, teacher quiz/summary assignments, study plan notes, and course-level AI token analytics (`UI-10`) | Security hardening (FR-02), TA customer meeting requests (`customer-requests`) and product usability improvements | FR-02, FR-18, FR-21–24, FR-28–34 / CMP-01, CMP-04 to CMP-09, CMP-11 |
| Level 2, subprocesses 6.3–6.8 | Added previous-week adherence input, teacher notes (6.8), weekly hour cap (default 10h) with deferred backlog, and maintenance mode when no weak topics exist | Prevent impossible weekly workloads and give high-performing students actionable reinforcement | FR-28 to FR-31 / CMP-07 |

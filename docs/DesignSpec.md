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
| **Document version** | 1.0 |

---

## Change Log

| Version | Date | Author(s) | Section(s) affected | Change type | Description of change |
|---|---|---|---|---|---|
| 1.0 | 2026-12-20 | Burak Emre Polat, Metin Furkan Amarat | Whole document | Added | First version. |

---

## 1. Introduction

Chiron is an AI study assistant for EBA-like Turkish school portals. Students get cited answers, summary PDFs, quizzes and weekly study plans from their own sources. Teachers and administrators follow the results and the AI usage of their students.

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

The client talks only to the API. It uses REST with JSON, and a server-sent event stream for answers. The API writes each long task to PostgreSQL as a job and puts the job ID in Redis. The worker takes the ID, reads the job from PostgreSQL and saves the result there. The client asks the API for the job status. So a slow AI request does not block the API (FR-01).

Both processes read and write PostgreSQL and Cloud Storage directly. The API reads the grades of a student at login. The worker reads the portal for imports and weekly plans. Both send requests to EVREN: the API for questions, the worker for all other tasks.

All parts run on Google Cloud in the region `europe-west1` (Belgium). `design/deployment.md` gives the details and the cost.

| Part | Where it runs |
|---|---|
| Client application | The browser loads it from the API service. So the web application and the API have one address, and the refresh cookie works. The mobile applications have the same pages inside Capacitor. |
| API process | Cloud Run service: 1 vCPU, 1 GiB, at most 20 requests at the same time, 0 to 2 instances |
| Worker process | Cloud Run worker pool: 1 instance, 2 GiB, 5 jobs at the same time |
| PostgreSQL | Cloud SQL for PostgreSQL 17 (`db-g1-small`, 50 connections), pgvector 0.8.5 |
| Redis | Memorystore for Valkey, with a private address only |
| Cloud Storage | One private bucket |

The API and the worker use one Docker image. GitHub Actions deploys `main` after all checks pass (NFR-25): first the migrations, then the API and the worker. Each process opens at most 6 database connections.

The database and the files are in Belgium, and EVREN is in Turkey. Before real student data, the team needs a KVKK decision for the data in Belgium.

**Architectural decisions and constraints:**

The architecture is client-server with layers. The client has the pages. The API layer (`app/api`) has the endpoints. The service layer (`app/services`, `app/ai`) has the rules. The data layer (`app/db`) has the tables. A layer uses only the layers below it.

| Decision | Alternative | Reason | Requirements |
|---|---|---|---|
| One backend code base with two processes | Microservices | A team of five can build and test one code base. The worker can still grow alone. | FR-01, NFR-18 |
| REST API with a written contract first (OpenAPI) | Endpoints first, contract later | The web and the mobile application use one contract. Tests compare the code with it. | NFR-26 |
| PostgreSQL with pgvector | A separate vector database | One transaction deletes a source and its vectors. There is one system less to run. | FR-17, NFR-06 |
| Redis has only job IDs, PostgreSQL has the jobs | Jobs only in Redis | A Redis failure does not lose a job. The worker finds waiting jobs again. | FR-01, NFR-18 |
| Own sessions: JWT for 15 minutes and a rotated refresh token | External identity service | Users activate an account with a portal ID, not with an e-mail. User data stays in Chiron. | FR-02 to FR-04, NFR-01 |
| All prompts go through one gateway | Each service calls the provider | Fallback, token records and limits are in one place. | FR-35 to FR-37, NFR-17 |
| Capacitor for the mobile applications | Native applications | The mobile applications use the pages of the web application. | FR-38, NFR-16 |

**Token limits** (team decision, 19.12.2026). Each student can use 5,000,000 tokens in a calendar month and 700,000 tokens in a day. The day of a student starts at 03:00 Turkish time, when the EVREN quota resets. With 30 students, the daily limit gives at most 21 million tokens. This is 84% of the daily quota of EVREN (25 million tokens). The rest is for embeddings, development and the weekly plans. If the day of a student started at 00:00, one EVREN day could get the tokens of two student days (42 million). Note: `design/gateway.md` section 5.3.

**Known limits:**

- A person who knows a portal ID can activate that account first (FR-02). This is acceptable with mock data. A one-time code is necessary before real use.
- An access token works until it expires, also after a logout. This is at most 15 minutes.
- Both models run on EVREN. If EVREN stops, no AI function works, but the rest of Chiron works.
- The second model is slow. A question that uses it can start after the 20 seconds of NFR-09.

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

**Component diagram notes:**

The API entry point checks each request and calls one service. CMP-01 gives the user, the role check and the course check to all endpoints. The worker (CMP-10) runs the same services as the API, without the API layer. Services that need a long task add a job with the queue of CMP-10.

The coupling is low for three reasons. No service calls the API layer. Only the gateway (CMP-09) sends prompts to a language model. Only the Portal Service (CMP-03) knows the portal, so a change to a real portal changes one component.

The diagram does not show the data stores. All backend components use PostgreSQL. CMP-01 and CMP-10 use Redis. CMP-04 and CMP-06 use Cloud Storage.

#### Component and Service Responsibilities

| Component ID | Component | Responsibility | Input | Output | Requirements | Status | Source |
|---|---|---|---|---|---|---|---|
| CMP-01 | Auth and Access Service | Activation, login, sessions, rate limits, role and data checks | Portal ID, password, tokens | Token pair, user, `401` or `403` | FR-02 to FR-07 | Built | `design/sessions.md` |
| CMP-02 | Assignment and Account Service | Assignments of a group, account deletion | Changes of an administrator | Assignment tree, files to delete | FR-08, FR-09 | Built | `design/assignments.md` |
| CMP-03 | Portal Service | Reads the portal through an adapter, imports accounts and grades | Portal records | Accounts, curriculum, grades | FR-10 to FR-12 | Designed | `design/portal-data.md`; the adapter and the setup import are built, the import job and the grade read are in PR #144 |
| CMP-04 | Source Service | Upload, parsing, passages, embedding, deletion of a source | PDF, DOCX or PPTX file | Passages, source status | FR-13 to FR-17 | Built for PDF; FR-14 is Designed (issue #168) | `design/rag.md`, `design/sources.md` |
| CMP-05 | Question Service | Search, citations, "no answer", history | Question, selected sources | Cited answer stream | FR-18 to FR-20 | Designed | `design/rag.md`, code in PR #126 |
| CMP-06 | Summary and Quiz Service | Summary PDF, quiz, score | Selected sources, quiz answers | PDF, quiz, score | FR-21 to FR-25; FR-26 is not in v1.0 | Designed | `design/summary-quiz.md` |
| CMP-07 | Study Planner Service | Success rates, weak topics, hours, steps | Grades | Weekly plan | FR-27 to FR-31 | Built | `design/study-planner.md` |
| CMP-08 | Dashboard Service | Success rates and token usage of assigned students | Filters, period | Tables for teachers and administrators | FR-32 to FR-34 | Built | `design/dashboard.md` |
| CMP-09 | LLM Gateway | Model fallback, token records, limits | Prompt, student, purpose | Answer, token record | FR-35 to FR-37 | Built | `design/gateway.md` |
| CMP-10 | Job Queue and Worker | Runs and watches background jobs | Job ID | Job status | FR-01, FR-25 | Built | Code in `app/worker`; `design/deployment.md` section 5 |
| CMP-11 | Client Application | Turkish interface for the three roles on web, Android and iOS | User actions | Pages, API requests | FR-06, FR-38 to FR-41 | Web pages are Built, mobile applications are Designed | `design/frontend-foundation.md`, `design/mobile.md` |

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

`AuthApi` has the four public endpoints. `Passwords` makes Argon2id hashes and refuses common passwords. `RateLimit` counts attempts in Redis and raises `TooManyAttempts`. `Sessions` signs the access token and keeps only the SHA-256 hash of a refresh token. All tokens of one login have the same `family_id`, so a logout ends one device.

`Deps` is the access check of all other endpoints. It reads the role from the database on every call, not from the token (NFR-03). Status: Built. Note: `design/sessions.md`.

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

The three assignment tables are independent. So a teacher can move to another administrator, and the students stay (UC-02 A3). `has_student` and `has_teacher` check the group and lock the row until the end of the change.

`Deletion` deletes a user in one transaction. The database deletes all rows of the user. The keys of the files go to `StorageDeletion`, because the database cannot delete files in Cloud Storage. A job of CMP-04 deletes them later. Status: Built. Note: `design/assignments.md`.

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

`PortalAdapter` is the only connection to the school portal. The other components do not know which portal is behind it. `MockPortal` reads JSON files with mock data (NFR-05). A real adapter can replace it. Each operation raises `PortalUnavailableError` when the portal is not reachable.

`import_portal` reads all portal data first. Then it writes the data in one transaction, so a failed import changes nothing. A second import adds only what is new: accounts with their assignments and grades, classes, courses, units, topics and assessments. It does not change the assignments of existing users, because administrators change them in Chiron (FR-08). `run_import_job` runs the import in the worker (CMP-10).

`read_student_grades` runs at activation and at login (FR-11). It replaces the stored grades of the student and saves the time of the read. If the portal is not reachable, the student keeps the last grades, and the login continues (UC-01 E3). The weekly run of CMP-07 reads the grades of each class.

Status: The adapter and the setup import are built (PR #143). The import job and the grade read are in review (PR #144). Note: `design/portal-data.md`.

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

`SourcesApi` checks and stores a file. `SourceJob` runs in the worker. It calls the parser of the file format, the splitter, the table of contents finder (only for a PDF) and the embedder, and saves their results in one transaction. So a source is `ready` with all its passages, or it has none.

A passage is a paragraph of at most 512 tokens with its location. The location is the page of a PDF, the slide of a PPTX or the nearest heading of a DOCX (FR-18). A passage never crosses a page, a slide or a heading. `TocFinder` reads the table of contents of a PDF with more than 50 pages. `Embedder` sends the texts to EVREN directly, not through the gateway (CMP-09), because it is not a language model request. CMP-05 uses the same embedder for questions.

`Storage` is an interface. `GcsStorage` uses Cloud Storage. `LocalStorage` uses a folder for development and tests. `Cleanup` is a loop in the worker. Every 5 minutes it deletes the files in `StorageDeletion` that are older than 45 minutes. Status: Built for PDF (PR #138), Designed for DOCX and PPTX. Notes: `design/sources.md`, `design/rag.md`.

**DOCX and PPTX (FR-14, "Should").** On 14.12.2026 we decided to accept only PDF. On 19.12.2026 we changed this decision: Chiron also accepts DOCX and PPTX, with the same limits as PDF. The code is not written yet (issue #168).

Chiron accepts only files with the extension `.pdf`, `.docx` or `.pptx`. It does not accept `.zip` files. The API checks the extension and the content, and both must match. So a `.zip` file with a new name is also refused.

| Extension | Content check at the upload | Library | Location of a passage |
|---|---|---|---|
| `.pdf` | The file starts with `%PDF-` | pypdf | Page |
| `.docx` | The file has the Word document part `word/document.xml` | python-docx | Nearest heading above the passage. Text before the first heading gets the document title, or the file name if there is no title. |
| `.pptx` | The file has the PowerPoint part `ppt/presentation.xml` | python-pptx | Slide number, from 1 |

- `DocxParser` reads the paragraphs and the tables in their order. It finds a heading by its Word heading style or its outline level.
- `PptxParser` reads the title of each slide first, then the other texts, tables and groups. It does not read the speaker notes.
- The API refuses all other files with `415 unsupported_format`. Examples are `.zip`, old `.doc` and `.ppt` files, and encrypted DOCX and PPTX files.
- The database and the API contract already have the two formats and the fields `slide` and `heading`. So this change needs no migration and no new endpoint.

In the class diagram, a `TextPart` is the text of one page, one slide or one heading. The built code has only pages. The names `DocxParser`, `PptxParser` and `TextPart` are a proposal for issue #168. `design/rag.md` section 12 has the open points.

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

`Retriever` finds the passages for a question. It puts the instruction of the embedding model before the question, because the Qwen3 models expect it. Then it embeds this text with the embedder of CMP-04 and reads the nearest `top_k` passages with pgvector. The vector index collects 100 candidates for each search. With the default of 40, it lost passages in our tests. The query uses only the selected `ready` sources of the student. `Reranker` then gives each passage a score. Only passages at or above `rerank_threshold` fit the question. The tests replace the embedder and the reranker.

`build_messages` writes the prompt with numbered passages and escapes their text (NFR-07). `MarkerFilter` checks the citations during the stream. It holds back the text until the first valid marker and removes unknown markers. So the student never sees an answer without a citation (FR-19).

The LLM request goes through the gateway (CMP-09). The embedder and the reranker call EVREN directly. They do not count for the token limit of the student. Status: Designed, the code is in review (PR #126). Note: `design/rag.md` sections 7 to 9.

`top_k` is 8 and `rerank_threshold` is 0.1.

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

The model returns JSON, never LaTeX. `SummaryJob` escapes each text and fills a fixed template. Tectonic compiles it without network and without shell commands. So a text in a source cannot run a command (NFR-07). `QuizJob` keeps a question only if its topic and its passage exist. It needs 5 to 10 questions, each with 4 options and 1 correct option. Status: Designed. Note: `design/summary-quiz.md`. The names of the functions are a proposal for WBS-5.3 and WBS-5.4.

#### 3.1.7 CMP-07 — Study Planner Service

```mermaid
classDiagram
    class Planner {
        <<module>>
        +run_weekly(job: Job) None
        +plan_new_students(week_start: date) None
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

The run has two phases. Phase 1 saves a plan with default steps for every student. Phase 2 asks the gateway for the steps of 5 students at the same time and replaces the default steps. So all students have a plan, also when the AI fails (UC-12 E1). The plan keeps the date of its grades (`grades_read_at`). Status: Built (PR #153, page in PR #156). The import does not call `plan_new_students` yet. Note: `design/study-planner.md`.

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

The token usage is the sum of the prompt and completion tokens in the period (FR-34). Both dates are included, in Turkish time. The usage is for the whole student, not for one subject. A student with no requests has 0. Status: Built. Note: `design/dashboard.md`.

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

`ProviderClient` and `UsageStore` are interfaces. `RouterClient` uses LiteLLM, and `SqlUsageStore` uses PostgreSQL. The tests give the gateway other classes, so they send no real request. Status: Built. Note: `design/gateway.md`.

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

A service saves a `Job` in PostgreSQL and then calls `enqueue`. Redis has only the ID of the job. If Redis does not answer, the job is still saved. `Runner` is the worker process. It runs 5 jobs at the same time.

`claim` changes a job from `waiting` to `running` in one statement. So two workers never run the same job. Then `run_job` calls the `Handler` of the job type. Each component registers its handler in `HANDLERS`, for example `process_source` (CMP-04). A handler raises `JobError` for a known failure. `finish` saves `done` or `failed`, but only if this attempt still owns the job.

Source processing, summary and quiz jobs have 2 minutes (NFR-18). After that, the job fails with `timeout`. Every 30 seconds, `sweep` does two things. It fails the `running` jobs of a stopped worker. It also adds each job that waits for more than 1 minute to the queue again.

`JobsApi` shows a job only to its owner. `retry_job` accepts only failed summary and quiz jobs (FR-25). Status: Built. Note: `design/deployment.md` section 5.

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

### 3.2 Sequence or Collaboration Diagrams

> **Rule for all diagrams:** use the component names of section 2.2 and the operations of section 3.1. Show the error branches with `alt`. Each use case needs about 120 words for the two flow texts.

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

FR-26 (flashcards) is a "Could" requirement and an optional flow of UC-07. It is not in v1.0, because the "Must" functions are not finished. The API contract does not have it. If the team builds it later, it belongs to CMP-06.

#### 3.2.2 UC-01 — Activate account and log in

| Field | Description |
|---|---|
| **Use case ID** | UC-01 |
| **Use case name** | Activate account and log in |
| **Related Project Plan task(s)** | T-02, T-03 |
| **Related functional requirement(s)** | FR-02 to FR-06, FR-11 |
| **Actor(s)** | UT-01, UT-02, UT-03; UT-04 (secondary) |
| **Participating components** | CMP-01 — Auth and Access Service, CMP-03 — Portal Service, CMP-11 — Client Application |
| **Pre-condition(s)** | The account was imported (FR-12). |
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

1. The client sends the portal ID and the password. A new user uses the activation page, and a returning user uses the login page.
2. `RateLimit` counts the attempt before the password check.
3. For an activation, one SQL statement sets the password only if the account has none. For a login, `Passwords` checks the Argon2id hash.
4. `Sessions` starts a token family. The web application gets the refresh token in an `HttpOnly` cookie. The mobile applications get it in the body.
5. The client reads `/me` and opens the start page of the role.

After a student logs in, the Portal Service (CMP-03) reads the latest grades. This step is designed, not built.

**Alternative / exception flows:**

- **A1, returning user:** the login branch of the diagram.
- **A2, logout:** the API revokes the token family of this device. Other devices stay logged in.
- **E1 and E2, unknown ID or wrong password:** the same `401` answer and about the same time (FR-05).
- **E3, portal not available:** the login continues with the stored grades.
- **Too many attempts:** after 5 failed attempts, the portal ID is locked for 15 minutes. An IP address has 20 attempts in a minute. If Redis does not answer, the login continues without a limit.
- **Reuse of a refresh token:** someone can have a copy, so the API ends all sessions of the user. The 10 seconds are for two browser tabs that refresh at the same time.

#### 3.2.3 UC-02 — Manage assignments and accounts

| Field | Description |
|---|---|
| **Use case ID** | UC-02 |
| **Use case name** | Manage assignments and accounts |
| **Related Project Plan task(s)** | T-02, T-03 |
| **Related functional requirement(s)** | FR-08, FR-09, FR-12 |
| **Actor(s)** | UT-03 |
| **Participating components** | CMP-01 — Auth and Access Service, CMP-02 — Assignment and Account Service, CMP-03 — Portal Service, CMP-10 — Job Queue and Worker, CMP-11 — Client Application |
| **Pre-condition(s)** | Assignments were imported. |
| **Post-condition(s)** | Assignments and dashboards are updated. |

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

1. The client asks for the assignments. `get_tree` returns only the group of the administrator. It also returns the students who have no teacher of the group in a subject.
2. The administrator moves a student. The API checks that the student and the teacher are in the group. The check locks both assignments until the end of the change.
3. `set_teacher` gives the new teacher all courses of the subject. The old teacher does not see the student any more.
4. The client reads the assignments again and shows the change.

**Alternative / exception flows:**

- **A1, delete an account:** one transaction saves the keys of the files and deletes the user. The database deletes all rows of the user, also the sessions. If the user is a teacher, the students stay and have no teacher in that subject.
- **A2, import new accounts:** `POST /admin/imports` adds a job for the Portal Service (CMP-03). Existing assignments do not change. This flow is designed, not built.
- **A3, move a teacher or a student to another administrator:** one statement checks the group and changes one row. The other assignments stay.
- **E1, teacher outside the group:** `409 teacher_not_in_group`. Nothing changes.
- **Person outside the group:** `404`, the same answer as for an unknown ID. So the API does not tell which IDs exist.

#### 3.2.4 UC-03 — Browse courses and topics

| Field | Description |
|---|---|
| **Use case ID** | UC-03 |
| **Use case name** | Browse courses and topics |
| **Related Project Plan task(s)** | T-03 |
| **Related functional requirement(s)** | FR-10 |
| **Actor(s)** | UT-01 |
| **Participating components** | CMP-01 — Auth and Access Service, CMP-03 — Portal Service, CMP-11 — Client Application |
| **Pre-condition(s)** | The student is logged in. |
| **Post-condition(s)** | The portal's courses are shown. |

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

1. The student opens the courses page. The API reads the class of the student from the database. It returns the courses that this class takes.
2. The client shows each course with its name and class, and opens the first course. The student does not type any course data.
3. The student can open another course. CMP-01 checks that the class of the student takes this course.
4. The API returns the units and topics in the order of the curriculum. The client also asks for the sources of the student in this course and shows them.

The courses, units and topics come from the portal import (CMP-03). The API reads only PostgreSQL in this use case. So the page also works when the portal is not reachable. Status: Built (PR #154).

**Alternative / exception flows:**

- **A1, no courses yet:** the student has no class, or the class has no courses. The API returns `200` with an empty list. The client shows "Henüz ders atanmamış. Okul yöneticinle iletişime geç."
- **Course of another class:** `404 not_found`, the same answer as for an unknown ID. So the API does not tell which courses exist.
- **Course without units:** the list of units is empty. The client shows a message, and the student can still upload sources.
- **Teacher or administrator:** `403 forbidden`. These roles use the dashboards (UC-09, UC-10).

#### 3.2.5 UC-04 — Upload a source (critical)

| Field | Description |
|---|---|
| **Use case ID** | UC-04 |
| **Use case name** | Upload a source |
| **Related Project Plan task(s)** | T-04, T-01 |
| **Related functional requirement(s)** | FR-01, FR-13 to FR-17 |
| **Actor(s)** | UT-01; UT-06 (secondary) |
| **Participating components** | CMP-01 — Auth and Access Service, CMP-04 — Source Service, CMP-10 — Job Queue and Worker, CMP-11 — Client Application |
| **Pre-condition(s)** | A course is open. |
| **Post-condition(s)** | The source can be selected. |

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

1. The student selects a file. The API checks the course before it reads the file. Then it checks the size, the format and the number of sources.
2. The API saves the file key in `storage_deletions` and then writes the file. If a later step fails, `Cleanup` finds the key and deletes the file.
3. One transaction adds the source and its job, and removes the key from `storage_deletions`. The API adds the job to the queue and answers `202`.
4. The worker parses the file with the parser of its format and makes the passages. For a PDF, it also finds the table of contents. Then it gets the vectors from EVREN.
5. One transaction saves the passages and sets the source to `ready`. The client asks for the status and shows it. The student can now select the source.

**Alternative / exception flows:**

- **A1, delete a source:** one transaction deletes the source and saves its file key. The database deletes the passages and their citations. Old answers stay in the history. If the job still runs, it saves nothing.
- **E1, invalid file:** `413`, `415` or `409` with a Turkish message. The message for a wrong format lists the accepted formats: PDF, DOCX and PPTX. Nothing is stored.
- **E2, no readable text:** the source is `failed` with `no_readable_text`. A broken file gives `unreadable_file`, and a PDF with a password gives `encrypted_file`. The API already refuses a DOCX or PPTX with a password at the upload (E1). The student deletes the source and uploads another file.
- **Storage not available:** `503 storage_unavailable` at the upload. In the job, the source is `failed` with the same code.
- **EVREN not available:** each failed request gets up to 2 more attempts. Then the source is `failed` with `ai_unavailable`.
- **Time limit:** a job that is longer than 2 minutes fails with `timeout` (FR-01).
- **Queue not available:** the job stays `waiting` in PostgreSQL. The worker finds it again later.

#### 3.2.6 UC-05 — Ask a question about my sources (critical)

| Field | Description |
|---|---|
| **Use case ID** | UC-05 |
| **Use case name** | Ask a question about my sources |
| **Related Project Plan task(s)** | T-04, T-08 |
| **Related functional requirement(s)** | FR-18 to FR-20 |
| **Actor(s)** | UT-01; UT-05 (secondary) |
| **Participating components** | CMP-01 — Auth and Access Service, CMP-05 — Question Service, CMP-09 — LLM Gateway, CMP-11 — Client Application |
| **Pre-condition(s)** | A ready source exists. |
| **Post-condition(s)** | A cited answer is in the history. |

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

1. The student selects sources and asks. The API checks that the sources belong to the student and the course and are `ready`. Then it releases its database connection and checks the token limits. The stream starts after these checks. The request holds no connection while the model writes (NFR-08).
2. `Retriever` embeds the question, reads the nearest passages of these sources and keeps the passages that the reranker scores high enough.
3. The API numbers the passages and sends the prompt to the gateway (UC-11). The model writes the marker `[n]` after each statement from passage n.
4. `MarkerFilter` checks each part. After the first valid marker, the client gets the text in `answer.delta` events.
5. The client gets the citations. The API saves the question, the answer and the citations, and sends `answer.done`.
6. The student clicks a citation. The client shows the passage and its page, slide or heading.

At least 90% of the answers must start in 20 seconds (NFR-09, team decision; the Requirements Analysis has 10 seconds, issue #158). The embedding, the reranker and the first checked text share this time.

**Alternative / exception flows:**

- **A1, no answer in the sources:** if no passage fits, the API sends no LLM request. The client gets only `answer.done` with `has_answer: false` and shows a Turkish message. The question is in the history.
- **No valid citation:** the model writes `CEVAP_YOK` or text without a valid marker. The result is the same as in A1. The student never sees the held text.
- **E1, AI limit reached:** `429 token_limit_reached` with the reset date. If another request uses the last tokens during the search, the same error comes as an `error` event.
- **E2, no provider answers:** the gateway tries the second model (UC-11). If it also fails, the client gets an `error` event with `ai_unavailable`. Nothing is saved, and the student can ask again.
- **Source not ready or unknown:** `409 source_not_ready` or `404 source_not_found`. The sources of another student also give `404`.
- **Instructions in a source:** the prompt treats the passages as data. An answer without a valid citation does not reach the student (NFR-07).

#### 3.2.7 UC-06 — Get a summary PDF

| Field | Description |
|---|---|
| **Use case ID** | UC-06 |
| **Use case name** | Get a summary PDF |
| **Related Project Plan task(s)** | T-05, T-01 |
| **Related functional requirement(s)** | FR-01, FR-21, FR-25 |
| **Actor(s)** | UT-01; UT-05, UT-06 (secondary) |
| **Participating components** | CMP-01 — Auth and Access Service, CMP-06 — Summary and Quiz Service, CMP-09 — LLM Gateway, CMP-10 — Job Queue and Worker, CMP-11 — Client Application |
| **Pre-condition(s)** | A ready source exists. |
| **Post-condition(s)** | The PDF is in the course. |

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

1. The student selects ready sources and asks for a summary. The API checks the sources and the token limit, adds the job and answers `202` at once (FR-01).
2. The worker reads the passages and sends one request to the gateway. The model writes JSON with a title, sections, key terms and review questions in Turkish (NFR-11).
3. `SummaryJob` checks the JSON, escapes all texts and fills the LaTeX template. Tectonic makes the PDF. The worker stores it and marks the job `done`.
4. The client asks for the job status. When the job is done, the student opens the PDF (FR-21).

**Alternative / exception flows:**

- **A1, the student leaves the page:** the job continues in the worker. The client shows the status again later.
- **E1, generation fails:** invalid JSON (`invalid_ai_output`), a compile error (`pdf_compile_failed`), no model (`ai_unavailable`) or more than 2 minutes (`timeout`). The job becomes `failed` with a Turkish message (NFR-18). The student can send `POST /jobs/{id}/retry`. The retry works only if all selected sources still exist and are ready (FR-25).
- **Token limit reached:** the API refuses the request with `429` before the job starts (FR-37).

#### 3.2.8 UC-07 — Take a quiz

| Field | Description |
|---|---|
| **Use case ID** | UC-07 |
| **Use case name** | Take a quiz |
| **Related Project Plan task(s)** | T-05, T-01 |
| **Related functional requirement(s)** | FR-22 to FR-26 |
| **Actor(s)** | UT-01; UT-05, UT-06 (secondary) |
| **Participating components** | CMP-01 — Auth and Access Service, CMP-06 — Summary and Quiz Service, CMP-09 — LLM Gateway, CMP-10 — Job Queue and Worker, CMP-11 — Client Application |
| **Pre-condition(s)** | A ready source exists. |
| **Post-condition(s)** | The result is saved. |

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

1. The student asks for a quiz of selected sources. The API adds the job and answers `202`.
2. The worker sends the passages and the topics of the course to the gateway. The model writes the questions, each with a topic, a passage and 4 options.
3. `QuizJob` keeps only valid questions and saves 5 to 10 of them (FR-22). It shuffles the options.
4. The client shows the questions. The API does not send which option is correct before the submission (FR-23).
5. The student submits. The API saves the answers and the score in one transaction. It returns the correct options, the citations and the score of each topic (FR-23, FR-24).

**Alternative / exception flows:**

- **A1, flashcards:** not in v1.0 (FR-26).
- **E1, generation fails:** fewer than 5 valid questions, no model or more than 2 minutes. The job becomes `failed`, and the student can try again (FR-25).
- **A second submission:** `409 quiz_already_submitted`.
- **An unanswered question:** it counts as wrong.
- **A source deleted after the quiz:** the question keeps its text, and its citation becomes empty. The contract must allow this (open point Q3 of `design/summary-quiz.md`).

#### 3.2.9 UC-08 — Follow my weekly study plan (critical)

| Field | Description |
|---|---|
| **Use case ID** | UC-08 |
| **Use case name** | Follow my weekly study plan |
| **Related Project Plan task(s)** | T-06 |
| **Related functional requirement(s)** | FR-27 to FR-29, FR-31 |
| **Actor(s)** | UT-01 |
| **Participating components** | CMP-01 — Auth and Access Service, CMP-07 — Study Planner Service, CMP-11 — Client Application |
| **Pre-condition(s)** | This week's plan exists (UC-12). |
| **Post-condition(s)** | Hours and steps per weak topic are shown. |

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

1. The student opens the plan of the week.
2. The API reads the plan of the current Monday. It does not compute it again, so the page opens fast.
3. The client shows each weak topic with its success rate, the class average (only for the class rule), the hours and the two steps (FR-29, FR-31). It also shows the date of the grades.
4. A step opens the sources of the topic or suggests a quiz.

**Alternative / exception flows:**

- **A1, no weak topics:** status `no_weak_topics`. The page suggests a quiz.
- **E1, no grades yet:** status `no_grades`.
- **No plan yet:** `404 plan_not_created`. A student who comes with a later import gets a plan after the import (CMP-07, `plan_new_students`).

#### 3.2.10 UC-09 — Monitor my students

| Field | Description |
|---|---|
| **Use case ID** | UC-09 |
| **Use case name** | Monitor my students |
| **Related Project Plan task(s)** | T-07, T-02 |
| **Related functional requirement(s)** | FR-07, FR-32, FR-34 |
| **Actor(s)** | UT-02 |
| **Participating components** | CMP-01 — Auth and Access Service, CMP-08 — Dashboard Service, CMP-11 — Client Application |
| **Pre-condition(s)** | The teacher has assigned students. |
| **Post-condition(s)** | Only own students were shown. |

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

1. The teacher opens the dashboard. CMP-01 reads the role from the database.
2. The service finds the students that are assigned to the teacher in the subject of the teacher. It returns their success rate in each topic of this subject.
3. The client first shows the token usage of the current month. The teacher can choose another period. The client asks for the token usage with the two dates.
4. The API returns the tokens and the number of AI requests of each assigned student. The numbers include the use in all subjects.
5. The teacher can filter both tables by class. The client does this without a new request.
6. The teacher can open one student. The service checks the assignment again.

**Alternative / exception flows:**

- **A1, no assigned students:** the API returns an empty list. The client shows "Henüz öğrenci atanmamış. Okul yöneticinle iletişime geç."
- **E1, student of another teacher:** `404 not_found`, the same answer as for an unknown ID. So the API does not tell which students exist.
- **Another subject:** if a teacher sends the ID of another subject, the API returns `403 forbidden`.
- **Student without grades:** the student is in the list, and the client shows that there is no success data. It does not show 0%.
- **Invalid period:** if the start is after the end, the client shows a message and sends no request. The API also checks the dates and returns `422 validation_error`.
- **Student role:** a student gets `403 forbidden` for all dashboard requests.

#### 3.2.11 UC-10 — Monitor students across subjects

| Field | Description |
|---|---|
| **Use case ID** | UC-10 |
| **Use case name** | Monitor students across subjects |
| **Related Project Plan task(s)** | T-07, T-02 |
| **Related functional requirement(s)** | FR-07, FR-33, FR-34 |
| **Actor(s)** | UT-03 |
| **Participating components** | CMP-01 — Auth and Access Service, CMP-08 — Dashboard Service, CMP-11 — Client Application |
| **Pre-condition(s)** | The administrator has assigned students. |
| **Post-condition(s)** | Own students' data was shown. |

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

1. The administrator opens the dashboard. The service finds the students that are assigned to this administrator.
2. The API returns the success rates in all subjects. For a teacher, it returns only one subject.
3. The administrator filters by subject and class. The client shows only the rows that fit, without a new request. The class filter also changes the token table. The subject filter does not, because the usage is for all subjects. The API accepts the same two filters for the success rates.
4. The administrator chooses a period. The API returns the token usage of each student.

**Alternative / exception flows:**

- **A1, no data for the period:** the API still returns every student, with 0 tokens and 0 requests. The client shows zero usage.
- **No student fits the filters:** the client shows "Seçilen filtrelere uygun öğrenci yok."
- **Student of another administrator:** `404 not_found`, as in UC-09 E1.
- **No assigned students and invalid period:** the same as in UC-09.

#### 3.2.12 UC-11 — Answer an AI request within the limits

| Field | Description |
|---|---|
| **Use case ID** | UC-11 |
| **Use case name** | Answer an AI request within the limits |
| **Related Project Plan task(s)** | T-08 |
| **Related functional requirement(s)** | FR-35 to FR-37 |
| **Actor(s)** | UT-01, UT-06 (through other use cases); UT-05 (secondary) |
| **Participating components** | CMP-09 — LLM Gateway |
| **Pre-condition(s)** | A use case sent an AI request. |
| **Post-condition(s)** | Answered or refused; tokens recorded. |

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

1. A service calls the gateway with the student, the purpose, the messages and a deadline.
2. The gateway adds the tokens of the student in this month and on this day. Both sums must be under their limit.
3. The gateway sends the request to the primary model through `ProviderClient`.
4. The model answers. The gateway records the real token counts for the student (FR-35).
5. The service gets the answer. For a question, the service gets it in parts, and the gateway records the tokens at the end of the stream.

**Alternative / exception flows:**

- **A1, a model fails:** the secondary model gets the request. A model has 8 seconds to start the answer to a question. If no model starts in 30 seconds, the gateway stops. A job request has 45 seconds, or the time until the deadline if this is shorter.
- **E1, limit reached:** the gateway sends no request. The client shows when the limit resets (FR-37).
- **E2, all models fail:** the service gets `AiUnavailable`. A question shows an error. A summary or quiz job becomes `failed`, and the student can try again (FR-25). The planner uses default steps.
- **Bad request (`400`):** the gateway does not try the other model, because the prompt itself is the problem.
- **The stream stops in the middle:** the gateway does not change the model, because the student already sees the first answer. It records the tokens up to this point.
- **Daily quota of EVREN used up:** the gateway sends no more requests to EVREN until the quota resets.

#### 3.2.13 UC-12 — Create the weekly study plans

| Field | Description |
|---|---|
| **Use case ID** | UC-12 |
| **Use case name** | Create the weekly study plans |
| **Related Project Plan task(s)** | T-06, T-03, T-08 |
| **Related functional requirement(s)** | FR-11, FR-27 to FR-30 |
| **Actor(s)** | UT-06; UT-04, UT-05 (secondary) |
| **Participating components** | CMP-03 — Portal Service, CMP-07 — Study Planner Service, CMP-09 — LLM Gateway, CMP-10 — Job Queue and Worker |
| **Pre-condition(s)** | A new week starts. |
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
    W->>P: run_weekly(job)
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

1. Every 30 seconds, the worker checks if this week has a planning job after Monday 06:00. If not, it adds one. So a missed run starts later (FR-30).
2. The planner reads the latest grades of each class from the portal and saves them (FR-11).
3. One SQL query gives the success rates and the class averages. The rules of FR-28 mark the weak topics, and the hours come from the rate (FR-27 to FR-29).
4. Phase 1 saves the plan of every student with default steps. Each student has their own transaction.
5. Phase 2 asks the gateway for better steps for 5 students at the same time. It replaces the default steps when the answer is valid. The tokens count for the student (UC-11).

**Alternative / exception flows:**

- **A1, portal not available:** the planner uses the stored grades. The plan keeps their date in `grades_read_at`.
- **E1, step generation fails:** the student keeps the default steps. Other students are not affected.
- **A second run in the same week:** a unique rule allows one job for each week. Two workers during a deployment cannot add two jobs.
- **The worker stops in the middle:** Phase 1 already saved the plans. After 30 minutes, the sweeper fails the job.

#### 3.2.14 UC-13 — Use Chiron on the phone

| Field | Description |
|---|---|
| **Use case ID** | UC-13 |
| **Use case name** | Use Chiron on the phone |
| **Related Project Plan task(s)** | T-12 |
| **Related functional requirement(s)** | FR-38 to FR-41 |
| **Actor(s)** | UT-01, UT-02, UT-03 |
| **Participating components** | CMP-01 — Auth and Access Service, CMP-04 — Source Service, CMP-06 — Summary and Quiz Service, CMP-11 — Client Application |
| **Pre-condition(s)** | The app runs on Android 10+ with an updated Android System WebView (Chrome 111+), or on iOS 16.4+. |
| **Post-condition(s)** | Same account and data as on the web. |

**Sequence diagram:**

The mobile application uses the same pages and the same API as the web application. The diagram shows only the differences.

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

1. The user opens the app. The app reads the refresh token from the secure storage of the phone (Keychain or Keystore).
2. The app asks for a new token pair and saves the new refresh token at once. The access token stays only in memory. Without a token, the app shows the login page (UC-01).
3. The student selects a PDF, DOCX or PPTX file with the file picker of the phone.
4. The app uploads the file. The next steps are the same as in UC-04.
5. The student opens a summary. The viewer of the phone cannot send the access token. So the app downloads the PDF itself.
6. The app saves the PDF in its own storage and opens it in the viewer of the phone.

On the web, the refresh token is in a cookie that JavaScript cannot read. The mobile app sends the token in the request body. The web build does not run on older WebViews, so the team changed the minimum versions of NFR-16 (iOS 15 before, PR #163). Status: Designed. Note: `design/mobile.md`.

**Alternative / exception flows:**

- **A1, back button (Android):** the button closes an open menu or dialog. If there is none, it goes to the previous screen. After a logout, it does not open a protected page.
- **E1, no internet connection:** the app shows a message with a retry button and keeps the refresh token.
- **Connection lost during an upload:** the API can have the file already. So the app reads the list of sources again before the student uploads the file again.
- **File picker cancelled:** the app returns to the sources page and shows no error.
- **No PDF viewer:** the app shows a message in Turkish.
- **Logout:** the app deletes the refresh token and the saved PDF files from the phone.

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
    Stu -- "login, files, questions, requests, quiz answers" --> P0
    P0 -- "session, courses, source status, answers, PDFs, quiz results, plan" --> Stu
    Tea -- "login, period" --> P0
    P0 -- "session, success rates, usage" --> Tea
    Adm -- "login, assignment changes, deletions, import request, filters" --> P0
    P0 -- "session, import status, success rates, usage" --> Adm
    Portal -- "accounts, assignments, curriculum, grades" --> P0
    P0 -- "prompts, texts to embed" --> AI
    AI -- "text, vectors, token counts" --> P0
```

**Diagram notes:**

Chiron is one process. The three users send their work and get their results. The school portal sends accounts, assignments, curriculum and grades. Chiron sends no data to the portal.

The AI provider gets prompts and texts to embed. It sends back text, vectors and token counts. This is the only place where the content of a student leaves Chiron. Chiron adds no name, portal ID or user ID to these requests. But an uploaded file can have personal data in it. The texts to embed and the vectors are new in this version.

The worker, the databases and the files are inside the system boundary.

#### 3.3.2 Level 1 — Main System Processes

The Level 1 diagram has two parts, so that it is easy to read. The processes and the data stores have the same numbers in both parts. An arrow with two heads has the flows of both directions. The table gives the input and the output of each process.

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
    Stu & Tea & Adm <-- "login, session" --> P1
    Adm -- "assignment changes, deletions" --> P1
    P1 <-- "accounts, assignments" --> D1
    P1 -- "files to delete" --> D8
    P1 -- "student login" --> P2
    Adm <-- "import request, import status" --> P2
    Portal -- "accounts, assignments, curriculum, grades" --> P2
    P2 -- "accounts, assignments" --> D1
    P2 -- "curriculum, grades" --> D2
    Stu <-- "files, courses, source status" --> P3
    D2 -- curriculum --> P3
    P3 <-- "sources, passages" --> D3
    P3 <-- "source files" --> D8
    P3 <-- "texts to embed, vectors" --> AI
    D1 -- assignments --> P7
    D2 -- grades --> P7
    D7 -- usage --> P7
    Tea & Adm <-- "period, filters, success rates, usage" --> P7
```

Part B — functions that use the AI provider:

```mermaid
flowchart TB
    Stu[Student]
    Portal[School portal]
    AI[AI provider]
    P4("4 Answer questions")
    P5("5 Generate summaries and quizzes")
    P6("6 Plan study weeks")
    D1[("D1 Users and assignments")]
    D2[("D2 Curriculum and grades")]
    D3[("D3 Sources and passages")]
    D4[("D4 Questions")]
    D5[("D5 Summaries and quizzes")]
    D6[("D6 Study plans")]
    D7[("D7 Token usage")]
    D8[("D8 Files")]
    Stu <-- "questions, answers" --> P4
    Stu <-- "requests, quiz answers, PDFs, quiz results" --> P5
    P6 -- plan --> Stu
    Portal -- grades --> P6
    D3 -- passages --> P4 & P5
    P4 <-- "questions, answers" --> D4
    P5 <-- "summaries, quizzes" --> D5
    P5 <-- "summary PDFs" --> D8
    P6 <-- grades --> D2
    D1 -- classes --> P6
    P6 <-- plans --> D6
    P4 & P5 & P6 <-- "prompts, text, token counts" --> AI
    P4 <-- "texts to embed, vectors" --> AI
    P4 & P5 & P6 <-- tokens --> D7
```

| Process ID | Process name | Input data flows | Output data flows | Related data store(s) | Related FR / UC ID(s) |
|---|---|---|---|---|---|
| 1 | Manage accounts and access | Login, assignment changes, deletions | Session, files to delete | D1, D8 | FR-02 to FR-09 / UC-01, UC-02 |
| 2 | Import portal data | Import request, portal records | Import status, accounts, curriculum, grades | D1, D2 | FR-10 to FR-12 / UC-01 to UC-03 |
| 3 | Manage courses and sources | Files, curriculum, vectors | Courses, source status, texts to embed | D2, D3, D8 | FR-10, FR-13 to FR-17 / UC-03, UC-04 |
| 4 | Answer questions | Questions, passages, vectors, AI text | Answers, prompts, texts to embed | D3, D4, D7 | FR-18 to FR-20, FR-35 to FR-37 / UC-05, UC-11 |
| 5 | Generate summaries and quizzes | Requests, quiz answers, passages, AI text | PDFs, quiz results, prompts | D3, D5, D7, D8 | FR-21 to FR-25 / UC-06, UC-07, UC-11 |
| 6 | Plan study weeks | Grades, classes, AI text | Plan, prompts | D1, D2, D6, D7 | FR-27 to FR-31 / UC-08, UC-12 |
| 7 | Report results and usage | Period, filters, assignments, grades, usage | Success rates, usage | D1, D2, D7 | FR-32 to FR-34 / UC-09, UC-10 |

**Diagram notes:**

Processes 1 to 3 keep the data that the other processes need. Process 1 has the accounts and the assignments. Process 2 reads the portal. Process 3 changes a file into passages with vectors.

Processes 4 to 6 use the AI provider. Each one reads the token usage in D7 before a request and adds the new tokens after it. Process 4 also embeds the question, so that it can find the passages. Process 7 only reads data.

D8 is Cloud Storage. Process 1 writes to it only the order to delete the files of a deleted account. The components do this with the table `storage_deletions`.

The flows balance with Level 0. The portal sends data to processes 2 and 6. The AI provider exchanges data with processes 3 to 6. Each user flow of Level 0 goes to one process of Level 1.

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
    D1[("D1 Users and assignments")]
    D2[("D2 Curriculum and grades")]
    D6[("D6 Study plans")]
    D7[("D7 Token usage")]
    S1("6.1 Read latest grades")
    S2("6.2 Compute rates and class averages")
    S3("6.3 Mark weak topics")
    S4("6.4 Set study hours")
    S5("6.5 Write study steps")
    S6("6.6 Save plan")
    S7("6.7 Show plan")
    Portal -- grades --> S1
    S1 -- grades --> D2
    D2 -- grades --> S2
    D1 -- classes --> S2
    S2 -- "rates, averages" --> S3
    S3 -- "weak topics" --> S4
    S4 -- hours --> S6
    S6 -- "plans with default steps" --> D6
    D6 -- "weak topics, hours" --> S5
    S5 -- prompts --> AI
    AI -- "text, token counts" --> S5
    S5 <-- tokens --> D7
    S5 -- "AI steps" --> D6
    D6 -- plans --> S7
    S7 -- plan --> Stu
```

| Subprocess ID | Subprocess name | Input data | Output data | Purpose |
|---|---|---|---|---|
| 6.1 | Read latest grades | Portal grades | Stored grades | Use the newest results. Keep the old grades if the portal does not answer. |
| 6.2 | Compute rates and class averages | Grades, classes | Rates, averages | One success rate for each student and topic (FR-27) |
| 6.3 | Mark weak topics | Rates, averages | Weak topics | Rules of FR-28 |
| 6.4 | Set study hours | Weak topics | Hours | 1 to 4 hours (FR-29) |
| 6.6 | Save plan | Hours | Plans with default steps | One plan for each student and week (FR-30). Every student has a plan before the AI runs. |
| 6.5 | Write study steps | Weak topics, hours, AI text | AI steps, prompts, tokens | Replace the default steps. If the AI gives none, the default steps stay. |
| 6.7 | Show plan | Plan | Plan of the week | UC-08 |

**Diagram notes:**

Subprocess 6.1 reads the newest grades. If the portal does not answer, the stored grades stay, with their date. Subprocesses 6.2 to 6.4 compute the rates, the weak topics and the hours without the AI. So the rules are easy to explain and to test.

Subprocess 6.6 saves a plan for every student before 6.5 calls the AI. Then 6.5 replaces the default steps one student at a time. This order keeps a plan for every student when the AI is slow or not available, and it finishes inside the 30 minutes of the worker. The numbers 6.5 and 6.6 stay as in the Requirements Analysis, but 6.6 now runs first.

The flows balance with process 6 of Level 1: grades from the portal, classes from D1, grades in D2, plans in D6, tokens in D7, prompts and text with the AI provider, and the plan to the student.

#### DFD Updates from Requirements Analysis

| Diagram / process affected | Change from Requirements Analysis | Reason for change | Related requirement or design component |
|---|---|---|---|
| Level 0; Level 1, processes 3 and 4 | Added: texts to embed go to the AI provider, and vectors come back | The embedding model runs on EVREN, not in Chiron | FR-16, FR-18 / CMP-04, CMP-05 |
| Level 1 | The diagram has two parts. The numbers stay the same. | One diagram was too large to read | All components |
| Level 1, data store D8 | Added: files, with flows to processes 1, 3 and 5 | Files are in Cloud Storage, not in the database. An account deletion also deletes the files. | FR-09, FR-13, FR-17, FR-21 / CMP-02, CMP-04, CMP-06 |
| Level 1, process 6; Level 2, subprocess 6.2 | Added: classes from D1 | The class average needs the class of each student | FR-27, FR-28 / CMP-07 |
| Level 2, subprocesses 6.5 and 6.6 | Changed order: the plan is saved with default steps first, and the AI steps replace them later | All students have a plan when the AI fails, and the run ends inside 30 minutes | FR-29, FR-30 / CMP-07 |

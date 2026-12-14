# Software Engineering — Design Specification

<!-- SKELETON. It follows the course template Design_Specification_Template.md.
Delete each "To write" block when the section is ready. Delete this comment before the release. -->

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

> **To write** — Burak, 150 words.
> - The purpose of the document. The relation to the Requirements Analysis. All IDs stay the same.
> - The status words: **Built** (the code is in `main`), **Designed** (a design note exists) and **Planned** (no design note yet).

---

## 2. System Architecture

### 2.1 System Architecture Diagram

```mermaid
flowchart LR
    Stu["Student"]
    Tea["Teacher"]
    Adm["Administrator"]
    subgraph System["Chiron"]
        APP["Client application: web, Android and iOS"]
        API["API process: FastAPI"]
        WRK["Worker process"]
        DB[("PostgreSQL with pgvector")]
        RED[("Redis")]
        FIL[("Cloud Storage")]
    end
    POR["School portal: mock EBA data"]
    AI["AI provider: EVREN"]
    Stu & Tea & Adm -->|"use"| APP
    APP <-->|"REST, answer stream"| API
    API <-->|"SQL"| DB
    API -->|"job IDs, login attempts"| RED
    API <-->|"files"| FIL
    RED -->|"job IDs"| WRK
    WRK <-->|"SQL"| DB
    WRK <-->|"files"| FIL
    API & WRK <-->|"prompts, texts, answers, vectors"| AI
    POR -->|"accounts, curriculum, grades"| API & WRK
```

#### Internal Components

> **To write** — Burak, 150 words. Table: part, technology, responsibility. Source: `design/architecture.md` section 1.

#### External Components

> **To write** — Burak, 80 words. School portal (UT-04) and EVREN (UT-05). Data that goes in and out. Limits: daily quota, data terms (`design/gateway.md` section 3.1).

**System architecture notes:**

> **To write** — Burak, 150 words. Explain each connection and its direction.
> **Missing:** the deployment design (WBS-9.1, issue #74). Berkay decides the region, one origin for the web application and the API, the Redis hosting and the number of trusted proxies.

**Architectural decisions and constraints:**

> **To write** — Burak, 400 words. Table: decision, alternatives, reason, requirements.
> - one backend code base with two processes, not microservices
> - contract-first REST API (NFR-26)
> - PostgreSQL with pgvector, not a separate vector database
> - Redis queue, with PostgreSQL as the source of truth
> - own sessions with rotation, not an identity service
> - AI requests only through the gateway (NFR-17, NFR-19). This section also gives the final monthly and daily token limit.
> - Capacitor, not native applications (NFR-16)
>
> Known limits: activation with only the portal ID (FR-02), the data terms of EVREN before real student data, and NFR-09 when a question uses the second model.

### 2.2 Component (Package) Diagram

```mermaid
flowchart TB
    APP["CMP-11: Client Application"]
    subgraph Backend["Backend"]
        ENTRY["API entry point: app/api"]
        AUTH["CMP-01: Auth and Access Service"]
        ASG["CMP-02: Assignment and Account Service"]
        POR["CMP-03: Portal Service"]
        SRC["CMP-04: Source Service"]
        QST["CMP-05: Question Service"]
        SUM["CMP-06: Summary and Quiz Service"]
        PLN["CMP-07: Study Planner Service"]
        DSH["CMP-08: Dashboard Service"]
        GTW["CMP-09: LLM Gateway"]
        JOB["CMP-10: Job Queue and Worker"]
    end
    DB[("PostgreSQL")]
    RED[("Redis")]
    FIL[("Cloud Storage")]
    EBA["School portal"]
    AI["AI provider"]
    APP -->|"REST"| ENTRY
    ENTRY --> AUTH & ASG & POR & SRC & QST & SUM & PLN & DSH & JOB
    JOB -->|"runs"| POR & SRC & SUM & PLN
    PLN -->|"grades"| POR
    QST & SUM & PLN -->|"prompts"| GTW
    GTW -->|"LiteLLM"| AI
    SRC & QST -->|"embeddings, reranker"| AI
    POR --> EBA
    AUTH & JOB --> RED
    SRC & SUM --> FIL
    AUTH & ASG & POR & SRC & QST & SUM & PLN & DSH & GTW & JOB --> DB
```

**Component diagram notes:**

> **To write** — Burak, 120 words. Why the coupling is low: the services do not call the API layer, only the gateway sends prompts, and only the Portal Service reads the portal.

#### Component and Service Responsibilities

| Component ID | Component | Responsibility | Input | Output | Requirements | Status |
|---|---|---|---|---|---|---|
| CMP-01 | Auth and Access Service | Activation, login, sessions, rate limits, role and data checks | Portal ID, password, tokens | Token pair, user, `401` or `403` | FR-02 to FR-07 | Built |
| CMP-02 | Assignment and Account Service | Assignments of a group, account deletion | Changes of an administrator | Assignment tree, files to delete | FR-08, FR-09 | PR #124 |
| CMP-03 | Portal Service | Reads the portal through an adapter, imports accounts and grades | Portal records | Accounts, curriculum, grades | FR-10 to FR-12 | Designed |
| CMP-04 | Source Service | Upload, parsing, passages, embedding, deletion of a source | PDF, DOCX or PPTX file | Passages, source status | FR-13 to FR-17 | Designed |
| CMP-05 | Question Service | Search, citations, "no answer", history | Question, selected sources | Cited answer stream | FR-18 to FR-20 | Designed |
| CMP-06 | Summary and Quiz Service | Summary PDF, quiz, score | Selected sources, quiz answers | PDF, quiz, score | FR-21 to FR-25 | PR #121 |
| CMP-07 | Study Planner Service | Success rates, weak topics, hours, steps | Grades | Weekly plan | FR-27 to FR-31 | PR #119 |
| CMP-08 | Dashboard Service | Success rates and token usage of assigned students | Filters, period | Tables for teachers and administrators | FR-32 to FR-34 | Planned |
| CMP-09 | LLM Gateway | Model fallback, token records, limits | Prompt, student, purpose | Answer, token record | FR-35 to FR-37 | Built |
| CMP-10 | Job Queue and Worker | Runs and watches background jobs | Job ID | Job status | FR-01, FR-25 | Built |
| CMP-11 | Client Application | Turkish interface for the three roles on web, Android and iOS | User actions | Pages, API requests | FR-06, FR-38 to FR-41 | In progress |

---

## 3. Low Level Design

### 3.1 Class Diagrams

> **Notation** — Burak writes 60 words. The backend uses Python modules with functions, not only classes. The diagrams show such a module as a class with the stereotype `<<module>>`. Show names, types, visibility (`+`, `-`) and multiplicities. Each diagram needs 60 words of text.

#### 3.1.1 CMP-01 — Auth and Access Service

> **To write** — Burak. Class diagram and text.
> Classes: `passwords`, `sessions`, `rate_limit` and `deps` as modules; `LoginRequest`, `ActivateRequest`, `TokenPair`, `User`, `RefreshToken`.
> Source: Code in `main`.

#### 3.1.2 CMP-02 — Assignment and Account Service

> **To write** — Burak. Class diagram and text.
> Classes: `assignments` and `deletion` as modules; `StudentTeacher`, `TeacherAdministrator`, `StudentAdministrator`, `StorageDeletion`.
> Source: PR #124.

#### 3.1.3 CMP-03 — Portal Service

> **To write** — Metin, with Berkay. Class diagram and text.
> Classes: `PortalAdapter` (interface), `MockPortalAdapter`, the import; `Course`, `Unit`, `Topic`, `Assessment`, `Grade`.
> Source: `design/portal-data.md` section 5.

#### 3.1.4 CMP-04 — Source Service

> **To write** — Metin. Class diagram and text.
> Classes: Upload, parsers for the three formats, passage splitter, embedder; `Source`, `Passage`, `SourceTocEntry`.
> Source: `design/rag.md`, code of WBS-4.3.

#### 3.1.5 CMP-05 — Question Service

> **To write** — Metin. Class diagram and text.
> Classes: Retriever, reranker, citation check, answer stream; `Question`, `QuestionCitation`.
> Source: `design/rag.md` sections 7 and 8.

#### 3.1.6 CMP-06 — Summary and Quiz Service

> **To write** — Burak. Class diagram and text.
> Classes: Summary job, LaTeX compiler, quiz job, quiz check; `Summary`, `Quiz`, `QuizQuestion`, `QuizOption`, `QuizAnswer`.
> Source: PR #121.

#### 3.1.7 CMP-07 — Study Planner Service

> **To write** — Burak. Class diagram and text.
> Classes: Rates query, weak-topic rule, hours, step writer; `StudyPlan`, `StudyPlanItem`, `StudyPlanStep`.
> Source: PR #119.

#### 3.1.8 CMP-08 — Dashboard Service

> **To write** — Metin, with Hasan. Class diagram and text.
> Classes: Success rates and token totals; uses `Grade`, `TokenUsage` and the assignment tables.
> Source: Contract, `dashboard` paths.

#### 3.1.9 CMP-09 — LLM Gateway

> **To write** — Burak. Class diagram and text.
> Classes: `Gateway`, `ProviderClient` (interface), `RouterClient`, `UsageStore` (interface), `SqlUsageStore`, `GatewaySettings`, `ModelConfig`, the error classes.
> Source: Code in `main`.

#### 3.1.10 CMP-10 — Job Queue and Worker

> **To write** — Metin. Class diagram and text.
> Classes: `queue` and `runner` as modules, `Handler`, `JobError`, `Job`.
> Source: Code in `main`.

#### 3.1.11 CMP-11 — Client Application

> **To write** — Metin, with Faruk. Class diagram and text.
> Classes: API client, session, pages for each role; the mobile token storage.
> Source: `design/frontend-foundation.md`, `design/api-client.md`, PR #122, PR #120.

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

> **To write** — Burak. Activation, login, refresh and logout. Branches: wrong ID or password, weak password, too many attempts, portal not available (UC-01 E3). Sources: `design/sessions.md`, `backend/app/api/auth.py`.

**Main success flow:**

> **To write** — Burak.

**Alternative / exception flows:**

> **To write** — Burak.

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

> **To write** — Burak. Read the tree, move a student, delete an account, start an import. Branches: teacher outside the group (`409`), person outside the group (`404`). Source: `design/assignments.md` (PR #124).

**Main success flow:**

> **To write** — Burak.

**Alternative / exception flows:**

> **To write** — Burak.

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

> **To write** — Metin. List the courses and open one course. Branch: student with no class (UC-03 A1). Source: `design/portal-data.md`.

**Main success flow:**

> **To write** — Metin.

**Alternative / exception flows:**

> **To write** — Metin.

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

> **To write** — Metin. Key in `storage_deletions`, upload, job, parsing, embedding, status. Branches: wrong format, too large, no readable text. Sources: `design/rag.md` sections 3 to 6, `design/assignments.md` section 3.1 (PR #124).

**Main success flow:**

> **To write** — Metin.

**Alternative / exception flows:**

> **To write** — Metin.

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

> **To write** — Metin. Retrieval, reranker, stream, citations, save. Branches: no passage fits, no valid citation, limit reached. Source: `design/rag.md` sections 7 and 8.

**Main success flow:**

> **To write** — Metin.

**Alternative / exception flows:**

> **To write** — Metin.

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

> **To write** — Burak. Job, gateway, LaTeX, compile, PDF in Cloud Storage, download. Branches: compile error, 2-minute limit, retry. **Waits for:** PR #121.

**Main success flow:**

> **To write** — Burak.

**Alternative / exception flows:**

> **To write** — Burak.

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

> **To write** — Burak. Job, gateway, check of the questions, submission, score. Branches: not enough valid questions, second submission. **Waits for:** PR #121.

**Main success flow:**

> **To write** — Burak.

**Alternative / exception flows:**

> **To write** — Burak.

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

> **To write** — Burak. Read the plan of the week. Branches: no weak topic, no grades, plan not created yet. **Waits for:** PR #119.

**Main success flow:**

> **To write** — Burak.

**Alternative / exception flows:**

> **To write** — Burak.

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

> **To write** — Metin. Success rates and token usage of the assigned students in one subject. Branch: student who is not assigned. **No design note exists.** Source: contract, `dashboard` paths.

**Main success flow:**

> **To write** — Metin.

**Alternative / exception flows:**

> **To write** — Metin.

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

> **To write** — Metin. The same as UC-09 for all subjects, with the class and subject filters. Say what is different, and do not repeat UC-09.

**Main success flow:**

> **To write** — Metin.

**Alternative / exception flows:**

> **To write** — Metin.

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

> **To write** — Burak. Limit check, primary model, secondary model, token record. Branches: limit reached, all models fail. Source: `design/gateway.md` sections 4 and 5.

**Main success flow:**

> **To write** — Burak.

**Alternative / exception flows:**

> **To write** — Burak.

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

> **To write** — Burak. The worker adds the job, reads the grades, saves the plans with default steps, then adds the AI steps. Branches: portal not available, AI not available, limit reached. **Waits for:** PR #119.

**Main success flow:**

> **To write** — Burak.

**Alternative / exception flows:**

> **To write** — Burak.

#### 3.2.14 UC-13 — Use Chiron on the phone

| Field | Description |
|---|---|
| **Use case ID** | UC-13 |
| **Use case name** | Use Chiron on the phone |
| **Related Project Plan task(s)** | T-12 |
| **Related functional requirement(s)** | FR-38 to FR-41 |
| **Actor(s)** | UT-01, UT-02, UT-03 |
| **Participating components** | CMP-01 — Auth and Access Service, CMP-04 — Source Service, CMP-06 — Summary and Quiz Service, CMP-11 — Client Application |
| **Pre-condition(s)** | The app runs on Android 10+ or iOS 15+. |
| **Post-condition(s)** | Same account and data as on the web. |

**Sequence diagram:**

> **To write** — Metin. Show only what is different from the web: token in secure storage, file selection, PDF. **Waits for:** PR #120.

**Main success flow:**

> **To write** — Metin.

**Alternative / exception flows:**

> **To write** — Metin.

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

> **To write** — Burak, 100 words.

#### 3.3.2 Level 1 — Main System Processes

```mermaid
flowchart TB
    Stu[Student]
    Tea[Teacher]
    Adm[Administrator]
    Portal[School portal]
    AI[AI providers]
    P1("1 Manage accounts and access")
    P2("2 Import portal data")
    P3("3 Manage courses and sources")
    P4("4 Answer questions")
    P5("5 Generate summaries and quizzes")
    P6("6 Plan study weeks")
    P7("7 Report results and usage")
    D1[("D1 Users and assignments")]
    D2[("D2 Curriculum and grades")]
    D3[("D3 Sources and passages")]
    D4[("D4 Questions")]
    D5[("D5 Summaries and quizzes")]
    D6[("D6 Study plans")]
    D7[("D7 Token usage")]
    D8[("D8 Files")]
    Stu & Tea & Adm <-- "login, session" --> P1
    Adm -- "assignment changes, deletions" --> P1
    P1 <-- "accounts, assignments" --> D1
    P1 -- "student login" --> P2
    Adm -- "import request" --> P2
    P2 -- "import status" --> Adm
    Portal -- "accounts, assignments, curriculum, grades" --> P2
    P2 -- "accounts, assignments" --> D1
    P2 -- "curriculum, grades" --> D2
    Stu -- files --> P3
    P3 -- "courses, source status" --> Stu
    D2 -- curriculum --> P3
    P3 <-- "sources, passages" --> D3
    Stu -- questions --> P4
    P4 -- answers --> Stu
    D3 -- passages --> P4 & P5
    P4 <-- "questions, answers" --> D4
    Stu -- "requests, quiz answers" --> P5
    P5 -- "PDFs, quiz results" --> Stu
    P5 <-- "summaries, quizzes" --> D5
    Portal -- grades --> P6
    P6 <-- grades --> D2
    P6 <-- plans --> D6
    P6 -- plan --> Stu
    P4 & P5 & P6 -- prompts --> AI
    AI -- "text, token counts" --> P4 & P5 & P6
    P3 & P4 -- "texts to embed" --> AI
    AI -- vectors --> P3 & P4
    P3 <-- "source files" --> D8
    P5 <-- "summary PDFs" --> D8
    P1 -- "files to delete" --> D8
    D1 -- classes --> P6
    P4 & P5 & P6 <-- tokens --> D7
    Tea -- period --> P7
    Adm -- filters --> P7
    D1 -- assignments --> P7
    D2 -- grades --> P7
    D7 -- usage --> P7
    P7 -- "success rates, usage" --> Tea & Adm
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

> **To write** — Burak, 150 words. Show that the flows balance with Level 0.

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
    S4 -- hours --> S5
    S5 -- prompts --> AI
    AI -- "text, token counts" --> S5
    S5 <-- tokens --> D7
    S5 -- steps --> S6
    S6 -- plans --> D6
    D6 -- plans --> S7
    S7 -- plan --> Stu
```

| Subprocess ID | Subprocess name | Input data | Output data | Purpose |
|---|---|---|---|---|
| 6.1 | Read latest grades | Portal grades | Stored grades | Use the newest results. Keep the old grades if the portal does not answer. |
| 6.2 | Compute rates and class averages | Grades, classes | Rates, averages | One success rate for each student and topic (FR-27) |
| 6.3 | Mark weak topics | Rates, averages | Weak topics | Rules of FR-28 |
| 6.4 | Set study hours | Weak topics | Hours | 1 to 4 hours (FR-29) |
| 6.5 | Write study steps | Hours, AI text | Steps, prompts, tokens | AI steps, or default steps if the AI gives none |
| 6.6 | Save plan | Steps | Plan | One plan for each student and week (FR-30) |
| 6.7 | Show plan | Plan | Plan of the week | UC-08 |

**Diagram notes:**

> **To write** — Burak, 120 words. **Waits for:** PR #119. If the planner first saves the default steps, flow 6.5 to 6.6 changes.

#### DFD Updates from Requirements Analysis

| Diagram / process affected | Change from Requirements Analysis | Reason for change | Related requirement or design component |
|---|---|---|---|
| Level 0; Level 1, processes 3 and 4 | Added: texts to embed go to the AI provider, and vectors come back | The embedding model runs on EVREN, not in Chiron | FR-16, FR-18 / CMP-04, CMP-05 |
| Level 1, data store D8 | Added: files, with flows to processes 1, 3 and 5 | Files are in Cloud Storage, not in the database. An account deletion also deletes the files. | FR-09, FR-13, FR-17, FR-21 / CMP-02, CMP-04, CMP-06 |
| Level 1, process 6; Level 2, subprocess 6.2 | Added: classes from D1 | The class average needs the class of each student | FR-27, FR-28 / CMP-07 |

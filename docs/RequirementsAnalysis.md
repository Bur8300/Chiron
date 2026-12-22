# Software Engineering — Requirements Analysis

## Cover Page

| Field | Details |
|---|---|
| **Course** | BLG 411E Software Engineering |
| **Report name** | Requirements Analysis |
| **Project title** | Chiron |
| **Group name / number** | Forge of Hephaistos |
| **Group members** | Burak Emre Polat — 150230328, Metin Furkan Amarat — 150230301, Hasan Yalçın Arıkanoğlu — 150220341, Berkay Türk — 150220320, Abdullah Faruk Özbek — 150220327 |
| **Instructor** | Prof. Dr. Tolga Ovatman, Assoc. Prof. Dr. Ayşe Tosun |
| **Submission date** | 2026-11-29 |
| **Document version** | 1.0 |

---

## Change Log

| Version | Date | Author(s) | Section(s) affected | Change type | Description of change |
|---|---|---|---|---|---|
| Req Spec 1.0 | 2026-11-08 | Hasan Yalçın Arıkanoğlu, Abdullah Faruk Özbek | Whole document | Added | Release requirements-spec-v1.0. |
| Req Spec 1.1 | 2026-11-18 | Hasan Yalçın Arıkanoğlu, Abdullah Faruk Özbek | 2.1, 3.4.1, 3.4.3 | Updated | UC-02 in the T-03 row (TA review), UC-05 and UC-12 in the T-08 row; UC-02 A3: moving a teacher no longer moves students; FR-08: students can change administrator. |
| 1.0 | 2026-11-29 | Hasan Yalçın Arıkanoğlu, Abdullah Faruk Özbek | 2, 3 | Updated | Shortened to the 7,500-word limit; acceptance scenarios and rationale table removed; IDs unchanged. |
| 1.0 | 2026-11-29 | Hasan Yalçın Arıkanoğlu, Abdullah Faruk Özbek | 2.1, 3.4 | Updated | Consistency fixes: FR-16 and UC-06 status names aligned with FR-01 and FR-16; FR-34 token usage per student total (keeps FR-07); FR-09 student and teacher accounts only; UC-05 saves before citation click. |
| 1.0 | 2026-11-29 | Hasan Yalçın Arıkanoğlu, Abdullah Faruk Özbek | 4, 5 | Added | User Interface Model (nine screens) and Flow Diagrams (ER, data exchanges, DFD levels 0-2). |
| Working copy | 2026-12-16 | Abdullah Faruk Özbek | FR-13, FR-15, UI-03, source upload | Proposed update | Apply the [6 December team decision](design/rag.md#11-changes-needed-in-other-documents) of 32,000,000 bytes per file. Keep the limit of 20 sources per course. |
| Working copy | 2026-12-20 | Burak Emre Polat, Metin Furkan Amarat | FR-02, FR-34, NFR-09, UC-01, UC-09, UC-10, US-05, UI-01, UI-10 | Updated | Single-use activation and password-reset codes (#183); course-level token analytics with the anonymous school average and CSV export (#189); 20-second answer start (team decision, #158). |
| Working copy | 2026-12-20 | Burak Emre Polat | FR-34, UC-09 | Updated | Teachers also see the anonymous school average of their own subject on UI-10 (Product Owner decision). |
| Working copy | 2026-12-22 | Burak Emre Polat | FR-35, FR-37, FR-42 to FR-50, NFR-07, UC-02, UC-04 to UC-12, SC-03 to SC-05, US-09, US-10, US-14 to US-16, US-20 to US-22, UI-03 to UI-09, 5.1 | Added | Requirements for the teacher features and the other v1.1 features (Product Owner decisions of 21.12.2026, #215). FR-35 and FR-37 also cover teachers. |

---

## 1. Introduction

Chiron is an AI study assistant for EBA-like Turkish school portals. Students get cited answers, summary PDFs, quizzes and weekly plans from their sources; teachers and administrators follow results and AI usage. Teachers also share sources, assign quizzes and summaries, and add plan notes. It runs on the web, Android and iOS.

This document extends our Requirements Specification with screens (Section 4) and data models and flows (Section 5), keeping all IDs of the specification and Project Plan v1.1. "Shall" marks mandatory, "should" desirable and "could" optional requirements.

---

## 2. System Requirements

### 2.1 Functional Requirements

| Requirement ID | Related task ID(s) | Related deliverable ID(s) | Functional requirement (natural language) | Priority | Verification / acceptance condition |
|---|---|---|---|---|---|
| FR-01 | T-01 | D-01 | The system shall run upload processing, summaries and quizzes in the background and show their status (waiting, running, done, failed). | Must | Status updates to done; jobs over 2 minutes fail |
| FR-02 | T-02 | D-01, D-03 | The system shall let a portal user activate their account with their portal ID and a single-use activation code by setting a password at the first login, and reset a password with a single-use reset code. | Must | Valid portal ID and code activate or reset; unknown IDs or invalid codes are rejected with the same error |
| FR-03 | T-02 | D-01, D-03 | The system shall let users log in with their portal ID and password. | Must | Login opens the role's start page |
| FR-04 | T-02 | D-01, D-03 | The system shall let users log out, after which their session can no longer be used. | Must | The old session gets the login page |
| FR-05 | T-02 | D-01, D-03 | The system shall give the same error for a wrong portal ID and a wrong password. | Must | Both errors read the same |
| FR-06 | T-02 | D-01, D-03 | The system shall show each user only the pages and functions of their role. | Must | Role tests (WBS-2.2) |
| FR-07 | T-02 | D-01 | The system shall show teachers only their assigned students in their subject, and administrators only their assigned students. | Must | Access tests (WBS-2.2, WBS-7.1) |
| FR-08 | T-02 | D-01, D-03 | The system shall let an administrator change student-teacher, student-administrator and teacher-administrator assignments. | Must | A moved student shows on the new dashboard |
| FR-09 | T-02 | D-01, D-03 | The system shall let an administrator delete a student or teacher account with its sources and generated material. | Must | No login, files or results remain |
| FR-10 | T-03 | D-01 | The system shall show a student the courses, units and topics of their classes from the portal. | Must | Matches the mock portal |
| FR-11 | T-03 | D-01 | The system shall read each student's per-topic grades from the portal at login and before each weekly planning run. | Must | A changed mock grade is used |
| FR-12 | T-03 | D-01 | The system shall import accounts and assignments at setup; later imports by an administrator shall add only new accounts with their assignments and keep existing assignments. | Must | A later import keeps earlier changes |
| FR-13 | T-04 | D-01, D-03 | The system shall let a student upload PDFs of up to 32 MB (32,000,000 bytes) to a course, at most 20 per course. | Must | Accept 32,000,000 bytes. Refuse the 21st source. |
| FR-14 | T-04 | D-01, D-03 | The system should also accept DOCX and PPTX files with the same limits. | Should | Citations show the heading or slide |
| FR-15 | T-04 | D-01, D-03 | The system shall reject a file with a wrong format, over 32 MB, without readable text or over the limit, giving the reason and the accepted formats. | Must | Reject 32,000,001 bytes. Show a separate message for each error (WBS-4.2). |
| FR-16 | T-04 | D-01, D-02 | The system shall process an uploaded source in the background and show its status (processing, ready, failed). | Must | Only ready sources can be selected |
| FR-17 | T-04 | D-01, D-03 | The system shall let students see and delete their own sources; deleted sources are no longer used. | Must | Its content is no longer answered |
| FR-18 | T-04 | D-02, D-03 | The system shall answer in Turkish only from the selected sources, citing the passage (PDF page, PPTX slide, DOCX heading) behind each part. | Must | 80% correct citations (WBS-10.2) |
| FR-19 | T-04 | D-02, D-03 | The system shall say when the selected sources contain no answer instead of answering from outside them. | Must | Off-source questions get "no answer" |
| FR-20 | T-04 | D-01, D-03 | The system should keep the student's earlier questions and answers per course. | Should | History stays after a new login |
| FR-21 | T-05 | D-02, D-03 | The system shall generate a Turkish summary of the selected sources as a PDF to download. | Must | 95% compile (WBS-10.2); opens on phones |
| FR-22 | T-05 | D-02, D-03 | The system shall generate a quiz of 5-10 multiple-choice questions from the selected sources, each tagged with its topic. | Must | Generated quizzes checked (WBS-5.2) |
| FR-23 | T-05 | D-03 | The system shall let the student submit the quiz and then show the score, correct answers and a citation per question. | Must | Score, correct answers and citations show after submit |
| FR-24 | T-05 | D-02 | The system shall save the quiz answers and the score per topic. | Must | Shown again on reopening |
| FR-25 | T-05 | D-02, D-03 | The system shall show an error and offer a retry when a summary or quiz cannot be generated. | Must | Failure tests show a retry (WBS-5.2) |
| FR-26 | T-05 | D-02, D-03 | The system could generate flashcards from the selected sources. | Could | Only if built |
| FR-27 | T-06 | D-01 | The system shall compute each student's per-topic success rate and the per-topic class average from the portal grades. | Must | Match hand calculations (WBS-6.2) |
| FR-28 | T-06 | D-01 | The system shall mark a topic as weak below a 60% success rate or at least 15 points under the class average, using the average only when at least 5 students of the class have grades in the topic. | Must | Boundary cases: 59%, 15 points, 4 graded students |
| FR-29 | T-06 | D-02, D-03 | The system shall create a weekly plan with the hours and steps (review the topic, solve practice questions) for each weak topic. | Must | Sample plans checked (WBS-6.2) |
| FR-30 | T-06 | D-01 | The system shall create a new plan for every student at the start of each week from the latest grades. | Must | Every student has a plan (UC-12) |
| FR-31 | T-06 | D-03 | The system should show why each topic is in the plan: its success rate and, for the class rule, the class average. | Should | Entries show their reason |
| FR-32 | T-07 | D-01, D-03 | The system shall show a teacher the per-topic success rates of their assigned students in their subject. | Must | All and only assigned students (WBS-7.1) |
| FR-33 | T-07 | D-01, D-03 | The system shall show an administrator the per-topic success rates of their assigned students in all subjects. | Must | All and only assigned students (WBS-7.1) |
| FR-34 | T-07 | D-01, D-03 | The system shall show teachers and administrators their assigned students' token usage for a chosen period with course-level analytics (teachers see their own subject breakdown plus each student's overall monthly quota percentage; administrators see all assigned courses; both roles see an anonymous school average when at least 15 students have data in it; for a teacher, the average and the 15 students cover only the teacher's own subject) and CSV export. | Must | Totals, course breakdowns and CSV exports match recorded usage and respect FR-07 |
| FR-35 | T-08 | D-02 | The system shall record the token usage of every AI request with the student or teacher who made it. | Must | Each test request is recorded (WBS-8.2) |
| FR-36 | T-08 | D-02 | The system shall switch to another AI provider when one fails, rate-limits or times out, without user action. | Must | A mocked failure is still answered (WBS-8.2) |
| FR-37 | T-08 | D-02 | The system shall refuse AI requests of a student or teacher over the monthly token limit and say when the limit resets. | Must | No request is sent (WBS-8.2) |
| FR-38 | T-12 | D-08 | The system shall provide Android and iOS apps with the same functions, roles and accounts as the web application. | Must | Smoke tests (WBS-12.2, WBS-10.5) |
| FR-39 | T-12 | D-08 | The mobile apps shall let the user upload a file from the phone and open downloaded summary PDFs. | Must | Works on Android and iOS |
| FR-40 | T-12 | D-08 | The mobile apps shall keep the user logged in with the login token in the phone's secure storage until logout. | Must | Survives reopening; logout clears it |
| FR-41 | T-12 | D-08 | The Android app should return to the previous screen when the back button is pressed. | Should | Back does not close the app |
| FR-42 | T-04 | D-01, D-03 | The system shall let a teacher upload a source for a course of their subject, with the limits of FR-13, and share it with a class or assigned students, who can select it but not change, delete or download it. | Must | Sharing works for a class and for one student; only chosen students can use it and none can delete it; the 21st source of the teacher is refused; student sources stay private |
| FR-43 | T-05 | D-02, D-03 | The system shall let a teacher generate a quiz or summary from their own sources and assign it to a class or assigned students, after reading the quiz, removing questions or generating it again. | Must | Students get the checked quiz, never the draft; a new generation replaces the draft; tokens count for the teacher |
| FR-44 | T-05 | D-01, D-03 | The system shall show a teacher the results of the quizzes they assigned: submissions, scores, and results per topic and question. | Must | Results match the answers; other quizzes stay private |
| FR-45 | T-06 | D-01, D-03 | The system shall let a teacher add a note of up to 500 characters to an assigned student's weekly plan, only for their subject. | Must | The student sees it; 501 characters, other students and other subjects are refused |
| FR-46 | T-05 | D-02, D-03 | The system should let a student choose the topics and style (quick review, detailed, exam preparation) of a summary and add an own instruction of up to 800 characters. | Should | The PDF follows the options and uses only the selected sources; 801 characters are refused |
| FR-47 | T-06 | D-01, D-03 | The system should let a student mark plan steps as completed, open past weekly plans and see the percentage of completed steps per week. | Should | 3 of 4 steps show 75%; only own plans |
| FR-48 | T-04 | D-02, D-03 | The system should let a student ask follow-up questions that use the earlier turns of the conversation. | Should | A follow-up gets a cited answer in context |
| FR-49 | T-06 | D-01, D-03 | The system should keep the weekly plan within an hour cap that the student can set, and give a student with no weak topic a maintenance plan. | Should | Topics over the cap are postponed; caps of 1 and 26 hours are refused; the maintenance plan has 2 to 3 hours |
| FR-50 | T-07 | D-01, D-03 | The dashboard should show the trend of each topic's success rate and each student's average score in assigned quizzes, separately from the portal grades. | Should | Trend matches the last two assessments; only submitted assigned quizzes count |

**Functional requirement notes:**
- **Sources:** Charter: FR-01 to FR-04, FR-06, FR-07, FR-10 to FR-13, FR-16, FR-18, FR-19, FR-21, FR-26, FR-27, FR-32 to FR-37; Customer Meeting 1: FR-28 to FR-30 (issue #2), FR-22, FR-23 (issue #3); TA review and issue #4: FR-38, FR-39; Project Plan v1.1: FR-01, FR-16, FR-24, FR-25, FR-31, FR-37, FR-40, FR-41; KVKK: FR-07, FR-09, FR-17; team decisions: FR-02, FR-05, FR-08, FR-09, FR-12 to FR-15, FR-17, FR-20, FR-22, FR-28; Product Owner decisions: FR-42 to FR-50 (#215); customer requests of December 2026: FR-42 to FR-45 and FR-49 (#185, #186), FR-46 (#213), FR-47 (#214).
- **Notes:** "register" in the plan (WBS-2.3, WBS-2.4) means activating an imported account. Upload limits (processing time, storage cost), the weak-topic rule, quiz size and deletion rights are team decisions to confirm with the customer. FR-14 is a Should because the plan's tests assume PDF. FR-05 stops portal ID guessing; the 5-student minimum of FR-28 keeps single grades hidden.
- **Rules:** DOCX citations use the nearest heading. Hours per weak topic: 50-59%: 1, 40-49%: 2, 30-39%: 3, below 30%: 4, class rule only: 1. The weekly run is on Monday morning. The token limit (FR-37) is a configuration value under the budget (NFR-19). A teacher has the same token limits as a student, and the usage counts only for the teacher. Teachers cannot ask questions in v1.0.0. For a teacher, "a class" means the students of the class who are assigned to the teacher; the access to shared sources, summaries and quiz results follows the current assignment (FR-07, FR-42 to FR-44). A shared source counts only in the 20 sources of the teacher. The hour cap (FR-49) is 10 hours by default and 2 to 25 by choice. A maintenance plan covers the two topics with the lowest rates and repeats the topic with the oldest assessment.
- **Order:** FR-46 and FR-47 come before the other new Should requirements. If time is short, FR-48 to FR-50 are dropped first.

### 2.2 Non-functional Requirements

| Requirement ID | Quality attribute | Non-functional requirement (natural language) | Applies to | Verification / measurement |
|---|---|---|---|---|
| NFR-01 | Security | Passwords shall be stored only as salted hashes. | FR-02, FR-03 | Database check (WBS-10.3) |
| NFR-02 | Security | API keys and other secrets shall stay out of the source code. | Whole system | Secret scan in CI (WBS-10.1) |
| NFR-03 | Security | Every API call shall check the user's role and assignments. | FR-06, FR-07 | Authorization tests (WBS-2.2, WBS-7.1) |
| NFR-04 | Privacy (KVKK) | Only personal data that functions need shall be stored. | Whole system | Privacy review (WBS-2.1, WBS-10.3) |
| NFR-05 | Privacy (KVKK) | No real student data shall be used in development and tests. | Whole system | Data set check (WBS-10.3) |
| NFR-06 | Privacy (KVKK) | Deleting an account shall remove all of the user's personal data. | FR-09, FR-17 | Deletion test (WBS-10.3) |
| NFR-07 | Security | Instructions inside uploaded files shall not change the AI's behavior or the data it shows. | FR-18, FR-21, FR-22, FR-43, FR-46 | Prompt-injection tests (WBS-10.3) |
| NFR-08 | Performance | Normal API calls shall answer within 1 second on average with 20 simultaneous users. | Whole system | Load test (WBS-10.3) |
| NFR-09 | Performance | At least 90% of cited answers shall start to appear within 20 seconds. | FR-18 | Timed questions (WBS-10.3, #158) |
| NFR-10 | Performance | Summary and quiz jobs shall show their status and finish within 2 minutes. | FR-01, FR-21, FR-22 | Timed jobs (WBS-10.3) |
| NFR-11 | Usability | The interface, answers and material shall be in Turkish, also for English input; quotes keep their language. | All users; FR-18, FR-21, FR-22 | Review (WBS-10.2, WBS-10.4) |
| NFR-12 | Usability | Every role shall have clear navigation to its main functions. | All users | Usability sessions (WBS-10.4) |
| NFR-13 | Usability | All pages shall be usable on phone screens from 360 px wide. | All pages; FR-38 | Viewport tests (WBS-12.2) |
| NFR-14 | Usability | The System Usability Scale (SUS) score shall be at least 70. | UT-01 | SUS with 5+ students (WBS-10.4) |
| NFR-15 | Accessibility | Pages shall meet WCAG 2.1 AA basics (keyboard, contrast, labels, alternative texts). | All pages | Lighthouse 90+, keyboard test (WBS-10.4) |
| NFR-16 | Portability | The mobile apps shall run on Android 10+ (updated Android System WebView, Chrome 111+) and iOS 16.4+ with the web app's functions and accounts. | FR-38, FR-39, FR-40, FR-41 | Device tests (WBS-12.2, WBS-10.5) |
| NFR-17 | Reliability | If an AI provider fails, the system shall retry and fall back to another provider. | FR-36 | Failure tests (WBS-8.2) |
| NFR-18 | Reliability | A generation job that fails or runs over 2 minutes shall be marked as failed with an error message. | FR-01, FR-25 | Failure tests (WBS-5.2) |
| NFR-19 | Cost | Paid AI usage shall stay under $20 per month for the team, with per-student usage records and limits. | FR-35, FR-37 | Budget tests (WBS-8.2), dashboard |
| NFR-20 | AI output quality | At least 80% of evaluation answers shall cite a correct passage. | FR-18 | About 50 questions (WBS-10.2) |
| NFR-21 | AI output quality | At least 95% of evaluation summaries shall compile to PDF. | FR-21 | Evaluation runs (WBS-10.2) |
| NFR-22 | Maintainability | The backend shall have at least 80% test coverage (course standard). | Whole system | CI coverage report (WBS-1.5) |
| NFR-23 | Maintainability | Code shall pass the linters before it is merged. | Whole system | CI lint checks (WBS-1.4) |
| NFR-24 | Maintainability | Every change shall be reviewed in a pull request before it is merged. | Whole system | Branch protection (WBS-1.4, WBS-10.1) |
| NFR-25 | Deployability | Merged changes shall deploy automatically to the cloud after all tests pass. | Whole system | Pipeline check (WBS-9.2) |
| NFR-26 | Architecture constraint | The web and mobile apps shall use the same documented REST API. | Whole system; FR-38 | Contract tests in CI (WBS-1.1, WBS-1.5) |

**Non-functional requirement notes / assumptions:**
Thresholds come from Project Plan v1.1 (1.4, D-02). The team changed NFR-09 from 10 to 20 seconds on 20.12.2026 (#158), because the EVREN service is often too busy to answer within 10 seconds. "Normal API calls" wait for no AI answer or job; 20 users is one class. The requirements hold on the deployed system with mock portal data.

---

## 3. Use Cases

### 3.1 User Types

| User type ID | User type / actor | Description and responsibilities | Goals / typical actions | Related requirement ID(s) |
|---|---|---|---|---|
| UT-01 | Student | Primary human actor; K-12 student with a portal account | Studies with sources, answers, summaries, quizzes and plans | FR-02, FR-03, FR-10, FR-13, FR-18, FR-21 to FR-23, FR-29, FR-38, FR-46 to FR-49 |
| UT-02 | Teacher | Primary human actor; teaches one subject to assigned students | Follows students' topic results and AI usage; shares sources, assigns quizzes and summaries, adds plan notes | FR-03, FR-07, FR-32, FR-34, FR-42 to FR-45, FR-50 |
| UT-03 | Administrator | Primary human actor; manages a group of teachers and students | Follows results, manages assignments, deletes accounts | FR-03, FR-07 to FR-09, FR-33, FR-34, FR-50 |
| UT-04 | School portal (mock EBA) | Secondary actor; external system behind the adapter | Provides accounts, assignments, courses, topics, grades | FR-10 to FR-12 |
| UT-05 | AI providers | Secondary actors; external systems behind the gateway | Generate answers, summaries, quizzes, study steps | FR-18, FR-21, FR-22, FR-29, FR-36, FR-43 |
| UT-06 | Background worker | Secondary actor; automated, inside the system | Processes uploads, generates material, runs weekly planning | FR-01, FR-16, FR-30 |

**Access or role distinctions:**
Students see only their own data and what a teacher shared with them. Teachers see their assigned students in their subject, administrators in all subjects; a teacher sees detailed quiz results only for quizzes that the teacher assigned; only administrators change assignments and delete accounts. Secondary actors have no interface.

### 3.2 User Scenarios

#### Personas

| Persona ID | Persona name | User type ID | Goals and context | Relevant needs or constraints |
|---|---|---|---|---|
| P-01 | Elif | UT-01 | 10th-grade student in Istanbul, weak in some chemistry topics | Uses a laptop at home and a phone on the bus |
| P-02 | Murat Bey | UT-02 | Chemistry teacher with three 10th-grade classes | Wants to see quickly where his students struggle |
| P-03 | Ayşe Hanım | UT-03 | The school's administrator for Chiron | Keeps assignments right and watches AI usage |

#### Scenario Narratives

**SC-01 — Getting started**  
**Persona:** P-01 — Elif  
**Related requirements:** FR-02, FR-03, FR-10, FR-11

At the start of the term Elif hears that her school now uses Chiron. She opens the website, enters her portal ID and, because it is her first login, sets a password. Her courses and topics are already there from the school portal, so she has nothing to set up.

**SC-02 — Asking about the course notes**  
**Persona:** P-01 — Elif  
**Related requirements:** FR-13, FR-15, FR-16, FR-18, FR-19

Elif has a chemistry test on Friday and uploads three PDFs. One is a scan without readable text, which Chiron reports; the others are soon ready. She asks how ionic and covalent bonds differ and gets a Turkish answer whose citations open the source page. For a topic outside her notes, Chiron says the answer is not in her sources.

**SC-03 — Revising before the test**  
**Persona:** P-01 — Elif  
**Related requirements:** FR-01, FR-21 to FR-25, FR-46

The night before the test Elif asks for a summary of chemical bonds in the exam preparation style and a quiz, and Chiron shows both as being prepared. The summary arrives as a PDF, and the quiz has eight questions. After submitting, she sees her score, the right answers and the passage behind each question, and rereads the passages on chemical bonds.

**SC-04 — Following the weekly plan**  
**Persona:** P-01 — Elif  
**Related requirements:** FR-27 to FR-31, FR-45, FR-47

On Monday Elif opens her study plan, made from her latest grades. It lists three weak topics: two below 60% and one at 70% while her class average is 88%. Each shows her rate, the class average where it applies, the hours and the steps: review the topic, then solve practice questions. A note from her chemistry teacher tells her where to start. Last week's plan shows that she completed 75% of its steps.

**SC-05 — A teacher checks his classes**  
**Persona:** P-02 — Murat Bey  
**Related requirements:** FR-07, FR-32, FR-34, FR-42 to FR-45

Before the next unit Murat Bey opens his dashboard. He sees only his assigned students, and only chemistry. Many of them are weak in chemical bonds, so he plans a revision lesson. He shares his notes with 10-A, creates a quiz from them, removes one question and assigns it. Two days later he reads the scores and adds a note to one student's weekly plan. He also checks his students' AI usage for the last month.

**SC-06 — The administrator fixes an assignment**  
**Persona:** P-03 — Ayşe Hanım  
**Related requirements:** FR-08, FR-09, FR-33, FR-34

A student changed class, but the imported assignments still list her old teacher. Ayşe Hanım moves her to the new teacher, whose dashboard now shows her. She checks her students' results in all subjects and their AI usage. When a student leaves, she deletes the account with the student's files and results.

**SC-07 — Studying on the phone**  
**Persona:** P-01 — Elif  
**Related requirements:** FR-38 to FR-41

On the bus Elif opens the Chiron app and is still logged in from yesterday. She uploads a PDF from her phone's files and reads yesterday's summary PDF. When she presses the back button, the app goes back to the previous screen instead of closing.

**SC-08 — An AI provider goes down**  
**Persona:** P-01 — Elif  
**Related requirements:** FR-35 to FR-37

While Elif asks a question, the first AI provider stops answering. Chiron switches to another one and she gets her answer as usual. Every request counts against her monthly token limit; near the end of a busy month she reaches it, and Chiron tells her when it resets.

#### User Stories Linked to the Project Plan

| User story ID | Scenario ID | Project Plan WBS activity ID | User story | Related requirement ID(s) |
|---|---|---|---|---|
| US-01 | SC-07 | WBS-1.6 | As a student, I want pages that work on laptop and phone so that I study anywhere. | FR-38 |
| US-02 | SC-03 | WBS-1.7 | As a student, I want to see if my summary or quiz is ready so that I can return in time. | FR-01 |
| US-03 | SC-01 | WBS-2.3 | As a user, I want to log in and out and see only my role's pages so that data stays private. | FR-03 to FR-07 |
| US-04 | SC-06 | WBS-2.3 | As an administrator, I want to change assignments and delete accounts so that data stays correct. | FR-08, FR-09 |
| US-05 | SC-01 | WBS-2.4 | As a new user, I want to activate my account with a single-use code so that I can start. | FR-02 |
| US-06 | SC-01 | WBS-3.3 | As a student, I want my courses and grades from the portal so that I need not type them. | FR-10 to FR-12 |
| US-07 | SC-02 | WBS-4.3 | As a student, I want to upload my notes and slides so that I can ask about them. | FR-13 to FR-17 |
| US-08 | SC-02 | WBS-4.4 | As a student, I want answers that cite my sources so that I can check them. | FR-18, FR-19 |
| US-20 | SC-05 | WBS-4.4 | As a teacher, I want to share my sources with a class or students so that they study the lesson's material. | FR-42 |
| US-09 | SC-02 | WBS-4.5 | As a student, I want cited passages and earlier questions so that I can study further. | FR-18, FR-20, FR-48 |
| US-10 | SC-03 | WBS-5.3 | As a student, I want a PDF summary so that I can revise quickly. | FR-21, FR-25, FR-46 |
| US-11 | SC-03 | WBS-5.4 | As a student, I want a quiz from my sources so that I can test myself. | FR-22, FR-24 |
| US-21 | SC-05 | WBS-5.4 | As a teacher, I want to check and assign quizzes and summaries and see quiz results so that I know what was not understood. | FR-43, FR-44 |
| US-12 | SC-03 | WBS-5.5 | As a student, I want corrections with sources after a quiz so that I learn from mistakes. | FR-23 |
| US-13 | SC-04 | WBS-6.3 | As a student, I want my weak topics found weekly so that I know where to focus. | FR-27, FR-28, FR-30 |
| US-22 | SC-05 | WBS-6.3 | As a teacher, I want to add a note to a student's weekly plan so that the student knows where to start. | FR-45 |
| US-14 | SC-04 | WBS-6.4 | As a student, I want hours and steps for each weak topic so that I can plan my week. | FR-29, FR-31, FR-47, FR-49 |
| US-15 | SC-05 | WBS-7.2 | As a teacher, I want my students' topic results and AI usage so that I see who needs help. | FR-32, FR-34, FR-50 |
| US-16 | SC-06 | WBS-7.3 | As an administrator, I want results in all subjects and AI usage so that I follow Chiron's use. | FR-33, FR-34, FR-50 |
| US-17 | SC-08 | WBS-8.3 | As a student, I want answers even if a provider is down so that I am not stuck. | FR-35 to FR-37 |
| US-18 | SC-07 | WBS-12.3 | As a student, I want a phone app that keeps me logged in so that I need no laptop. | FR-38, FR-40 |
| US-19 | SC-07 | WBS-12.4 | As a student, I want uploads, PDFs and the back button to work on my phone as on the web. | FR-39, FR-41 |

These internal WBS activities have no user story: WBS-1.1 to WBS-1.5, WBS-2.1, WBS-2.2, WBS-3.1, WBS-3.2, WBS-4.1, WBS-4.2, WBS-5.1, WBS-5.2, WBS-6.1, WBS-6.2, WBS-7.1, WBS-8.1, WBS-8.2, WBS-9.1, WBS-9.2, WBS-10.1 to WBS-10.6, WBS-11.1 to WBS-11.8, WBS-12.1, WBS-12.2.

### 3.3 Use Case Diagrams

Dashed arrows are «include» relationships; critical use cases are red.

#### 3.3.1 Whole-System Use Case Diagram

```mermaid
flowchart LR
    Stu["Student"]
    Tea["Teacher"]
    Adm["Administrator"]
    subgraph S["Chiron"]
        UC01(["UC-01: Activate account and log in"])
        UC02(["UC-02: Manage assignments and accounts"])
        UC03(["UC-03: Browse courses and topics"])
        UC04(["UC-04: Upload a source"])
        UC05(["UC-05: Ask a question about my sources"])
        UC06(["UC-06: Get a summary PDF"])
        UC07(["UC-07: Take a quiz"])
        UC08(["UC-08: Follow my weekly study plan"])
        UC09(["UC-09: Monitor my students"])
        UC10(["UC-10: Monitor students across subjects"])
        UC11(["UC-11: Answer an AI request within the limits"])
        UC12(["UC-12: Create the weekly study plans"])
        UC13(["UC-13: Use Chiron on the phone"])
    end
    Portal["School portal (mock EBA)"]
    AI["AI providers"]
    Worker["Background worker"]
    Stu --> UC01
    Tea --> UC01
    Adm --> UC01
    Adm --> UC02
    Stu --> UC03
    Stu --> UC04
    Stu --> UC05
    Stu --> UC06
    Stu --> UC07
    Stu --> UC08
    Tea --> UC04
    Tea --> UC06
    Tea --> UC07
    Tea --> UC09
    Adm --> UC10
    Stu --> UC13
    Tea --> UC13
    Adm --> UC13
    UC01 --> Portal
    UC11 --> AI
    Worker --> UC12
    UC12 --> Portal
    UC04 --> Worker
    UC06 --> Worker
    UC07 --> Worker
    UC05 -.->|«include»| UC11
    UC06 -.->|«include»| UC11
    UC07 -.->|«include»| UC11
    UC13 -.->|«include»| UC01
    UC13 -.->|«include»| UC04
    UC08 -.->|uses the plan of| UC12
    UC12 -.->|«include»| UC11
    classDef critical fill:#ffe1e1,stroke:#d33,stroke-width:3px;
    class UC04,UC05,UC08 critical;
```

**Whole-system diagram notes:**  
Every AI request goes through UC-11. The worker runs the jobs of UC-04, UC-06 and UC-07 and the weekly UC-12, whose plan UC-08 shows. UC-13 brings the use cases to the phone.

#### 3.3.2 Functionality-Specific Use Case Diagram — Accounts and access

```mermaid
flowchart LR
    Stu["Student"]
    Tea["Teacher"]
    Adm["Administrator"]
    subgraph S["Accounts and access"]
        UC01(["UC-01: Activate account and log in"])
        UC02(["UC-02: Manage assignments and accounts"])
        UC03(["UC-03: Browse courses and topics"])
    end
    Portal["School portal"]
    Stu --> UC01
    Tea --> UC01
    Adm --> UC01
    Adm --> UC02
    Stu --> UC03
    UC01 --> Portal
```

**Functionality covered:** T-02, T-03 / FR-02 to FR-12 / UC-01, UC-02, UC-03  
**Diagram notes:** Accounts come from the portal; only administrators change them.

#### 3.3.3 Functionality-Specific Use Case Diagram — Sources and cited answers

```mermaid
flowchart LR
    Stu["Student"]
    Tea["Teacher"]
    subgraph S["Sources and cited answers"]
        UC04(["UC-04: Upload a source"])
        UC05(["UC-05: Ask a question about my sources"])
        UC11(["UC-11: Answer an AI request within the limits"])
    end
    AI["AI providers"]
    Worker["Background worker"]
    Stu --> UC04
    Stu --> UC05
    Tea --> UC04
    UC04 --> Worker
    UC11 --> AI
    UC05 -.->|«include»| UC11
    classDef critical fill:#ffe1e1,stroke:#d33,stroke-width:3px;
    class UC04,UC05 critical;
```

**Functionality covered:** T-04, T-08 / FR-13 to FR-20, FR-35 to FR-37, FR-42, FR-48 / UC-04, UC-05, UC-11  
**Diagram notes:** The worker processes uploads.

#### 3.3.4 Functionality-Specific Use Case Diagram — Summaries and quizzes

```mermaid
flowchart LR
    Stu["Student"]
    Tea["Teacher"]
    subgraph S["Summaries and quizzes"]
        UC06(["UC-06: Get a summary PDF"])
        UC07(["UC-07: Take a quiz"])
        UC11(["UC-11: Answer an AI request within the limits"])
    end
    AI["AI providers"]
    Worker["Background worker"]
    Stu --> UC06
    Stu --> UC07
    Tea --> UC06
    Tea --> UC07
    UC06 --> Worker
    UC07 --> Worker
    UC11 --> AI
    UC06 -.->|«include»| UC11
    UC07 -.->|«include»| UC11
```

**Functionality covered:** T-05 / FR-21 to FR-26, FR-43, FR-46 / UC-06, UC-07  
**Diagram notes:** Flashcards (FR-26) are an optional flow of UC-07.

#### 3.3.5 Functionality-Specific Use Case Diagram — Weekly study planner

```mermaid
flowchart LR
    Stu["Student"]
    subgraph S["Weekly study planner"]
        UC08(["UC-08: Follow my weekly study plan"])
        UC12(["UC-12: Create the weekly study plans"])
        UC11(["UC-11: Answer an AI request within the limits"])
    end
    Worker["Background worker"]
    Portal["School portal"]
    AI["AI providers"]
    Stu --> UC08
    Worker --> UC12
    UC12 --> Portal
    UC11 --> AI
    UC08 -.->|uses the plan of| UC12
    UC12 -.->|«include»| UC11
    classDef critical fill:#ffe1e1,stroke:#d33,stroke-width:3px;
    class UC08 critical;
```

**Functionality covered:** T-06, T-03, T-08 / FR-27 to FR-31, FR-47, FR-49 / UC-08, UC-12, UC-11  
**Diagram notes:** "Uses the plan of" is a data dependency, not an include.

#### 3.3.6 Functionality-Specific Use Case Diagram — Dashboards

```mermaid
flowchart LR
    Tea["Teacher"]
    Adm["Administrator"]
    subgraph S["Dashboards"]
        UC09(["UC-09: Monitor my students"])
        UC10(["UC-10: Monitor students across subjects"])
    end
    Tea --> UC09
    Adm --> UC10
```

**Functionality covered:** T-07, T-05, T-06 / FR-32 to FR-34, FR-44, FR-45, FR-50 / UC-09, UC-10  
**Diagram notes:** Teachers see one subject, administrators all.

#### 3.3.7 Functionality-Specific Use Case Diagram — Mobile application

```mermaid
flowchart LR
    Stu["Student"]
    Tea["Teacher"]
    Adm["Administrator"]
    subgraph S["Mobile application"]
        UC13(["UC-13: Use Chiron on the phone"])
        UC01(["UC-01: Activate account and log in"])
        UC04(["UC-04: Upload a source"])
    end
    Stu --> UC13
    Tea --> UC13
    Adm --> UC13
    UC13 -.->|«include»| UC01
    UC13 -.->|«include»| UC04
    classDef critical fill:#ffe1e1,stroke:#d33,stroke-width:3px;
    class UC04 critical;
```

**Functionality covered:** T-12 / FR-38 to FR-41 / UC-13  
**Diagram notes:** Login and upload behave differently on a phone.

### 3.4 Use Cases

#### 3.4.1 Use Case Coverage Matrix

| Project Plan task ID | Functional requirement ID(s) | Use case ID(s) | Scenario ID(s) |
|---|---|---|---|
| T-01 | FR-01 | UC-04, UC-06, UC-07 | SC-02, SC-03 |
| T-02 | FR-02 to FR-09 | UC-01, UC-02, UC-09, UC-10 | SC-01, SC-05, SC-06 |
| T-03 | FR-10 to FR-12 | UC-01 to UC-03, UC-12 | SC-01, SC-04 |
| T-04 | FR-13 to FR-20, FR-42, FR-48 | UC-04, UC-05 | SC-02, SC-05 |
| T-05 | FR-21 to FR-26, FR-43, FR-44, FR-46 | UC-06, UC-07, UC-09 | SC-03, SC-05 |
| T-06 | FR-27 to FR-31, FR-45, FR-47, FR-49 | UC-08, UC-09, UC-12 | SC-04, SC-05 |
| T-07 | FR-32 to FR-34, FR-50 | UC-09, UC-10 | SC-05, SC-06 |
| T-08 | FR-35 to FR-37 | UC-05, UC-11, UC-12 | SC-08 |
| T-09 | None (NFR-25) | None | None |
| T-10 | None (NFRs) | None | None |
| T-11 | None | None | None |
| T-12 | FR-38 to FR-41 | UC-13 | SC-07 |

T-09 to T-11 have no user goal.

#### 3.4.2 UC-01 — Activate account and log in

| Field | Description |
|---|---|
| **Use case ID** | UC-01 |
| **Use case name** | Activate account and log in |
| **Goal / Purpose** | Use one's role functions. |
| **Actor(s)** | UT-01, UT-02, UT-03; UT-04 (secondary) |
| **Related Project Plan task(s)** | T-02, T-03 |
| **Related functional requirement(s)** | FR-02 to FR-06, FR-11 |

**Pre-condition(s):**  
The account was imported (FR-12). For the first login, the user has an activation code.

**Main success flow:**

1. **Actor:** Opens activation at the first login.
2. **System:** Asks for the portal ID, the single-use code and a new password.
3. **Actor:** Enters them.
4. **System:** Checks the code, activates, logs in and reads a student's grades.
5. **System:** Shows the role's start page.

**Alternative flows:**

- **A1 — Returning user (branches from step 1):** Enters the portal ID and password; continues at step 4 without activation.
- **A2 — Log out (branches from step 5):** The session ends.
- **A3 — Forgotten password (branches from step 1):** Sets a new password with a single-use reset code from a teacher or administrator; continues at step 4 without activation.

**Exception / error flows (if applicable):**

- **E1 — Unknown portal ID, or invalid, used or expired code (occurs at step 4, in A1 or in A3):** One general error.
- **E2 — Wrong password (occurs in A1):** The same error as E1.
- **E3 — Portal not reachable (occurs at step 4):** Last grades and their date are shown.

**Post-condition(s):**  
Only the role's pages are available.

#### 3.4.3 UC-02 — Manage assignments and accounts

| Field | Description |
|---|---|
| **Use case ID** | UC-02 |
| **Use case name** | Manage assignments and accounts |
| **Goal / Purpose** | Keep assignments and accounts correct. |
| **Actor(s)** | UT-03 |
| **Related Project Plan task(s)** | T-02, T-03 |
| **Related functional requirement(s)** | FR-08, FR-09, FR-12 |

**Pre-condition(s):**  
Assignments were imported.

**Main success flow:**

1. **Actor:** Opens the assignments page.
2. **System:** Shows their teachers and students.
3. **Actor:** Moves a student to another teacher.
4. **System:** Saves the change.
5. **System:** Shows the student to the new teacher.

**Alternative flows:**

- **A1 — Delete an account (branches from step 3):** After confirmation the account, sources and material are deleted. For a teacher, the confirmation says that the shared sources and quiz assignments are also deleted.
- **A2 — Import new accounts (branches from step 1):** Only new accounts are added; assignments stay.
- **A3 — Move a teacher to another administrator (branches from step 3):**
  1. The administrator moves a teacher; the students stay.
  2. The system saves the change.
  3. Students can follow one by one (FR-08).

**Exception / error flows (if applicable):**

- **E1 — Teacher outside the group (occurs at step 3):** Refused with the reason.

**Post-condition(s):**  
Assignments and dashboards are updated.

#### 3.4.4 UC-03 — Browse courses and topics

| Field | Description |
|---|---|
| **Use case ID** | UC-03 |
| **Use case name** | Browse courses and topics |
| **Goal / Purpose** | See one's courses without typing them. |
| **Actor(s)** | UT-01 |
| **Related Project Plan task(s)** | T-03 |
| **Related functional requirement(s)** | FR-10 |

**Pre-condition(s):**  
The student is logged in.

**Main success flow:**

1. **Actor:** Opens the courses page.
2. **System:** Shows courses, units and topics.
3. **Actor:** Opens a course.
4. **System:** Shows its topics and sources.

**Alternative flows:**

- **A1 — No courses yet (branches from step 2):** Suggests contacting the administrator.

**Post-condition(s):**  
The portal's courses are shown.

#### 3.4.5 UC-04 — Upload a source (critical)

| Field | Description |
|---|---|
| **Use case ID** | UC-04 |
| **Use case name** | Upload a source |
| **Goal / Purpose** | Add material to study with. |
| **Actor(s)** | UT-01, UT-02; UT-06 (secondary) |
| **Related Project Plan task(s)** | T-04, T-01 |
| **Related functional requirement(s)** | FR-01, FR-13 to FR-17, FR-42 |

**Pre-condition(s):**  
A course is open.

**Main success flow:**

1. **Actor:** Selects a file (PDF; DOCX, PPTX if FR-14 is built).
2. **System:** Checks type, size and limit.
3. **System:** Stores and starts processing it.
4. **System:** Shows "processing".
5. **System:** Shows "ready".

**Alternative flows:**

- **A1 — Delete a source (branches from step 1):** After confirmation it is no longer used.
- **A2 — A teacher shares a source (branches from step 1):** The teacher also chooses a class or assigned students, who can then select it.

**Exception / error flows (if applicable):**

- **E1 — Invalid file (occurs at step 2):** Rejected with the reason and accepted formats.
- **E2 — No readable text (occurs at step 3):** Marked as failed; delete or replace it.

**Post-condition(s):**  
The source can be selected.

#### 3.4.6 UC-05 — Ask a question about my sources (critical)

| Field | Description |
|---|---|
| **Use case ID** | UC-05 |
| **Use case name** | Ask a question about my sources |
| **Goal / Purpose** | Get a checkable answer from one's sources. |
| **Actor(s)** | UT-01; UT-05 (secondary) |
| **Related Project Plan task(s)** | T-04, T-08 |
| **Related functional requirement(s)** | FR-18 to FR-20, FR-48 |

**Pre-condition(s):**  
A ready source exists.

**Main success flow:**

1. **Actor:** Selects sources and asks.
2. **System:** Finds fitting passages.
3. **System:** Asks the AI (includes UC-11).
4. **System:** Shows a Turkish answer with citations.
5. **System:** Saves the question and answer.
6. **Actor:** Clicks a citation.
7. **System:** Opens the passage.

**Alternative flows:**

- **A1 — No answer in the sources (branches from step 2):** Says so; no AI request.
- **A2 — Follow-up question (branches from step 5):** The earlier turns of the conversation are also used; back to step 2.

**Exception / error flows (if applicable):**

- **E1 — AI limit reached (occurs at step 3):** Limit message with reset date.
- **E2 — No provider answers (occurs at step 3):** Error; the student can retry.

**Post-condition(s):**  
A cited answer is in the history.

#### 3.4.7 UC-06 — Get a summary PDF

| Field | Description |
|---|---|
| **Use case ID** | UC-06 |
| **Use case name** | Get a summary PDF |
| **Goal / Purpose** | Revise quickly with a summary. |
| **Actor(s)** | UT-01, UT-02; UT-05, UT-06 (secondary) |
| **Related Project Plan task(s)** | T-05, T-01 |
| **Related functional requirement(s)** | FR-01, FR-21, FR-25, FR-43, FR-46 |

**Pre-condition(s):**  
A ready source exists.

**Main success flow:**

1. **Actor:** Asks for a summary of sources.
2. **System:** Starts the job; shows its status (FR-01).
3. **System:** Generates a Turkish summary (includes UC-11) and a PDF.
4. **System:** Shows it as ready.
5. **Actor:** Downloads and opens the PDF.

**Alternative flows:**

- **A1 — Student leaves the page (branches from step 2):** The job continues; resumes at step 4.
- **A2 — Options (branches from step 1):** The student chooses topics, a style or an own instruction; the summary follows them.
- **A3 — A teacher shares a summary (branches from step 1):** The teacher chooses own sources and a class or assigned students, who can download the PDF when it is ready.

**Exception / error flows (if applicable):**

- **E1 — Generation fails (occurs at step 3):** PDF error or over 2 minutes: failed, with retry.

**Post-condition(s):**  
The PDF is in the course.

#### 3.4.8 UC-07 — Take a quiz

| Field | Description |
|---|---|
| **Use case ID** | UC-07 |
| **Use case name** | Take a quiz |
| **Goal / Purpose** | Test oneself on the sources. |
| **Actor(s)** | UT-01, UT-02; UT-05, UT-06 (secondary) |
| **Related Project Plan task(s)** | T-05, T-01 |
| **Related functional requirement(s)** | FR-22 to FR-26, FR-43 |

**Pre-condition(s):**  
A ready source exists.

**Main success flow:**

1. **Actor:** Asks for a quiz of sources.
2. **System:** Generates 5-10 topic-tagged questions (includes UC-11).
3. **Actor:** Answers and submits.
4. **System:** Shows score, correct answers and citations.
5. **System:** Saves answers and topic scores.

**Alternative flows:**

- **A1 — Flashcards (optional scope) (branches from step 1):** If FR-26 is built, cards with passages instead.
- **A2 — A teacher assigns a quiz (branches from step 1):**
  1. The system generates a draft from the teacher's sources that only the teacher sees.
  2. The teacher removes questions or generates the quiz again.
  3. The teacher assigns it to a class or assigned students, with a due date if necessary; students continue at step 3.

**Exception / error flows (if applicable):**

- **E1 — Generation fails (occurs at step 2):** Message and retry.

**Post-condition(s):**  
The result is saved.

#### 3.4.9 UC-08 — Follow my weekly study plan (critical)

| Field | Description |
|---|---|
| **Use case ID** | UC-08 |
| **Use case name** | Follow my weekly study plan |
| **Goal / Purpose** | Know what to study this week. |
| **Actor(s)** | UT-01 |
| **Related Project Plan task(s)** | T-06 |
| **Related functional requirement(s)** | FR-27 to FR-29, FR-31, FR-45, FR-47, FR-49 |

**Pre-condition(s):**  
This week's plan exists (UC-12).

**Main success flow:**

1. **Actor:** Opens the plan.
2. **System:** Shows weak topics (below 60%, or 15+ points under the class average).
3. **System:** Shows rate, class average if used, hours and steps.
4. **Actor:** Opens a step.
5. **System:** Opens the topic's sources; suggests a quiz.

**Alternative flows:**

- **A1 — No weak topics (branches from step 2):** Suggests a quiz; with FR-49, also shows a maintenance plan.
- **A2 — Past weeks (branches from step 1):** Shows a past plan and the percentage of its completed steps.
- **A3 — More hours than the cap (branches from step 3):** The topics over the cap are shown as postponed.
- **A4 — Teacher note (branches from step 3):** Shows the note with the teacher's name.
- **A5 — Mark a step as completed (branches from step 4):** Saved; the percentage is updated.
- **A6 — Set the hour cap (branches from step 1):** Saved for the planning runs (UC-12).

**Exception / error flows (if applicable):**

- **E1 — No grades yet (occurs at step 2):** The plan comes with the grades.

**Post-condition(s):**  
Hours and steps per weak topic are shown.

#### 3.4.10 UC-09 — Monitor my students

| Field | Description |
|---|---|
| **Use case ID** | UC-09 |
| **Use case name** | Monitor my students |
| **Goal / Purpose** | See who needs help in one's subject. |
| **Actor(s)** | UT-02 |
| **Related Project Plan task(s)** | T-07, T-02, T-05, T-06 |
| **Related functional requirement(s)** | FR-07, FR-32, FR-34, FR-44, FR-45, FR-50 |

**Pre-condition(s):**  
The teacher has assigned students.

**Main success flow:**

1. **Actor:** Opens the dashboard.
2. **System:** Shows topic rates in the subject; with FR-50, also the trend and the average score of assigned quizzes.
3. **Actor:** Chooses a period.
4. **System:** Shows own-subject token usage, each student's monthly quota percentage and the anonymous school average of the own subject (at least 15 students with data), with CSV export.

**Alternative flows:**

- **A1 — No assigned students (branches from step 2):** Suggests contacting the administrator.
- **A2 — Results of an assigned quiz (branches from step 2):** Shows submissions, scores and results per topic and question.
- **A3 — Add a note to a weekly plan (branches from step 2):** Saved for the teacher's subject and shown to the student (UC-08 A4).

**Exception / error flows (if applicable):**

- **E1 — Another student (occurs at step 2):** Access refused.

**Post-condition(s):**  
Only own students were shown.

#### 3.4.11 UC-10 — Monitor students across subjects

| Field | Description |
|---|---|
| **Use case ID** | UC-10 |
| **Use case name** | Monitor students across subjects |
| **Goal / Purpose** | Follow one's students in all subjects. |
| **Actor(s)** | UT-03 |
| **Related Project Plan task(s)** | T-07, T-02 |
| **Related functional requirement(s)** | FR-07, FR-33, FR-34, FR-50 |

**Pre-condition(s):**  
The administrator has assigned students.

**Main success flow:**

1. **Actor:** Opens the dashboard.
2. **System:** Shows topic rates in all subjects; with FR-50, also the trend and the average score of assigned quizzes.
3. **Actor:** Filters by subject, class and period.
4. **System:** Shows results and token usage in all assigned courses, the anonymous school average (at least 15 students with data) and CSV export.

**Alternative flows:**

- **A1 — No data for the period (branches from step 4):** Zero usage is shown.

**Post-condition(s):**  
Own students' data was shown.

#### 3.4.12 UC-11 — Answer an AI request within the limits

| Field | Description |
|---|---|
| **Use case ID** | UC-11 |
| **Use case name** | Answer an AI request within the limits |
| **Goal / Purpose** | Get AI answers within limits, despite failures. |
| **Actor(s)** | UT-01, UT-02, UT-06 (through other use cases); UT-05 (secondary) |
| **Related Project Plan task(s)** | T-08 |
| **Related functional requirement(s)** | FR-35 to FR-37, FR-43 |

**Pre-condition(s):**  
A use case sent an AI request.

**Main success flow:**

1. **System:** Checks the monthly token limit.
2. **System:** Sends the request to the first provider.
3. **System:** Records the tokens of the answer.
4. **System:** Returns the answer.

**Alternative flows:**

- **A1 — Provider fails (branches from step 2):** Error, rate limit or timeout: the next provider is tried; back to step 3.

**Exception / error flows (if applicable):**

- **E1 — Limit reached (occurs at step 1):** No request; limit message with reset date.
- **E2 — All providers fail (occurs at step 2):** An error is returned.

**Post-condition(s):**  
Answered or refused; tokens recorded.

#### 3.4.13 UC-12 — Create the weekly study plans

| Field | Description |
|---|---|
| **Use case ID** | UC-12 |
| **Use case name** | Create the weekly study plans |
| **Goal / Purpose** | Give every student a new weekly plan. |
| **Actor(s)** | UT-06; UT-04, UT-05 (secondary) |
| **Related Project Plan task(s)** | T-06, T-03, T-08 |
| **Related functional requirement(s)** | FR-11, FR-27 to FR-30, FR-49 |

**Pre-condition(s):**  
A new week starts.

**Main success flow:**

1. **System:** The worker starts the run.
2. **System:** Reads all students' latest grades.
3. **System:** Computes rates and averages; marks weak topics.
4. **System:** Sets hours and AI-written steps (includes UC-11).
5. **System:** Saves the plans for UC-08.

**Alternative flows:**

- **A1 — Portal not reachable (branches from step 2):** Stored grades are used and dated.
- **A2 — Hour cap or no weak topic (branches from step 4):** Topics over the cap are postponed, or a maintenance plan is created (FR-49).

**Exception / error flows (if applicable):**

- **E1 — Step generation fails (occurs at step 4):** Default steps are used.

**Post-condition(s):**  
Every student has this week's plan.

#### 3.4.14 UC-13 — Use Chiron on the phone

| Field | Description |
|---|---|
| **Use case ID** | UC-13 |
| **Use case name** | Use Chiron on the phone |
| **Goal / Purpose** | Use Chiron on a phone as on the web. |
| **Actor(s)** | UT-01, UT-02, UT-03 |
| **Related Project Plan task(s)** | T-12 |
| **Related functional requirement(s)** | FR-38 to FR-41 |

**Pre-condition(s):**  
The app runs on Android 10+ (updated Android System WebView, Chrome 111+) or iOS 16.4+.

**Main success flow:**

1. **Actor:** Opens the app.
2. **System:** Uses the stored token or shows login (UC-01).
3. **Actor:** Picks a file on the phone.
4. **System:** Uploads it (UC-04).
5. **Actor:** Opens a summary PDF.
6. **System:** Downloads and opens it.

**Alternative flows:**

- **A1 — Back button (Android) (branches from step 3):** Goes to the previous screen.

**Exception / error flows (if applicable):**

- **E1 — No internet connection (occurs at step 2):** Says so and retries later.

**Post-condition(s):**  
Same account and data as on the web.

---

## 4. User Interface Model

UI-01 to UI-07 come from the WBS-11.3 wireframes; UI-08 and UI-09 follow the same style for teacher and administrator flows. UI-10 was added on 20.12.2026 and has no wireframe yet (#194). All interface text is in Turkish.

| Screen ID | Screen name | User story ID(s) | Project Plan component(s) | Related requirement or use case ID(s) |
|---|---|---|---|---|
| UI-01 | Login and activation | US-03, US-05 | Login pages, WBS-2.4; Auth & roles, WBS-2.3; T-02 | FR-02 to FR-06, UC-01 |
| UI-02 | Courses | US-06 | Frontend foundation, WBS-1.6; Adapter, WBS-3.3; T-03 | FR-10, UC-03 |
| UI-03 | Sources | US-07, US-02 | Upload & embedding, WBS-4.3; Job queue, WBS-1.7; T-04 | FR-01, FR-13 to FR-17, FR-42, UC-04 |
| UI-04 | Questions and citations | US-08, US-09, US-17 | Q&A page, WBS-4.5; Cited Q&A service, WBS-4.4; LLM gateway, WBS-8.3; T-04, T-08 | FR-18 to FR-20, FR-37, FR-48, UC-05, UC-11 |
| UI-05 | Summary | US-10, US-02 | Summary & quiz pages, WBS-5.5; Summary generation, WBS-5.3; Job queue, WBS-1.7; T-05 | FR-01, FR-21, FR-25, FR-46, UC-06 |
| UI-06 | Quiz and results | US-11, US-12 | Summary & quiz pages, WBS-5.5; Quiz generation, WBS-5.4; T-05 | FR-22 to FR-25, FR-43, UC-07 |
| UI-07 | Weekly study plan | US-13, US-14, US-01, US-22 | Study plan page, WBS-6.4; Planner service, WBS-6.3; Frontend foundation, WBS-1.6; T-06 | FR-27 to FR-29, FR-31, FR-38, FR-45, FR-47, FR-49, UC-08, UC-13 |
| UI-08 | Teacher and administrator dashboard | US-15, US-16, US-20 to US-22 | Dashboard pages, WBS-7.3; Dashboard API, WBS-7.2; T-07 | FR-07, FR-32 to FR-34, FR-42 to FR-45, FR-50, UC-04, UC-06, UC-07, UC-09, UC-10 |
| UI-09 | Assignments and accounts | US-04 | Auth & roles, WBS-2.3; Adapter, WBS-3.3; T-02, T-03 | FR-08, FR-09, FR-12, UC-02 |
| UI-10 | AI token analytics | US-15, US-16 | Dashboard pages, WBS-7.3; Dashboard API, WBS-7.2; T-07 | FR-07, FR-34, UC-09, UC-10 |

### 4.1 UI-01 — Login and activation

![Login wireframe](design/wireframes/login-desktop.svg)

![Activation wireframe](design/wireframes/activation-desktop.svg)

Used by all roles. The form has portal ID, password and "Giriş yap"; "İlk kez mi geliyorsun?" opens activation, where an imported user enters the portal ID and a single-use activation code and sets a password. A user who forgot the password sets a new one with a single-use reset code. Success opens the role's start page, and logout returns here. A wrong ID, password or code gives one general error.

### 4.2 UI-02 — Courses

![Courses wireframe](design/wireframes/courses-desktop.svg)

The student's start page. The sidebar keeps the selected course visible. Courses, units and topics come from the portal; a course opens its sources, questions, summaries and quizzes. Without courses an empty state appears; if the portal is down, the last data and its date show.

### 4.3 UI-03 — Sources

![Sources wireframe](design/wireframes/sources-desktop.svg)

Reached from the sidebar or a course. It has a course selector, "PDF yükle" with the limits, and a file list with status (işleniyor, hazır, başarısız) and delete buttons. Only ready sources can be selected. Each upload error has its own message; deleting asks for confirmation. A source shared by a teacher has no delete button (FR-42).

### 4.4 UI-04 — Questions and citations

![Questions wireframe](design/wireframes/questions-desktop.svg)

The student picks ready sources, types a question and presses "Gönder". The Turkish answer has numbered citations; a citation opens the passage and its page (a separate view on the phone). Earlier questions stay in the history, and a conversation takes follow-up questions (FR-48). "No answer", the token limit with its reset date and service errors have their own messages.

### 4.5 UI-05 — Summary

![Summary wireframe](design/wireframes/summaries-desktop.svg)

Reached from a course. The student chooses sources and, if necessary, topics, a style and an own instruction (FR-46), and presses "Özet oluştur"; the job card shows waiting and running, then download and open buttons. The student can leave and come back. A failed job, or one over 2 minutes, shows an error and a retry button.

### 4.6 UI-06 — Quiz and results

![Quiz wireframe](design/wireframes/quiz-desktop.svg)

Reached from a course or a plan step. 5-10 questions appear as radio groups, and answers stay hidden until "Yanıtları gönder". Then the score, correct options, topics and citations appear; a citation opens the passage as in UI-04. A generation error shows a message and a retry button. Quizzes assigned by a teacher also open here (FR-43).

### 4.7 UI-07 — Weekly study plan

![Study plan wireframe, desktop](design/wireframes/planner-desktop.svg)

![Study plan wireframe, phone](design/wireframes/planner-phone.svg)

Reached from the sidebar. The plan shows the week, the grade date and, for each weak topic, its reason, hours, steps and a button to its sources and a quiz. The phone mock-up shows the stacked mobile layout (UC-13). Without weak topics a quiz is suggested; without grades the plan comes later. The student marks completed steps and opens past weeks with their percentage (FR-47). Teacher notes (FR-45), postponed topics and the hour cap (FR-49) also appear here.

### 4.8 UI-08 — Teacher and administrator dashboard

![Teacher and administrator dashboard wireframe](images/requirements-analysis/teacher-dashboard-desktop.svg)

Teachers land here after login; administrators get the same layout for all subjects (UC-10). Filters set the subject (for administrators), class and usage period. Only assigned students appear, with topic rates, the class average and token usage; weak results are marked with text, not only color. An unassigned student's link gives an access error. A teacher also shares sources (FR-42), checks and assigns quizzes and summaries (FR-43), reads the quiz results (FR-44) and adds plan notes (FR-45) here. The trend and the average score of assigned quizzes are shown for each student (FR-50).

### 4.9 UI-09 — Assignments and accounts

![Assignments and accounts wireframe](images/requirements-analysis/admin-accounts-desktop.svg)

Administrators open it from the sidebar. The import button adds only new accounts and shows the job status. Student rows have teacher and administrator drop-downs and a delete button; the teachers tab moves a teacher without the students. Deleting needs confirmation; for a teacher, the dialog names the shared sources and the quiz assignments that are also deleted. A move to a teacher outside the group is refused with the reason.

---

## 5. Flow Diagrams

### 5.1 General Data Model

```mermaid
erDiagram
    SUBJECT ||--o{ COURSE : has
    SUBJECT |o--o{ USER : "taught by"
    SCHOOL_CLASS |o--o{ USER : "student in"
    COURSE ||--|{ UNIT : has
    UNIT ||--|{ TOPIC : has
    COURSE ||--o{ TEACHING : ""
    SCHOOL_CLASS ||--o{ TEACHING : ""
    USER |o--o{ TEACHING : teacher
    USER ||--o{ STUDENT_TEACHER : ""
    COURSE ||--o{ STUDENT_TEACHER : ""
    USER ||--o| TEACHER_ADMIN : ""
    USER ||--o| STUDENT_ADMIN : ""
    COURSE ||--o{ ASSESSMENT : ""
    ASSESSMENT ||--o{ GRADE : ""
    TOPIC ||--o{ GRADE : ""
    USER ||--o{ GRADE : earns
    USER ||--o{ SOURCE : uploads
    COURSE ||--o{ SOURCE : ""
    SOURCE ||--o{ PASSAGE : ""
    USER ||--o{ QUESTION : asks
    QUESTION }o--o{ PASSAGE : cites
    SOURCE ||--o{ SOURCE_SHARE : "shared by teacher"
    USER ||--o{ SUMMARY : ""
    SUMMARY }o--|{ SOURCE : uses
    USER ||--o{ QUIZ : takes
    QUIZ }o--|{ SOURCE : uses
    QUIZ ||--|{ QUIZ_QUESTION : ""
    QUIZ_QUESTION }o--|| TOPIC : ""
    QUIZ_QUESTION }o--o| PASSAGE : cites
    USER ||--o{ QUIZ_ASSIGNMENT : "teacher assigns"
    QUIZ ||--o| QUIZ_ASSIGNMENT : ""
    USER ||--o{ STUDY_PLAN : ""
    STUDY_PLAN ||--o{ STUDY_PLAN_NOTE : ""
    STUDY_PLAN ||--o{ STUDY_PLAN_ITEM : ""
    STUDY_PLAN_ITEM }o--|| TOPIC : ""
    USER ||--o{ TOKEN_USAGE : ""
    USER |o--o{ JOB : ""
    USER ||--o{ REFRESH_TOKEN : ""
    USER {
        uuid id PK
        string portal_id UK
        string role
    }
    STUDENT_TEACHER {
        uuid student_id PK, FK
        uuid course_id PK, FK
        uuid teacher_id FK
    }
    GRADE {
        uuid assessment_id PK, FK
        uuid topic_id PK, FK
        uuid student_id PK, FK
    }

```

The model follows the WBS-1.2 database design. Keys are a UUID `id` or composite foreign keys (examples shown); portal records keep a unique portal ID. Link tables appear as many-to-many relations; quiz options, answers, plan steps, conversations, summary shares and the quiz copies of students are left out.

- **Portal data:** USER holds all roles; a student is in 0..1 SCHOOL_CLASS, a teacher teaches 0..1 SUBJECT. GRADE holds points per student, topic and ASSESSMENT, so success rates are computed.
- **Assignments:** one teacher per student and course, exactly one administrator per teacher and per student; TEACHING links a teacher to a course and class.
- **Material and plans:** SOURCE rows (0..n per student and course) are split into cited PASSAGE rows. A SOURCE_SHARE lets a class or one student select a teacher's source; each student of a QUIZ_ASSIGNMENT gets a copy of the quiz. One STUDY_PLAN per student and week; one TOKEN_USAGE row per AI request.

**Business rules:** only administrators change assignments; later imports only add accounts; moving a teacher does not move students, because the assignment tables are independent; deleting a user deletes all their rows and files, for a teacher also the shared sources and quiz assignments; the application checks the 20-source and 5-10-question limits.

### 5.2 Important Data Considerations

| Interface or data exchange | Format or mechanism | Reason for choice | Validation or compatibility constraints |
|---|---|---|---|
| Apps and backend API | REST, JSON, OpenAPI 3.1; JWT (15 minutes) plus rotated refresh token | One contract for web and mobile (NFR-26); no server session | `application/problem+json` errors; token hashes only; secure storage on phones |
| Source upload | `multipart/form-data`, answer `202` | Files of up to 32 MB | Format, size, count; text checked in processing |
| Cited answer | Server-sent events (`text/event-stream`) | The answer starts early (NFR-09) | Limit checked first; read with `fetch`, as `EventSource` is GET-only |
| Background jobs and summary PDF | Redis queue; the client polls `GET /jobs/{id}`; PDF as `application/pdf` | Long tasks do not block calls (FR-01) | Failed after 2 minutes, with retry; LaTeX errors fail the job |
| Portal adapter | Python interface; the mock reads JSON files | A real portal can replace the mock | Matched by portal ID; last grades kept when the portal is down |
| LLM gateway | LiteLLM calls to several providers | Fallback and token records in one place | File text is only content (NFR-07); one usage row per request |

Polling and streaming keep slow AI work out of normal calls (NFR-08).

### 5.3 Data Flow Diagrams

Rectangles are external entities, rounded shapes processes and cylinders data stores (groups of tables from 5.1).

#### 5.3.1 Level 0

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
    P0 -- prompts --> AI
    AI -- "text, token counts" --> P0
```

Chiron is one process. Users send their work and get results; the portal sends school data, and AI providers turn prompts into text. The worker is inside Chiron.

#### 5.3.2 Level 1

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
    P4 & P5 & P6 <-- tokens --> D7
    Tea -- period --> P7
    Adm -- filters --> P7
    D1 -- assignments --> P7
    D2 -- grades --> P7
    D7 -- usage --> P7
    P7 -- "success rates, usage" --> Tea & Adm
```

Processes 1-3 handle accounts (D1), portal data (D2) and sources (D3); 4-6 make answers (D4), summaries and quizzes (D5) and plans (D6) and record tokens (D7); 7 builds dashboards. All Level 0 flows appear here.

#### 5.3.3 Level 2

```mermaid
flowchart TB
    Portal[School portal]
    AI[AI providers]
    Stu[Student]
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

Decomposes Process 6 (Plan study weeks), which runs every Monday morning. 6.1 stores the latest grades (old ones stay if the portal is down); 6.2-6.4 compute rates, weak topics (FR-28) and hours; 6.5 gets AI or default steps; 6.6 saves and 6.7 shows the plan. Its flows match Level 1.

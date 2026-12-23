# Login, student and staff wireframes

**Activity:** WBS-11.3. **Issue:** [#32](https://github.com/Bur8300/Chiron/issues/32).
**Owner:** Abdullah Faruk Özbek. **Reviewer:** Hasan Yalçın Arıkanoğlu.
**Status:** The team merged the [student layouts](https://github.com/Bur8300/Chiron/pull/41) and the [staff and account layouts](https://github.com/Bur8300/Chiron/pull/110). This handoff update is a draft.

## Scope and prototype

The original slice covers login, account activation and the student pages.
The 29 November additions cover teacher and administrator dashboards and account management.
The supplied team message calls these UI-08 and UI-09. These report labels do not replace the UC or FR identifiers.
The 2 December update adds a shared account screen for all roles.
The prototype covers 12 screens in two sizes. See the [validation record](../../testing/staff-wireframes.md) for the navigation checks.

Open the [clickable navigation prototype](index.html) locally.
GitHub's file view shows its source, not the running prototype.
From this folder, run `python3 -m http.server 4174 --bind 127.0.0.1` and open `http://127.0.0.1:4174`.
Choose a screen, then choose desktop or phone.
The prototype changes screens; it does not implement login, uploads, questions or quizzes.
The repository includes the prototype and its assets. No external hosting is necessary to run it.

The image exports are SVG, so they remain sharp when zoomed.
Run `python3 generate.py` to recreate them from the reviewed screen definitions.

## Screen inventory

| Screen | Use case / requirements | Desktop | Phone |
|---|---|---|---|
| Login | UC-01; FR-03 to FR-06 | [Image](login-desktop.svg) | [Image](login-phone.svg) |
| Account activation | UC-01; FR-02 | [Image](activation-desktop.svg) | [Image](activation-phone.svg) |
| Courses | UC-03; FR-10 | [Image](courses-desktop.svg) | [Image](courses-phone.svg) |
| Sources | UC-04; FR-13 to FR-17 | [Image](sources-desktop.svg) | [Image](sources-phone.svg) |
| Questions and citations | UC-05; FR-18 to FR-20, FR-37 | [Image](questions-desktop.svg) | [Image](questions-phone.svg) |
| Summary | UC-06; FR-21, FR-25 | [Image](summaries-desktop.svg) | [Image](summaries-phone.svg) |
| Quiz and results | UC-07; FR-22 to FR-25 | [Image](quiz-desktop.svg) | [Image](quiz-phone.svg) |
| Weekly plan | UC-08; FR-27 to FR-31 | [Image](planner-desktop.svg) | [Image](planner-phone.svg) |
| UI-08: Teacher student panel | UC-09; FR-07, FR-32, FR-34 | [Image](teacher-dashboard-desktop.svg) | [Image](teacher-dashboard-phone.svg) |
| UI-08: Administrator student panel | UC-10; FR-07, FR-33, FR-34 | [Image](admin-dashboard-desktop.svg) | [Image](admin-dashboard-phone.svg) |
| My account | UC-01; FR-03, FR-04, FR-06 | [Image](account-desktop.svg) | [Image](account-phone.svg) |
| UI-09: Assignments and accounts | UC-02; FR-08, FR-09, FR-12 | [Image](assignments-desktop.svg) | [Image](assignments-phone.svg) |

UC-11 and UC-12 are backend/background flows, not separate student screens.
UC-13 uses the same flows on phones. Native file selection, PDF opening and secure token storage need the mobile design owners' decisions.

## Navigation and accessibility rules

- Keep the selected course visible while moving between its study tools.
- Use a sidebar on desktop and a labelled expandable menu on phones.
- Use one main heading, a main content landmark and a skip link.
- Move focus to the main heading after navigation. Update the browser title.
- Give each field a visible label. Associate hints and errors with that field.
- Use radio groups for quiz choices. Do not communicate selection or correctness by color alone.
- Keep interactive targets at least 44 CSS px. Keep text and controls within a 360 px viewport.
- Make citations keyboard accessible. Name the source and page in the link.
- Retain input when validation fails. Announce errors and long job status changes accessibly.
- Show confirmation before deleting a source. Return focus to a sensible location after a dialog closes.
- Respect reduced motion. Avoid interaction that requires dragging or hovering.

## States to review

Each export contains an alternative/error-state note.
The implementation must cover loading, empty, success and failure states where applicable.
The source screen must distinguish processing, ready and failed sources.
The question screen must handle no answer in sources and token limit/reset date.
Summary and quiz screens must show job status and failure after the specified timeout.
Quiz answers and citations appear only after submission.
The planner must show why a topic is weak and the date of the grades used.

The wireframes do not define new password thresholds, API endpoints or an unanswered-quiz policy.
Those decisions must be agreed with the relevant owners.
DOCX and PPTX are Should scope in FR-14; PDF is the Must baseline.

## Submission and review

These are inputs for `docs/RequirementsAnalysis.md` and `docs/DesignSpec.md`, not a formal report release.
The supplied Project Submission and Tracking Guide says the grade uses the released report version.
The report owners must include the reviewed diagrams and decisions in that submission.
Issue #32 lists 29 November when checked on 29 November. Earlier dates below describe the original slice.
Requirements Analysis was released on 29 November from its document branch. PR #107 uses separate UI-08/09 report exports. Its approved exports are not replaced by this draft.

Codex drafted these wireframes and notes from Requirements Specification v1.0.
Faruk reviewed the original draft before publication. Hasan approved PR #41 on 12 November and left follow-up comments.
Faruk approved publication of the 13 November revisions. The team merged PR #41.
No usability study, SUS score or customer approval is claimed.

## Validation

All 16 SVG exports loaded in Chrome on 12 November 2026.
The prototype's eight screen links and both size selectors were checked in a browser.
The source-page desktop and phone exports were also visually inspected.
This checks the artifact files and navigation, not student usability or final feature behavior.

## Review fixes on 13 November

- Login uses FR-03 to FR-06 in both the generator and the manifest. Activation keeps FR-02.
- The quiz screen cites FR-25 and states that a generation error has a message and a retry action.
- The planner states that a student with no weak topics can try a quiz from their sources (UC-08 A1).
- Sources show a course selector, upload button, selection controls and ready, processing and failed rows.
- Questions show a labelled question field, send button, answer, source/page citation and passage.
- The planner shows a desktop table and stacked phone entries with success rates, hours and study steps.

The sample filenames, answer and passage only show the proposed layout. They are not real sources or AI output.
The planner's sample rates and topics follow the UC-08 acceptance scenario. Hours follow the FR-29 note.
Controls inside the SVG images are drawings. The HTML prototype provides screen navigation only.
Teacher and administrator screens remained outside the 13 November slice.

All 16 exports loaded in Chrome on 13 November. Both sizes of all eight screens passed navigation checks.
Browser checks found no text outside the SVG canvas. Sources, questions and planner were visually inspected at both sizes.
The question-page footer overlap found during inspection was corrected.
The generator reproduces the checked-in SVG and manifest files exactly.
These checks do not replace the student usability study.

## Staff additions on 29 November

The additions retain the existing grayscale palette, system font, sidebar and labelled controls.
The phone layouts stack the desktop rows and forms at 360 px. Long pages include alternative-state annotations.
UI/UX Pro Max supplied responsive table guidance. Its marketing-page suggestion did not fit the task and was not applied.
The original 16 SVG files are unchanged.

- Teacher panels show only assigned students and the teacher's subject. Administrator panels offer subject and class filters.
- Token usage has separate start and end dates. Both dates are inclusive. The current contract accepts a class filter for token usage, but no subject filter. The layout states this difference.
- Missing grades show no performance data, not a zero success rate. A period with no AI usage shows zero tokens.
- Assignment changes have explicit save or move actions. Keep the selected values on failure and show the result after saving.
- Students without a teacher remain visible for assignment. Moving a teacher to another administrator does not move the students automatically.
- Portal imports add new accounts and preserve existing assignments. Account deletion names the selected account and requires confirmation.
- Only assigned students and teachers can be deleted. Administrator accounts are excluded. Deleting a teacher leaves the students without that teacher in the subject.

Sources: Requirements Specification UC-02, UC-09, UC-10; `contracts/openapi.yaml` dashboard and admin paths.
The supplied UI-09 screenshot was reviewed after these local drafts were created. Its layout and Turkish labels fit the existing style.
Suggested changes to that screenshot: show an explicit assignment save action with feedback, and include the unassigned-student state.
The updated UI-08 and UI-09 report exports were reviewed later in PR #107. Faruk approved that PR on 29 November. That approval does not cover these separate reusable staff and phone additions.
The screenshot uses WBS-11.4 for its analysis-report context; these reusable wireframes belong to WBS-11.3.

The image controls are drawings. The prototype supports screen and size navigation only; it does not implement saving, deletion or authentication.
The sample identities, rates and token counts illustrate layout and are not student records or measured results.
Faruk approved publication on 2 December. Hasan approved the revised PR #110 before merge. See [validation](../../testing/staff-wireframes.md).

## Account and navigation update on 2 December

The account screen shows read-only fields from `GET /api/v1/me`. It includes logout and failure states from the merged access design. No profile-edit or password-change endpoint is proposed.
The prototype has a keyboard skip link. Staff navigation includes the account screen.
There are 24 exports: the 16 original files, six staff views and two account views. The original 16 exports are unchanged.

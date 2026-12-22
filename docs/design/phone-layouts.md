# Phone layouts for Chiron

| Field | Details |
|---|---|
| Owner | Abdullah Faruk Özbek |
| Activity | WBS-12.1, T-12, D-08, [issue #37](https://github.com/Bur8300/Chiron/issues/37) |
| Status | Proposal for section 3 of [PR #120](https://github.com/Bur8300/Chiron/pull/120). Based on `dc22681`. Prepared with Codex on 16 December 2026. Team review is pending. |
| Inputs | [Requirements Analysis](../RequirementsAnalysis.md), UC-13 and UI-01 to UI-09. [Requirements Specification](../RequirementsSpec.md), FR-38 to FR-41 and NFR-11 to NFR-16. [Wireframes](wireframes/README.md). |
| Dependencies | [Staff and account screens](https://github.com/Bur8300/Chiron/pull/110), [authenticated web shell](https://github.com/Bur8300/Chiron/pull/122), and the Capacitor decisions in section 4 of the mobile design. |

## 3. Phone layouts

Use the shared web pages in a single column at 360 CSS pixels. Let the page scroll vertically.
Show the current role and a labelled menu button. Keep the course name visible on course pages.
Put filters above results. Wrap long filenames, names and headings. Keep each touch target at least 44 CSS pixels as specified in the wireframe guide.
Use Turkish labels. Keep page headings, focus order and button names consistent across Android and iOS.

### 3.1 Proposed answers to the mobile design questions

| Question | Proposed interaction | Reason and check |
|---|---|---|
| Q4. Citation | Open a separate passage view in the app. Show the file, page, slide or heading and the cited text. Keep a visible return control. | UI-04 and UI-06 require the passage. A student can inspect a citation without downloading the whole source. Return to the same answer or quiz result and restore focus to the link. |
| Q5. Menu and headings | Keep the menu labels `Özetlerim`, `Kısa sınavlar` and `Çalışma planım`. Use the page headings `Özet oluştur`, `Kısa sınav` and `Haftalık çalışma planım`. | The menu names destinations. The heading describes the current task. Mark the active link and update the page title. |
| Q6. Logout | Put `Hesabım` last in every role menu. Put `Çıkış yap` below the read-only profile. | This matches #110 and #122. Update the shared screen list in section 2.1 when integrating. Clear protected history on logout, including when the server cannot be reached. |
| Q7. Offline | At cold start show a full-page connection message and `Tekrar dene` until the session can be checked. During an active session use a banner above the affected content. | The cold start must not reveal protected data. During use, keep the current task visible. After a lost upload response, check the course source list before offering another upload. |
| Q8. Back navigation | Give detail views a visible, named action such as `Yanıta dön` or `Sonuca dön`. Android Back closes the top dialog or menu first. Otherwise it returns to the previous view. | iOS users can return without a hardware key. Keep the previous scroll position and filters. Never return to another role or a signed-out session. Android root exit remains Q3. |

### 3.2 Screen order and states

| Screen | Top to bottom on a phone | Recovery and access |
|---|---|---|
| UI-01, [login](wireframes/login-phone.svg) and [activation](wireframes/activation-phone.svg) | Portal ID, password, confirmation for activation, primary action and alternate entry link. | Focus a linked error summary. Use one invalid-login message. Keep the retry action separate from sign-in. |
| Personal account, UC-01 | Full name, portal ID, role, teacher subject if supplied, then logout. | Use the signed-in profile only. Never show cached data after logout. |
| UI-02, [courses](wireframes/courses-phone.svg) | Course selector, units and topics, then course tools and the weekly plan. | Explain an empty course list. Keep the selection when opening a tool. |
| UI-03, [sources](wireframes/sources-phone.svg) | Course, file picker, limits, then filename, state and actions per source. | Allow selection of ready sources only. Confirm deletion. Use the [current limit](rag.md#11-changes-needed-in-other-documents) of 32,000,000 bytes per file and 20 sources per course. The original SVG shows the earlier limit. |
| UI-04, [questions](wireframes/questions-phone.svg) | Course and ready sources, question, send button, answer, citations and history. | Use Q4. Distinguish no supporting passage, token limit with reset date and a service error. |
| UI-05, [summary](wireframes/summaries-phone.svg) | Selected sources, create action, job status, then PDF action. | Announce status changes. Offer retry on failure. Use M3 for the native viewer. |
| UI-06, [quiz](wireframes/quiz-phone.svg) | One labelled radio group per question. Place submit after the last group. | Hide correct options before submission. Show the score, topic results and citations afterwards. |
| UI-07, [weekly plan](wireframes/planner-phone.svg) | Week and grade date, then one card per topic with its reason, hours, steps and links. | Use the saved grade date from [#129](https://github.com/Bur8300/Chiron/pull/129) when available. Display a class average only when supplied. Separate missing grades from no weak topics. |
| UI-08, UC-09 and UC-10 | Place subject and class filters before student cards. Pair each topic with its percentage. Keep the chosen token period beside the per-student totals. | Teachers see their subject only. Administrators can filter across subjects. Both see assigned students only. Mark weak topics in text and show zero for no usage. |
| UI-09, UC-02 | Show import status, student or teacher selection, current assignment and the corresponding change control. Separate deletion from reassignment. | Name the target account and the consequence in the confirmation dialog. Cancel without changing data. Moving a teacher leaves students with their current administrator. |

The four staff and account layouts in [PR #110](https://github.com/Bur8300/Chiron/pull/110/files) are
`account-phone.svg`, `teacher-dashboard-phone.svg`, `admin-dashboard-phone.svg` and `assignments-phone.svg`.
The authenticated shell in #122 retires the public preview URLs. Do not use preview URLs as app links.

### 3.3 Verification handoff

1. At 360 px, open each screen with long Turkish labels. Check for clipped controls and horizontal page scrolling. Repeat with enlarged text and the on-screen keyboard open.
2. Use only the keyboard to open and close the menu, follow a citation, return to the same question and cancel a deletion. Check focus and the visible page title after each action.
3. Test cold start offline and a lost upload response separately. Reconnect and check that a saved upload is listed only once.
4. On Android and iOS, check the file picker, PDF viewer, return navigation, logout and a second user on the same phone. Verify role access on the API.
5. Record device versions and results under WBS-12.2, WBS-12.4 and WBS-10.5. Use WBS-10.4 for keyboard and usability results.

These are proposed layouts and planned checks. No native build, device result or usability score is claimed.

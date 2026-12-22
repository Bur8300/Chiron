# Teacher and administrator dashboards

Abdullah Faruk Özbek owns this AI-assisted draft for [WBS-7.3](https://github.com/Bur8300/Chiron/issues/71).
It needs human review. It follows [UC-09 and UC-10](../RequirementsAnalysis.md),
[FR-07 and FR-32 to FR-34](../RequirementsSpec.md), the [dashboard design](dashboard.md)
and the [API contract](../../contracts/openapi.yaml).
The [teacher](wireframes/teacher-dashboard-desktop.svg) and
[administrator](wireframes/admin-dashboard-desktop.svg) wireframes define the two views.

## Student performance

[DashboardPage](../../frontend/src/pages/DashboardPage.tsx) uses the signed-in session.
The API checks the role and assignments on each request.
A teacher sees the subject from the profile. An administrator can select a subject or view all subjects.
The subject options come from graded topics. A student with no grades has a text label.
A missing grade never becomes a zero score.

Each student row shows the topic names, rates and bars on the same 0 to 100 scale.
The printed percentage provides the same information as the bar.
Selecting a name requests the student detail from the API.
A denied request shows an access message. The page does not use cached grades for that detail.
Returning to the list keeps the filters and restores keyboard focus to the student.
Each topic rate has a trend arrow (`↑`, `↓` or `→`) when the API gives a trend.
A text for screen readers says the same thing. A topic without a trend has no arrow.
A separate column shows the average score of the quizzes that the teacher assigned (`assigned_quiz_average`).
A student without an assigned quiz shows `—`.

## AI token analytics (UI-10)

The token usage table moved from UI-08 to a separate page (#194).
[TokenAnalyticsPage](../../frontend/src/pages/TokenAnalyticsPage.tsx) is at `/ogretmen/token-analitigi` and `/yonetici/token-analitigi`.
It uses `GET /api/v1/dashboard/token-analytics` ([dashboard design](dashboard.md), section 3.1).
The layout follows the UI-10 Stitch screen of the product package of Burak.
The teacher view and the table view follow the HTML prototype of the same package.

- **Period:** Bugün, Son 7 gün, Son 30 gün (default), Bu ay, or a custom range. Both dates count. The page rejects reversed dates.
- **Filters:** class, course, person, purpose and, for an administrator only, role. The options come from all reports of the current role, so one filter does not hide the other options. Usage without a course is not a filter option. A teacher sees only the purposes of student usage with a course: question, summary and quiz. With `role=teacher` the class filter is hidden, because teachers have no class.
- **Cards:** total tokens, average per student with usage (the same rule as the API averages) with the school average or a "not enough data" text, the number of students (or teachers) at ≥80% of the monthly quota, and active users.
- **Charts:** daily tokens stacked by course, the purpose split in percent, and the average per class with the school average as a dashed line. The administrator also sees classes, not courses: a class average and the school average both cover all courses, so the line is a fair comparison (review of #210).
- **Accessibility (NFR-15):** the charts are hidden from screen readers. "Tablo görünümü" gives the same data as tables. The quota badge shows the percentage and, at ≥80%, the text "Sınıra yakın". The student table scrolls inside its own keyboard-reachable region on small screens.
- **CSV:** the page downloads the CSV with the current filters through the authenticated API client.
- **With `role=teacher`:** the quota card and the quota column show the usage of the teachers, because a teacher has the same monthly limit as a student (#215, decision 3). The comparison chart is hidden, because it compares classes and teachers have no class.
- The page is loaded on demand, because Recharts is large. Students do not load it.

## Limits

This issue covers the two read-only dashboards. Account and assignment changes use a separate route.
See the [validation record](../testing/dashboard-pages.md) for integration checks.

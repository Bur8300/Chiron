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

## Token usage

[TokenTable](../../frontend/src/pages/TokenTable.tsx) starts with the current month through today in Istanbul.
This is a display default. Staff can select another period. Both dates count.
The caption shows the applied dates while the user edits the next query.
The page rejects reversed dates and cancels obsolete requests.

The client joins usage to assigned students by student ID.
Zero usage shows zero tokens and zero requests. A missing response row shows a missing data label.
The subject filter affects grades only. Token usage covers all subjects.
The class filter affects both tables. StudentRef provides the class name without a class ID.
The page filters the authorized rows by that name. Classes with identical names would share a filter.

A separate page, UI-10, will show the course-level analytics, the anonymous school average and the CSV export (#189, #194).
See the [dashboard design](dashboard.md), section 3.1.

## Limits

This issue covers the two read-only dashboards. Account and assignment changes use a separate route.
See the [validation record](../testing/dashboard-pages.md) for integration checks.

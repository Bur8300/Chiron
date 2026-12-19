# Weekly study plan page

Abdullah Faruk Özbek owns this AI-assisted draft for [WBS-6.4](https://github.com/Bur8300/Chiron/issues/81).
It needs human review. The design follows [UC-08](../RequirementsAnalysis.md),
[FR-28 to FR-31](../RequirementsSpec.md), the [planner rules](study-planner.md)
and the [UI-07 wireframe](wireframes/planner-desktop.svg).

## Read the current week

[StudyPlanPage](../../frontend/src/pages/StudyPlanPage.tsx) uses the authenticated
[API client](../../contracts/openapi.yaml) to request GET /api/v1/study-plans/current.
The server chooses the topics, order, reasons and hours. The page sums the hours.
It uses the Monday in the response to show the week through Sunday.
It displays the grade snapshot time in Europe/Istanbul when available.
A later grade import does not change the date shown for this plan.

## Follow a topic

Each card shows the topic, hours, success rate and selection reason.
Only the class comparison rule shows the class average.
The page lists the Turkish steps in server order. If the list is empty, the page
offers a topic review and practice questions.
Each step opens the course sources. A separate link opens the quiz page for the same course.
The links pass the course ID. The contract does not map individual files to a topic.

## Handle missing data

- A student with no grades sees when to expect a plan.
- A student with no weak topics can open the quiz page.
- A plan_not_created response offers a refresh.
- Other request failures offer a retry. The page does not display sample grades.

The live flow needs the weekly planner, source page and quiz page.
See the [validation record](../testing/study-plan-page.md).

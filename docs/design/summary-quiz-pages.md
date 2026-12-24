# Student summary and quiz pages

Abdullah Faruk Özbek owns this AI-assisted draft for [WBS-5.5](https://github.com/Bur8300/Chiron/issues/66).
It needs human review. It follows the [requirements](../RequirementsSpec.md),
[UC-06 and UC-07](../RequirementsAnalysis.md), [generation design](summary-quiz.md)
and [OpenAPI contract](../../contracts/openapi.yaml).

## WBS-5.1 design review and page behavior

**Owner of this review note:** Abdullah Faruk Özbek ([#62](https://github.com/Bur8300/Chiron/issues/62)).
**Status:** Draft. Hasan owns the [shared design](summary-quiz.md) for #61.
The [project plan](../ProjectPlan.md) assigns WBS-5.1 to both members.
Faruk reviewed [PR #121](https://github.com/Bur8300/Chiron/pull/121) and approved the changes at `3f8e9a6`.

| Design decision | Effect on the student pages | Evidence |
|---|---|---|
| Sections 3 and 5 specify the summary prompt and the A4 PDF template. | Send the selected source IDs. Download the completed PDF. The server renders the document. | [Prompt](../../backend/app/ai/prompts/summary.py), [template](../../backend/app/ai/templates/summary.tex.j2) |
| Sections 4.1 and 4.2 require four choices, one correct answer, a source passage and a curriculum topic. | Keep the answer key hidden until submission. Show topic scores and available citations in the result. | [Quiz prompt](../../backend/app/ai/prompts/quiz.py), [page tests](../../tests/frontend/Materials.test.tsx) |
| Section 4.3 separates the question from its graded result. Section 6 covers partial source deletion. | Keep saved scores when a citation disappears. Do not retry a job with only part of its original source set. | [Saved results](../../tests/backend/db/test_quiz_api.py), [retry checks](../../tests/backend/db/test_summary_generation.py) |

This review records the page implications of the shared design. It does not measure AI output quality.

## Select sources and track work

[MaterialsPage](../../frontend/src/pages/MaterialsPage.tsx) loads the student's courses.
The student can select one or more ready files from one course.
A course change clears the selection. The student can open the source page for the same course.

The page lists past requests even if no sources are ready.
It shows the file names, request time and job status (FR-01).
It checks each waiting or running job every two seconds while the page is open.
The worker owns the timeout. Leaving the page stops polling and leaves the job on the server.
Opening the page again loads the current list.

A failed job shows the server message. The retry button sends the job ID to the retry endpoint (FR-25).
The server checks the original sources. If the creation response is lost, the user must refresh the list before sending another request.
A completed summary enables an authenticated PDF download (FR-21).

## Take a quiz

[QuizPanel](../../frontend/src/pages/QuizPanel.tsx) loads the questions from the API (FR-22).
Each question shows its topic and a radio group. The student can leave questions blank.
The page sends only selected question and option IDs. The API grades the answers.

The page disables submission while the request is in progress.
If the response is lost, the student can reopen the quiz to check the saved state.
The page never submits the answers automatically.
It displays the server score, topic totals, selected answers and correct options (FR-23 and FR-24).
After the submission, the page scrolls to the score and moves the focus to it.
The student can open each citation to read the original passage.
A submitted quiz opens in read-only mode.

## Integration limits

The web pages depend on the course API, the source API, the job worker,
the summary and quiz services and the passage endpoint.
The native PDF viewer and cache belong to the mobile integration.
See the [validation record](../testing/summary-quiz-pages.md) for the remaining checks.

## Deleted sources (FR-17)

The archive keeps a visible heading when the source list is empty.
If a graded question has no citation, the page shows the deleted source message.
The score, answers and remaining citations stay available. The student cannot submit again.
This fallback handles the response from [#161](https://github.com/Bur8300/Chiron/pull/161).
The contract still requires an object for each citation. The team must resolve [Q3](summary-quiz.md) before integration.

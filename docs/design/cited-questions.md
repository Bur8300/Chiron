# Questions and source passages

Abdullah Faruk Özbek · WBS-4.5 · [#60](https://github.com/Bur8300/Chiron/issues/60) · 18 December 2026

Codex drafted this design for review. It follows [UC-05 and UI-04](../RequirementsAnalysis.md),
[FR-18 to FR-20 and FR-37](../RequirementsSpec.md), the [API contract](../../contracts/openapi.yaml)
and the [authenticated shell](https://github.com/Bur8300/Chiron/pull/122).

The student opens `/ogrenci/soru-cevap`. The page loads the student's courses.
It opens the first course and lists only ready files. The student must choose a source and enter a question.
A course change replaces the form and history. It cancels pending reads and the active answer stream.

The client sends one POST request for each submission. It displays the incoming text while the stream runs.
Only the final answer enters the history. A no-answer response replaces the provisional text.
An interrupted stream leaves the draft for manual retry. The client never replays a generation automatically.
For a monthly limit error, the page shows the reset date in Istanbul time when the API supplies it.

The newest question appears first. A student can load older entries by cursor.
Each numbered source control names the file and page, slide or heading.
It opens the passage next to the answer without leaving the course.
The page checks the source and passage IDs before it displays the text.
The API must enforce ownership for every request.

The [component tests](../../tests/frontend/App.test.tsx) and
[browser checks](../../tests/frontend/browser/foundation.browser.ts) use synthetic responses.
They do not measure retrieval accuracy or prove that the backend enforces access.
Verify both against the deployed question service before acceptance.

## Local verification

The branch starts at the reviewed login commit `a554c51`. Recheck the integrated branch after #122 merges.
The initial component run failed four question cases before the page existed.
The token reset case also failed before the limit message was added.

From `frontend/`, run `npm test`, `npm run typecheck:tests`, `npm run lint`,
`npm run build`, `npm run api:check` and `npm run test:browser`.
All 56 unit and component tests and 10 browser tests passed. The other checks passed.
Chrome used port 4296 because port 4173 was busy.
The phone test opened a passage by keyboard with a long file name at 360 px.
The route checks also covered 768 and 1440 px.

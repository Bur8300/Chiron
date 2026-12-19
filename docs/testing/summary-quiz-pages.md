# Summary and quiz page validation

Abdullah Faruk Özbek owns this draft for WBS-5.5, issue #66.
It covers the [student pages](../design/summary-quiz-pages.md) for UC-06 and UC-07.
Human review and deployed acceptance are pending.

## Local results

Run the following commands from the frontend directory with the locked dependencies and Chrome or Chromium.

```sh
npm test
npm run typecheck:tests
npm run lint
npm run build
npm run api:check
npm run test:browser
```

The frontend suite passed 57 tests on this branch. All 12 browser tests passed.
Test type checking, lint, the production build and the generated client check passed.

| Requirement | Evidence |
|---|---|
| FR-01, FR-21 and FR-25 | [Component tests](../../tests/frontend/Materials.test.tsx) checked ready source selection, request data, job polling and retry by job ID. |
| FR-22 to FR-24 | The component tests checked blank answers, the submitted IDs, topic scores, passage access and saved results after a lost response. |
| UC-06 and UC-07 | The [Chrome test](../../tests/frontend/browser/materials.browser.ts) checked the PDF download name, quiz creation and answer selection at 360 px. The automated checks found no horizontal overflow or reported WCAG A or AA violations on those two views. |

The tests used simulated API responses. The PDF fixture checks download behavior only.
The tests do not measure PDF quality, question accuracy or server persistence.

## Pending integration checks

Use a mock portal student after the course, passage, summary and quiz APIs and the worker are available.

1. Request a summary from a ready PDF. Leave the page and return. Download and open the generated PDF.
2. Retry a failed job. Check the message if a selected source was deleted.
3. Create a quiz. Check that it has five to ten questions with topics.
4. Leave one question blank. Submit once and compare the result with the saved record.
5. Reopen the result after sign-in. Open each citation and compare its passage with the source.
6. Check native PDF opening on Android and iOS during mobile integration.

## Deleted source checks, 19 December 2026

The two new component tests first reproduced a blank heading and a crash when reading the citation location.
They now check the heading and a saved result with one missing citation and four working links.
Chrome opened a result with all sources removed at 360 and 1360 px.
The topic score stayed visible. The submit button stayed hidden. Neither layout overflowed.
The tests used simulated responses. The nullable citation decision in the API contract remains open.

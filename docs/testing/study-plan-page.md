# Weekly plan validation

Abdullah Faruk Özbek owns this local validation draft for WBS-6.4 and UC-08.
It covers the [study plan page](../design/study-plan-page.md).
Human review and deployed acceptance are pending.

## Reproduce the checks

Run these commands from the frontend directory with the locked dependencies and Chromium.

```sh
npm test
npm run typecheck:tests
npm run lint
npm run build
npm run api:check
npm run test:browser
```

The [component tests](../../tests/frontend/StudyPlan.test.tsx) use synthetic responses.
They check the week across a year boundary, the grade snapshot in Istanbul, hours,
selection reasons, fallback steps and course links. They also cover missing grades,
no weak topics, a pending weekly run and recovery after a network failure.

The [browser test](../../tests/frontend/browser/planner.browser.ts) checks the populated page
at 360 and 1280 pixels. It checks horizontal overflow, automated accessibility rules
and keyboard navigation to the selected course. Local Chrome uses a temporary port.

The local run passed 55 frontend tests and 10 browser tests.
Type checking, lint, the build and the generated client check passed.
The populated plan browser test passed again after the date format change.

## Remaining checks

1. Sign in with a mock portal student after the weekly worker runs.
2. Compare the topic order, hours and reasons with the saved plan.
3. Check the grade snapshot after another login and after the next weekly run.
4. Open a step and a quiz. Check that both pages select the intended course.

The local tests do not exercise the deployed worker, grade import or native apps.

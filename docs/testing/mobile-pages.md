# Phone layout and navigation checks

Abdullah Faruk Özbek owns this draft for [#106](https://github.com/Bur8300/Chiron/issues/106), WBS-12.4, D-08.
Codex prepared it on 19 December 2026. Human review and native checks are pending.
The baseline is main at `858846d`. See [phone layouts](../design/phone-layouts.md),
[mobile design](../design/mobile.md) and [NFR-12 to NFR-16](../RequirementsSpec.md).

## Rotation and focus

The original menu stayed open after a student, teacher or administrator opened it at 360 × 740,
changed to 800 × 360 and returned to portrait. All three new tests failed before the change.
The [shared shell](../../frontend/src/app/AppShell.tsx) now closes the disclosure when the phone layout returns.
If a navigation link had focus, the menu button receives focus. The menu shows the role in Turkish.
The desktop layout and route names stay the same.

The [navigation tests](../../tests/frontend/browser/foundation.browser.ts) check each role, link targets
of at least 44 × 44 CSS pixels in the menu, focus after rotation, and keyboard access to the account.
The [screen test](../../tests/frontend/browser/design-review.browser.ts) now checks populated views at 360, 390 and 1360 px.
The foundation tests also cover activation and the unknown route.

## Results

Use Chrome from the frontend directory. The local run used an alternate port for the test server.

```sh
npm run typecheck:tests
npm run lint
npm run build
npm test -- --maxWorkers=1
DESIGN_AUDIT=1 PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/google-chrome npm run test:browser -- --workers=2 --timeout=240000
```

Type checking, lint and build passed. All 83 unit tests and 23 browser tests passed.
The browser suite used simulated API responses. Axe checked the selected WCAG A and AA rules.
Viewport changes simulate layout changes. They do not exercise native orientation events.

## Quiz input on 24 December 2026

Codex prepared this follow-up for #106 on main at `0df3d62`. Human review is pending.
The [Android CI run](https://github.com/Bur8300/Chiron/actions/runs/51625430513/job/159571397876)
recorded four taps but only three answers. The second answer was blank.
The trace shows that the question renderer loaded during the second tap.
Eight local runs on `581d1c2` passed without the patch. The trace suggests a timing issue.

The [loading test](../../tests/frontend/QuizLoading.test.tsx) holds the renderer until the test releases it.
Before the change, the radio buttons appeared while the renderer was still loading.
The [quiz panel](../../frontend/src/pages/QuizPanel.tsx) now shows one loading message until the questions and options can appear together.
The [phone test](../../tests/mobile/browser/student.browser.ts) checks each selection before the next tap.
It still checks the score, the blank answer and the submitted data.

On the patched branch, 156 frontend tests, 38 browser tests and 13 Android browser tests passed.
The Android quiz test passed eight more runs. All five Docker scenarios passed with a simulated EVREN service.
These results do not verify a physical phone.

## Remaining device checks

Use the builds from [#78](https://github.com/Bur8300/Chiron/issues/78) and the mock school.
The baseline has no Android or iOS projects. Record the build, OS, WebView version, device and result for each case.
Use the agreed platform versions after [#167](https://github.com/Bur8300/Chiron/pull/167).

| Case | Expected result | Android | iOS |
|---|---|---|---|
| Activate and sign in. Rotate with the keyboard open. | Input, errors and submit action remain reachable. | Pending | Pending |
| Open the menu as each role. Rotate and open the account. | Only authorized links appear. The menu closes on navigation. | Pending | Pending |
| Choose a course. Cancel the picker. Select a mock PDF and switch apps. | Cancellation creates no upload. Return shows the current source status. | Pending | Pending |
| Ask a question. Open a passage and return. | The answer and citation remain reachable. | Pending | Pending |
| Open a summary PDF, submit a quiz and inspect the plan. | Return preserves the course. The quiz cannot be submitted twice. | Pending | Pending |
| Open student details and cancel an assignment deletion. | Tables fit or scroll locally. Cancellation changes no data. | Pending | Pending |
| Sign out and navigate back. Sign in as another role. | The previous account's data stays hidden. | Pending | Pending |

# Usability and accessibility check

Abdullah Faruk Özbek owns this draft for [#90](https://github.com/Bur8300/Chiron/issues/90), T-10, WBS-10.4.
Hasan helps with the sessions. This note records local browser checks on 19 December 2026.
Human review and student sessions are pending. No SUS score is available.

The [Project Plan](../ProjectPlan.md) and [Requirements Specification](../RequirementsSpec.md)
define NFR-11 to NFR-15. See the [phone layouts](../design/phone-layouts.md).
Use mock accounts and sample files only. Do not record names or credentials.

## Browser evidence on main at `858846d`

Chrome 156 ran the production build from `npm run build` and `npm run preview`.
Lighthouse 13.9.1 took an accessibility snapshot of each page at 360 × 800 CSS pixels.
The local run used the synthetic responses from [the screen test](../../tests/frontend/browser/design-review.browser.ts).
The activation and unknown paths used an anonymous session.
The account page used an administrator session. The table records initial states only.

| Path | Visible heading | Lighthouse accessibility |
|---|---|---:|
| `/hesap-etkinlestir` | İlk adım, hesabın. | 100 |
| `/not-found` | Bu sayfayı bulamadık. | 100 |
| `/giris` | Öğrenmeye yer aç. | 100 |
| `/ogrenci/dersler` | Derslerim | 100 |
| `/ogrenci/kaynaklar` | Kaynaklarım | 100 |
| `/ogrenci/soru-cevap` | Soru sor | 100 |
| `/ogrenci/ozetler` | Özetlerim | 100 |
| `/ogrenci/sinavlar` | Kısa sınavlar | 100 |
| `/ogrenci/calisma-plani` | Haftalık çalışma planım | 100 |
| `/ogretmen/ogrenciler` | Öğrenci takibi | 100 |
| `/yonetici/ogrenciler` | Öğrenci genel görünümü | 100 |
| `/yonetici/hesaplar` | Hesap ve atama yönetimi | 100 |
| `/hesabim` | Hesabım | 100 |

All 13 page snapshots met the NFR-15 threshold of 90. This result does not cover every interaction.
The [browser tests](../../tests/frontend/browser/) also passed all 20 cases with simulated responses.
The foundation checks covered 360, 768 and 1440 px. The populated screen checks ran at 390 and 1360 px.
Axe found no violations in the selected A and AA rules in those states.

To repeat the Playwright checks, run this command from `frontend` with Chrome available.

```sh
DESIGN_AUDIT=1 PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/google-chrome npm run test:browser -- --workers=2 --timeout=240000
```

| Area | Evidence and limits |
|---|---|
| NFR-11 | The headings above are Turkish. Live generated content still needs evaluation. |
| NFR-12 and NFR-13 | The browser tests checked navigation and horizontal overflow. Observe independent student use in the sessions. |
| NFR-14 | Student responses are pending. The Lighthouse scores do not measure SUS. |
| NFR-15 | Automated checks covered the menu, Escape, skip link, validation focus and dashboard details. A human must still complete the keyboard-only walkthrough. |

### Manual walkthrough

Use Tab, Shift+Tab, Enter, Space and Escape without a pointer. Record the page, key, expected focus and actual focus for each problem.
Check the login errors and account activation. Follow each student task below.
Open a supporting passage and return to the question. Check focus on return.
Open student details as a teacher. Return to the list. As an administrator, cancel deletion and check focus.
Check the account and unknown page. Record the result for each role and retest any correction.
Native navigation and file handling belong to [#106](https://github.com/Bur8300/Chiron/issues/106).

## Proposed student session

Use the same build and task order for each session. Give each participant a fresh mock account.
Explain the goal in Turkish. Let the participant choose the steps.
Record where the participant needs help. Do not record names, credentials or personal files.

| Student task | What to observe |
|---|---|
| Find chemistry and add the sample PDF. | Can the student find the file status and tell when it is ready? |
| Ask a question about the PDF. Find the supporting text. | Can the student identify the source and return to the answer? |
| Create a summary. Open the PDF. | Can the student distinguish a waiting request from a completed one? |
| Take a quiz and find a topic that needs practice. | Can the student explain the topic score and open a citation? |
| Find the weekly plan and return to the course. | Can the student identify the hours and the next study step? |

After the tasks, use the same [Turkish SUS questionnaire](https://vable.erdogan.edu.tr/Files/ckFiles/vable-erdogan-edu-tr/vable-sus.html) for each student.
Use the ten items in order. Keep responses outside the repository. Report only aggregate results.
Follow the [SUS scoring method](https://www.ux4all.org/en/methods/sus/). For odd items, subtract 1 from the response.
For even items, subtract the response from 5. Multiply the sum by 2.5.
Average the complete scores. Compare the unrounded mean with the target. Do not treat a missing response as zero.
NFR-14 requires at least five students and a SUS score of at least 70.
Do not count browser checks as student sessions.

| Evidence | Status |
|---|---|
| Build, session date and device types | Pending |
| Student count and completed questionnaires | Pending |
| SUS score and comparison with NFR-14 | Pending |
| Tasks that needed help and observed barriers | Pending |
| Corrections and retest results | Pending |

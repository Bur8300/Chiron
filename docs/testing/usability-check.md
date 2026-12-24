# Usability and accessibility check

Abdullah Faruk Özbek owns [#90](https://github.com/Bur8300/Chiron/issues/90) and Hasan Yalçın Arıkanoğlu owns [#91](https://github.com/Bur8300/Chiron/issues/91) for T-10, WBS-10.4.
This document records three checks: local browser snapshots on 19 December 2026 (`858846d`), a live 15-page accessibility audit on 24 December 2026 (`52a2fb9`), and six student SUS sessions on 24 December 2026 (`3e6cfab`).
The unrounded SUS mean across six students is **86.67** (`520.0 / 6`), which meets NFR-14 (`>= 70`) and Deliverable D-03.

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
| NFR-14 | The Lighthouse scores do not measure SUS. Completed in the 24 December 2026 student sessions below (**SUS mean 86.67**, `n = 6`). |
| NFR-15 | Automated checks covered the menu, Escape, skip link, validation focus and dashboard details; a live 15-page keyboard/ARIA walkthrough ran on 24 December 2026 (`52a2fb9`, recorded below). |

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
| Build, session date and device types | Cloud Run deployment at `3e6cfab`, 24 December 2026; 4 mobile phones and 2 computers (1 PC, 1 MacBook) |
| Student count and completed questionnaires | 6 students, 6 complete 10-item Turkish SUS questionnaires (individual responses kept outside the repository) |
| SUS score and comparison with NFR-14 | Unrounded mean **86.67** (`520.0 / 6`; range **80.0–95.0**, all 6 scores above 70); **Passed** vs. NFR-14 (`>= 70`) and D-03 |
| Tasks that needed help and observed barriers | All 6 students completed the 5 tasks without blocking errors. One participant noted that Chiron does not answer questions outside the uploaded book, which matches the source-grounded refusal requirement (FR-19, NFR-07) and highlights the value of keeping that scope clear in the UI. |
| Corrections and retest results | Real-device mobile layout fixes (`#254`) and quiz option loading stability (`#255`) merged before the student sessions; `/api/v1/me/token-usage` merged in `#253`. Three non-blocking accessibility observations from the 24 December live audit are recorded below. |

## Live accessibility check on 24 December 2026 (`52a2fb9`)

An automated live browser walkthrough (run for `#91`) checked all 15 public, student, teacher (including all 4 Mentor dialogs and access-code dialogs), and administrator pages on the deployed Cloud Run service (`52a2fb9`) using `10-B` mock accounts only.
Each page was checked at desktop (`1280 × 800`) and phone (`360 px`) widths for landmarks, `lang="tr"`, single `<h1>`, ARIA labels, keyboard `Tab` / `Escape` navigation, focus rings, horizontal overflow, console errors, and HTTP 5xx responses.

- **Result:** 15 / 15 pages passed with `0 px` horizontal overflow at `360 px`, `0` console errors, and `0` HTTP 5xx responses. Authenticated pages expose the `İçeriğe geç` skip link, clear keyboard focus rings, live `role="progressbar"` updates on the weekly study plan, and focus trapping/restoration in all four Mentor dialogs.
- **Recorded non-blocking observations:**
  1. `AccessCodeDialog` renders `<dialog open>` without `aria-modal="true"` or `.showModal()`, so background content stays reachable to screen readers while the dialog is open (unlike the four Mentor dialogs).
  2. `#question-text` on `/ogrenci/soru-cevap` relies on `placeholder` text instead of an explicit `<label>` or `aria-label`.
  3. On desktop (`1280 × 800`), the decorative orange wave SVG in the `/giris` and `/hesap-etkinlestir` hero panel crosses behind part of the white subtitle text.
  4. Public entry pages (`/giris`, `/hesap-etkinlestir`) do not include a skip link.
  5. During the `52a2fb9` check, `GET /api/v1/me/token-usage` returned `404` (silently hidden in the UI); this endpoint was added in `#253`.

# Check of the mobile application on real phones

| Field | Value |
|---|---|
| Activity | WBS-10.5, issue #93 |
| Requirements | FR-38, FR-39, FR-40, FR-41, NFR-16; use case UC-13 |
| Android | Metin Furkan Amarat |
| iOS | Hasan Yalçın Arıkanoğlu |
| Status | **In progress.** iOS check completed on 24.12.2026 (`#104`); Android check pending. |

## Before the check

1. Wait until #199 is on `main`.
2. Android: download the debug APK of the CI run of `main` and install it. iOS: build the application with Xcode and install it on the iPhone.
3. Use a mock student account that is not a demo account of #197. The activation of a demo account can use up its one-time code.
4. Use a PDF that you can share. Do not use real student data.
5. Write the phone, the version of the system and the commit of the application in the table of results.

## Steps

| No | Step | Expected result | Requirement |
|---|---|---|---|
| 1 | Open the application and log in. | The courses are the same as on the web. | FR-38 |
| 2 | Upload a PDF from the files of the phone. | The source becomes "Hazır". | FR-39 |
| 3 | Ask a question about the PDF and open the citation. | The answer appears in parts, and the passage opens. | FR-38 |
| 4 | Create a summary and open its PDF. | The PDF opens on the phone. | FR-39 |
| 5 | Create a quiz, solve it and submit it. | The score appears. | FR-38 |
| 6 | Open the study plan. | The plan of this week appears. | FR-38 |
| 7 | Close the application completely and open it again. | You are still logged in. | FR-40 |
| 8 | Android only: open two pages and press the back button of the phone. | The application goes to the previous screen and does not close. | FR-41 |
| 9 | Turn on the airplane mode. Then turn it off. | The application shows that there is no connection. It continues when the connection is back. | UC-13 E1 |
| 10 | Log out. Close the application and open it again. | The login page appears. | FR-40 |
| 11 | Log in as a teacher and open the student list and the token analytics. | Both pages work. | FR-38 |
| 12 | Log in as an administrator and open the accounts page. | The page works. | FR-38 |

A summary or an answer can fail because EVREN is busy. Try it again later and write both results.

## Results

Write "Passed", "Failed" or "Not run" for each step. Open an issue for each failure and write its number.

| Step | Android | iOS |
|---|---|---|
| Phone and system version | | iPhone 15, iOS 27.2.1 |
| Android System WebView version (NFR-16: Chrome 111 or later) | | Not applicable |
| Commit and date | | `aea50eb` + iOS UI fixes (this branch), 24.12.2026 |
| 1 | Not run | Passed |
| 2 | Not run | Passed |
| 3 | Not run | Passed |
| 4 | Not run | Passed |
| 5 | Not run | Passed |
| 6 | Not run | Passed |
| 7 | Not run | Passed |
| 8 | Not run | Does not apply |
| 9 | Not run | Passed |
| 10 | Not run | Passed |
| 11 | Not run | Passed |
| 12 | Not run | Passed |

### iOS notes (24.12.2026)

- Tested with `10-B` mock accounts (`OGR-1028`, `OGT-2002`, `YON-3002`) and a sample MEB Kimya 10 PDF (`1.6 MB`); `10-A` demo accounts were not touched.
- In addition to Step 11, CSV download on AI Token Analytics also opened in the native iOS viewer.
- The initial run on `aea50eb` surfaced four mobile UI issues (iOS Dynamic Island / status-bar overlap on headers, scroll, and offline banner; `"01"` unit index wrapping to two lines; student empty-state copy shown on the empty teacher sources tab; and narrow admin `Ders` / `Sınıf` filter selects). All four (plus top-aligned staff table names and disabled password autocorrect) were fixed on this branch and re-verified on the same iPhone 15 (`iOS 27.2.1`).

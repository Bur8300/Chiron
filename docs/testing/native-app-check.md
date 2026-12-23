# Check of the mobile application on real phones

| Field | Value |
|---|---|
| Activity | WBS-10.5, issue #93 |
| Requirements | FR-38, FR-39, FR-40, FR-41, NFR-16; use case UC-13 |
| Android | Metin Furkan Amarat |
| iOS | Hasan Yalçın Arıkanoğlu |
| Status | **Not started.** The application comes with PR #199. |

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
| Phone and system version | | |
| Android System WebView version (NFR-16: Chrome 111 or later) | | Not applicable |
| Commit and date | | |
| 1 | Not run | Not run |
| 2 | Not run | Not run |
| 3 | Not run | Not run |
| 4 | Not run | Not run |
| 5 | Not run | Not run |
| 6 | Not run | Not run |
| 7 | Not run | Not run |
| 8 | Not run | Does not apply |
| 9 | Not run | Not run |
| 10 | Not run | Not run |
| 11 | Not run | Not run |
| 12 | Not run | Not run |

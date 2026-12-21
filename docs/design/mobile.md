# Mobile Application Design (WBS-12.1)

| Field | Details |
|---|---|
| WBS activity | WBS-12.1 Mobile application design (task T-12, deliverable D-08, issue #35) |
| Owners | Hasan Yalçın Arıkanoğlu (flows and screens), Abdullah Faruk Özbek (phone layouts), Burak Emre Polat (Capacitor setup) |
| Reviewer | Abdullah Faruk Özbek (for Section 2) |
| Status | Draft, 19.12.2026 (Section 2 updated after Faruk review; Section 3 points to the phone layouts note; Section 4 written by Burak) |

**Sources:**

- [Project Plan v1.1](../ProjectPlan.md): T-12, D-08, WBS-12.1 to WBS-12.4, Portability NFR and risk R-14.
- [Requirements Specification](../RequirementsSpec.md) and Requirements Analysis (PR #107): FR-38 to FR-41, NFR-13, NFR-16, NFR-26, UC-13, SC-07 and screens UI-01 to UI-09.
- [Access and Privacy Design](access-privacy.md) (PR #49): mobile token lifecycle (`client: mobile`, 15-minute JWT in memory, 30-day rotated refresh token in Keychain/Keystore, reuse detection).
- [API Contract](../../contracts/openapi.yaml): auth, source upload and summary PDF endpoints.
- [Frontend Foundation](frontend-foundation.md) (PR #39) and [Wireframes](wireframes/README.md) (PR #41): Turkish screen labels, routes and student/login phone wireframes.

**Dependencies and limits:**

- Dependencies `WBS-1.1` (architecture and OpenAPI) and `WBS-1.6` (frontend foundation) are merged.
- Section 2 covers Hasan's flows and screens slice. Section 3 points to the [phone layouts note](phone-layouts.md) (Faruk, PR #132). Section 4 gives the Capacitor setup (Burak).
- Frontend preview routes currently live under `/onizleme/` until authentication replaces them (issue #43).
- No Android emulator, iOS simulator or real-device test has run yet (WBS-12.2, WBS-12.3, WBS-10.5).

---

## 1. Scope

The mobile application packages the React + Vite web frontend with Capacitor for Android and iOS (T-12, D-08).
It offers the same functions, roles and accounts as the web application (FR-38).
It calls the same REST API (`contracts/openapi.yaml`, NFR-26).
It runs on Android 10 or later and iOS 15 or later (NFR-16). **Change proposed on 19.12.2026:** Android 10 or later with an updated Android System WebView (Chrome 111 or later) and iOS 16.4 or later (Section 4.1).

The mobile application adds no extra business screens.
Five interaction flows need phone-specific handling (Section 2.2).
All other flows reuse the web pages and API calls with 360 px responsive layouts (Section 2.3, NFR-13).

Out of scope (Project Plan): a separately coded native application and app store publishing.

---

## 2. Flows and screens (Hasan)

### 2.1 Screens for each role

Each user sees only the pages and functions of their role (FR-06).
Preview routes come from `docs/design/frontend-foundation.md`; the `/onizleme` prefix is removed when WBS-2.4 connects real authentication (issue #43).

**All roles**

| Screen ID | Screen (Turkish label) | Route | Use case | Requirements | Wireframe |
|---|---|---|---|---|---|
| UI-01 | Giriş yap | `/giris` | UC-01 | FR-03 to FR-06 | `wireframes/login-phone.svg` |
| UI-01 | Hesabını etkinleştir | `/hesap-etkinlestir` | UC-01 | FR-02 | `wireframes/activation-phone.svg` |
| — | Çıkış yap (menu action; final label in Q6) | Shell menu | UC-01 A2 | FR-04, FR-40 | None |
| — | Bağlantı yok bildirimi (working name) | App overlay/banner | UC-13 E1 | FR-38 | None |

**Student (UT-01).** Start page: `Derslerim`.

| Screen ID | Screen (Turkish label) | Preview route | Use case | Requirements | Wireframe |
|---|---|---|---|---|---|
| UI-02 | Derslerim | `/onizleme/ogrenci/dersler` | UC-03 | FR-10 | `wireframes/courses-phone.svg` |
| UI-03 | Kaynaklarım | `/onizleme/ogrenci/kaynaklar` | UC-04 | FR-01, FR-13 to FR-17, FR-39 | `wireframes/sources-phone.svg` |
| UI-04 | Soru sor (with passage view) | `/onizleme/ogrenci/soru-cevap` | UC-05 | FR-18 to FR-20, FR-37 | `wireframes/questions-phone.svg` |
| UI-05 | Özet oluştur (menu: Özetlerim) | `/onizleme/ogrenci/ozetler` | UC-06 | FR-01, FR-21, FR-25, FR-39 | `wireframes/summaries-phone.svg` |
| UI-06 | Kısa sınav (menu: Kısa sınavlar) | `/onizleme/ogrenci/sinavlar` | UC-07 | FR-22 to FR-26 | `wireframes/quiz-phone.svg` |
| UI-07 | Haftalık çalışma planım (menu: Çalışma planım) | `/onizleme/ogrenci/calisma-plani` | UC-08 | FR-27 to FR-31 | `wireframes/planner-phone.svg` |

**Teacher (UT-02).** Start page: `Öğrenciler` (`Öğrenci paneli` in UI-08).

| Screen ID | Screen (Turkish label) | Preview route | Use case | Requirements | Wireframe |
|---|---|---|---|---|---|
| UI-08 | Öğrenci paneli (teacher view) | `/onizleme/ogretmen/ogrenciler` | UC-09 | FR-07, FR-32, FR-34 | `images/requirements-analysis/teacher-dashboard-desktop.svg` (phone layout in Section 3) |

**Administrator (UT-03).** Start page: `Öğrenciler` (`Öğrenci paneli` in UI-08).

| Screen ID | Screen (Turkish label) | Preview route | Use case | Requirements | Wireframe |
|---|---|---|---|---|---|
| UI-08 | Öğrenci paneli (all subjects) | `/onizleme/yonetici/ogrenciler` | UC-10 | FR-07, FR-33, FR-34 | `images/requirements-analysis/teacher-dashboard-desktop.svg` (phone layout in Section 3) |
| UI-09 | Atamalar ve hesaplar | `/onizleme/yonetici/hesaplar` | UC-02 | FR-08, FR-09, FR-12 | `images/requirements-analysis/admin-accounts-desktop.svg` (phone layout in Section 3) |

UC-11 (LLM gateway) and UC-12 (weekly planning run) have no screen. They run in the backend and worker.

### 2.2 Flows that differ on a phone

UC-13 and SC-07 specify these flows. Labels M1 to M5 are local to this document.

#### M1. Open the app, refresh the session and log out

**Requirements:** FR-40, FR-38, FR-02 to FR-06, UC-13 steps 1–2, UC-01.
**Aligned with:** `docs/design/access-privacy.md` sections 3.3 and 3.4.

```mermaid
sequenceDiagram
    actor U as User
    participant A as Chiron app
    participant S as Secure storage
    participant B as Backend API
    U->>A: Opens the app
    A->>S: Read refresh_token
    alt Refresh token found
        A->>B: POST /api/v1/auth/refresh {refresh_token}
        alt 200 TokenPair
            B-->>A: access_token (15 min) + new refresh_token (30 days)
            A->>S: Overwrite with rotated refresh_token
            A->>B: GET /api/v1/me (Bearer access_token)
            B-->>A: User + role
            A-->>U: Start page of the role
        else 401 Unauthorized (expired or reused)
            A->>S: Delete refresh_token
            A-->>U: Giriş yap
        end
    else No refresh token
        A-->>U: Giriş yap
        U->>A: Portal ID and password (UC-01)
        A->>B: POST /api/v1/auth/login (or /activate) {client: "mobile"}
        B-->>A: access_token + refresh_token
        A->>S: Store refresh_token (Keychain / Keystore)
        A->>B: GET /api/v1/me (Bearer access_token)
        B-->>A: User + role
        A-->>U: Start page of the role
    end
```

1. The mobile app sends `client: "mobile"` on `POST /api/v1/auth/login` and `POST /api/v1/auth/activate`.
2. The app stores **only** `refresh_token` in phone secure storage (Keychain on iOS, Keystore on Android) and keeps the 15-minute `access_token` in memory (FR-40). It never writes tokens to `localStorage` or `sessionStorage`.
3. **Session-generation guard (refresh vs logout ordering):** the mobile auth controller keeps a monotonic `sessionGeneration` counter (matching web `useSession.ts` / `client.ts`) incremented on every login, expiry reset, and logout. Every cold-start refresh, `401`-triggered refresh, `/me` load, and protected request replay captures `startedGeneration = sessionGeneration`. If `startedGeneration !== sessionGeneration` when a response arrives, the result is discarded — it must **never** write tokens to secure storage, replay protected requests, or navigate to a protected page.
4. On cold start, the app reads `refresh_token` from secure storage and calls `POST /api/v1/auth/refresh`. On `200` (and only if `startedGeneration === sessionGeneration`), it saves the rotated `refresh_token` immediately before making other calls (to avoid reuse-detection revocation in `access-privacy.md` section 3.4), then calls `GET /api/v1/me` to route to the role's start page.
5. When any authenticated API call returns `401`, the app attempts one `POST /api/v1/auth/refresh` (serialized so parallel requests share one refresh call) and retries the request only if `startedGeneration === sessionGeneration`. If refresh fails with `401`, the app increments `sessionGeneration`, deletes the stored token, clears navigation history and opens `Giriş yap`.
6. On log out (UC-01 A2), the app immediately increments `sessionGeneration`, aborts pending protected requests, clears in-memory `access_token`, deletes `refresh_token` from secure storage, clears cached summary PDFs and navigation history, and opens `Giriş yap` (FR-04, FR-40). Before sending `POST /api/v1/auth/logout`, it awaits any in-flight refresh (without writing the late token back to storage) so the server revokes the latest rotated `refresh_token` as well. If `POST /api/v1/auth/logout` fails over the network, the app stays signed out locally (with `sessionGeneration` still blocking any late refresh writeback or navigation) and offers a retry-logout notice so the student can retry server revocation.
7. **30-day refresh lifetime note:** `access-privacy.md` section 3.1 sets a 30-day expiry on `refresh_token`. Active users rotate the token on every launch and stay logged in; a phone unused for 30 days returns to `Giriş yap`.
8. If the device has no network on cold start, the app does **not** delete `refresh_token`; it shows the offline state (M5) and retries M1 when connectivity returns.

**Difference from web:** the web app receives the refresh token in an `HttpOnly; SameSite=Strict` cookie and sends no body on refresh or logout. The mobile app sends `client: "mobile"` and passes `refresh_token` in the JSON body.

#### M2. Upload a source from the phone

**Requirements:** FR-39, FR-13 to FR-16, UC-04, UC-13 steps 3–4.
**Endpoint:** `POST /api/v1/courses/{course_id}/sources` (`multipart/form-data`, returns `202`).

```mermaid
flowchart TD
    K["Kaynaklarım: user taps 'PDF yükle'"] --> P["Phone file picker opens (Android picker / iOS Files)"]
    P -->|User cancels| K
    P -->|User picks a file| U["POST /api/v1/courses/{id}/sources (multipart + Bearer token)"]
    U -->|"Connection lost"| N["Outcome unknown (M5): server may have accepted upload before 202 dropped"]
    N --> L["On reconnect, reload GET /api/v1/courses/{id}/sources before offering re-upload"]
    L --> K
    U --> C{"Backend validates format, 32 MB, 20 sources"}
    C -->|4xx Problem JSON| E["Show Turkish reason and accepted formats (FR-15)"]
    E --> K
    C -->|202 Source processing| W["Row shows 'işleniyor'; poll GET /api/v1/sources/{id}"]
    W -->|ready| R["Row shows 'hazır' (FR-16)"]
    W -->|failed| F["Row shows 'başarısız' (UC-04 E2)"]
```

1. The student taps `"PDF yükle"` on `Kaynaklarım`.
2. The app opens the native document picker (Android system picker / iOS Files), filtered to `application/pdf` (plus DOCX and PPTX MIME types per `docs/design/rag.md`).
3. Canceling the picker returns to `Kaynaklarım` with no error.
4. The app uploads the selected file via `multipart/form-data` with the Bearer `access_token`, then polls `GET /api/v1/sources/{source_id}` until `ready` or `failed`.
5. **Lost connection during upload (unknown outcome):** because the backend can save the source and enqueue processing before its `202` response reaches the phone, a connection drop during upload does **not** mean the source was rejected. The app shows an offline/uncertain-outcome message (M5) instead of claiming the file was not added, and on reconnect reloads `GET /api/v1/courses/{course_id}/sources` to check whether the file already appears (`processing` or `ready`) before letting the student upload again — avoiding duplicate files and protecting the 20-source limit.
6. **Proposal:** do not offer the phone camera as a source option. Photos of paper have no extractable text layer and would fail FR-15.

#### M3. Download and open a summary PDF

**Requirements:** FR-39, FR-21, UC-06 step 5, UC-13 steps 5–6, NFR-03.
**Endpoint:** `GET /api/v1/summaries/{summary_id}/pdf` (`application/pdf`, requires Bearer auth).

```mermaid
sequenceDiagram
    actor U as Student
    participant A as Chiron app
    participant B as Backend API
    participant F as App cache storage
    participant V as Phone PDF viewer
    U->>A: Taps "PDF indir / aç" on ready summary
    A->>B: GET /api/v1/summaries/{id}/pdf (Bearer access_token)
    B-->>A: 200 application/pdf
    A->>F: Write temporary PDF file
    A->>V: Open file with native viewer / share sheet
    V-->>U: Displays summary PDF
    U->>V: Closes viewer
    V-->>A: Returns to summary screen
```

1. The student taps `"PDF indir / aç"` on a ready summary in `Özet oluştur`.
2. Because the endpoint requires Bearer authentication (NFR-03), the app cannot hand a raw URL to an external browser or viewer. It fetches the PDF bytes with the Bearer token, writes the file to app storage and opens it with the phone's PDF viewer (Quick Look / share sheet on iOS; FileOpener intent on Android).
3. Closing the viewer returns to the same summary screen.
4. If the download fails (`401`/`409`/network error), the app shows a Turkish error message with a retry button. On Android, if no PDF viewer is installed, the app shows a clear Turkish message.
5. On logout (M1 step 5), the app removes cached summary PDFs from app storage so no student files remain on a shared device (NFR-04).
6. **Fallback (R-14):** if native file-opening breaks on one platform near code freeze, fall back to a short-lived signed download URL opened in the system browser only after team and customer agreement.

#### M4. Android hardware back button

**Requirements:** FR-41 (Should), UC-13 A1, FR-04.

```mermaid
flowchart TD
    B["User presses Android back button"] --> O{"Menu or dialog open?"}
    O -->|Yes| C["Close menu or dialog; stay on screen"]
    O -->|No| H{"Previous in-app route in history?"}
    H -->|Yes| G["Navigate to previous route"]
    H -->|"No (role start page or Giriş yap)"| X["App goes to the background (Q3, Section 4.8)"]
```

1. Pressing back closes an open navigation drawer or confirmation dialog (for example source or account deletion) before changing routes.
2. Otherwise, pressing back pops the React Router history stack inside the app instead of closing the app (FR-41).
3. After login or activation, the app replaces history so pressing back from the role start page never returns to `Giriş yap`.
4. After logout, the app clears history so pressing back never opens an authenticated page (FR-04).
5. Native pickers and PDF viewers handle their own back button and return to the app.
6. iOS has no hardware back button; sub-screens need a visible in-app back control (Q8).

#### M5. Lost connection and app resume

**Requirements:** UC-13 E1, UC-06 A1, FR-01, FR-16.

1. If the device is offline on launch or during use, the app shows a Turkish offline message with a retry action (UC-13 E1) and preserves the stored `refresh_token`.
2. **Proposal:** preserve unsent user input (such as a typed question on `Soru sor`) across temporary disconnects.
3. **Proposal:** on Capacitor `appStateChange` (resume from background), refresh any open `processing` source (`GET /api/v1/sources/{id}`) or active `waiting`/`running` summary/quiz job (`GET /api/v1/jobs/{id}`) so status matches UC-06 A1.

### 2.3 Flows shared with the web application

"Shared" means the same React page and API calls with no extra Capacitor plugin code. Every screen must still pass the 360 px phone layout check (NFR-13, WBS-12.4).

| Flow | Use case | Mobile-specific work | Owner |
|---|---|---|---|
| Activate account and log in | UC-01 | `client: "mobile"` + secure storage (M1) | Burak / Hasan |
| Log out | UC-01 A2 | Revoke, wipe secure storage, cached PDFs and history (M1, M3, M4) | Burak / Hasan |
| Browse courses and topics | UC-03 | None (360 px layout) | Faruk |
| Upload a source | UC-04 | Native file picker (M2) | Burak / Hasan |
| Delete a source | UC-04 A1 | Back button closes confirm dialog (M4) | Hasan |
| Ask a question and open citations | UC-05 | Passage view on 360 px screen (Q4); SSE via `fetch` | Faruk / Hasan |
| Get a summary PDF | UC-06 | Authenticated download + native viewer (M3); resume poll (M5) | Burak / Hasan |
| Take a quiz | UC-07 | None (360 px radio groups); resume poll (M5) | Faruk |
| Follow weekly study plan | UC-08 | Stacked cards (`wireframes/planner-phone.svg`) | Faruk |
| Teacher / admin dashboard | UC-09, UC-10 | Responsive tables at 360 px | Faruk |
| Assignments and accounts | UC-02 | Responsive controls at 360 px; confirm dialog (M4) | Faruk |
| Job status, token limit and errors | UC-11 | None | — |
| Weekly planning run | UC-12 | Backend worker only | — |

### 2.4 Verification and test-first matrix (WBS-12.2, WBS-12.3)

The contract tests in `tests/backend/test_openapi_contract.py` (`test_mobile_auth_contract_supports_body_refresh_token` and `test_mobile_upload_and_pdf_download_contracts`) lock the backend API assumptions of M1–M3.
WBS-12.3 and WBS-12.2 write the following tests **before** implementing the Capacitor wrappers in `frontend/`:

| Test ID | Target file | Requirement | Case | Expected result |
|---|---|---|---|---|
| MOB-01 | `tests/mobile/authStorage.test.ts` | FR-40 | Login with `client: "mobile"` | `refresh_token` saved to secure storage; nothing written to `localStorage`/`sessionStorage`; `access_token` in memory only |
| MOB-02 | `tests/mobile/authStorage.test.ts` | FR-40 | Cold start with valid stored token | Calls `/auth/refresh`, saves rotated `refresh_token`, calls `/me`, routes to role start page |
| MOB-03 | `tests/mobile/authStorage.test.ts` | FR-04, FR-40 | Cold start with revoked/expired token (`401`) | Deletes stored token and opens `Giriş yap` |
| MOB-04 | `tests/mobile/authStorage.test.ts` | FR-04, FR-40 | Logout (normal, during in-flight refresh, and failed `/auth/logout`) | Increments `sessionGeneration`, clears secure storage/cached PDFs/history, opens `Giriş yap`; late refresh response is discarded (no token writeback, no replay, no protected navigation); failed logout stays signed out locally and offers retry |
| MOB-05 | `tests/mobile/authStorage.test.ts` | UC-13 E1 | Cold start while offline | Keeps stored `refresh_token`, shows offline state, retries on reconnect |
| MOB-06 | `tests/mobile/files.test.ts` | FR-39 | Pick PDF and upload (normal, cancel, and disconnect after server acceptance) | Opens picker with PDF filter, sends `multipart/form-data` + Bearer token, handles cancel silently; on disconnect before `202`, shows unknown-outcome state and reconciles via `GET /courses/{id}/sources` on reconnect without duplicate re-upload |
| MOB-07 | `tests/mobile/files.test.ts` | FR-39, NFR-03 | Open ready summary PDF | Fetches `/summaries/{id}/pdf` with Bearer token, writes file, calls native opener, shows error if no viewer |
| MOB-08 | `tests/mobile/backButton.test.ts` | FR-41 | Android back button | Closes open menu/dialog first; pops route stack; never returns to `Giriş yap` after login or to app after logout |
| MOB-09 | `tests/mobile/smoke/` | NFR-13, NFR-16 | Android 10+ emulator with an updated WebView (CI) & iOS 16.4+ simulator | All 9 screens usable at 360 px, login→upload→PDF→back flow passes; on `Soru sor`, the answer text appears in parts before the stream ends (Section 4.5) |

### 2.5 Open questions

Resolved since the early draft:
- *Web vs mobile token mechanism & refresh lifetime:* resolved by `docs/design/access-privacy.md` sections 3.1–3.4 (`client: mobile`, 15-minute JWT, 30-day rotated refresh token in Keychain/Keystore, reuse detection).

**For Burak (Section 4 — Capacitor setup):** resolved on 19.12.2026.
- **Q1.** Plugins: Section 4.2.
- **Q2.** Answer stream: Section 4.5. The `fetch` of the WebView streams the answer. MOB-09 checks it on the Android 10 emulator and the iOS 16.4 simulator.
- **Q3.** Back button on the role start page: the app goes to the background (Section 4.8).

**For Faruk (Section 3 — phone layouts):**
- **Q4.** On a phone, does tapping a citation on `Soru sor` show the cited passage text in a sheet/modal (preferred, needs no PDF download) or open the source PDF file?
- **Q5.** Confirm whether menu labels (`Özetlerim`, `Kısa sınavlar`, `Çalışma planım`) stay distinct from page titles (`Özet oluştur`, `Kısa sınav`, `Haftalık çalışma planım`) on mobile headers.
- **Q6.** Where does `"Çıkış yap"` sit in the phone menu?
- **Q7.** Is the offline state (`UC-13 E1`) a top banner or a full-screen card when launching offline?
- **Q8.** Confirm visible in-app back links on sub-screens (such as passage view) for iOS users.

**For the team:** confirm the two proposals in M2 (no camera upload) and M5 (keep unsent typed input on disconnect; reload active job/source status on app resume).

---

## 3. Phone layouts (Faruk)

The phone layouts are in the [phone layouts note](phone-layouts.md) (Faruk, PR #132).

---

## 4. Capacitor setup (Burak)

This section gives the Capacitor setup for WBS-12.3 (application and builds) and WBS-12.2 (mobile tests).
It answers Q1 to Q3 of Section 2.5.

### 4.1 Decisions

| Decision | Reason | Decided by |
|---|---|---|
| Minimum versions: Android 10 or later with an updated Android System WebView (Chrome 111 or later), and iOS 16.4 or later. This changes NFR-16 (iOS 15 or later). | The web build does not run on older WebViews. Vite 8 builds for Safari 16.4 and Chrome 111 by default. Tailwind CSS 4 needs Safari 16.4 and Chrome 111. `client.ts` uses `AbortSignal.throwIfAborted` (Safari 15.4, Chrome 100). On iOS 15 the pages lose most of their styles and the API calls fail. Support for iOS 15 needs a lower build target, polyfills and CSS fallbacks or Tailwind CSS 3: a large change to the frontend just before the code freeze. Phones that stay on iOS 15 (iPhone 6s, iPhone 7, iPhone SE of the first generation) are not supported. Metin found this in the review of PR #163. | Burak, 19.12.2026. The Requirements Specification and the Project Plan need the same change (section 4.10). |
| Capacitor **8** (8.7.1), not Capacitor 9 | Capacitor 8 supports iOS 15 and Android 7 (API 24) and later. Capacitor 9 needs iOS 16, which the new minimum allows, but the secure storage and PDF opener plugins support only Capacitor 8 today. | Burak, 19.12.2026 |
| iOS signing with a free Apple ID (personal team in Xcode) | No cost. Store publishing is out of scope. The install on the demo iPhone expires after 7 days, so the team installs it in the week of the demo (section 4.9). | Burak, 19.12.2026 |
| Android back button on the role start page and on `Giriş yap`: the app goes to the background (Q3) | This is the standard Android behavior. The session stays. The user cannot close the app by mistake. | Burak, 19.12.2026 |
| File picker with the HTML file input, no plugin | The Capacitor WebView opens the system file picker for `<input type="file">` on Android and iOS. One plugin less to update. | Proposal (Burak) |
| Answer stream with the `fetch` of the WebView; the `CapacitorHttp` plugin stays off (Q2) | `CapacitorHttp` replaces `fetch` and reads the full response before it returns. Then the answer does not stream. | Proposal (Burak) |
| Exact plugin versions (section 4.2), no `^` ranges | A plugin update can drop a supported Android or iOS version. The team updates plugins only on purpose. | Proposal (Burak) |

### 4.2 Project and plugins (Q1)

- The Capacitor project is in `frontend/` (AGENTS.md section 3). `npx cap add android` and `npx cap add ios` create `frontend/android/` and `frontend/ios/`. These folders go into git.
- `frontend/capacitor.config.ts`:
  - `appName`: `Chiron`
  - `appId`: **Proposal:** `com.chiron.app`. Store publishing is out of scope, so the ID only must be unique on the device.
  - `webDir`: `dist` (the output of `npm run build`)
  - `server.androidScheme`: `https` (the default). The Android origin is then `https://localhost`.
  - `plugins.CapacitorHttp.enabled`: `false` and `plugins.CapacitorCookies.enabled`: `false` (the defaults; write them down so nobody turns them on).
- Minimum platform versions (section 4.1):
  - Android: `minSdkVersion = 29` (Android 10) in `android/variables.gradle`. Capacitor 8 uses `compileSdkVersion` and `targetSdkVersion` 36.
  - Android System WebView: Chrome 111 or later. Google Play updates it on Android 10 and later. **Proposal:** at start, the application reads the Chrome version from `navigator.userAgent`. If it is older than 111, the application shows a Turkish message that asks the user to update "Android System WebView" in Google Play.
  - iOS: deployment target 16.4 in the Xcode project. The WebView of iOS updates only with iOS, so the deployment target is the minimum.
- The Vite build target stays at its default (Safari 16.4, Chrome 111). The web application and the mobile application use the same build.

| Package | Version | Use | Flow |
|---|---|---|---|
| `@capacitor/core`, `@capacitor/cli`, `@capacitor/android`, `@capacitor/ios` | 8.7.1 | Capacitor | All |
| `@aparajita/capacitor-secure-storage` | 8.0.1 | Refresh token in the iOS Keychain and the Android Keystore (FR-40) | M1 |
| `@capacitor/filesystem` | 8.1.6 | Write the summary PDF to the cache folder of the app | M3 |
| `@capacitor-community/file-opener` | 8.0.1 | Open the PDF with the PDF viewer of the phone | M3 |
| `@capacitor/app` | 8.1.2 | Android back button, app to the background, app resume | M4, M5 |
| `@capacitor/network` | 8.0.1 | Offline state (UC-13 E1) | M5 |

All plugins support Android 10 and iOS 15, so also iOS 16.4 (checked on 19.12.2026 in the package files: Android minimum API 24, iOS deployment target 15.0).
The build needs Node.js 22 or later, JDK 21 and the Android SDK 36. The iOS build needs a Mac with Xcode.

### 4.3 API address and CORS

- The web application calls `/api/v1` on its own origin (deployment design, section 3). The mobile application has no such origin, so it needs the full address of the API.
- The mobile build reads the address from the build variable `VITE_API_BASE_URL`, for example the Cloud Run address of the API service. The web build does not set it.
- `VITE_API_BASE_URL` is only an origin, with no path: `https://<api-host>`, not `https://<api-host>/api/v1`. `createWebApi` stops with an error for an address with a path.
- The API client takes the address as `baseUrl` (`createWebApi` in `frontend/src/api/client.ts` already has this option).
- CORS: the API already allows `capacitor://localhost` (iOS) and `https://localhost` (Android) through `CORS_ORIGINS` (access and privacy design, section 5; deployment design, section 3). No change.
- Mobile builds use only an HTTPS API address. An HTTP address does not work from the `https://localhost` origin of Android (mixed content). If WBS-12.3 needs a local backend for development, the development setup must not go into the CI build or the demo build.

### 4.4 Tokens in secure storage (M1, FR-40)

- The API client gets a mobile mode. The application chooses it with `Capacitor.isNativePlatform()`.
- The mobile mode is different from the web mode in these points (access and privacy design, section 3.3):

| Point | Web mode (current) | Mobile mode |
|---|---|---|
| `client` on login and activation | `"web"` | `"mobile"` |
| Refresh token | `HttpOnly` cookie | JSON body of `/auth/refresh` and `/auth/logout` |
| Where the refresh token is kept | The browser cookie | Secure storage, key `chiron.refresh_token` |
| `credentials` of `fetch` | `include` | `omit` |

- The access token stays in memory in both modes.
- **Proposal:** one small interface `RefreshTokenStore` with `read()`, `write(token)` and `clear()`. The mobile mode uses the secure storage plugin. The tests MOB-01 to MOB-05 use a fake store. The rest of the client (one refresh at a time, `sessionGeneration`, retry after `401`) stays the same for both modes.
- No token goes to `localStorage`, `sessionStorage` or `@capacitor/preferences` (MOB-01).

### 4.5 Answer stream (Q2)

- The answer stream (`frontend/src/api/answer-stream.ts`) reads `response.body` with `getReader()`. This works only with the `fetch` of the WebView, so `CapacitorHttp` stays off (section 4.1).
- The iOS 16.4 WKWebView and the Android System WebView (Chrome 111 or later) support streamed `fetch` responses. On Android, the WebView gets updates through Google Play, but an emulator image can have an old WebView. The CI emulator must use an image with Google Play or an updated WebView.
- MOB-09 (WBS-12.2) asks a question on the Android 10 emulator and on the iOS 16.4 simulator, and checks that the answer text appears in parts before the end.
- If MOB-09 fails on one platform, WBS-12.3 adds a fallback: read the full response and then show the answer. This is slower but correct. NFR-09 (first text within 20 seconds for at least 90% of the cited answers) then can fail on that platform. The team decides before the code freeze.

### 4.6 Upload a source (M2)

- The upload page uses `<input type="file">` with `accept=".pdf,.docx,.pptx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.presentationml.presentation"`.
- The application checks the size before the upload: at most 32,000,000 bytes (team decision, 06.12.2026). The API checks it again.
- The application sends the file with `fetch` as `multipart/form-data` and the Bearer token, like the web application.
- No camera upload (Section 2.2, M2 proposal).

### 4.7 Download and open a summary PDF (M3)

1. Get the PDF with `fetch` and the Bearer token (`GET /api/v1/summaries/{id}/pdf`).
2. Write it with `Filesystem.writeFile` to `Directory.Cache`, path `summaries/{summary_id}.pdf`, with `recursive: true`. Without `recursive`, the first write fails, because the folder `summaries/` does not exist. The plugin takes the data as Base64.
3. Open it with `FileOpener.open({ filePath, contentType: "application/pdf" })`. iOS opens it in a document preview. Android shows the installed PDF viewers.
4. If no viewer can open the file, show a Turkish message (M3 step 4).
5. On logout, delete the folder `summaries/` in `Directory.Cache` (MOB-04, NFR-04).

The file opener uses the Android `FileProvider` of the Capacitor template. WBS-12.3 checks that `res/xml/file_paths.xml` has the cache path.

### 4.8 Android back button (M4, Q3)

The application listens to the `backButton` event of `@capacitor/app` and does the first step that applies:

1. A menu or a dialog is open: close it.
2. There is an earlier page in the history of the application: go back one page.
3. Otherwise (role start page or `Giriş yap`): call `App.minimizeApp()`. The application goes to the background and keeps the session.

After a login, an activation or a logout, the application replaces the history (M4 steps 3 and 4). So step 2 never opens `Giriş yap` after a login, or a page with data after a logout.
iOS has no back button. The swipe-back gesture of the iOS WebView stays off (the WKWebView default). The pages have visible back links (Q8, Section 3).

### 4.9 Builds and signing

**Android (WBS-12.3, WBS-12.2):**

- A CI job builds the APK from `main`: `npm ci`, `npm run build` with `VITE_API_BASE_URL`, `npx cap sync android`, then `./gradlew assembleDebug` in `frontend/android/`. The job uses JDK 21 and keeps the APK as a workflow artifact.
- The APK is signed with a debug key. Store publishing is out of scope, so no release key is needed.
- Each new CI runner makes its own debug key, and Android does not install an APK with a different key over the old application. **Proposal:** one shared debug keystore in `frontend/android/app/debug.keystore`, used by the CI job and by local builds. A debug keystore has a public default password and signs only test builds, so it is not a secret. The same APK runs on the emulator (MOB-09) and on the demo phone (installed from the file).
- The CI job does not need a secret. The API address is not a secret.

**iOS:**

- CI builds the application for the iOS simulator (`xcodebuild -sdk iphonesimulator`). A simulator build needs no signing. This job needs a macOS runner.
- Burak and Hasan have a Mac. Hasan has the iPhone for the demo (19.12.2026).
- The demo iPhone: Hasan runs `npx cap open ios` in `frontend/`. This opens `frontend/ios/App/App.xcodeproj` in Xcode. Capacitor 8 uses Swift Package Manager, so there is no `.xcworkspace`. In Xcode, Hasan chooses a free Apple ID as the team and installs the application on the demo iPhone with a cable. Burak can make simulator builds on the second Mac. The iPhone must allow the developer in its settings.
- The install expires after 7 days. Install it on or after 20.12.2026 for the demo on 26.12.2026, and check it on the morning of the demo (WBS-10.5).

### 4.10 Open points

| Point | Status | Decides in |
|---|---|---|
| macOS runner for the iOS simulator job | The repository is public, so GitHub-hosted macOS runners are free. A macOS job is slower than a Linux job, so it can run only on `main` and not on every PR. | Berkay (CI), WBS-12.2 |
| `appId` | Proposal `com.chiron.app` (section 4.2) | Review of this section |
| Streamed answers on the Android 10 emulator | Checked by MOB-09 (section 4.5) | WBS-12.2 |
| New minimum versions in NFR-16 (Requirements Specification, section 3.2) and in the Portability row of the Project Plan | Decided by Burak on 19.12.2026 (section 4.1). The two documents still say iOS 15. | Team; owners of the two documents |
| The demo iPhone runs iOS 16.4 or later | Not checked yet | Hasan, before the install (section 4.9) |


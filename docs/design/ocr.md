# OCR of Formula Pages Design (WBS-4.3)

| Field | Details |
|---|---|
| WBS activity | WBS-4.3 Source processing (issue #188) |
| Owner | Metin Furkan Amarat |
| Status | Draft, 21.12.2026 |

This note describes how the `source_processing` job reads formula pages of a PDF with the EVREN OCR model `dots-ocr`.
It extends the [processing and retrieval design](rag.md), section 3.1, and the [sources design](sources.md), section 6.

## 1. Goal

pypdf reads the text layer of a PDF. On formula pages of MEB books, this text is broken. Example from Matematik 11, page 115:

| Reader | Text |
|---|---|
| pypdf | `mA mB mB mC 180+=+= c__ _ _ii i iW WWX` |
| `dots-ocr` | `$m(\widehat{A}) + m(\widehat{B}) = m(\widehat{B}) + m(\widehat{C}) = 180^{\circ}$` |

A passage with broken text gives a bad embedding, a bad answer and a bad citation.

- The job sends only the formula pages and the pages that pypdf cannot read to `dots-ocr`.
- The text of a page from OCR replaces the pypdf text of that page.
- The source still finishes in the 2-minute job limit (NFR-18).

Not in this work:

- Scanned PDFs (pages without a text layer). They still fail with `no_readable_text`. OCR of a whole book does not fit in 2 minutes.
- DOCX and PPTX files.
- Formulas drawn in the frontend (KaTeX). The stored text is readable plain text (section 5.4).
- A new processing of sources that are already `ready`.

An upload must never fail because of OCR. Questions of students must keep working while uploads run.

## 2. Constraints

- The job limit is 2 minutes (NFR-18). The embeddings need time after OCR.
- The EVREN account allows 8 requests at the same time, for all models together (section 3.1). OCR, embeddings and the questions of the API share them.
- OCR calls do not go through the LLM gateway and write no `token_usage` rows, as the embeddings (`rag.md` section 6).
- OCR uses the daily quota of 25,000,000 tokens: about 3,000 tokens for each page (section 3.4).
- OCR text is source text. The prompts escape it as all passage text (`rag.md` section 9, NFR-07).
- The contract and the database do not change. The page number of a passage stays the PDF page index.

## 3. Measurements (21.12.2026)

### 3.1 The EVREN limit of requests at the same time

`GET /v1/quota` of EVREN gives `concurrency_limit: 8`, "maximum concurrent requests for your account across all models". `dots-ocr` and `qwen3-embedding-8b` had no own limit (`model_concurrency_limit: null`). The value 32 in the [deployment design](deployment.md), section "Sources", is not correct for this account.

### 3.2 OCR and embeddings together

One single-page PDF for each OCR request, Matematik 11, pages 41 to 52, Monday 19:30 (outside the peak hours). Each embedding request had 16 short texts.

| Requests at the same time | Result |
|---|---|
| 4 OCR + 4 embedding | No error. 10.9 s. OCR pages 4 to 10 s. |
| 8 OCR + 4 embedding | No error. 19.2 s. OCR pages 7 to 18 s. EVREN made the extra requests wait. |
| 12 OCR + 4 embedding | Two OCR requests got `429` after about 7 s: "Eşzamanlı istek sınırınız doldu, devam eden isteklerden biri tamamlanınca tekrar deneyin." |

`/v1/quota` never showed more than 8 requests in progress.

The speed test of the team (Fizik 10, 16 formula pages, one request for each page) gave: one at a time 172 s with 3 connection errors, 4 at a time 51 s, 8 at a time 34 s, 12 at a time 24 s with three `429`, 16 at a time 22 s with six `429`. One page takes 10 to 20 s.

### 3.3 Signals of a formula page in the pypdf text

The share of math symbols (Unicode category `Sm`, for example `=`, `+`, `<`) in the characters of a page:

| Book | Pages | Pages with at least 2% | Highest page |
|---|---|---|---|
| Matematik 11 | 377 | 66 (18%) | 8.1% |
| Kimya 9 | 287 | 6 (2%) | 9.7% |
| Tarih 11 | 350 | 0 | 0.1% |

The symbol font of a formula also gives runs of the same character, for example `c____`, `%%%%`, `66@@`, `jjjj%%%%`, ```` ```` ````.

Glyph names in the text (for example `Sanay/i.loclTRKs/i.loclTRK`) are on 3% of the pages of all three books, also Tarih 11. They do not show a formula page.

pypdf cannot read pages 128 and 131 of Kimya 9 (`LimitReachedError`). Today the job skips them.

### 3.4 Tokens

About 26 OCR pages used about 77,000 tokens of the daily quota: about 3,000 tokens for each page. A book of 300 pages with 20% formula pages uses about 180,000 tokens.

### 3.5 Measurement of the code (21.12.2026, 22:30, outside the peak hours)

`tests/performance/measure_ocr.py` does the steps of the job with a deadline of 2 minutes and the real EVREN. Matematik 11 has 44 MB and is over the upload limit of 32,000,000 bytes. So the test uses two parts of it, as a student must upload them.

| File | Pages | Selected | Read by OCR | OCR | Embedding | Total | Time left |
|---|---|---|---|---|---|---|---|
| Matematik 11, pages 1 to 120 | 120 | 30 (25%) | 30 | 48.3 s | 7.2 s | 59.8 s | 60.2 s |
| Matematik 11, pages 121 to 300 | 180 | 51 (28%) | 35 | 70.8 s | 10.0 s | 90.0 s | 30.0 s |

In the second part, 15 pages did not start because the 40 s for the embeddings were near, and 1 page did not answer in time. These 16 pages kept the pypdf text. The job finished 30 s before the deadline.

The selection without OCR on the books under 32 MB: Mantık 0 of 177 pages, Türk Dili ve Edebiyatı 9 1 of 317, Peygamberimizin Hayatı 0 of 138, Biyoloji 11 0 of 239, Felsefe 10 0 of 212. The selection sends no page of a book without formulas.

## 4. Approaches

| Approach | Advantage | Disadvantage |
|---|---|---|
| **A. OCR in the `source_processing` job, between parsing and embedding (selected)** | One job. The source becomes `ready` with the good text. A page falls back to pypdf alone. | OCR uses part of the 2 minutes. |
| B. A later job that reads the formula pages again after `ready` | No pressure on the 2 minutes. | The passages change after the student uses them. Passage IDs in citations break. The embeddings are made two times. |
| C. One OCR request with the whole PDF | One request. | No requests at the same time, no fallback for one page, and one time-out stops all pages. The speed test advises against it. |

Metin selected A on 21.12.2026.

## 5. Design

### 5.1 Steps of the job

The steps of `sources.md` section 6.1 change for a PDF:

1. Parse the file with pypdf in a thread, as today. Keep the skipped pages.
2. Find the table of contents with the pypdf text (`rag.md` section 4). OCR does not change it.
3. Select the pages for OCR (section 5.2).
4. Send the selected pages to `dots-ocr` (sections 5.3 and 5.4). Pages without a usable result keep the pypdf text.
5. Convert the OCR text (section 5.5) and clean it with the rules of `rag.md` section 3.1, step 4.
6. Make the passages from all pages, then embed and save them as today.

`parse_pdf` keeps its checks. A file in which no page has readable pypdf text still fails with `no_readable_text` before OCR (scanned PDFs are not in this work, section 1). A page that pypdf skipped and OCR read is a normal page. It goes back to its place in the order of the pages.

The selection uses the cleaned pypdf text (`ParsedPdf.pages`) and the skipped pages (`ParsedPdf.skipped_pages`). `pdf.py` does not change.

### 5.2 Selection of the pages

A page goes to OCR if one of these is true:

- At least 2% of the characters of its pypdf text are math symbols (Unicode category `Sm`).
- Its pypdf text has a run of symbol-font characters (section 3.3).
- pypdf could not read the page (a skipped page).

These pages do not go to OCR: a page with no text, and a page with a glyph name only.

The run rule must not match the normal text of a book. It must not match:

- the dots of a table of contents (`.....`),
- the lines of a table (`-----`, `=====`),
- numbers (`10 000`, `2000`).

The selection keeps the order of the pages. If there is not time for all pages (section 5.3), the first pages of the book get OCR.

### 5.3 Limits and time

| Point | Value | Source |
|---|---|---|
| OCR requests at the same time | 4 for each worker process, for all jobs | Decision of Metin, 21.12.2026 (section 3.2) |
| Time-out of one request | 30 s, or less near the end (below) | Speed test (section 3.2) |
| `429`, `5xx` or a connection error | Wait 1 s, then try one more time. After a second failure, keep the pypdf text. | Speed test; the same rule as `gateway.md` section 4.1 |
| `400`, `401`, `403`, `404`, `422` | No new attempt. Keep the pypdf text. Write an error to the log. | As the embeddings (`sources.md` section 6.3) |
| Time kept for the embeddings | 40 s before the deadline of the job | About two times the slowest embedding of `sources.md` section 9 (24.4 s with parsing), for the peak hours |

The rules of the time:

- A page waits for a free OCR place. After the wait, the job checks the time again.
- A page starts only if more than 40 s are left until the deadline. Then the time-out is the smaller of 30 s and (the time left − 40 s). So OCR never uses the 40 s of the embeddings.
- A time-out shorter than 5 s is not useful: one page takes at least 4 s (section 3.2). Then the page does not start. *(Proposal of the agent.)*
- Without a deadline (only in tests), the time-out is 30 s.
- The second attempt follows the same rule.
- When the 40 s start, no new page starts. The pages that did not start keep the pypdf text.

The semaphore is one for the worker process, as the semaphore of the embeddings (`backend/app/ai/rag/embedding.py`). The embeddings keep their own 4 places. So one worker uses at most 8 EVREN requests at the same time. The questions of the API can then wait or get `429` while many uploads run. Metin accepted this on 21.12.2026.

`OCR_CONCURRENCY=0` turns OCR off. Then all pages keep the pypdf text. *(Proposal of the agent: a way to stop OCR without a deployment of new code.)*

Without `EVREN_API_KEY`, the job does not call OCR. The embeddings then fail as today.

### 5.4 The OCR request

From the OpenAPI document of EVREN and a test on 21.12.2026:

- `POST {EVREN_BASE_URL}/ocr`, `multipart/form-data`, with `model=dots-ocr` and `file` (a PDF of one page, `application/pdf`).
- The answer is JSON. `text` has the text of the page. Formulas are LaTeX between `$` signs. Tables are HTML. Titles and lists are Markdown.
- The job makes the PDF of one page with pypdf (`PdfWriter`) in a thread.

A result is usable if `text` has at least one letter or digit after the conversion and the cleaning. Another result keeps the pypdf text.

### 5.5 Conversion to plain text

The stored text must be readable for a student in the cited passage, and for the models. Decision of Metin, 21.12.2026: convert LaTeX to plain text when the job stores it.

- LaTeX between `$...$` and `$$...$$`: convert with `pylatexenc` (`LatexNodes2Text`). Example: `$m(\widehat{A}) = 90^{\circ}$` gives about `m(Â) = 90°`. `\frac{a}{b}` gives `a/b`.
- HTML tables: one line for each row. The cells are separated by ` | `. Remove the other HTML tags.
- Markdown: remove `#` at the start of a title, `*` or `-` at the start of a list item, and `**` around bold text.
- A formula that `pylatexenc` cannot convert keeps its LaTeX text without the `$` signs.

`pylatexenc` is a new dependency of the backend (MIT license, pure Python).

### 5.6 Log

- For each source: the number of selected pages, of OCR pages, of fallbacks (by reason) and the time of OCR. Level `info`.
- A refused request (`400` to `422`): level `error`, with the status code.
- The log never has the text of a page (access and privacy design, section 7.3).

## 6. Code

| File | Change |
|---|---|
| `backend/app/ai/rag/ocr.py` | New. The selection of the pages, the OCR client with its semaphore and its time rules, the conversion of the text. |
| `backend/app/services/sources/processing.py` | The steps of section 5.1. |
| `backend/pyproject.toml`, `uv.lock` | `pylatexenc`. |
| `tests/backend/fake_llm.py` | The fake provider answers `POST /ocr`. |
| `tests/performance/measure_ocr.py` | New. The measurement of section 3.5 with the real EVREN. CI does not run it. |

## 7. Tests

The tests use the fake provider. They send no request to EVREN. They are written before the code.

| Test | Requirement |
|---|---|
| A page with 2% math symbols is selected. A page of normal Turkish text is not. | Section 5.2 |
| A page with symbol-font runs is selected. Table of contents dots, table lines and numbers are not. | Section 5.2 |
| A page that pypdf skipped is sent to OCR. If OCR reads it, it has passages. | Section 5.1 |
| The OCR text replaces the pypdf text of the page. The page number of the passages stays. | Section 5.1 |
| The table of contents uses the pypdf text. | Section 5.1 |
| LaTeX, an HTML table and Markdown become plain text. A formula that cannot be converted keeps its text. | Section 5.5 |
| `429`, then success: the page has the OCR text. Two `429`: the page keeps the pypdf text. | Section 5.3 |
| `401`: no new attempt, the page keeps the pypdf text, an error is in the log. | Section 5.3 |
| A request that does not answer in 30 s: the page keeps the pypdf text. The job finishes. | Section 5.3, NFR-18 |
| With 50 s left, a page starts with a time-out of 10 s. With 44 s left, no page starts. | Section 5.3 |
| Two jobs at the same time never have more than 4 OCR requests in progress. | Section 5.3 |
| `OCR_CONCURRENCY=0`: no OCR request. | Section 5.3 |
| An empty OCR answer keeps the pypdf text. | Section 5.4 |
| The log has no page text. | Section 5.6 |

A separate script measures a real book with `EVREN_API_KEY`, as the spike of #181 (`tests/performance/`). CI does not run it.

## 8. Changes needed in other documents

| Document | Change | Owner |
|---|---|---|
| `rag.md` section 3.1 | Formula pages and pages that pypdf cannot read go to OCR (this note). | Metin, in this PR |
| `sources.md` sections 6.1 and 6.3 | The OCR step, and `OCR_CONCURRENCY` (4) in the list of settings. | Metin, in this PR |
| `deployment.md`, section "Sources" | The EVREN account allows 8 requests at the same time, not 32 (section 3.1). | Metin, in this PR |
| `README.md` | `OCR_CONCURRENCY` in the list of the variables of source processing. | Metin, in this PR |

## 9. Open points

| Point | Status | Owner |
|---|---|---|
| The 2% threshold on Fizik 10 | Check it on the book of the speed test before the merge. The book is not in the test set of Metin. Matematik 11 is checked (section 3.5). | Metin |
| The 40 s for the embeddings in the peak hours | Outside the peak hours, the embeddings used 10 s of the 40 s (section 3.5). Measure one part again on a weekday afternoon before the demo. | Metin |
| The questions while many uploads run (section 5.3) | Accepted. If students get `ai_unavailable` during uploads, look at one shared limit for OCR and embeddings. | Team |

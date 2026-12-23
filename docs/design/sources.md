# Source Upload and Processing (WBS-4.3)

| Field | Details |
|---|---|
| WBS activity | WBS-4.3 Upload, parsing and embedding pipeline (task T-04, issue #58) |
| Owner | Metin Furkan Amarat |
| Reviewer | Berkay Türk |
| Depends on | [Processing and retrieval design](rag.md), [architecture note](architecture.md), [database design](database.md), [API contract](../../contracts/openapi.yaml), PR #123 (sessions), the PR of migration 0005 (`storage_deletions`, Burak) |
| Status | Draft, 14.12.2026. The code and the tests are in the same PR. |

This note says how the API and the worker build the upload part of the [processing and retrieval design](rag.md).
It does not repeat the decisions of that design. It adds only what is missing for the code, and the values that the design left open.

## 1. Goal

A student uploads a PDF, DOCX or PPTX file to a course. The API stores the file and starts a `source_processing` job.
The worker reads the file, finds the passages and the table of contents, and embeds the passages.
Then the source is `ready`, and WBS-4.4 can search it. A student can list, download and delete their sources.

Requirements: FR-13, FR-15, FR-16, FR-17, NFR-02, NFR-18.

**In this part:** `uploadSource`, `listSources`, `getSource`, `deleteSource`, `downloadSourceFile`, the `source_processing` job, the file storage, and the cleanup of deleted files.

**Not in this part:**

| Work | Where |
|---|---|
| DOCX and PPTX (FR-14) | Issue #168. **Change of 19.12.2026:** the team builds FR-14. This replaces the decision of Metin of 14.12.2026 (only PDF). Chiron accepts only the extensions `.pdf`, `.docx` and `.pptx`, and the content must match the extension. It does not accept `.zip` files. PR #170 builds it. The design is in `rag.md`, sections 3.2 and 3.3. |
| `getPassage` and the search | WBS-4.4 |
| The upload page | WBS-4.5 and the sources page of the frontend |
| The Cloud Storage bucket and its access rights | WBS-9.1 (Berkay) |
| Account deletion (it writes file keys to `storage_deletions`) | WBS-2.3, part 2 (Burak) |

The contract does not change. This PR needs no migration.

## 2. Approaches

| Approach | Result |
|---|---|
| **A. One job in one pass.** The worker reads the file, parses it, embeds all passages, and writes the passages, the table of contents and `ready` in one transaction. | **Selected (Metin, 14.12.2026).** A failure leaves no part of a source. The student deletes the failed source and uploads it again (contract `retryJob`, UC-04 E2), so a half-processed source never exists. The measurements (section 9) show that the job fits in the 2-minute limit with a large margin. |
| B. Write the passages page by page during the embedding. | Rejected. It helps only near the time limit, and the jobs are far from it. A failure leaves a half-processed source, and the contract has no "partly ready" state. |
| C. Two jobs: one parses, one embeds. | Rejected. It needs a new `job_type` value and a migration. Migration 0005 belongs to Burak, and this PR needs none. |

## 3. Decided values

`rag.md` section 12 left these values open for Metin. Metin approved them on 14.12.2026 from the measurements of section 9.

| Value | Decision | Reason |
|---|---|---|
| Maximum passage size | 512 tokens. A longer paragraph is split at a sentence end. | Only 5.9% of the paragraphs are longer. The reranker accepts 4,096 tokens for one question and one passage. The prompt of WBS-4.4 stays small (k × 512). |
| Short passage (`is_short`) | Fewer than 20 tokens | It finds list numbers, headers and one-line notes. A limit of 30 tokens marks a third of the passages as short, and a summary does not use short passages. |
| Text without a letter | Not stored. For example "2." or "45". | **Change to `rag.md` section 5, step 5** ("the worker embeds every passage"). Text without a letter answers no question and adds noise to the search. Approved by Metin, 14.12.2026. |
| `no_readable_text` | The source fails if every page has fewer than 50 characters. A DOCX or a PPTX fails if the whole file has fewer than 50 characters (#168). | Covers and full-page images have fewer than 50 characters. No real book had all pages under this value. A scanned PDF has 0 characters on each page. |
| Paragraph rule (`rag.md` section 5, step 1) | A paragraph ends at an empty line, or at a line that ends with `.`, `!`, `?`, `…` or `:` and is shorter than 0.8 × the median line length of the page. | Section 9 used this rule. |
| Tokens of a text | The number of characters divided by 2.7. No tokenizer. | Measured: 2.79 characters per token with `qwen3-embedding-8b` on EVREN (section 9). 2.7 counts a few more tokens, to be safe. The `rag.md` value of 4.4 comes from the bge-m3 tokenizer. A tokenizer needs the model files in the worker, and the sizes are not exact limits. **Change to `rag.md` section 5** ("the tokenizer of the embedding model"). Approved by Metin, 14.12.2026. |
| Embedding requests | 32 passages in one request. At most 4 requests at the same time in one worker process, for all jobs together. | Section 9. The EVREN account allows 8 requests at the same time. The questions of the API use the same account. |

Failure codes (`Source.failure_code` and `Job.error_code`, free strings in the contract):

| Code | When | Message for the student (Turkish) |
|---|---|---|
| `unreadable_file` | pypdf, python-docx or python-pptx cannot open the file. | "Dosya açılamadı. Dosya bozuk olabilir." |
| `encrypted_file` | The PDF needs a password to open. | "Dosya şifreli. Şifresiz bir PDF yükle." |
| `no_readable_text` | Every page has fewer than 50 characters. | "Dosyada okunabilir metin yok. Taranmış bir belge olabilir." |
| `ai_unavailable` | EVREN does not give the embeddings after the attempts of section 6.3. | "Yapay zekâ hizmetine şu an ulaşılamıyor. Lütfen tekrar dene." |
| `storage_unavailable` | The worker cannot read the file from the storage. | "Dosya okunamadı. Lütfen tekrar dene." |
| `timeout`, `internal_error` | Set by the worker runner (WBS-1.7). | The runner messages |

The Turkish messages are proposals. The upload page (WBS-4.5) can change them.

## 4. File storage

### 4.1 Storage interface

The API and the worker use one small interface with three operations: write a file, read a file, delete a file.

| Version | When | Notes |
|---|---|---|
| Cloud Storage | `GCS_BUCKET` is set | Library `google-cloud-storage`. Its calls are not async, so the code runs them in `asyncio.to_thread`. |
| Local folder | `GCS_BUCKET` is not set. The folder is `STORAGE_DIR`. | For development and tests. |

- Delete: a file that does not exist counts as deleted. No error.
- Read: a file that does not exist is an error (`storage_unavailable` in the job).

### 4.2 File keys

- Each upload gets a new key: `sources/<new UUID>.<format>`, for example `.pdf` or `.docx`. The UUID is new for each upload. It is not the source id.
- A key is never used again.
- A key has no name, no file name and no portal ID (privacy, rule of Burak).
- The original file name stays only in `sources.file_name`.

### 4.3 The `storage_deletions` table

Migration 0005 (Burak) adds the table. It has two columns: `storage_key` (varchar 512, primary key) and `created_at`. It has no attempt counter and no error column, on purpose. `app/services/deletion.py` (Burak) has `record_files(session, keys)`.

A row means: "this file must be deleted from the storage". Three parts of Chiron write rows:

- The upload, before the file is stored (section 5.1).
- `deleteSource`, in the transaction that deletes the source (section 5.4).
- The account deletion (WBS-2.3, part 2).

### 4.4 Cleanup loop

The worker runs a cleanup loop next to the sweeper of WBS-1.7. It is a loop in the worker process, not a job. A job type needs a migration.

1. Every 5 minutes, read up to 100 rows that are older than 45 minutes.
2. For each row: delete the file from the storage. Then delete the row.
3. If the storage delete fails: keep the row and write the error to the log. The next run tries again.
4. Two workers must not delete the same row at the same time. Use `SELECT ... FOR UPDATE SKIP LOCKED`.

The 45 minutes protect a file during its upload: the upload writes the row before it stores the file (section 5.1). Burak proposed 1 hour. Metin set 45 minutes on 14.12.2026, about the time of one lesson. `created_at` shows the rows that stay too long.

## 5. Endpoints

The endpoints of sections 5.1 to 5.5 have `x-roles: [student]` and `x-access: own`. They use `Student`, `OwnCourse` and `Session` from `app/api/deps.py` (PR #123).

A source of another student, or a source that does not exist, gives `404 not_found`, the same as `OwnCourse`. So the answer does not tell that the source exists.

### 5.1 `uploadSource`

The API checks the user and the course before it reads the body. So a caller without a login cannot send a large file.
For this reason, the endpoint has no `UploadFile` parameter: FastAPI reads the whole body of such an endpoint first.

Checks, in this order:

1. `OwnCourse`. A course that the student does not take gives `404`.
2. Size. The API stops reading a little after 32,000,000 bytes (64 KiB more, for the multipart headers). A file larger than 32,000,000 bytes gives `413 file_too_large`. An empty file, or a request without a file, gives `415 unsupported_format`.
3. Format. The file name must end in `.pdf`, `.docx` or `.pptx`, and the content must match the extension (decision of Metin, 19.12.2026, `rag.md` section 3): a PDF starts with `%PDF-`, a DOCX or a PPTX is a ZIP file whose `[Content_Types].xml` gives the type of a Word document or a presentation, with at most 100,000,000 bytes unpacked (decision of Burak, #170). Another file gives `415 unsupported_format`. The message lists the accepted formats: PDF, DOCX and PPTX.
4. Limit. If the student has 20 sources in the course, the API gives `409 source_limit_reached`. All sources count: `processing`, `ready` and `failed`. A student deletes a failed source to free its place.

Then the API stores the file in this order (proposal of Burak). The order is safe if the API stops or the database fails in the middle:

1. Write the new key with `record_files(session, [key])` and commit.
2. Write the file to the storage.
3. In one transaction: add the `sources` row (`processing`) and the `jobs` row (`source_processing`, `waiting`), and delete the key from `storage_deletions`.
4. Add the job to the queue (`enqueue`, WBS-1.7).
5. Answer `202` with the source.

If step 2 or step 3 fails, the row stays in `storage_deletions`, and the cleanup loop deletes the file after 45 minutes. If step 4 fails, the sweeper of WBS-1.7 adds the job later.

- A storage error in step 2 gives `503 storage_unavailable`.
- If the row is not in `storage_deletions` in step 3, the cleanup loop took it, because the upload was slower than 45 minutes. Then the API saves no source, writes the key again and gives `503 storage_unavailable`.

The file name has no path and no control characters. It has at most 255 characters.

Two parallel uploads can both pass the limit check of step 4 of the checks. The 21st source is then possible. Metin accepts this: the limit protects the cost, and one extra source does not change it. Section 11 keeps it open for the review.

### 5.2 `listSources`

The own sources of the student in the course, and the `ready` sources that a teacher shared with the student (section 5.6), newest first.

### 5.3 `getSource`

The source with its status, `failure_code`, `failure_message` and `job_id`. The client polls it (architecture note, section 2.1). A student can also read a shared source that is `ready` (section 5.6).

### 5.4 `deleteSource`

In one transaction: delete the `sources` row, and write its key with `record_files`. The database deletes the passages and the table of contents rows (`ON DELETE CASCADE`). The answer is `204`.

A source can be deleted while its job runs. Then the job finds no source at the end (section 6.4).

### 5.5 `downloadSourceFile`

The API reads the file from the storage and sends it as `application/octet-stream`, as the contract says. The `Content-Disposition` header has the original file name. A storage error gives `503 storage_unavailable`.

### 5.6 Teacher sources (#187, FR-42)

A teacher uploads a source for a course and shares it with a class or with assigned students. The students use it like an own source. They cannot change, delete or download it.

A teacher source is a normal `sources` row. `sources.student_id` is the owner, so it is the ID of the teacher. Each target is one row of `source_shares`. There is one copy of the file and of the passages.

**Endpoints of the teacher.** They have `x-roles: [teacher]`. The code is in `app/api/teacher_sources.py`.

| Operation | Rule |
|---|---|
| `listTeacherCourses` | All courses of the subject of the teacher. Each course has the classes of the assigned students. A course with no assigned student has no class. |
| `listTeacherSources` | The own sources of the teacher in the course, newest first. A course of another subject gives `404`. |
| `uploadTeacherSource` | The same checks and the same order of the steps as in section 5.1. The form also has `class_id` or `student_ids`. |
| `deleteTeacherSource` | The same as section 5.4. The database also deletes the shares. |

The target of an upload:

- No target, both targets, a wrong ID or the same student two times gives `422 validation_error`.
- A student who is not assigned to the teacher in this course gives `404 not_found`. A class with no such student gives the same answer. An unknown ID also gives the same answer.

**Access of the student.** One SQL condition decides which sources a student can use: `usable_by` in `app/services/sources/access.py`. The student is the owner, or these two points are true:

1. A share has the student or the current class of the student.
2. The teacher of the share is the teacher of the student in this course now (`student_teachers`).

These parts use the condition: `listSources`, `getSource`, `getPassage`, the check of the selected sources (questions, summaries, quizzes), the search of the passages, the summary and quiz jobs, and the retry of a job. `deleteSource`, `downloadSourceFile` and the limit of 20 sources use only the owner.

A summary or quiz job checks the access when it starts to read the sources. If the student lost the access while the job waited, the job fails with `source_not_ready`.

**Decisions** (22.12.2026)

| Decision | By |
|---|---|
| A share with a class reaches only the assigned students of the teacher in this class (FR-07). | Burak |
| The API checks the access when the student reads, not when the teacher shares. If the assignment changes, the access changes. | Burak |
| The limit of 20 sources in a course is also the limit of a teacher. A shared source does not count in the 20 sources of a student. | Burak |
| A student who loses the access keeps the saved answers. The citations to the source do not open. | Metin |
| A teacher sees all courses of the own subject. | Metin |
| A student sees a shared source only when it is `ready`. | Metin |

## 6. The `source_processing` job

The handler is registered as `HANDLERS["source_processing"]` (WBS-1.7). It gets the job and its deadline (2 minutes from the start).

### 6.1 Steps

1. Read the source of the job. If there is no source, or it is not `processing`, stop without an error. The student deleted it.
2. Read the file from the storage. An error gives `storage_unavailable`.
3. Parse the file in `asyncio.to_thread` (rules of the runner, WBS-1.7). The thread checks the deadline after each page.
4. Find the table of contents if the PDF has more than 50 pages (`rag.md` section 4).
5. Send the formula pages and the skipped pages of a PDF to OCR, then make the passages ([OCR design](ocr.md), #188). A page without an OCR result keeps its pypdf text. OCR never fails the job.
6. Embed the passages (section 6.3).
7. Write the result (section 6.4).

### 6.2 Parsing

The steps of `rag.md` sections 3.1 and 5, with the values of section 3 of this note:

1. Open the file with pypdf. An error gives `unreadable_file`. A file that needs a password gives `encrypted_file`. A file with only an owner password opens normally.
2. Read each page. If a page fails, skip it and write its number to the job log.
3. Clean the text: NFC, remove U+0307 after "İ", remove soft hyphens, remove control characters (PostgreSQL does not accept NUL in a text), join a word that a line end split, collapse spaces.
4. If every page has fewer than 50 characters, the job fails with `no_readable_text`.
5. Split each page into paragraphs (section 3).
6. Split a paragraph longer than 512 tokens at a sentence end. A sentence longer than 512 tokens is split at a space.
7. Drop a paragraph without a letter.
8. Set `is_short` for a passage with fewer than 20 tokens.
9. Number the passages from 0 in their order in the file (`passages.position`). The page is the PDF page index from 1.

### 6.3 Embedding

- `POST {EVREN_BASE_URL}/embeddings` with `model: qwen3-embedding-8b`, `dimensions: 1024` and up to 32 passages in `input`. The client is `httpx`. The call does not go through the LLM gateway (`rag.md` section 6).
- `EVREN_API_KEY` comes from the environment (`.env` in development, GCP Secret Manager in production, NFR-02).
- One semaphore in the worker process allows 4 requests at the same time, for all jobs.
- Each response must have one vector for each passage, with 1024 values. Another answer is a failure.
- A failed request (`429`, `5xx`, time-out, wrong answer) gets up to 2 more attempts, if the deadline allows. After a `429`, wait the `Retry-After` time if it is before the deadline. Then the job fails with `ai_unavailable`. A `400` or `401` gets no new attempt.
- The settings are environment variables with these defaults: `EVREN_BASE_URL` (`https://evren-llmapi.ssyz.org.tr/v1`, the same as `api_base` in `gateway.toml`), `EMBEDDING_BATCH_SIZE` (32), `EMBEDDING_CONCURRENCY` (4), `OCR_CONCURRENCY` (4, `0` turns OCR off).
- OCR has its own semaphore of 4 requests in the worker process. With the 4 embedding requests, the worker sends at most 8 requests at the same time. This is the limit of the EVREN account for all models (`ocr.md` section 3.1).

### 6.4 Result

In one transaction:

1. Lock the source row. If the source does not exist any more, or it is not `processing`, write nothing. The job ends without an error.
2. Add the passages and the table of contents rows.
3. Set the source to `ready`.

A failure before this transaction leaves no passages. The runner (WBS-1.7) then sets the job and the source to `failed` with the code.
A `source_processing` job does not run again: `retryJob` accepts only `summary` and `quiz` jobs. The student deletes the failed source and uploads the file again (contract, UC-04 E2).

## 7. Code

| Part | Place |
|---|---|
| Endpoints | `backend/app/api/sources.py` |
| Storage interface | `backend/app/services/storage.py` |
| Cleanup loop | `backend/app/worker/cleanup.py`, started by `backend/app/worker/__main__.py` |
| Parsing, paragraphs, table of contents | `backend/app/ai/rag/pdf.py`, `backend/app/ai/rag/office.py` (DOCX and PPTX), `backend/app/ai/rag/passages.py`, `backend/app/ai/rag/toc.py` |
| EVREN embeddings | `backend/app/ai/rag/embedding.py` |
| Job handler | `backend/app/services/sources/processing.py` |

New dependencies: `pypdf` (BSD), `google-cloud-storage` (Apache 2.0), `python-docx` and `python-pptx` (MIT, #168). `httpx` and `python-multipart` come with `fastapi[standard]`.

The builder can change the file names and add helper modules.

## 8. Tests

Test first (`AGENTS.md`). All tests are in `tests/backend/`. No test calls EVREN or Cloud Storage: the tests use a fake embedder and the local folder storage.

| Area | Tests |
|---|---|
| Cleaning and paragraphs | Turkish letters, "İ" with a combining dot, soft hyphens, a word split at a line end, the paragraph rule, the split at 512 tokens, text without a letter, `is_short` |
| Parsing | A text PDF, a broken PDF, an encrypted PDF, a PDF with only an owner password, a PDF of images (no text), a page that fails |
| Table of contents | Outline, "İçindekiler" page, the offset of printed page numbers, the page ranges (`rag.md` section 4, step 5) |
| Embedding | Batches of 32, the limit of 4 requests, a wrong vector size, `429` with `Retry-After`, `5xx` then success, `400` with no new attempt, the deadline |
| Job | `ready` with passages and table of contents rows, each failure code (the source and the job both get it), a source deleted during the job, no passages after a failure |
| Endpoints (database) | All checks of section 5.1, including 20 sources and a file of 32,000,001 bytes. The access of another student (404). Delete and download. The order of the upload when step 2 or step 3 fails |
| Cleanup loop | A row younger than 45 minutes stays. A deleted file is not an error. A failed delete keeps the row. Two workers do not take the same row |

The test PDFs are made in the tests or are small files in `tests/backend/fixtures/`. They do not contain material with a copyright.

**Real books (local only).** A test reads the MEB books in `example_books/` (not in git, `.gitignore`) when `CHIRON_BOOKS_DIR` is set. It runs the parsing and the table of contents on each file under 32 MB and checks the time. It uses the fake embedder. CI does not have the books, so CI skips this test. With `EVREN_API_KEY` set, a separate command measures the real embedding time.

## 9. Measurements

Metin's MEB books, 14.12.2026. 11 books from 9.5 MB to 176 MB. Six books are over 32 MB. They were split by pages into 23 parts under 32,000,000 bytes, as a student must do. The test set has 28 files: 5 books and 23 parts.

| Topic | Result |
|---|---|
| Parsing (pypdf) of a whole book | 3.7 s to 30.6 s. Slowest page: 3.1 s. |
| Unreadable pages | 2 pages in one book (Kimya 9). The other books are read completely. |
| Encrypted files | None |
| PDF outline | Five books have none. Most others have 1 or 2 entries. The "İçindekiler" page search is the usual case. |
| Characters per token | 2.79 (`qwen3-embedding-8b`, EVREN `usage.prompt_tokens`) |
| Embedding, TDE 9 (500 passages, 185,458 tokens) | 16 × 1: 37.4 s. 32 × 1: 32.3 s. **32 × 4: 16.9 s.** 64 × 4: 17.0 s. (batch × requests at the same time) |
| All 28 files, 32 × 4, one job at a time | Parsing and embedding together: 2.6 s to 24.4 s. 1.8 million tokens in total. No error, no `429`. |
| Paragraphs (8 books, 7,025 paragraphs) | Median 66 tokens. 90%: 395. 99%: 892. Longest: 2,077. 27% under 20 tokens. 5.9% over 512 tokens. |

The worst file uses about 20% of the 2-minute limit. The runs were outside the peak hours of EVREN (Monday to Friday, 09:00 to 18:00), with one job at a time.

## 10. Changes needed in other documents

| Document | Change | Owner |
|---|---|---|
| `rag.md` section 5, step 5 | "The worker embeds every passage" becomes "The worker embeds every passage that has a letter". | Metin, in this PR |
| `rag.md` section 5 | "Counted with the tokenizer of the embedding model" becomes "the number of characters divided by 2.7". The token values of section 3 of this note. | Metin, in this PR |
| `rag.md` section 10 | 2.79 characters per token for `qwen3-embedding-8b` (the 4.4 is for bge-m3). | Metin, in this PR |
| `rag.md` section 12 | Close the open points that section 3 decides: passage sizes, paragraph rule, `no_readable_text`, failure codes, the 2-minute limit of `source_processing`. | Metin, in this PR |
| `contracts/openapi.yaml` | `uploadSource` and `downloadSourceFile` have the response `503 storage_unavailable`. | Metin, in this PR |
| README | The new environment variables: `EVREN_API_KEY`, `EVREN_BASE_URL`, `GCS_BUCKET`, `STORAGE_DIR`, `EMBEDDING_BATCH_SIZE`, `EMBEDDING_CONCURRENCY`, `CHIRON_BOOKS_DIR` | Metin, in this PR |

## 11. Open points

| Question | Proposal | Who decides |
|---|---|---|
| Two parallel uploads can pass the limit of 20 sources (section 5.1). | Accept it. Metin agrees. | Review |
| The age of a `storage_deletions` row before the cleanup (section 4.4) | 45 minutes (Metin). Burak proposed 1 hour. | Review |
| Many uploads at the same time: 5 jobs share the 4 EVREN requests of a worker. A job can then take longer than in section 9. | The load test measures it (WBS-10.3). | WBS-10.3 |

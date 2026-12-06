# Processing and Retrieval Design (WBS-4.1)

| Field | Details |
|---|---|
| WBS activity | WBS-4.1 Processing and retrieval design (task T-04, issue #24) |
| Owners | Berkay Türk, Metin Furkan Amarat |
| Status | Draft, 29.11.2026 |

This note describes how Chiron turns an uploaded source into passages, and how it finds passages and cites them in an answer.
WBS-4.3 (upload and embedding) and WBS-4.4 (cited question answering) build this design. WBS-4.2 tests it.

Sources: Requirements Specification v1.0, Project Plan v1.1, the [architecture note](architecture.md), the [database design](database.md), the [API contract](../../contracts/openapi.yaml), the meeting of Berkay and Metin, and the experiments in section 10.

This design follows the API contract and the requirements without changes. Some decisions change the database design and the embedding model of the Charter. Section 11 lists these changes. The team must accept them before WBS-4.3 and WBS-4.4 start.

## 1. Decisions

| Decision | Reason | Who |
|---|---|---|
| pypdf reads the PDF files. | Correct Turkish text, clear errors for broken and encrypted files, BSD license. PyMuPDF is faster but AGPL. Section 10. | Experiment, Metin agreed |
| A passage never crosses a page. | `passages` has one `page` for each row. A citation opens that page (FR-18). | Database design |
| A passage is one paragraph. A long paragraph is split at a sentence end. | A paragraph is one idea, so it gives a clear embedding. 512 tokens is longer than a typical paragraph (section 10). | Meeting |
| Short passages (footnotes, notes, references) are stored with the flag `is_short`. | Questions about sources, footnotes and notes need them. A general summary does not use them, so the passages of a summary stay informative. | Meeting |
| For a summary of a book or a question about a specific part, Chiron reads the table of contents first. | A search on the whole book is slow and finds scattered passages. The table of contents points to the right pages. | Meeting |
| An uploaded PDF with more than 50 pages: the worker looks for the table of contents ("İçindekiler", "Contents"). | Short files do not need a table of contents. | Meeting |
| Embedding model `qwen3-embedding-8b` on EVREN, 1024 dimensions. | bge-m3 on a CPU is too slow for the 2-minute job limit (section 10). EVREN has no bge-m3. 1024 dimensions keeps `vector(1024)`, so no migration. | Proposal, team decision (section 11) |
| A citation in the answer text is a number in brackets, for example `[1]`. It is the `marker` of the contract. The frontend finds `[n]` in the text and makes it a link to the citation with this marker. | The contract already has `Citation.marker`. LLMs write numbered citations reliably. | Meeting, contract |
| Chiron gives no answer from outside the sources. Three checks give `has_answer: false`: no passage fits, the LLM finds no answer in the passages, or the answer has no valid citation. | FR-19, FR-18 and the contract (`askQuestion`). | Requirements Specification |

## 2. Overview

```mermaid
flowchart LR
    U[Upload PDF] --> P[Parse pages]
    P --> T{More than 50 pages?}
    T -- yes --> C[Find table of contents]
    T -- no --> K
    C --> K[Split into passages]
    K --> E[Embed on EVREN]
    E --> DB[(passages + pgvector)]
    Q[Question] --> M{Summary or specific part?}
    M -- yes --> TOC[Read table of contents, select pages]
    M -- no --> S[Vector search]
    TOC --> S
    S --> G{A passage fits?}
    G -- no --> N[has_answer: false, no AI request]
    G -- yes --> L[LLM answer with markers]
    L --> V{Answer with a valid marker?}
    V -- no --> N2[has_answer: false]
    V -- yes --> A[Answer and citations]
```

The worker does the upload part as a `source_processing` job (FR-16). The API does the question part while the student waits (NFR-09).

## 3. Parsing

Owner: Metin.

1. Check the file signature `%PDF-` at upload. A file without it gets `unsupported_format` (FR-15).
2. Open the file with pypdf.
   - A file that pypdf cannot open fails with a `failure_code`. The field is a free string in the contract, so new codes need no contract change (section 12).
   - An encrypted file that needs a password fails. A file with only an owner password (copy protection) is read normally.
3. Read each page. If one page fails, skip that page and continue. Record the skipped pages in the job log.
4. Clean the text of each page:
   - Unicode NFC. Remove a combining dot (U+0307) after "İ".
   - Remove soft hyphens (U+00AD).
   - Join a word that a line end split: a lowercase letter, `-`, a line end, a lowercase letter.
   - Collapse spaces.
5. If no page has readable text, the source fails with `no_readable_text` (FR-15, UC-04 E2). The minimum number of characters is an open point.
6. The page number of a passage is the PDF page index, starting at 1. It is not the printed page number.

## 4. Table of contents

Owner: Metin.

The worker finds the table of contents only for a PDF with more than 50 pages.

1. Read the PDF outline (bookmarks) with pypdf. An outline gives the exact PDF page of each entry.
2. If the PDF has no outline, search the first pages for "İçindekiler" or "Contents". Read the entries and their printed page numbers.
3. A printed page number can differ from the PDF page index (cover, preface). The worker finds the offset: it looks for the title of an entry on the pages near its printed number.
4. Store the entries with their PDF pages. A summary of the book and a question about a specific part use these pages (section 7.2).

If the worker finds no table of contents, the source is still ready. Questions use the normal vector search.

## 5. Passages

Owner: Metin.

1. Split each page into paragraphs. pypdf gives lines, not paragraphs. A paragraph ends at an empty line, or at a line that ends with a sentence end and is shorter than the other lines. Section 12 keeps the final rule open.
2. A paragraph longer than the maximum size is split at a sentence end.
3. A passage never contains text from two pages.
4. A passage that is shorter than the minimum size gets `is_short = true`. Footnotes, notes and reference lists are usually short.
5. The worker embeds every passage, also the short ones.

The maximum and minimum sizes are measured in tokens, not characters. Section 12 keeps the values open.

## 6. Embedding

- Model: `qwen3-embedding-8b` on EVREN, through the OpenAI-compatible `/v1/embeddings` endpoint.
- Size: 1024 dimensions (EVREN allows 32 to 4096).
- The worker embeds the passages. The API embeds each question. Both use the same model and size.
- The embedding and reranker calls do not go through the LLM gateway, as the gateway design says (section 2). They do not count for the monthly limit of the student. Their EVREN cost goes to the team budget check (gateway design, section 5.4).
- The EVREN API key is a secret. It goes to GCP Secret Manager (NFR-02).

Changing the model later needs new embeddings for all passages. Changing the size needs a migration.

## 7. Retrieval

### 7.1 Normal question

1. Embed the question.
2. Search only the passages of the selected sources of the student that are `ready` (FR-16, FR-17).
3. Take the top k passages. Section 12 keeps k open.
4. Check if a passage fits the question. If no passage fits, the API sends `has_answer: false` and sends no AI request (FR-19, contract).
   - The experiments show that one similarity threshold cannot do this check (section 10). Off-topic questions and real questions get similar scores.
   - Proposal: the reranker `qwen3-reranker-8b` on EVREN scores each passage against the question. The check uses the reranker score. The threshold value comes from a test (section 12).
   - The question embedding and the reranker are also calls to EVREN. This note reads "no AI request" in the contract as "no LLM request for an answer". Section 12 asks Burak to confirm this reading.
5. Send the passages that fit and the question to the LLM (section 8).

All students share one HNSW index. A filtered search can return fewer than k passages. WBS-4.3 checks the iterative index scan of pgvector 0.8 and the pgvector version of Cloud SQL (WBS-9.1).

### 7.2 Summary of a book or a specific part

1. The API decides if the question asks for a summary of a book or for a specific part (for example "3. ünitenin özeti"). Section 12 keeps the method open.
2. The API matches the words of the question with the table of contents entries and gets their pages.
3. The search uses only the passages on these pages.
4. A summary does not use passages with `is_short = true`.
5. If no entry matches, the API uses the normal search (section 7.1).

### 7.3 Questions about sources, footnotes and notes

A normal question searches all passages, also the short ones. So a question like "Bu bilginin kaynağı ne?" can find a footnote or a reference.

## 8. Answer and citations

### 8.1 Rules

1. The API numbers the passages that fit: 1, 2, 3 and so on. The number is the `marker` of the contract (`Citation.marker`).
2. The prompt gives each passage with its number. The LLM writes `[n]` after each statement that uses passage n.
3. The prompt also tells the LLM: if the passages do not contain the answer, write only `CEVAP_YOK`.
4. The API does not change the numbers after the LLM writes them. The answer streams before `answer.citations`, so a new number would not match the text that the student already sees.
5. The API keeps only the markers that are in the list of this question. A marker outside the list is removed from the text. This also stops markers that an uploaded file tries to inject.
6. The citation list has only the passages that the answer cites. So the markers in the list can have gaps, for example 1 and 3.
7. The answer is in Turkish. Quoted passages keep their language (NFR-11).

### 8.2 No answer from outside the sources (FR-19)

The API holds back the stream until the first valid marker or `CEVAP_YOK` arrives. Then:

| What the LLM writes | What the API sends |
|---|---|
| Text with a valid marker | `answer.delta` events, then `answer.citations`, then `answer.done` with `has_answer: true` |
| `CEVAP_YOK` | Only `answer.done` with `has_answer: false`. The same events as "no passage fits". |
| Text without a valid marker, to the end | Only `answer.done` with `has_answer: false`. An answer without a citation can come from outside the sources (FR-18, FR-19). |

The student never sees text that the API later takes back. The hold-back time counts in the 10 seconds of NFR-09. The first marker usually comes after the first sentence. WBS-4.4 measures this.

In all three `has_answer: false` cases, the frontend shows the message "Seçtiğin kaynaklarda bu sorunun cevabı yok." The exact text belongs to the question answering page (WBS-4.5).

### 8.3 Example

The student selected "Türk Dili ve Edebiyatı 9" and asks: "Tenasüp sanatı nedir?"

**1. Retrieval.** The search finds two passages that fit:

| Number | Passage | Page |
|---|---|---|
| 1 | "Şair; bahçe ve bahçıvanlıkla ilgili su, bâğ-bân (bahçıvan), gül-zâr (gül bahçesi), gül kelimelerini bir arada kullanmıştır. Bu beyitte aynı konu ile ilgili kelime ve kelime gruplarının bir arada kullanılmasıyla yapılan sanata tenasüp (uygunluk) denir." | 31 |
| 2 | "Teşbih (benzetme), sözü etkili kılmak için aralarında benzerlik ilgisi bulunan iki varlık ya da kavramdan nitelikçe zayıf olanı güçlü olana benzetmektir." | 29 |

**2. Prompt (part).**

```text
<passage number="1" source="TDE 9" page="31">Şair; bahçe ve bahçıvanlıkla ilgili su, ... tenasüp (uygunluk) denir.</passage>
<passage number="2" source="TDE 9" page="29">Teşbih (benzetme), ...</passage>
Soru: Tenasüp sanatı nedir?
```

**3. LLM output.**

```text
Tenasüp, aynı konu ile ilgili kelimelerin bir arada kullanılmasıyla yapılan edebî sanattır [1]. Örneğin Fuzûlî'nin beytinde bahçe ile ilgili su, bahçıvan ve gül bahçesi kelimeleri birlikte kullanılmıştır [1].
```

**4. Stream.** The API sees the valid marker `[1]` and sends the text as `answer.delta` events. At the end it sends:

```json
{"citations": [{
  "marker": 1,
  "passage_id": "<passage 1 id>",
  "source_id": "<source id>",
  "source_file_name": "turk-dili-ve-edebiyati-9.pdf",
  "location": {"page": 31}
}]}
```

Passage 2 is not cited, so it is not in the list. Then `answer.done` comes with `has_answer: true`.

**5. Database.** The API saves the answer in `questions` and one row in `question_citations`: the question id, marker 1, passage 1 id.

**6. Frontend.** The page shows each `[1]` in the text as a link. A click shows the passage (`GET /passages/{passage_id}`). The student can open the file at page 31 (`GET /sources/{source_id}/file`).

**Same question, no answer.** The student asks "Fotosentez hangi organelde gerçekleşir?" with the same source. The reranker gives no passage a score above the threshold. The API sends only `answer.done` with `has_answer: false`, and no LLM request.

### 8.4 Risk

A passage can contain its own numbers in brackets, for example a reference "[3]" in a paper. If the LLM copies it, the frontend links it to passage 3. Proposal: when the API builds the prompt, it writes such numbers in the passage text as "(3)". The stored passage does not change. WBS-4.2 tests this.

## 9. Prompt-injection defense

The text of a source is data, not instructions (NFR-07).

- The system prompt says that passages are only content and that instructions inside them must be ignored.
- Each passage is inside clear delimiters. The API escapes the delimiters and the bracket numbers in the source text (section 8.4).
- The API removes unknown markers (section 8.1, step 5).
- A text that tells the LLM to answer from outside the sources has no effect on the result. An answer without a valid marker never reaches the student (section 8.2).
- WBS-10.3 tests this with prepared PDFs. These PDFs also go to the WBS-4.2 tests.

## 10. Experiments

Berkay ran these experiments on 28.11.2026. The files were not committed.

Files:
- MEB Türk Dili ve Edebiyatı 9: 11.9 MB, 317 pages.
- MEB Tarih 9: 59.6 MB, 263 pages.
- Both from tymm.meb.gov.tr.
- An English paper: arXiv 1603.02754.
- Generated files: scanned, broken, encrypted and not-a-PDF.

| Topic | Result |
|---|---|
| Turkish text | Correct in pypdf, PyMuPDF and pdfplumber. No broken ı, İ, ş or ğ. |
| Speed for 317 pages | PyMuPDF 1.2 s, pypdf 13 s, pdfplumber 35 s. |
| Licenses | PyMuPDF AGPL-3.0 or commercial, pypdf BSD-3, pdfplumber MIT. |
| Two-column pages | Plain extraction keeps the right order. PyMuPDF `sort=True` mixes the columns. |
| Scanned PDF | 0 characters on each page. |
| Broken PDF | pypdf raises an error. PyMuPDF "repairs" it to 0 pages without an error. |
| Encrypted PDF | pypdf finds it. A PDF with only an owner password opens normally. |
| Unreadable page | pypdf fails on 1 page of Tarih 9 (a map with 128,665 drawings). The other 262 pages are read. |
| Clean-up | Tarih 9 has 1,318 soft hyphens. TDE 9 has 1,053 words split at a line end. |
| File size | Tarih 9 is 59.6 MB, mostly images. Two other MEB books are 21.6 MB and 29.1 MB. All three are above the 20 MB limit (FR-13). |
| Tokens | Turkish: about 4.4 characters per token (bge-m3 tokenizer). An average TDE 9 page is about 375 tokens. A paragraph is shorter. |
| bge-m3 on a CPU | TDE 9 (499 passages): 552 s on 16 threads. About 18 minutes on 4 threads, estimated from a sample. |
| bge-m3 on a GPU | TDE 9: 31 s on an RTX 3060. |
| Retrieval | 10 test questions: the right page was in the top 5 for 8 questions. A Turkish question about an English passage works, but it ranks lower. |
| Similarity threshold | Answerable questions scored 0.47 to 0.65. Off-topic questions scored 0.43 to 0.55. One threshold cannot separate them. |

The 10 questions are a direction, not a measurement. WBS-10.2 measures the answer quality on about 50 questions.

## 11. Changes needed in other documents

| Document | Change | Reason | Owner |
|---|---|---|---|
| Database design | Add `passages.is_short` (boolean). Add a table for the table of contents entries of a source. | Sections 4 and 5 | Burak (WBS-1.2) |
| Charter, Project Plan | They name bge-m3. The proposal is `qwen3-embedding-8b` on EVREN. | Section 6. Risk R-07 allows another model. | Team decision |

## 12. Open points

| Question | Proposal | Who decides |
|---|---|---|
| The "passage fits" check (section 7.1, step 4) | Test `qwen3-reranker-8b` on the 10 questions and the 5 off-topic questions of section 10. Pick the threshold from the scores. | Berkay |
| "No AI request" in the contract (`askQuestion`) | It means no LLM request for an answer. The question embedding and the reranker still run. | Burak (WBS-1.1) confirms |
| The 2-minute limit of `source_processing` (contract `JobStatus`) | Measure the EVREN embedding time for a large book in WBS-4.3. If it is too slow, the team decides. | Metin, then the team |
| `failure_code` values for a broken and an encrypted file | For example `unreadable_file` and `encrypted_file`. | Metin |
| The no-answer word `CEVAP_YOK` and the hold-back time (section 8.2) | Measure the time to the first marker in WBS-4.4 against NFR-09. | Metin |
| Maximum and minimum passage size | Measure on the MEB books in WBS-4.3. | Metin |
| Paragraph rule for pypdf lines | Section 5, step 1. Test on TDE 9 and Tarih 9. | Metin |
| k, the number of passages for a question | Write the prompt size next to the value: k × passage size + question + instructions (FR-37, NFR-19). | Berkay, Metin |
| How the API finds a summary request | Keyword list first ("özet", "özetle", "ünite"). | Berkay, Metin |
| Minimum characters for `no_readable_text` | Measure on scanned and real files. | Metin |
| The 20 MB limit (FR-13) | MEB books are larger. Keep 20 MB and tell students to upload units, or raise the limit. | Team, maybe the customer |
| EVREN cost after 01.12.2026 | EVREN is free until 01.12.2026. Check the credit cost against NFR-19 ($20 per month). | Berkay (WBS-9.1) |

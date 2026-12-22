# Processing and Retrieval Design (WBS-4.1)

| Field | Details |
|---|---|
| WBS activity | WBS-4.1 Processing and retrieval design (task T-04, issue #24) |
| Owners | Berkay Türk, Metin Furkan Amarat |
| Status | Draft, 06.12.2026 |

This note describes how Chiron turns an uploaded source (PDF, DOCX or PPTX) into passages, and how it finds passages and cites them in an answer.
WBS-4.3 (upload and embedding) and WBS-4.4 (cited question answering) build this design. WBS-4.2 tests it.

Sources: Requirements Specification v1.0, Project Plan v1.1, the [architecture note](architecture.md), the [database design](database.md), the [API contract](../../contracts/openapi.yaml), the meeting of Berkay and Metin, and the experiments in section 10.

The citation and no-answer flow uses the API contract without changes. Some decisions change other documents: the embedding model of the Charter and the Project Plan, the source size limit of the Requirements Specification and the contract, and the database design. The team made these decisions on 06.12.2026. Section 11 lists the changes. They must be done before WBS-4.3 and WBS-4.4 start.

## 1. Decisions

| Decision | Reason | Who |
|---|---|---|
| pypdf reads the PDF files. | Correct Turkish text, clear errors for broken and encrypted files, BSD license. PyMuPDF is faster but AGPL. Section 10. | Experiment, Metin agreed |
| A passage never crosses a page. | `passages` has one `page` for each row. A citation opens that page (FR-18). | Database design |
| python-docx reads DOCX files. python-pptx reads PPTX files. A DOCX passage never crosses a heading. A PPTX passage never crosses a slide. | FR-14 asks for DOCX and PPTX. FR-18 cites the heading of a DOCX and the slide of a PPTX. `passages` has `heading` and `slide`. Both libraries have the MIT license. Section 3. | Proposal, review of Burak |
| A passage is one paragraph. A long paragraph is split at a sentence end. | A paragraph is one idea, so it gives a clear embedding. 512 tokens is longer than a typical paragraph (section 10). | Meeting |
| Short passages (footnotes, notes, references) are stored with the flag `is_short`. | Questions about sources, footnotes and notes need them. A general summary does not use them, so the passages of a summary stay informative. | Meeting |
| The table of contents of a PDF is used in two flows: a question about a specific part (`askQuestion`) and the summary PDF job (`createSummary`, FR-21). | A search on the whole book is slow and finds scattered passages. The table of contents points to the right pages and gives the order of the units. Section 7.2. | Meeting, review of Burak |
| An uploaded PDF with more than 50 pages: the worker looks for the table of contents ("İçindekiler", "Contents"). | Short files do not need a table of contents. | Meeting |
| Embedding model `qwen3-embedding-8b` on EVREN, 1024 dimensions. | bge-m3 on a CPU is too slow for the 2-minute job limit (section 10). EVREN has no bge-m3. 1024 dimensions keeps `vector(1024)`, so no migration. | Team decision, 06.12.2026 (section 11) |
| A citation in the answer text is a number in brackets, for example `[1]`. It is the `marker` of the contract. The frontend finds `[n]` in the text and makes it a link to the citation with this marker. | The contract already has `Citation.marker`. LLMs write numbered citations reliably. | Meeting, contract |
| Chiron gives no answer from outside the sources. Three checks give `has_answer: false`: no passage fits, the LLM finds no answer in the passages, or the answer has no valid citation. | FR-19, FR-18 and the contract (`askQuestion`). | Requirements Specification |
| "No AI request" in the contract means "no LLM request". The question embedding and the reranker still run. | The "passage fits" check needs them (section 7.1). | Decision of Burak (WBS-1.1), 06.12.2026 |
| The size limit of a source is 32 MB, defined as 32,000,000 bytes. A student splits a larger file. | The MEB books are larger than 20 MB (section 10). 32,000,000 bytes stays under the Cloud Run request limit of 32 MiB. The decimal definition removes the difference between FR-13 (20 MB) and the contract and code (20 MiB). | Team decision, 06.12.2026 (section 11) |

## 2. Overview

```mermaid
flowchart LR
    U[Upload PDF, DOCX or PPTX] --> P[Parse]
    P --> T{PDF with more than 50 pages?}
    T -- yes --> C[Find table of contents]
    T -- no --> K
    C --> K[Split into passages]
    K --> E[Embed on EVREN]
    E --> DB[(passages + pgvector)]
    Q[Question] --> M{Question about a specific part?}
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

At upload, the API checks the file extension and the file signature. Chiron accepts only the extensions `.pdf`, `.docx` and `.pptx` (decision of Metin, 19.12.2026). It does not accept `.zip` files. A file with another extension, or a file that does not match its extension, gets `unsupported_format` (FR-15). The size limit is 32 MB (32,000,000 bytes) for each file, and 20 sources for each course. A larger file gets `file_too_large` (FR-15). The limits are the same for all formats (FR-14). The 32 MB limit is a team decision of 06.12.2026; section 11 lists the changes in FR-13, the contract and the database.

### 3.1 PDF

1. The file starts with `%PDF-`.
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
6. Send the formula pages and the skipped pages to EVREN `dots-ocr` ([OCR design](ocr.md), #188). The plain text of the OCR answer replaces the pypdf text of the page. A skipped page that OCR reads goes back to its place in the order of the pages. If OCR fails or the time is short, the page keeps its pypdf text. The table of contents uses the pypdf text (section 4). **Change of 21.12.2026** (Metin).
7. The page number of a passage is the PDF page index, starting at 1. It is not the printed page number.

### 3.2 DOCX (FR-14)

1. The file has the extension `.docx` and the Word document part `word/document.xml`. The DOCX format is a ZIP container (`PK`) inside, but Chiron does not accept `.zip` files. An old `.doc` file or an encrypted DOCX does not match and gets `unsupported_format`. `[Content_Types].xml` must give the type of a Word document, so a macro-enabled `.docm` file or a template also gets `unsupported_format` (#168).
2. Open the file with python-docx. A file that python-docx cannot open fails with a `failure_code` (section 12).
3. Read the paragraphs and the tables of the body in their order. Read a table row by row.
4. A paragraph is a heading if its style is a built-in heading style (Heading 1 to Heading 9) or if it has an outline level. Turkish Word files show these styles as "Başlık 1" and so on. Section 12 keeps a test on Turkish files open.
5. The `heading` of a passage is the text of the nearest heading above it (contract `Location.heading`). Text before the first heading gets the document title. If the document has no title, it gets the file name (section 12).
6. Clean the text with the same steps as a PDF (section 3.1, step 4).
7. If the file has no readable text, the source fails with `no_readable_text`.

### 3.3 PPTX (FR-14)

1. The file has the extension `.pptx` and the presentation part `ppt/presentation.xml`. The PPTX format is a ZIP container (`PK`) inside, but Chiron does not accept `.zip` files. An old `.ppt` file or an encrypted PPTX does not match and gets `unsupported_format`. `[Content_Types].xml` must give the type of a presentation, so a macro-enabled `.pptm` file or a template also gets `unsupported_format` (#168).
2. Open the file with python-pptx. A file that python-pptx cannot open fails with a `failure_code` (section 12).
3. Read the text of each slide: the title first, then the other text shapes, tables and groups from top to bottom and from left to right.
4. The `slide` of a passage is the slide number, starting at 1 (contract `Location.slide`).
5. Speaker notes are not read. Section 12 keeps this open.
6. Clean the text with the same steps as a PDF (section 3.1, step 4).
7. If no slide has readable text, the source fails with `no_readable_text`. A presentation of only pictures is like a scanned PDF.

## 4. Table of contents

Owner: Metin.

The worker finds the table of contents only for a PDF with more than 50 pages. A DOCX or a PPTX has no table of contents rows: `source_toc_entries.page` needs a PDF page, and the headings or slides already give the structure.

1. Read the PDF outline (bookmarks) with pypdf. An outline gives the exact PDF page of each entry.
2. If the PDF has no outline, search the first pages for "İçindekiler" or "Contents". Read the entries and their printed page numbers.
3. A printed page number can differ from the PDF page index (cover, preface). The worker finds the offset: it looks for the title of an entry on the pages near its printed number.
4. Store the entries with their PDF pages in `source_toc_entries`, in their order (`position`) and with their `level` (1 = unit, 2 = section). A question about a specific part and the summary PDF job use these pages (section 7.2).
5. An entry stores only its first page. Its last page is the page before the next entry with the same or a higher level (the same or a smaller `level` number). An entry with no later entry of the same or a higher level ends at the last page of the PDF. If the next entry starts on the same page, the range is that one page.

If the worker finds no table of contents, the source is still ready. Questions use the normal vector search.

## 5. Passages

Owner: Metin.

1. Split each page into paragraphs. pypdf gives lines, not paragraphs. A paragraph ends at an empty line, or at a line that ends with a sentence end and is shorter than the other lines. Section 12 keeps the final rule open.
2. A paragraph longer than the maximum size is split at a sentence end.
3. A passage never contains text from two pages. In a DOCX, a passage never contains text under two headings. In a PPTX, a passage never contains text from two slides.
4. A passage that is shorter than the minimum size gets `is_short = true`. Footnotes, notes and reference lists are usually short.
5. The worker embeds every passage that has a letter, also the short ones. A passage without a letter (for example "2." or "45") is not stored. **Change of 14.12.2026** (Metin, [sources design](sources.md), section 3): the first version embedded every passage.

The maximum and minimum sizes are measured in tokens. **Change of 14.12.2026** (Metin, [sources design](sources.md), section 3): the tokens are the number of characters divided by 2.7, not the count of a tokenizer. The measured value for `qwen3-embedding-8b` is 2.79 characters per token (section 10). The values are 512 tokens at most and 20 tokens for `is_short`.

## 6. Embedding

- Model: `qwen3-embedding-8b` on EVREN, through the OpenAI-compatible `/v1/embeddings` endpoint.
- Size: 1024 dimensions (EVREN allows 32 to 4096).
- The worker embeds the passages. The API embeds each question. Both use the same model and size.
- The API puts an instruction before the question: `Instruct: Given a web search query, retrieve relevant passages that answer the query`, a new line, then `Query:` and the question. The Qwen3 embedding models expect this format. The passages have no instruction. Measured on TDE 9 (18.12.2026, 20 questions, exact search): the right page is in the top 8 for 20 questions with the instruction, and for 17 without it.
- The embedding and reranker calls do not go through the LLM gateway, as the gateway design says (section 2). They do not count for the monthly limit of the student.
- The EVREN cost of the embedding and the reranker is not part of the gateway budget check (gateway design, section 5.4 is for a paid external fallback). Berkay checks this cost against NFR-19 ($20 per month) in WBS-9.1, together with the EVREN cost of the LLM (section 12).
- EVREN keys: in development, each member uses their own EVREN key. In production, Chiron uses the EVREN key of Burak. If necessary, the team changes to another provider. Decision of 06.12.2026.
- The EVREN API key is a secret. It goes to GCP Secret Manager (NFR-02).

Changing the model later needs new embeddings for all passages. Changing the size needs a migration.

## 7. Retrieval

### 7.1 Normal question

1. Embed the question.
2. Search only the passages of the selected sources of the student that are `ready` (FR-16, FR-17).
3. Take the top k passages. k is 8 (`RAG_TOP_K`, section 12).
4. Check if a passage fits the question. If no passage fits, the API sends `has_answer: false` and sends no AI request (FR-19, contract).
   - The experiments show that one similarity threshold cannot do this check (section 10). Off-topic questions and real questions get similar scores.
   - Proposal: the reranker `qwen3-reranker-8b` on EVREN scores each passage against the question. The check uses the reranker score. The threshold value comes from a test (section 12).
   - The question embedding and the reranker are also calls to EVREN. "No AI request" in the contract means "no LLM request" (decision of Burak, WBS-1.1, 06.12.2026). The question embedding and the reranker still run. They do not count for the monthly limit of the student.
   - Under this reading, the embedding and reranker calls are not "AI requests" that FR-35 records for each student. FR-35 records the LLM requests.
5. Send the passages that fit and the question to the LLM (section 8).

A follow-up question in a conversation also uses the earlier turns. The [conversations design](conversations.md) describes its search text and its prompt.

The search sets `hnsw.ef_search = 100`. With the default of 40, the index did not return the right page for 1 of 20 questions in 3 of 4 index builds (TDE 9, 18.12.2026). With 100, it returned the right page for all 20 questions in all 4 builds.

All students share one HNSW index. A filtered search can return fewer than k passages. WBS-4.3 checks the iterative index scan of pgvector 0.8 and the pgvector version of Cloud SQL (WBS-9.1).

### 7.2 Specific part and summary (table of contents)

Two flows use the table of contents of a PDF (section 4). A DOCX uses its headings in the same way (step 2). A source without table of contents rows or headings (a short PDF or a PPTX) uses the normal steps of each flow.

**Question about a specific part (`askQuestion`).** For example "3. ünitede neler anlatılıyor?" or "3. ünitenin özeti".

1. The API decides if the question asks about a specific part. Section 12 keeps the method open.
2. The API matches the words of the question with the table of contents entries. It gets the page range of each matching entry (section 4, step 5). For a DOCX, the API matches the words of the question with `passages.heading` instead.
3. The search uses only the passages on these pages, or the passages under the matching headings of a DOCX.
4. The search does not use passages with `is_short = true`.
5. If no entry matches, the API uses the normal search (section 7.1).
6. The answer follows the normal rules: the "passage fits" check, markers and `has_answer` (sections 7.1 and 8).

**Summary PDF job (`createSummary`, FR-21).** The request has only the selected sources (`SourceSelection`), so the job summarizes the whole selected sources.

1. The job does not use passages with `is_short = true`.
2. For a source with table of contents rows, the job groups the passages by the level 1 entries (units) and keeps their order. Each group is the page range of one entry (section 4, step 5).
3. For a source without table of contents rows, the job keeps the order of the passages in the file.
4. The prompts, the LaTeX template and the size of the summary belong to WBS-5.1.

### 7.3 Questions about sources, footnotes and notes

A normal question searches all passages, also the short ones. So a question like "Bu bilginin kaynağı ne?" can find a footnote or a reference.

## 8. Answer and citations

### 8.1 Rules

1. The API numbers the passages that fit: 1, 2, 3 and so on. The number is the `marker` of the contract (`Citation.marker`).
2. The prompt gives each passage with its number. The LLM writes `[n]` after each statement that uses passage n.
3. The prompt also tells the LLM: if the passages do not contain the answer, write only `CEVAP_YOK`.
4. The API does not change the numbers after the LLM writes them. The answer streams before `answer.citations`, so a new number would not match the text that the student already sees.
5. The API keeps only the markers that are in the list of this question. A marker outside the list is removed from the text. This also stops markers that an uploaded file tries to inject. A marker can come in two parts of the LLM stream (`[1` and `2]`). The API (WBS-4.4) keeps the text from a `[` until the marker is complete. Then it checks the marker and sends the text in `answer.delta`.
6. The citation list has only the passages that the answer cites. So the markers in the list can have gaps, for example 1 and 3.
7. The answer is in Turkish. Quoted passages keep their language (NFR-11).

### 8.2 No answer from outside the sources (FR-19)

The API holds back the stream until the first valid marker or `CEVAP_YOK` arrives. Then:

| What the LLM writes | What the API sends |
|---|---|
| Text with a valid marker | `answer.delta` events, then `answer.citations`, then `answer.done` with `has_answer: true` |
| `CEVAP_YOK` | Only `answer.done` with `has_answer: false`. The same events as "no passage fits". |
| Text without a valid marker, to the end | Only `answer.done` with `has_answer: false`. An answer without a citation can come from outside the sources (FR-18, FR-19). |
| Text with a valid marker, then `CEVAP_YOK` | The same as text with a valid marker, without the word `CEVAP_YOK`. The student already sees the text, so the API does not take it back. |

The student never sees text that the API later takes back. The hold-back time counts in the 20 seconds of NFR-09. The first marker usually comes after the first sentence. The team keeps this rule (#158).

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
- The earlier turns of a conversation have the same protection ([conversations design](conversations.md), section 5).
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
| File size | Tarih 9 is 59.6 MB, mostly images. Two other MEB books are 21.6 MB and 29.1 MB. All three are above the old 20 MB limit. The two smaller books are under the new 32 MB limit. A student splits Tarih 9. |
| Tokens | Turkish: about 4.4 characters per token (bge-m3 tokenizer). An average TDE 9 page is about 375 tokens. A paragraph is shorter. With `qwen3-embedding-8b` on EVREN: 2.79 characters per token (Metin, 14.12.2026, [sources design](sources.md), section 9). |
| bge-m3 on a CPU | TDE 9 (499 passages): 552 s on 16 threads. About 18 minutes on 4 threads, estimated from a sample. |
| bge-m3 on a GPU | TDE 9: 31 s on an RTX 3060. |
| Retrieval | 10 test questions: the right page was in the top 5 for 8 questions. A Turkish question about an English passage works, but it ranks lower. |
| Similarity threshold | Answerable questions scored 0.47 to 0.65. Off-topic questions scored 0.43 to 0.55. One threshold cannot separate them. |

The 10 questions are a direction, not a measurement. WBS-10.2 measures the answer quality on about 50 questions.

How to repeat the experiments:

1. Download the two MEB books from tymm.meb.gov.tr and the paper arXiv 1603.02754 as PDF.
2. Create the special files: a scanned PDF (pages of images only), a broken PDF (a real PDF cut in half), an encrypted PDF (a user password), a PDF with only an owner password, and a text file renamed to `.pdf`.
3. Parsing: read every page of each file with pypdf, PyMuPDF and pdfplumber. Measure the time for the whole file. Count the characters of each page and look for broken Turkish letters. Read each special file and record the error.
4. Clean-up: apply the steps of section 3.1, step 4. Count the soft hyphens and the words split at a line end.
5. Passages for the embedding test: page-bounded passages, split at sentence ends, at most 1,500 characters. Pages under 200 characters are skipped. This is simpler than the paragraph rule of section 5.
6. Embedding: `BAAI/bge-m3` with sentence-transformers, `max_seq_length = 512`, normalized vectors, batch size 16. Measure on a CPU with 16 and 4 threads and on a GPU (CUDA).
7. Retrieval: search the passages of the three files together with cosine similarity. Questions with their expected pages:
   - "Tenasüp sanatı nedir?" (TDE 9, page 31)
   - "Bilinen bir gerçeği bilmiyormuş gibi davranmaya ne denir?" (TDE 9, page 31)
   - "Teşbihin temel ögeleri nelerdir?" (TDE 9, page 29)
   - "İlk ay takvimini kim hazırlamıştır?" (Tarih 9, page 28)
   - "Herodot Mısır için ne söylemiştir?" (Tarih 9, page 88)
   - "Batı Roma ne zaman yıkıldı?" (Tarih 9, page 91)
   - "Medine Müdafaası'nda kim önemli bir şöhrete ulaşmıştır?" (Tarih 9, page 41 or 256)
   - "XGBoost'ta shrinkage yöntemi ne işe yarar?" (paper, page 3)
   - "XGBoost eksik değerleri nasıl ele alır?" (paper, page 5)
   - "Ağırlıklı quantile sketch ne için kullanılır?" (paper, page 4 or 7)
8. Off-topic questions (no answer in the files): "Fotosentez hangi organelde gerçekleşir?", "Bir üçgenin iç açıları toplamı kaçtır?", "Türkiye'nin en yüksek dağı hangisidir?", "Python'da liste nasıl sıralanır?", "Mitoz bölünmenin evreleri nelerdir?". Record the best score of each question.

Limits: one run on one computer, 10 questions, and the bge-m3 model, not the proposed `qwen3-embedding-8b`. The reranker test (section 12) uses the same questions.

## 11. Changes needed in other documents

| Document | Change | Reason | Owner |
|---|---|---|---|
| Database design | Add `passages.is_short` (boolean). Add a table for the table of contents entries of a source. | Sections 4 and 5 | Burak (WBS-1.2), PR #113 (`source_toc_entries`) |
| Charter, Project Plan | Change bge-m3 to `qwen3-embedding-8b` on EVREN. | Section 6. Team decision, 06.12.2026. Risk R-07 allows another model. | Burak (project manager, WBS-11.1, WBS-11.8) |
| Database design | `database.md` says "`vector(1024)` is the size of bge-m3" (open points table) and "`size_bytes` up to 20 MB" (`sources`). Change them to `qwen3-embedding-8b` and 32 MB. | Sections 3 and 6 | Burak (WBS-1.2) |
| Requirements Specification | FR-13 and FR-15: 32 MB (32,000,000 bytes) in place of 20 MB. | Section 3. Team decision, 06.12.2026. | Hasan, Faruk (WBS-11.2) |
| Contract | `uploadSource` description (line 340) and the `413` response (line 377): 32 MB. `Source.size_bytes`: `maximum: 32000000` in place of `20971520` (line 1537). | Section 3 | Burak (WBS-1.1) |
| Database code | `MAX_SOURCE_BYTES = 32_000_000` in `backend/app/db/models.py`. A new migration for the `size_limit` check constraint of `sources`. | Section 3 | Burak (WBS-1.2) |

## 12. Open points

| Question | Proposal | Who decides |
|---|---|---|
| The "passage fits" check (section 7.1, step 4) | Test `qwen3-reranker-8b` on the 10 questions and the 5 off-topic questions of section 10. Pick the threshold from the scores. Value for now: 0.1 (`RAG_RERANK_THRESHOLD`, Metin, 18.12.2026). Measured on TDE 9 with k = 8: the best passage has a score of 0.1 or more for 19 of 20 questions, and of 0.6 or more for only 6. The highest score of the 10 off-topic questions is 0.050. Open: check the value with all files of WBS-10.2. | Berkay |
| The 2-minute limit of `source_processing` (contract `JobStatus`) | **Closed, 14.12.2026.** The slowest file under 32 MB took 24.4 s with the embeddings ([sources design](sources.md), section 9). The limit stays. | Metin |
| `failure_code` values for a broken and an encrypted file | **Closed, 14.12.2026.** `unreadable_file`, `encrypted_file`, `no_readable_text`, `ai_unavailable`, `storage_unavailable` ([sources design](sources.md), section 3). | Metin |
| The no-answer word `CEVAP_YOK` and the hold-back time (section 8.2) | **Closed, 20.12.2026.** Measured on TDE 9 (18.12.2026): 18 of 19 answers started within 20 seconds. The hold-back rule stays, and NFR-09 is now 20 seconds for at least 90% of the cited answers (#158). | Team |
| Maximum and minimum passage size | **Closed, 14.12.2026.** 512 tokens at most, `is_short` under 20 tokens ([sources design](sources.md), section 3). | Metin |
| Paragraph rule for pypdf lines | **Closed, 14.12.2026.** An empty line, or a line that ends a sentence and is shorter than 0.8 × the median line of the page ([sources design](sources.md), section 3). | Metin |
| k, the number of passages for a question | Write the prompt size next to the value: k × passage size + question + instructions (FR-37, NFR-19). Value for now: 8 (`RAG_TOP_K`, Metin, 18.12.2026). The passages have at most 8 × 512 = 4,096 tokens. The question and the instructions come on top. | Berkay, Metin |
| How the API finds a question about a specific part (section 7.2) | Keyword list first ("özet", "özetle", "ünite"). | Berkay, Metin |
| DOCX headings in Turkish Word files (section 3.2) | Test the heading style and the outline level on DOCX files made with Turkish Word. | Metin |
| Text before the first heading of a DOCX (section 3.2) | The document title, then the file name. | Metin |
| PPTX speaker notes and short slides (section 3.3) | Do not read the notes at first. Check if most slides get `is_short`. If they do, a summary of the presentation has almost no passages. | Metin |
| `failure_code` values for a broken DOCX or PPTX | **Open again, 19.12.2026:** the team builds FR-14 (issue #168). Proposal: use `unreadable_file` and `no_readable_text`, the same as for a PDF. PR #170 builds this proposal. A DOCX or a PPTX gets `no_readable_text` if the whole file has fewer than 50 characters. | Metin |
| Unpacked size of a DOCX or PPTX (sections 3.2 and 3.3) | The content of a DOCX or PPTX is compressed. A file of 32 MB can unpack to many times its size, and the worker has 2 GiB of memory. Proposal: check the unpacked size before the worker opens the file. **Closed, 19.12.2026 (decision of Burak in PR #170):** at most 100,000,000 bytes unpacked, the sum of the sizes in the ZIP directory. A larger file gets `unsupported_format` at upload. | Metin |
| Number of files in a DOCX or PPTX (sections 3.2 and 3.3) | The archive of a DOCX or PPTX can have very many small files. Chiron does not limit their number. An archive with 300,000 empty files took 0.65 seconds to open (Burak, 22.12.2026) and used 168 MB of memory (Burak, review of #177). The API opens the archive in a thread (#208), so it still answers other requests, but more slowly. Some of these uploads at the same time can use most of the memory of the API and make logins wait. **Closed, 22.12.2026 (decision of Burak):** no limit in v1.0. This is a known risk. A later limit must check the number of files before the API opens the archive. | Burak |
| The summary job of a large source (section 7.2) | The summary job summarizes the whole selected sources. The 2-minute limit of `summary` jobs (contract `JobStatus`) and the monthly token limit of the student also apply. A book of 317 pages probably does not fit in either. | WBS-5.1 |
| Minimum characters for `no_readable_text` | **Closed, 14.12.2026.** The source fails if every page has fewer than 50 characters ([sources design](sources.md), section 3). | Metin |
| EVREN cost against NFR-19 ($20 per month) | The free period of EVREN ended on 01.12.2026. Decided: each member uses their own key in development, and Chiron uses the key of Burak in production (section 6). Open: check the LLM, embedding and reranker cost against $20 per month. If necessary, the team changes to another provider. | Berkay (WBS-9.1) |

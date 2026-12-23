# AI evaluation

| Field | Value |
|---|---|
| Activity | WBS-10.2; issues #87 and #88 |
| Owners | Berkay Türk (question set, script), Metin Furkan Amarat (run, results) |
| Requirements | NFR-20, NFR-21. Also information for FR-19 and NFR-09. |
| Date | Tuesday, 22 December 2026, 19:55 to 20:21 (`Europe/Istanbul`). Second run of the summaries: section 3.1. Third run: section 3.2. Fourth run: section 3.3. |
| Status | Reviewed. Metin read 10 answers (section 2.4). Burak approved the first two runs (#139), and Berkay approved the third run (#242). The fourth run is in section 3.3. |

## 1. Result

| Requirement | Limit | Result | Status |
|---|---|---|---|
| NFR-20: answers that cite a correct source passage | At least 80% | 47 of 50 (94.0%) | **Passed** |
| NFR-21: summaries that compile to PDF | At least 95% | 3 of 30 (10.0%). Second run: 7 of 30 (23.3%), section 3.1. Third run, with 90 seconds for a request: 7 of 30 (23.3%), section 3.2. Fourth run: 29 of 30 (96.7%), section 3.3 | **Not met reliably (passed in run 4, failed in runs 1 to 3)** |

- The first four questions failed on the first try and were correct on the second try (section 2.3). Without the second try, the result of NFR-20 is 43 of 50 (86.0%). This also passes.
- No summary failed in the PDF compile in the four runs. In the first run, 25 of the 27 failed summaries got no complete answer from EVREN in time. A clock error of the test computer stopped the other two (section 3).
- The application refused all 10 off-topic questions (FR-19).

### Conditions

| Item | Value |
|---|---|
| Script | `tests/evaluation/run_evaluation.py`, commit `b89e0b2` |
| Application | Production image (`infra/Dockerfile`) of commit `01588a3`. It does not have #230 and #234. The third run of the summaries used commit `e5ce61a` (section 3.2), and the fourth run used commit `9177388` (section 3.3). |
| Computer | A local computer, not the deployed system |
| Questions | `deepseek-v4.1-flash`, then `gemma-4-31b`. `deepseek-v4.1-flash` wrote all 49 answers. |
| Summaries | `gemma-4-31b`, then `deepseek-v4.1-flash` |
| Search | `RAG_TOP_K=8`, `RAG_RERANK_THRESHOLD=0.1`. All five files are selected for each question. |
| Load | Two questions or two summaries at the same time |
| Sources | Türk Dili ve Edebiyatı 9, Tarih 9 (three parts) and the XGBoost paper. The links are in `questions.yaml`. |

A question is correct when one citation or more points to an expected page of the expected file. An error and an answer without a citation are not correct. Only `ai_unavailable` gets one more try. A failed summary gets no second try.

## 2. Questions

### 2.1 Correct citations

| Group | Correct |
|---|---|
| Türk Dili ve Edebiyatı 9 | 19 of 20 |
| Tarih 9 | 20 of 20 |
| XGBoost paper | 8 of 10 |
| Questions in Turkish | 39 of 40 |
| Questions in English | 8 of 10 |

### 2.2 Answers that are not correct

| ID | What happened | Cause |
|---|---|---|
| T19 | No answer. The best passage has a reranker score of 0.080, under the threshold of 0.1. | Search: an English question about a Turkish book |
| X03 | The answer agrees with the expected answer. It cites pages 2 and 11, but the set expects page 4 or 7. | Citation: pages 2 and 11 are about the same topic, but they are not in the set. The set stays as it is, because a change after the run would change the score. |
| X08 | The answer cites page 6 and says that the value is not in the passages. The value is on page 7. The PDF reader loses the exponent there: 2^16 becomes "216". So a correct value was not possible from this text. The answer ends with the internal word `CEVAP_YOK`. | Search or model. We did not check which passages the model got. #234 removes the word. In this version, the answer still counts as an answer. |

### 2.3 Tries

Four questions (T01 to T04) got `ai_unavailable` on the first try. They were the first questions of the run. The log shows time-outs of both models, a failed connection to the reranker and an embedding request that was too late. All four were correct on the second try. No other question needed a second try.

### 2.4 Quality of the answers

A correct page does not show that the answer is correct. An AI agent compared the 47 answers with the expected answers. It found no wrong fact. Metin read 10 answers and compared them with the text of the sources: T13, T17, H04, H10, H19, H20, X02, X03, X06 and X08. Metin agrees with the result of each one.

These answers are correct but weak:

- H10 does not name the Hittites. It says only "two large states".
- T17 describes travel writing ("gezi yazısı") correctly, but it does not say that "seyahatname" is another word for it.
- H04 is a part of a sentence from the book, not a full answer.

X02 gives quotes in English to a question in Turkish, and X06, X07, X09 and X10 are in English. Metin accepts this: the source is in English, and a quote must stay as it is in the source (rule 4 of the question prompt).

### 2.5 Off-topic questions and the threshold

The highest reranker score of the 10 off-topic questions is 0.050 (O03). The lowest score of the 50 questions with an answer is 0.080 (T19), and the second lowest is 0.120 (T04). So the threshold of 0.1 refuses all off-topic questions and one question with an answer. A lower value, for example between 0.050 and 0.080, would let T19 pass. The difference is small and the set has only 10 off-topic questions. We did not change the value. Berkay decides ([RAG design](../design/rag.md), section 12).

### 2.6 Time of the first text (NFR-09)

The load test (WBS-10.3) checks NFR-09. These values are only information, because the API ran on a local computer.

| Value | Result |
|---|---|
| Median | 9.3 s |
| Slowest | 30.3 s (T12) |
| Within 20 seconds | 47 of 49 answers (95.9%) |

The time of the second try is used for T01 to T04. If their failed first try counts as late, 43 of 49 answers (87.8%) are in time. This is under the 90% of NFR-09.

An off-topic question makes no request to a chat model, but it takes 4.2 seconds (median). So the search takes about 4 seconds. The [gateway design](../design/gateway.md), section 4.2, plans at most 2 seconds for this step.

## 3. Summaries

The run started 30 summaries: five files, three styles, two times.

| Style | PDF | `timeout` | `ai_unavailable` |
|---|---|---|---|
| Quick review | 3 | 3 | 4 |
| Detailed | 0 | 4 | 6 |
| Exam preparation | 0 | 4 | 6 |
| **Total** | **3** | **11** | **16** |

The three PDFs took 88.1, 60.2 and 65.2 seconds. The limit of a job is 120 seconds (NFR-18).

**Failed requests to EVREN in the summary jobs**

| Model | Time-out (60 s) | `429` | `5xx` |
|---|---|---|---|
| `gemma-4-31b` | 15 | 13 | 2 |
| `deepseek-v4.1-flash` | 15 | 10 | 0 |

**Cause.** The models answered too slowly, so the first jobs ended with `timeout`. Later, EVREN refused most requests with `429`, and the jobs ended with `ai_unavailable`. After the end of the run, `GET /v1/quota` still counted 5 running requests of `deepseek-v4.1-flash`, with a limit of 2. The daily quota was not the reason (1.6 of 25 million tokens). So EVREN probably continues to count a request after Chiron stops waiting for it. A slow request then blocks the next requests. The [gateway design](../design/gateway.md), section 8.3, gives the same probable cause.

**Clock error.** The clock of Docker on the test computer jumped 58 seconds forward one time, at about 20:05. Two running jobs then reached their limit too early: `tde9-exam_prep` after 113.0 seconds and `tarih9-1-quick_review` after 73.3 seconds. The second one had a complete answer from `gemma-4-31b`. If both had compiled, the result would be 5 of 30 (16.7%), so NFR-21 fails in both cases.

**Compared with other measurements.** Both summaries of the trial at 19:47 on the same day compiled (43.8 and 59.5 seconds). So the result depends on the load of EVREN.

**The limit of 60 seconds.** A part of the cause is in Chiron. The gateway stops each job request after 60 seconds (`JOB_REQUEST_TIMEOUT`, [gateway design](../design/gateway.md), section 4.2). Burak measured both models without this limit:

| Style | `gemma-4-31b` | `deepseek-v4.1-flash` |
|---|---|---|
| Quick review | 46.9 s | Not complete after 200 s |
| Detailed | 79.7 s | Not complete after 200 s |
| Exam preparation | 83.2 s | Not complete after 200 s |

- **Conditions:** Tuesday, 22 December 2026, 23:11 to 23:21. One run with the summary prompt of `main`, `json_object` and no thinking mode.
- **Source:** the MEB book Kimya 9, PDF pages 21 to 35 (15 pages, 11,575 tokens). This book is not in the evaluation set.
- **Load:** one request at a time for each model, with the two models in parallel. The evaluation made two summaries at the same time, so the times are not directly comparable.
- **Limits:** the three answers of `gemma-4-31b` were valid JSON. Burak did not compile them to PDF. Burak stopped the requests to `deepseek-v4.1-flash` after 200 seconds, so 200 seconds is not an answer time.

So Chiron can stop `gemma-4-31b` before a long summary is complete. The job then goes to `deepseek-v4.1-flash`, which is slower or refuses the request with `429`. This agrees with the results: in the two runs, only 1 of 40 detailed and exam preparation summaries became a PDF, but 9 of 20 quick reviews did. The limit does not explain all failures. Some jobs ended after 10 to 16 seconds, probably because both models refused the request.

Burak increased the limit to 90 seconds in #239. Section 3.2 has the third run with this limit.

**Decision of the team.** A time-out of EVREN counts for NFR-21 (Burak, 22.12.2026). So the result of the first run stays "failed". No compile failed, but only 3 summaries came to the compile in this run. That is too few to show that the PDF step meets 95%.

### 3.1 Second run of the summaries

The second run started 30 new summaries on 22 December 2026, 22:01 to 22:20. It used the same image, sources, settings and load. It did not repeat the questions.

| Style | PDF | `timeout` | `ai_unavailable` |
|---|---|---|---|
| Quick review | 6 | 2 | 2 |
| Detailed | 0 | 5 | 5 |
| Exam preparation | 1 | 4 | 5 |
| **Total** | **7 (23.3%)** | **11** | **12** |

The seven PDFs took 26.0 to 62.9 seconds. EVREN had 30 time-outs and refused 19 requests with `429`. No PDF compile failed.

**NFR-21 failed in both runs.** Together, 10 of 60 summaries became PDFs (16.7%). No detailed summary was completed in 20 tries.

| Model | Answers | Input tokens | Output tokens |
|---|---|---|---|
| `gemma-4-31b` | 4 | 48,377 | 3,403 |
| `deepseek-v4.1-flash` | 3 | 43,111 | 5,125 |

### 3.2 Third run of the summaries, with 90 seconds for a request

The third run started 30 new summaries on Wednesday, 23 December 2026, 14:31 to 14:48. It did not repeat the questions.

| Item | Value |
|---|---|
| Application | Production image of `main`, commit `e5ce61a`. It has #239. |
| Limit of a job request | 90 seconds. We read the value from the image before the run. |
| Limit of a job | 120 seconds (NFR-18), not changed |
| Script, sources, settings and load | The same as in the first two runs |

| Style | PDF | `timeout` | `ai_unavailable` |
|---|---|---|---|
| Quick review | 5 | 0 | 5 |
| Detailed | 1 | 3 | 6 |
| Exam preparation | 1 | 4 | 5 |
| **Total** | **7 (23.3%)** | **7** | **16** |

**NFR-21 failed again.** The seven PDFs took 20.3 to 80.0 seconds. No PDF compile failed. In the three runs together, 17 of 90 summaries became PDFs (18.9%).

**Failed requests to EVREN in the summary jobs**

| Model | Time-out | `429` |
|---|---|---|
| `gemma-4-31b` | 10 | 14 |
| `deepseek-v4.1-flash` | 10 | 13 |

A time-out comes after 90 seconds, or earlier when the job has less time left.

**Effect of the 90 seconds.** Three of the seven PDFs came from answers of `gemma-4-31b` that took more than 60 seconds. The old limit would stop these requests. One of them is the first detailed summary that became a PDF in the three runs. But the total did not increase, because EVREN refused more requests.

**What a longer job limit can change.** Ten of the 23 failed jobs ended after about 11 seconds, because both models refused the request with `429`. A longer job limit does not give these jobs more time with a model. If all other jobs of this run had become PDFs, the result would be 20 of 30 (66.7%). So a longer job limit alone would not pass NFR-21 in this run. A longer limit can also change the number of `429` answers. This run did not measure that.

| Model | Answers | Input tokens | Output tokens |
|---|---|---|---|
| `gemma-4-31b` | 6 | 66,857 | 5,493 |
| `deepseek-v4.1-flash` | 1 | 13,960 | 1,931 |

**Limits.** The first two runs were in the evening, and this run was in the afternoon. So the load of EVREN can be different. We compared the clock of Docker with the clock of the computer about every 15 seconds. The difference was 1 second or less.

### 3.3 Fourth run of the summaries, with new rounds for busy models

The fourth run started 30 new summaries on Wednesday, 23 December 2026, 15:54 to 16:05. It did not repeat the questions.

| Item | Value |
|---|---|
| Application | Production image of `main`, commit `9177388`. The only change after the third run is #244. |
| New rule | A summary job asks the busy models again after a `429` ([gateway design](../design/gateway.md), section 4.5) |
| Limits | 90 seconds for a request and 120 seconds for a job, not changed |
| Script, sources, settings and load | The same as in the first three runs |

| Style | PDF | `timeout` | `ai_unavailable` |
|---|---|---|---|
| Quick review | 10 | 0 | 0 |
| Detailed | 9 | 1 | 0 |
| Exam preparation | 10 | 0 | 0 |
| **Total** | **29 (96.7%)** | **1** | **0** |

**NFR-21 passed in this run.** The limit of 95% needs 29 of 30 summaries, so one more failure would fail NFR-21. The 29 PDFs took 17.5 to 87.5 seconds. No PDF compile failed. In the four runs together, 46 of 120 summaries became PDFs (38.3%).

**The failed job.** `tarih9-1-detailed` failed after 120 seconds. `gemma-4-31b` and then `deepseek-v4.1-flash` had a time-out.

**Cause of the better result.** EVREN sent no `429` in this run. In the third run, it sent 27. So the new rule of #244 did not start, and this run does not show its effect. The answers of `gemma-4-31b` were also faster: the median time from the start of the job to the answer was 37.0 seconds (29 answers), and 67.4 seconds in the third run (6 answers). The probable cause is a lower load of EVREN. We did not measure this load.

**Effect of the 90 seconds.** Three answers came 65.0 to 86.3 seconds after the start of the job. The old limit of 60 seconds would stop these requests. Two more answers came after about 61 seconds, so they are near the old limit.

| Model | Answers | Input tokens | Output tokens |
|---|---|---|---|
| `gemma-4-31b` | 29 | 346,874 | 41,867 |

**Limits.** The difference between the clock of Docker and the clock of the computer was 1 second or less. The result can be different when EVREN is busy.

## 4. Tokens

| Purpose | Model | Answers | Input tokens | Output tokens |
|---|---|---|---|---|
| Question | `deepseek-v4.1-flash` | 49 | 56,864 | 2,880 |
| Summary | `gemma-4-31b` | 2 | 21,662 | 2,090 |
| Summary | `deepseek-v4.1-flash` | 2 | 28,782 | 2,602 |

The table is for the first run. It has only the requests with a complete answer. It does not have the trial, the embeddings, the reranker or the requests that timed out.

## 5. Limits and open points

- NFR-21 passed in the fourth run and failed in the first three runs. The result depends on the load of EVREN.
- The team does not count NFR-21 as met, because the result depends on the load of EVREN (Burak, 23.12.2026).
- The effect of #244 is not measured, because EVREN sent no `429` in the fourth run (section 3.3).
- The limit of a job stays 120 seconds (NFR-18; Burak, 23.12.2026).
- One run of the questions and four runs of the summaries, on two days. The results change with the load of EVREN.
- Three sources and 50 questions. The questions are short and ask for facts.
- A team member read 10 of the 50 answers, not all of them.
- One page of the first part of Tarih 9 (page 39 of the file) could not be read and was skipped. No question expects this page.

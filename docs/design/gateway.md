# LLM Gateway Design (WBS-8.1)

| Field | Details |
|---|---|
| WBS activity | WBS-8.1 Gateway design (task T-08, issue #27) |
| Owner | Burak Emre Polat |
| Reviewer | Metin Furkan Amarat |
| Used by | WBS-8.2 gateway tests (Berkay), WBS-8.3 LLM gateway (Burak), WBS-4.4 cited question answering, WBS-5.3 summary generation, WBS-5.4 quiz generation, WBS-6.x study planner, WBS-7.x dashboards |
| Status | Draft, 29.11.2026. The due date in the plan was 08.11.2026. |

This note describes how Chiron sends AI requests to the providers.
It gives the provider chain, the retry and time-out rules and the monthly token limit for each student.
It builds on the [architecture note](architecture.md), the [access and privacy design](access-privacy.md), the [database design](database.md) and the [API contract](../../contracts/openapi.yaml).

Requirements: FR-35, FR-36, FR-37, NFR-09, NFR-17, NFR-18, NFR-19. Use case: UC-11.
Items marked **Proposal** are not decided yet. The review of this PR decides them.

## 1. Decisions

| Decision | Section | Who |
|---|---|---|
| All AI requests go through one gateway in `backend/app/ai/`. The gateway uses the LiteLLM Router. | 2 | Charter; architecture note |
| EVREN is the main LLM platform of Chiron. | 3 | Team decision (the first decision of the team). Written in this note on 29.11.2026 after the review of Metin. |
| The provider chain has three roles: primary (an EVREN model), secondary (an EVREN model of another model family), external fallback (a provider outside EVREN, only if the team adds one). | 3.2 | Burak, 29.11.2026 |
| WBS-8.3 chooses the two EVREN models with the rules in section 3.2. | 3.2 | Burak, 29.11.2026 |
| Chiron uses only providers that do not use API data for training. This rule applies to EVREN and to an external fallback. | 3.2 | Burak, 26.11.2026 (access and privacy design, section 7.2) |
| Retry and time-out rules in section 4. | 4 | Burak, 26.11.2026, open for team review |
| The gateway checks the limit before the request and records the real tokens after the request. The last request of a student can go a little over the limit. | 5.2 | Burak, 26.11.2026 |
| The monthly limit is a configuration value. Section 5.3 gives the formula and a default. The Design Specification gives the final value. | 5.3 | Burak, 26.11.2026 |
| Two student limits: monthly (FR-37) and daily. | 5.2, 5.3 | Burak, 29.11.2026 |
| A teacher has the same limits as a student. The usage of a teacher counts only for the teacher. | 2, 5.2 | Burak, 21.12.2026 (#215, decision 3) |

## 2. Place in the system

The gateway is a Python module in `backend/app/ai/gateway/`. It is not a separate service.
The API process (questions) and the worker process (summaries, quizzes, study steps) both call it.
No other code calls a language model provider directly.

Limits of the gateway:

- **Embeddings.** The bge-m3 embeddings of passages and questions (WBS-4.1) do not go through the gateway. They do not count for the monthly limit of the student. If bge-m3 runs on a paid hosted API (open point in the architecture note, section 6), WBS-4.1 adds its cost to the team budget check (section 5.4).
- **Prompt injection (NFR-07).** The gateway sends the messages as it gets them. It does not change or check their content. The generation code (WBS-4.4, WBS-5.3, WBS-5.4) builds the prompts so that the text of an uploaded file is only content (NFR-07).

The gateway has one entry point for each kind of call:

- `stream(student_id, purpose, messages, deadline)` for questions. It returns the answer in parts.
- `complete(student_id, purpose, messages, deadline, job_id)` for jobs. It returns the full answer.

`purpose` is one of `question`, `summary`, `quiz`, `study_plan`, `teacher_quiz`, `teacher_summary` (the `token_purpose` type in the database).
`deadline` is the time when the caller stops waiting. Section 4 gives the values.

`stream` and `complete` also take an optional `course_id` (#189). The gateway records it in `token_usage.course_id` for the course-level token analytics (`dashboard.md` section 3.1). A study plan has no course.

`teacher_quiz` and `teacher_summary` are the purposes of teacher requests. The gateway records them under the teacher. It checks the limits of the teacher (section 5.2) before them.

Each call does these steps (UC-11):

1. Check the monthly limit of the student (section 5). If the student is over the limit, stop. Do not send a request.
2. Send the request to the first provider of the chain (section 3). Jobs can use another order (`job_order`, section 3.3).
3. If the provider fails, apply the rules of section 4.
4. Record the tokens of the request in `token_usage` (section 5.1).
5. Return the answer, or an error if all providers fail.

## 3. Providers and fallback order (FR-36, NFR-17)

### 3.1 EVREN

EVREN is an LLM platform of the Presidency of Defence Industries of Turkey (Savunma Sanayii Başkanlığı, SSB).
Burak gave these facts on 29.11.2026:

- A user logs in to EVREN with e-Devlet.
- Each account gets 25 million tokens each day. The quota resets at 03:00 Turkish time. It also includes embeddings and the reranker (EVREN page "LLM Çıkarımı", found by Berkay in PR #128, read on 14.12.2026). On 29.11.2026, this note had 15 million.
- The models are `glm-5.3`, `deepseek-v4.1-flash`, `gemma-4-31b` and `qwen3.8-flash-next`.
- The API is compatible with the OpenAI API (`https://evren-llmapi.ssyz.org.tr/v1`). LiteLLM calls it as an OpenAI-compatible provider.

Burak found two written sources on 07.12.2026:

- The page "Milli Veri Egemenliği" on the EVREN web site.
- The EVREN user agreement and KVKK information text ("Kullanıcı Sözleşmesi ve KVKK Aydınlatma Metni"). Each user accepts it at registration.

The sources give these facts:

- **Where the models run.** EVREN processes the prompts, the answers and the usage logs in Turkey. EVREN does not send data out of Turkey (web page; agreement, item 3.6). This answers the point of Metin in the review: the requests do not go to the original providers.
- **Data terms.** Not met. Item 4.9 of the agreement says that EVREN can use the data on the platform, the feedback and the user contributions for model training. No item excludes the API requests. EVREN also keeps logs of the requests (web page; agreement, items 2 and 3.8). EVREN can share data with authorized institutions (agreement, item 3.6).
- **Cost.** The credits of EVREN have no monetary value (agreement, item 5.7). The quota has no cost in money for Chiron.
- **Account.** The agreement is between EVREN and one person who logs in with e-Devlet. Chiron uses the account of Burak.

Consequence: the rule "no training on API data" (section 3.2) is not met for EVREN. This is acceptable now, because Chiron uses only the mock portal data. Before real student data, the team chooses one option (section 8):

- A. Ask EVREN (SSB) in writing if the API requests are excluded from item 4.9.
- B. Keep EVREN and send no personal data in the requests.
- C. Use another provider that does not use API data for training.

### 3.2 Roles

| Order | Role | Purpose |
|---|---|---|
| 1 | Primary | An EVREN model. Takes all requests in normal operation. |
| 2 | Secondary | An EVREN model of another model family. Takes the requests when the primary fails, rate-limits or does not answer in time. |
| 3 | External fallback | A provider outside EVREN. **Not set.** The team adds it only when it is necessary (section 3.4). |

Limits of this chain:

- The primary and the secondary use the same EVREN account. When the daily quota is used up, both fail (section 5.5).
- An outage of EVREN stops both. Only an external fallback helps then.
- FR-36 says "another AI provider". The team decides if two EVREN models meet FR-36, or if FR-36 needs an external fallback (section 8).

WBS-8.3 chooses the primary and the secondary from the EVREN models. Each model must meet all these rules:

- **Another model family.** The secondary is from another model family than the primary. Then a problem of one model does not stop both.
- **No training on API data** (access and privacy design, section 7.2). The questions and the uploaded sources go to the provider, and they can contain personal data.
  - Write the data terms next to each model in the configuration file (`data_terms`).
  - For EVREN, this rule is not met (section 3.1). The team decides before real student data (section 8).
- **LiteLLM support** with streaming and token usage in the response.
- **Turkish.** The model answers in good Turkish (NFR-11). Check this with some questions from the evaluation set (WBS-10.2) before the choice.
- **Context.** The model accepts the prompt of the largest summary job.

### 3.3 Configuration

The chain is in the configuration, not in the code. A change of a model does not need a code change.

- The order of the chain and the model names are in a configuration file in `backend/`.
- Jobs (`complete`) can have another order of the roles (`job_order`). Without it, jobs use the order of the chain. Questions (`stream`) always use the order of the chain (section 8.2).
- The configuration names the job purposes that ask for a JSON object (`json_purposes`). The gateway then sends `response_format: json_object`. The application still checks the JSON (section 8.2). The purposes are `summary`, `quiz` and `study_plan`.
- Each model has a `tier` value in the configuration: `free` or `paid`. The EVREN models are `free`. Section 5.1 uses this value for `cost_usd`.
- A model can have a `reasoning_effort` value: `none`, `minimal`, `low`, `medium` or `high`. The gateway sends it with each request of that model. With no value, the gateway does not send it, and the provider uses its default.
  - The primary has `none`. With the default thinking step, the first part of an answer came after about 30 seconds (the first-part time-out is 8 seconds, section 4.2). With `none`, it came in 1 to 2 seconds (WBS-8.3 check, 06.12.2026).
- A model can have an `enable_thinking` value: `true` or `false`. It is for a model that does not accept `reasoning_effort`. The gateway sends it as `chat_template_kwargs` of the model server. With no value, the gateway does not send it.
  - The secondary (`gemma-4-31b`) has `false`.
- The API keys are environment variables (for example `EVREN_API_KEY`). On GCP they come from Secret Manager. They are never in the repository.
- A role with no API key is skipped. Then development works with only the EVREN key.
- The tests use mocked providers (WBS-1.5). They send no real request and cost nothing.

### 3.4 External fallback

The team adds an external fallback only when it decides that it is necessary. For example:

- EVREN has outages or quota problems in development or in the tests.
- The team decides that FR-36 needs a provider outside EVREN.

An external fallback must meet the rules of section 3.2. It must also meet these rules:

- **KVKK.** An external provider is outside Turkey, so the data leaves Turkey. The team decides the KVKK basis for this before it adds the provider (access and privacy design, section 7.2).
- **Free tiers.** Free tiers often have other data terms than paid tiers. If the free tier of a provider uses API data for training, Chiron does not use that free tier.
- **Price.** A paid external fallback has a blended price of at most $1.33 for 1 million tokens. Section 5.3 explains this value.
  - Blended price = (9 × input price + 1 × output price) / 10.
  - **Proposal:** the ratio of input tokens to output tokens is 9:1, because the prompts contain the source passages. WBS-8.3 measures the real ratio.

## 4. Retry and time-out rules (FR-36, NFR-09, NFR-17, NFR-18)

### 4.1 Kinds of failure

| Failure | Action |
|---|---|
| `429` rate limit, `5xx` error, connection error | Wait 1 second. Try the same provider again one time. If it fails again, go to the next provider. If `Retry-After` is longer than 2 seconds, go to the next provider at once. For a summary or a quiz, section 4.5 also applies. |
| Time-out (section 4.2) | Go to the next provider at once. Do not try the same provider again. |
| `401` or `403` (wrong or expired API key) | Go to the next provider at once. Write an error log, because the configuration is wrong. |
| `400` (bad request, for example the prompt is too long) | Stop. Do not try other providers. Return an error. |
| Invalid answer (for example no text) | Treat it like a `5xx` error. |
| EVREN daily quota used up (section 5.5) | Do not call the EVREN models until the quota resets. Go to the external fallback. If there is no external fallback, return `ai_unavailable`. |

The validation of the content (for example an invalid quiz or LaTeX that does not compile) is not a gateway failure.
The generation code (WBS-5.3, WBS-5.4) handles it with the job rules (FR-25).

### 4.2 Time-outs

| Call | Rule | Source |
|---|---|---|
| Question (`stream`) | The first part of the answer must come in 8 seconds. If not, go to the next provider. | NFR-09 (20 seconds) |
| Question (`stream`), all attempts | If no provider started the answer after 30 seconds, stop and return an error. | Proposal |
| Job request (`complete`) | The time-out of one request is 90 seconds or the time left until the deadline of the job, whichever is shorter. | Measurement of 22.12.2026 (section 8.5) |
| Job, all attempts | The job has 2 minutes in total (NFR-18). The gateway gets the deadline of the job. It does not start a new attempt when less than 10 seconds are left. | NFR-18 |

**Time budget of a question (NFR-09).** At least 90% of the cited answers start within 20 seconds (team decision, 20.12.2026, #158). The 20 seconds start when the client sends the question.
The 20 seconds are split as in this table.

| Step | Time |
|---|---|
| API: token check, limit check, retrieval of the passages (pgvector), prompt | At most 2 seconds |
| Gateway: first part of the answer from the first provider | At most 8 seconds |
| Reserve: a fallback to the second provider, and the wait for the first citation marker ([rag.md](rag.md), section 8.2) | The time that is left, at least 10 seconds |

The API gives the gateway the deadline `sent time + 20 seconds`.
The first-part time-out of the first provider is the time left until this deadline, at most 8 seconds.
WBS-4.4 measures the time of retrieval. If it takes more than 2 seconds, the reserve gets shorter. If it takes more than 12 seconds, the first-part time-out also gets shorter.

**NFR-09 during a fallback (closed, 20.12.2026, #158).** The team changed NFR-09 from 10 to 20 seconds, because the EVREN service is often too busy to answer within 10 seconds.
The measurement of 18.12.2026 had 19 answers: 7 started within 10 seconds, 16 within 15 seconds and 18 within 20 seconds.

- The 20 seconds include a fallback. NFR-09 has no exception for it.
- The first-part time-out of the first provider stays at 8 seconds.
- An answer that starts after 20 seconds counts in the 10% that NFR-09 allows. The limit of 30 seconds for all attempts stays.

### 4.3 After the answer started

The gateway does not fall back after the first part of an answer reached the student.
A second provider would write a different answer, and the student already sees the first one.

- For a question, the API sends the `error` event of the stream with a `Problem` (contract, `askQuestion`).
- For a job, the job becomes `failed`. The student can try again (FR-25).

### 4.4 All providers fail (UC-11 E2)

The gateway returns the error code `ai_unavailable`.

- For a question, the `error` event has this code. The client shows a message and the student can ask again.
- For a job, `error_code` is `ai_unavailable`.

### 4.5 Busy models in a summary or quiz job (NFR-18, NFR-21)

In the third run of the evaluation ([AI evaluation](../testing/ai-evaluation.md), section 3.2, 23.12.2026), 10 of 30 summary jobs failed after about 11 seconds, because both models refused the request with `429`. The other 109 seconds of the job were not used.

So a summary or quiz job starts a new round when no model answered and at least one model was busy (its last attempt got a `429`):

1. The gateway waits 5 seconds. If the shortest `Retry-After` of the busy models is longer, it waits that time.
2. It asks only the busy models again, in the same order and with the rules of section 4.1.
3. It repeats this until a model answers or no model is busy. A `400` also stops the job. It starts no new round if less than 35 seconds are left after the wait. The corrective request of a summary or a quiz has the same limit ([summary-quiz.md](summary-quiz.md), section 3.2).

| Not changed | Reason |
|---|---|
| Questions (`stream`) | The answer must start in 20 seconds (NFR-09). |
| Study plan (`study_plan`) | The student gets the default steps, so the plan does not need a new round. |
| Time-out, `5xx`, `400`, `401` and `403` | Only `429` tells that the model was busy. |
| EVREN daily quota used up (section 5.5) | The quota does not reset during the job. |
| 2 minutes for a job (NFR-18) | The requirement sets this limit. The new rounds do not need a longer one. |

**Wait time.** EVREN sent `Retry-After: 15` on 23.12.2026 at 15:14 (Metin, one `429` of each model, error code `fair_share_limit_exceeded`). At that moment, the limit of requests at the same time was 2 for `deepseek-v4.1-flash` and 3 for `gemma-4-31b`. So the wait was 15 seconds in this check. The 5 seconds are only for a `429` with no `Retry-After` or a shorter one. The 5 and the 35 seconds are choices, not measurements. Burak accepted them on 23.12.2026.

In section 8.3, a `429` came only after 5.2 to 5.5 seconds. So a round with two busy models takes about 11 seconds, and a job with waits of 15 seconds has at most 4 rounds.

**Not measured yet:** the effect on NFR-21. If EVREN still counts the requests that timed out, 15 seconds can be too short. The new rounds also send more requests to EVREN. If all 10 jobs of the third run had become PDFs, the result would be 17 of 30 (56.7%), and NFR-21 needs 95%.

**Known effects:**

- A late round can start a request that does not finish. With waits of 15 seconds, round 4 has about 42 seconds left, and a detailed summary took 79.7 seconds in section 8.5.
- A refused job now holds its place in the worker for about 85 seconds, not 11. With five such jobs (`WORKER_CONCURRENCY`), other jobs wait.
- Questions use the same EVREN limits. More job requests can cause more `429` answers for questions (NFR-09).

## 5. Token usage and the monthly limit (FR-35, FR-37, NFR-19)

### 5.1 Records (FR-35)

The gateway writes one `token_usage` row for each provider request that used tokens:

- `student_id`, `purpose`, `job_id` (only for jobs),
- `provider` and `model` of the provider that answered,
- `prompt_tokens` and `completion_tokens` from the response of the provider,
- `cost_usd`:
  - For a model with `tier: free` in the configuration (the EVREN models), `cost_usd` is always `0`. The LiteLLM price data can give a price for a model with the same name at another provider. The gateway ignores this price.
  - For a model with `tier: paid`, `cost_usd` comes from the LiteLLM price data.

Rules:

- For a stream, the gateway asks the provider for the token usage at the end of the stream. If the provider does not give it, the gateway counts the tokens with the LiteLLM token counter.
- If a stream stops after it started, the gateway records the tokens up to that point.
- A request that failed before the answer started (for example `429`) used no tokens. The gateway writes no row for it.
- The weekly planning run records its requests for the student of the plan, with `purpose = study_plan`.

### 5.2 Limit check (FR-37)

Each student has two limits: a monthly limit (FR-37) and a daily limit (section 5.3).
A teacher has the same two limits (#215, decision 3). The usage of a teacher counts only for the teacher, never for a student.

1. Before each request, the gateway adds `prompt_tokens + completion_tokens` of the student in the current month and in the current day.
2. If one of the sums is equal to or more than its limit, the gateway stops. It sends no request (FR-37).
3. If both sums are less than their limits, the gateway sends the request. It records the real tokens after the request.

The result of a stop is `token_limit_reached` with `resets_at`:

- Monthly limit: `resets_at` is the first day of the next month at 00:00.
- Daily limit: `resets_at` is the next reset time of EVREN, 03:00 (section 5.3). The day of a student starts at 03:00, not at 00:00.
- If the student is at both limits, `resets_at` is the later time.

The last request of a student can go over the limit by the size of one request.
Two requests of one student at the same time can also both pass the check.
We accept this. The overshoot is small, and the EVREN quota and the team budget have their own checks (sections 5.4 and 5.5).

All purposes and all providers count, also the free tiers. The limit shares the AI use fairly between the students.

The API checks the limit also before it accepts a request (contract: `askQuestion`, summary and quiz jobs).
Then the student gets `429 token_limit_reached` with `resets_at` at once (FR-37).
`GET /me/token-usage` shows `used_tokens`, `limit_tokens` and `resets_at`.

**Proposal:** a month is a calendar month in the `Europe/Istanbul` time zone. A day goes from 03:00 to 03:00 in the same time zone (section 5.3).
The monthly limit resets on the first day of the month at 00:00. The daily limit resets each day at 03:00 (section 5.3).

### 5.3 Value of the limits

The limits are configuration values: `CHIRON_MONTHLY_TOKEN_LIMIT` and `CHIRON_DAILY_TOKEN_LIMIT`. The Design Specification gives the final values (architecture note, section 6).

The limit must keep two rules:

1. **EVREN quota.** The usage of all students in one day stays under the EVREN quota (25 million tokens).
2. **Paid budget.** If the team adds a paid external fallback, all requests stay under the paid budget (NFR-19), also when all requests go to the paid fallback:

```
limit for each student = paid budget / (number of students × price of the paid fallback for 1 token)
```

**Values** (team decision, 19.12.2026; before: 3,000,000 and 400,000, Burak, 29.11.2026):

- **Monthly limit:** 5,000,000 tokens for each student in a calendar month.
- **Daily limit:** 700,000 tokens for each student in a day. The day starts at 03:00 `Europe/Istanbul`, the reset time of the EVREN quota (section 5.5).

Reasons:

- The first proposal (500,000 tokens in a month) was too low. One question with its passages uses about 5,000 tokens. So 500,000 tokens are about 100 questions in a month. A summary uses much more.
- Number of students: 30 in the mock portal data ([portal data design](portal-data.md)).
- 30 × 700,000 = 21 million tokens in a day. This is 84% of the EVREN quota of one day (25 million tokens). The other 4 million tokens stay free for embeddings, development, the evaluation runs (WBS-10.2) and the weekly planning run.
- The day of a student and the day of EVREN start at the same time (03:00). If the day of a student started at 00:00, one EVREN day could have the tokens of two student days: 30 × 2 × 700,000 = 42 million, over the quota.
- The daily limit keeps rule 1. The monthly limit alone does not keep rule 1, because a student can use the full monthly limit in one day.
- Rule 2 (paid budget) applies only with a paid external fallback (section 3.4). There is no paid fallback now.
  - With the monthly limit, all students can use 30 × 5,000,000 = 150 million tokens in a month. $20 / 150 million tokens = about $0.13 for 1 million tokens.
  - The first default gave $1.33 for 1 million tokens (section 3.4). This price limit is not safe with the new monthly limit.
  - **Open point:** before the team adds a paid fallback, the team changes the price limit of section 3.4 or the limits of this section (section 8).

The Design Specification (section 2) has the same values.

### 5.4 Team budget for a paid external fallback (NFR-19)

This section applies only when the team adds a paid external fallback (section 3.4). If the EVREN quota has no cost (section 3.1), Chiron meets NFR-19 without this check.
The limit of section 5.3 is not enough alone. The number of students or the price can change.

**Proposal:**

- The gateway adds `cost_usd` of all students in the current month. Free models have `cost_usd = 0` (section 5.1), so only the paid fallback counts.
- If the sum reaches the paid budget ($20), the gateway removes the paid fallback from the chain until the next month. EVREN still works.
- When the sum reaches 80% of the budget, the gateway writes a warning log. Burak checks it.
- The team also sets a spend limit in the account of the paid provider, if the provider has one.

### 5.5 EVREN daily quota

The EVREN quota is for the account, not for each student. Requests of the weekly planning run and of all students use the same quota.

**Proposal:**

- The gateway adds `prompt_tokens + completion_tokens` of all rows with `provider = evren` in the current day.
- If the sum reaches the quota, the gateway does not call the EVREN models until the quota resets (section 4.1).
- If EVREN returns a quota error before this, the gateway does the same.
- When the sum reaches 80% of the quota, the gateway writes a warning log. Burak checks it.
- EVREN resets the quota at 03:00 in the `Europe/Istanbul` time zone (section 3.1). The gateway uses the same time.
- **Limit of this check:** the sum has only the requests of the gateway. Embeddings and the reranker use the same quota, but they have no row in `token_usage`. If the quota ends earlier, the quota error of EVREN stops the requests.

### 5.6 Weekly planning run

The planning run is not started by the student (UC-12), but its requests count for the student (UC-11).

**Proposal:** if the student is over the limit, the planner makes the study steps with simple rules and no AI request.
Then each weak student still gets a weekly plan (FR-30). WBS-6.1 (Hasan) decides this.

## 6. Privacy (access and privacy design, section 7.2)

- The gateway sends no name, portal ID or user ID to a provider. It does not set the `user` field of the request.
- The gateway does not write the prompts or the answers to the logs. It writes the provider, the model, the purpose, the token counts, the time and the error codes.
- The LiteLLM proxy server, its database and its dashboard are not used. Chiron uses LiteLLM only as a Python library. The usage data stays in the Chiron database.

## 7. Tests (WBS-8.2)

The tests use mocked providers. They send no real request.

| Test | Requirement |
|---|---|
| Each request makes one `token_usage` row with the right student, purpose, provider and tokens. | FR-35 |
| Primary returns `5xx` two times: the secondary answers. | FR-36, NFR-17 |
| Primary and secondary are of the same model family in the configuration: the configuration check fails. | Section 3.2 |
| Primary returns `429` one time, then answers: the primary answers after one retry. | NFR-17 |
| Primary returns `429` with `Retry-After` longer than 2 seconds: no retry, the secondary answers. | Section 4.1 |
| Primary returns `400`: no retry, no other provider is called, the result is an error. | Section 4.1 |
| Primary does not start the stream in 8 seconds: the secondary answers. | FR-36, NFR-09 |
| Retrieval took 14 seconds: the first-part time-out of the primary is 6 seconds. | NFR-09, section 4.2 |
| Primary has a wrong API key: the secondary answers and an error log is written. | FR-36 |
| A job request does not answer in 90 seconds: the next provider is called. | Section 4.2 |
| A job with 30 seconds left: the time-out of the next request is 30 seconds, not 90. | NFR-18, section 4.2 |
| All providers fail: the result is `ai_unavailable`. | UC-11 E2 |
| All models return `429` in a summary or quiz job: the gateway waits and asks the busy models again. | Section 4.5 |
| The models stay busy: no new round with less than 35 seconds left, the result is `ai_unavailable`. | NFR-18, section 4.5 |
| All models return `429` for a question or a study plan: no new round. | NFR-09, section 4.5 |
| Stream stops after the first part: `error` event, no fallback, tokens up to that point are recorded. | Section 4.3 |
| Student at the limit: no request is sent, the result is `token_limit_reached` with `resets_at`. | FR-37 |
| Student one token under the limit: the request is sent. | FR-37 |
| Usage of the last month does not count in the new month. | FR-37 |
| Student at the daily limit: no request is sent, the result is `token_limit_reached` with `resets_at` of the next day. | Section 5.2 |
| Student one token under the daily limit: the request is sent. | Section 5.2 |
| Usage of yesterday does not count today. | Section 5.2 |
| Monthly limit reached while the daily limit is free: the result is `token_limit_reached` with `resets_at` of the next month. | FR-37, section 5.2 |
| EVREN daily quota used up, no external fallback: no EVREN request is sent, the result is `ai_unavailable`. | Sections 4.1, 5.5 |
| EVREN daily quota used up, with an external fallback: the external fallback answers. | Sections 4.1, 5.5 |
| EVREN usage reaches 80% of the daily quota: a warning log is written. | Section 5.5 |
| An EVREN model with a LiteLLM price: the row has `cost_usd = 0`. | Section 5.1 |
| Only with a paid external fallback: paid budget reached, the paid fallback is not called, EVREN still answers. | NFR-19, section 5.4 |
| Only with a paid external fallback: paid usage reaches 80% of the budget, a warning log is written. | Section 5.4 |
| A job with less than 10 seconds left does not start a new attempt. | NFR-18 |
| No name, portal ID or user ID is in the request to the provider. | Section 6 |

## 8. Open points

| Point | Proposal in this draft | Decides in |
|---|---|---|
| Where EVREN runs the models (in Turkey or not) | In Turkey (section 3.1: web page and user agreement, item 3.6) | Burak, 07.12.2026 |
| Data terms of EVREN (no training on API data) | Not met: user agreement, item 4.9 (section 3.1). Options A, B and C in section 3.1. | Team, before real student data |
| Cost of the EVREN quota | No cost in money: user agreement, item 5.7 (section 3.1) | Burak, 07.12.2026 |
| Chiron uses the personal EVREN account of Burak | The agreement is with one person (section 3.1). Check this with the data controller question of KVKK. | Team, before real student data |
| Reset time of the EVREN daily quota | 03:00 `Europe/Istanbul` (section 5.5) | Closed: EVREN page, 14.12.2026 |
| Do two EVREN models meet FR-36 ("another AI provider")? | Section 3.2 | Team decision |
| External fallback | Not set. Rules in section 3.4. | Team, when it is necessary |
| Primary and secondary EVREN models | Questions: `deepseek-v4.1-flash`, then `gemma-4-31b` (section 8.1). Jobs: `gemma-4-31b`, then `deepseek-v4.1-flash` (section 8.2). The repeat supports the order for jobs (section 8.3). After the comparison, the order for questions stays (section 8.4). | Burak, 06.12.2026, 21.12.2026 and 22.12.2026 (questions) |
| Final values of the monthly and the daily limit | 5,000,000 tokens in a month and 700,000 tokens in a day (section 5.3) | Closed: team decision, 19.12.2026 |
| Price limit of a paid external fallback with the new monthly limit | $1.33 for 1 million tokens in section 3.4 is not safe. About $0.22 is safe (section 5.3). | Team, before a paid fallback |
| Time zone of the month | `Europe/Istanbul` calendar month | Review of this PR |
| Planning run for a student over the limit | Rule-based steps (section 5.6) | WBS-6.1 (Hasan) |
| Team budget check for a paid external fallback | Section 5.4 | Review of this PR |
| Time-outs of 30 seconds (question) and 90 seconds (job request) | Section 4.2. The job request was 45 seconds before the spike (section 8.2) and 60 seconds before the measurement of section 8.5. | Burak, 23.12.2026 (job request) |
| NFR-09 during a fallback | The 20 seconds include a fallback (section 4.2) | Closed: team decision, 20.12.2026 (#158) |
| Ratio of input tokens to output tokens for the blended price | Measured about 3.5:1 (section 8.2). Section 3.4 still uses 9:1. | Team, before a paid fallback |

### 8.1 Check of the EVREN models (WBS-8.3, 06.12.2026)

The check sent short Turkish questions to the EVREN chat models on a Sunday evening (no peak hours). It measured the time of the first part of a streamed answer. One check on one day only. The evaluation set (WBS-10.2) does not exist yet.

| Model | Setting | First part | Result |
|---|---|---|---|
| `deepseek-v4.1-flash` | default | 32 s and 46 s | Too slow for NFR-09 |
| `deepseek-v4.1-flash` | `reasoning_effort = "none"` | 1.3 s and 3.9 s | Primary |
| `qwen3.8-flash-next` | all settings | 44 to 59 s | Too slow |
| `glm-5.3` | `reasoning_effort = "none"` | 1.8 s, then no answer in 40 s four times | Not stable |
| `gemma-4-31b` | `enable_thinking = false` | 2.8 s, 23.2 s, 7.6 s; full answer in 26 s or less | Secondary: safe for jobs, not for NFR-09 |

Results:

- This check used the old limit of 10 seconds. No EVREN model other than the primary met it every time. The slow answers do not come from the thinking step.
- So a question that falls back to the secondary can start after the limit. The team changed the limit to 20 seconds for at least 90% of the cited answers (section 4.2).
- `glm-5.3` costs about 7 to 9 times more than the primary for each token. It was also not stable.
- EVREN gives a price for each token of these models (`free_until` is empty). The `tier` of both models is still `free`, so `cost_usd` is 0. The team decides how the gateway records the EVREN cost (section 5.1).

### 8.2 Spike of the summary and quiz jobs (WBS-8.3, #181, 20.12.2026)

The spike sent the quiz and summary prompts of the application to the EVREN chat models. It used two parts of a real MEB book (Kimya 9, pages 25 to 30 and pages 25 to 35), as a student does with a large book. The script is `tests/performance/evren_spike.py`. It sends real requests, so CI does not run it. The book is not in the repository.

Conditions: Sunday night, 23:30 to 00:05. One attempt for each request, with a time-out of 120 seconds (the job limit of NFR-18). One run only. In the first run, LiteLLM repeated a request of `deepseek-v4.1-flash` that did not answer, so one result took about 360 seconds. The tables give the second run of this model, with no repeats. The other models had no repeats, because all their requests answered in time. EVREN was busy during the run: two requests of the primary got "Model şu an yoğun" (`429`).

Load of the spike itself: the first run asked the four models at the same time with one EVREN key, and one request at a time for each model. So the results of `gemma-4-31b`, `glm-5.3` and `qwen3.8-flash-next` can be slower because of the spike. The second run asked only `deepseek-v4.1-flash`, so the other models did not affect its results. Its own requests that timed out can still have caused the two `429` answers, because EVREN was possibly still busy with them. The repeat must use the same conditions, or run each model alone (`--models`).

The 11 pages have about 8,500 tokens of passages, the 6 pages about 5,500. For the budgets of 6,000 and 4,000 tokens, the script keeps the first passages. The application takes passages from the whole source (`generation.py`), so its prompts at these budgets have other passages.

**Format of the answer (quiz, 6 pages).** All valid answers had 10 questions.

| Model | No `response_format` | `json_object` | `json_schema` (strict) |
|---|---|---|---|
| `deepseek-v4.1-flash` | Valid, 46.6 s and 77.5 s | Valid, 40.3 s. In the first run, no answer in 3 attempts of 120 s. | No answer in 120 s |
| `gemma-4-31b` | Valid, 25.8 s | Valid, 23.4 s | Valid, 19.2 s |
| `glm-5.3` | Valid, 51.7 s | Valid, 49.9 s | Valid, 87.2 s |
| `qwen3.8-flash-next` | Valid, 111.7 s | Valid, 115.8 s | Invalid: one question had no correct option. 103.2 s |

**Jobs on 11 pages.** The passage budget cuts the passages to this number of tokens.

| Model | Job | 12,000 tokens | 6,000 tokens | 4,000 tokens |
|---|---|---|---|---|
| `deepseek-v4.1-flash` | Quiz | Valid, 101.8 s | No answer in 120 s | `429` busy |
| `deepseek-v4.1-flash` | Summary | No answer in 120 s | `429` busy | No answer in 120 s |
| `gemma-4-31b` | Quiz | Valid, 45.5 s | Valid, 54.7 s | Valid, 39.0 s |
| `gemma-4-31b` | Summary | Valid, 60.0 s | Valid, 96.7 s | Valid, 20.5 s |

**Stream with token usage.** All four models sent the token usage at the end of a stream (`stream_options.include_usage`). The first part came after 2.6 s (`deepseek-v4.1-flash`), 1.1 s (`gemma-4-31b`), 1.3 s (`glm-5.3`) and 10.2 s (`qwen3.8-flash-next`).

**Ratio of input tokens to output tokens.** 2.4:1 to 5.7:1 in the valid answers, about 3.5:1 on average. The 9:1 of section 3.4 is too high. The blended price of an external fallback must use the measured ratio (section 3.4).

Results:

- On this night the primary did not finish most jobs on 11 pages in 120 seconds. The secondary finished all of them in 20 to 97 seconds.
- A smaller passage budget did not make the jobs clearly faster. The length of the answer and the load of EVREN have more effect.
- `json_object` gave valid JSON on both job models. `json_schema` was not stable.
- The spike had a time-out of 120 seconds. With the 60 seconds that Chiron used then, the `gemma-4-31b` summary of 60.0 seconds (12,000 tokens) is at the limit, and the one of 96.7 seconds (6,000 tokens) stops. Such a job then goes to `deepseek-v4.1-flash`, which did not finish the summaries of the spike.
- A time-out of 45 seconds is shorter than most job requests of the spike. The jobs then fall back too often.

Decisions of the Product Owner (Burak, 21.12.2026):

| Point | Decision | Built in |
|---|---|---|
| Order of the models for jobs (`complete`) | `gemma-4-31b` first, then `deepseek-v4.1-flash`. Questions (`stream`) keep `deepseek-v4.1-flash` first, because its first part comes quickly. | `job_order` in `gateway.toml` (section 3.3) |
| Time-out of one job request | 60 seconds. The next provider then has about 60 seconds of the 2 minutes. The Product Owner keeps this value after the review (21.12.2026). The repeat of the spike checks it again. Replaced on 23.12.2026: 90 seconds (section 8.5). | `JOB_REQUEST_TIMEOUT` in `core.py` (#206) |
| `response_format` of the quiz and summary jobs | `json_object`. The application still checks the JSON (summary-quiz.md, sections 3.2 and 4.1). | `json_purposes` in `gateway.toml` (section 3.3) |
| `response_format` of the study plan jobs | `json_object`, added on 24.12.2026. In a live test, a LaTeX backslash made the JSON of the study plan invalid, and the student got the default steps. The prompt now also forbids LaTeX, and the application rejects a step with `\` or `$`. | `json_purposes` in `gateway.toml`, `steps_ai.py` |
| Passage budget | Stays 12,000 tokens. The spike showed no clear gain with less. | No change |

Limits: one night and one book only. Section 8.3 has the repeat on a weekday afternoon.

### 8.3 Repeat of the spike on a weekday afternoon (WBS-8.3, 22.12.2026)

Conditions: Tuesday, 16:49 to 17:07. The same script, book and time-out as in section 8.2. The spike ran only the two job models, one after the other (`--models`), with one request at a time: `gemma-4-31b` from 16:49 to 16:55 and `deepseek-v4.1-flash` from 16:55 to 17:05. So the job requests of one model did not run at the same time as those of the other model. One run only.

**Quiz (6 pages).** All valid answers had 10 questions.

| Model | No `response_format` | `json_object` | `json_schema` (strict) |
|---|---|---|---|
| `gemma-4-31b` | Valid, 52.4 s | Valid, 43.8 s | Valid, 40.1 s |
| `deepseek-v4.1-flash` | No answer in 120 s | No answer in 120 s | Valid, 58.5 s |

**Jobs on 11 pages.**

| Model | Job | 12,000 tokens | 6,000 tokens | 4,000 tokens |
|---|---|---|---|---|
| `gemma-4-31b` | Quiz | Valid, 36.7 s | Valid, 31.8 s | Valid, 31.5 s |
| `gemma-4-31b` | Summary | Valid, 38.7 s | Valid, 31.6 s | Valid, 26.5 s |
| `deepseek-v4.1-flash` | Quiz | Valid, 61.1 s | No answer in 120 s | `429` busy |
| `deepseek-v4.1-flash` | Summary | No answer in 120 s | `429` busy | `429` busy |

**First part of a streamed answer.** The same short question, seven times for each model, without passages. The last six of each model ran from 17:06 to 17:07, one model after the other in turns.

| Model | First part |
|---|---|
| `gemma-4-31b` | 0.3 s to 1.0 s |
| `deepseek-v4.1-flash` | 0.7 s, 1.5 s, 2.8 s, 3.2 s, 6.3 s, 6.6 s and 11.7 s |

**Requests at the same time.** The `429` answers said that the account can have at most 2 requests at the same time for this model. `GET /v1/quota?model=<name>` showed the same at 17:07:

| Limit | Value |
|---|---|
| Account, all models (`concurrency_limit`) | 8 |
| `deepseek-v4.1-flash` (`model_concurrency_limit`) | 2, with `fair_share_active: true` |
| `gemma-4-31b` (`model_concurrency_limit`) | No own limit, with `fair_share_active: false` |

This is the value at one moment. In the evening of the same day, `gemma-4-31b` also had the limit of 2 (section 8.4). The limit of a model can possibly change with `fair_share_active`. The [OCR design](ocr.md), section 3.1, has the account limit.

The script sent one request at a time and still got `429`. A probable cause is that EVREN still counted the requests that had timed out.

Results:

- The repeat gives no reason to change the job settings of section 8.2. `gemma-4-31b` gave 9 valid answers of 9, all in less than 60 seconds. With `json_object`, the slowest answer took 43.8 seconds.
- `deepseek-v4.1-flash` gave 2 valid answers of 9. With the settings of Chiron at that time (`json_object`, 60 seconds), none of its 7 requests gave a valid answer in time. Three of these 7 got `429`, probably because of the requests of the spike that had timed out. So it is a weak second model for jobs.
- Questions use `deepseek-v4.1-flash` first. When the limit is 2, a third question at the same time gets `429`. The gateway tries again after 1 second, if `Retry-After` is not longer than 2 seconds, and then uses `gemma-4-31b` (section 4.1). In the spike, each `429` came only after 5.2 to 5.5 seconds. So the request to `gemma-4-31b` can start about 12 seconds after the first request. This is a risk for the 20 seconds of NFR-09.
- One of the seven first parts came after more than 8 seconds. The gateway then also uses `gemma-4-31b` (section 4.2).

Limits: one afternoon and one book. The short question had no passages, so it does not show the time or the quality of a cited answer. It was the same text each time, so a cache at EVREN can possibly make the later answers faster. On 06.12.2026, `gemma-4-31b` had first parts of up to 23.2 seconds (section 8.1).

The first parts of `gemma-4-31b` were faster in this check, so it was a possible first model for questions. Section 8.4 compares both models with questions on sources.

### 8.4 Comparison of the models for questions (WBS-8.3, 22.12.2026)

The comparison sent the same 14 questions to `deepseek-v4.1-flash` and `gemma-4-31b`: 10 questions about pages 25 to 69 of Kimya 9, 3 questions that these pages do not answer, and 1 follow-up question. It used the embeddings, the reranker, the prompt and the marker rules of the application (k = 8, threshold 0.1). Both models got the same prompts. The script is `tests/performance/compare_question_models.py`. CI does not run it.

Conditions: Tuesday, 19:27 to 19:36, two runs. Each question went to both models at the same time. One attempt with a time-out of 60 seconds, and no fallback. The times start at the request to the model. They do not have the time of the retrieval.

**Time, 28 questions for each model.** The student sees the answer from the first valid marker ([rag.md](rag.md), section 8.2). The two models wrote a text with a valid marker for 19 and 20 questions.

| Value | `deepseek-v4.1-flash` | `gemma-4-31b` |
|---|---|---|
| First part, median | 2.6 s | 1.3 s |
| First part, slowest | 7.1 s | 22.8 s |
| First part after more than 8 seconds | 0 of 28 | 4 of 28 |
| First valid marker, median | 7.8 s | 4.3 s |
| First valid marker, slowest | 16.3 s | 24.1 s |

All passages of the 3 questions with no answer were under the threshold, so the application would send no request for them. The comparison sent the best three passages to test the models. Of the other 22 questions for each model, 4 of `gemma-4-31b` started after more than 8 seconds and none of `deepseek-v4.1-flash`.

**Answers.** Claude Code compared all answers with the passages. Burak also read 12 of them (6 questions, one answer of each model).

- Both models answered `CEVAP_YOK` to the 3 questions with no answer in the pages, in both runs.
- The citations of both models pointed to passages with the cited information.
- One question had only half of its answer in the passages. `deepseek-v4.1-flash` answered `CEVAP_YOK`. `gemma-4-31b` gave the half with a citation and wrote that the other half is missing.
- The passages of one question (the electrons of chromium) did not have the reason that the question asks for. Both models refused it in both runs. In one run, `deepseek-v4.1-flash` explained the refusal with citations and then wrote `CEVAP_YOK`. This is one of its 19 texts with a marker.
- `gemma-4-31b` also wrote `CEVAP_YOK` after a cited half answer, one time in the test with four questions. The application now removes the word (#234), but the text stays as an answer.
- `gemma-4-31b` wrote LaTeX in 4 of its 28 answers and Markdown stars in 7. On `main`, the page shows plain text, so the student sees these signs. PR #219 (open) adds Markdown and formulas to the page. In one of the answers, citation markers were inside the formula signs (`$[2][4]$`). `deepseek-v4.1-flash` used no LaTeX and only simple lists with "-".
- One answer of `gemma-4-31b` had the English word "Electron".

Result of the reading by Burak (22.12.2026). The 6 questions are those where the models differ, so they do not show the average quality.

- He found no wrong fact in the answers.
- The Turkish text of `gemma-4-31b` was better in two questions (skin contact with an acid, limits of the Bohr theory).
- The cited half answer of `gemma-4-31b` was more useful than `CEVAP_YOK`.
- For the chromium question, the approach of `deepseek-v4.1-flash` was better, because it explained why there is no answer.
- The format of `gemma-4-31b` was worse in two questions (LaTeX signs, and "Electron").

**Four questions at the same time.** In the first run, both models took all four. In the second run, `gemma-4-31b` refused two of the four and `deepseek-v4.1-flash` one, with the `429` of section 8.3 (at most 2 requests at the same time for this model). These `429` answers came after 5.4 to 5.8 seconds. In the same run, one accepted answer of `deepseek-v4.1-flash` started after 34.7 seconds and two of `gemma-4-31b` after 9.7 seconds.

Results:

- With one question at a time, `gemma-4-31b` was usually faster, but it had more slow starts: 4 of 28 after more than 8 seconds, and none of `deepseek-v4.1-flash`. After 8 seconds, the gateway uses the fallback (section 4.2).
- `deepseek-v4.1-flash` can also start slowly: 34.7 seconds in the test with four questions, and 11.7 seconds one time in section 8.3.
- The facts and the citations do not show a clear difference. The text of `deepseek-v4.1-flash` fits the page of `main` better.
- The limit of 2 can apply to both models. If it applies to both at the same time, EVREN takes about 4 chat requests of Chiron together. Summary and quiz jobs also use these requests.

Decision of the Product Owner (Burak, 22.12.2026): questions keep `deepseek-v4.1-flash` first and `gemma-4-31b` second. No change in `gateway.toml`.

Limits: one evening, one book and 14 questions, so the numbers are small. Each question went to both models at the same time, so the times include this load on the account. The script leaves out short passages (`is_short`) and does no OCR of formula pages. The application searches short passages and does this OCR, so it can choose other passages. The evaluation set of WBS-10.2 checks the quality with more questions.

### 8.5 Time of the three summary styles (WBS-8.3, 22.12.2026)

The AI evaluation (WBS-10.2, #139) made 60 summaries in two runs, and only 10 of them became a PDF. No detailed summary was completed in 20 tries. The spikes of sections 8.2 and 8.3 did not measure the three styles separately. So this measurement sent one request for each style, without the limit of 60 seconds.

Conditions: Tuesday, 23:11 to 23:21. Source: the MEB book Kimya 9, PDF pages 21 to 35 (15 pages, 11,575 tokens of passages). It used the summary prompt and the model options of the application, with `json_object`. The answers were streamed. Each model got one request at a time, and both models ran at the same time. The measurement stopped a request after 200 seconds. One run only.

| Style | `gemma-4-31b` | Output tokens | `deepseek-v4.1-flash` |
|---|---|---|---|
| Quick review | Valid JSON, 46.9 s | 853 | Not complete in 200 s |
| Detailed | Valid JSON, 79.7 s | 1,555 | Not complete in 200 s |
| Exam preparation | Valid JSON, 83.2 s | 1,727 | Not complete in 200 s |

Results:

- With 60 seconds, Chiron would stop both long summaries of this measurement before they are complete. The job would then go to `deepseek-v4.1-flash`, which was not complete after 200 seconds. Its detailed answer was also much longer: 18,151 characters at 200 seconds, and 5,397 characters for the full answer of `gemma-4-31b`.
- So the limit of 60 seconds is probably one cause of the failed summaries. The `429` answers of EVREN are another cause. A longer time-out does not remove them.

Decision of the Product Owner (Burak, 23.12.2026): the time-out of one job request is 90 seconds. The job keeps its 2 minutes (NFR-18).

- 90 seconds are enough for both long summaries of this measurement. They leave 30 seconds for the other steps ([summary-quiz.md](summary-quiz.md), section 1.1). A limit of 100 seconds leaves only 20 seconds, and the PDF compile alone can take 20 seconds.
- After a time-out of the first model, the second model has less than 30 seconds. It will rarely complete a job in this time. Burak and Metin accept this. After a quick error, for example `429` or `5xx`, the second model still has most of the time.
- The limit applies to all job requests, also to quizzes and to the steps of the study plan. The steps of one student have 90 seconds in total ([study-planner.md](study-planner.md)). So after a time-out of the first model, there is no time for the second model, and the student keeps the default steps.

Limits: one run, one book, one request at a time for each model. EVREN possibly still counted a stopped request of `deepseek-v4.1-flash` during the next one. The measurement checked only that the answer is JSON with sections. It did not run the summary check of the application or the PDF compile. The slowest summary was only 6.8 seconds under the new limit, so a busy EVREN can still stop a long summary. The next run of the evaluation (#139) checks the result.

## 9. Changes for other activities

| Change | Activity |
|---|---|
| Contract: write `ai_unavailable` as an example code of the `error` event of `askQuestion` and of `Job.error_code` | WBS-1.1 (small contract PR) |
| Architecture note, section 6: link the open point "Monthly token limit" to section 5.3 of this note | This PR |
| Mocked providers that can return `429`, `5xx`, an EVREN quota error, a slow first part and a broken stream | WBS-8.2 (Berkay) |

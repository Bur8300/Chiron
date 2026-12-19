import { useMaterialRequest } from "./useMaterialRequest";
import { useEffect, useState } from "react";
import type { components } from "../api/generated/schema";
import { useAuth } from "../app/auth-context";
import { tr } from "../i18n/tr";

type Schema = components["schemas"];
const copy = tr.materials;

function Citation({ citation }: { citation: Schema["Citation"] }) {
  const { api } = useAuth();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const startRequest = useMaterialRequest();
  const [error, setError] = useState(false);
  const { page, slide, heading } = citation.location;
  async function show() {
    if (text) {
      setText("");
      return;
    }
    setBusy(true);
    setError(false);
    try {
      const { data } = await api.client.GET("/api/v1/passages/{passage_id}", {
        signal: startRequest(),
        params: { path: { passage_id: citation.passage_id } },
      });
      if (data) setText(data.text);
      else setError(true);
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div>
      <button
        className="text-button text-left text-(--primary-dark)"
        disabled={busy}
        aria-expanded={!!text}
        onClick={show}
      >
        {citation.source_file_name} ·{" "}
        {page
          ? copy.page + " " + page
          : slide
            ? copy.slide + " " + slide
            : heading || copy.passage}
      </button>
      {error && <p role="alert">{copy.loadError}</p>}
      {text && (
        <blockquote className="border-l-4 border-(--primary) p-3 whitespace-pre-wrap">
          {text}
        </blockquote>
      )}
    </div>
  );
}

export function QuizPanel({ id, close }: { id: string; close: () => void }) {
  const { api } = useAuth();
  const [quiz, setQuiz] = useState<Schema["Quiz"]>();
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [attempt, setAttempt] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const startRequest = useMaterialRequest();
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    api.client
      .GET("/api/v1/quizzes/{quiz_id}", {
        params: { path: { quiz_id: id } },
        signal,
      })
      .then(({ data }) => {
        if (signal.aborted) return;
        if (
          !data ||
          data.job.status !== "done" ||
          (data.submitted && !data.result)
        ) {
          setError(copy.loadError);
          return;
        }
        setQuiz(data);
      })
      .catch(() => {
        if (!signal.aborted) setError(copy.loadError);
      });
    return () => controller.abort();
  }, [api, id, attempt]);
  async function submit() {
    if (!quiz || quiz.submitted || busy || error) return;
    setBusy(true);
    try {
      const { data, error } = await api.client.POST(
        "/api/v1/quizzes/{quiz_id}/submission",
        {
          params: { path: { quiz_id: id } },
          signal: startRequest(),
          body: {
            answers: Object.entries(answers).map(
              ([question_id, option_id]) => ({ question_id, option_id }),
            ),
          },
        },
      );
      if (data) setQuiz({ ...quiz, submitted: true, result: data });
      else setError(error?.detail || copy.submissionError);
    } catch {
      setError(copy.submissionError);
    } finally {
      setBusy(false);
    }
  }
  const result = quiz?.result;
  return (
    <section className="grid min-w-0 gap-4">
      <div>
        <button className="text-button" disabled={busy} onClick={close}>
          {copy.close}
        </button>
      </div>
      {error ? (
        <div role="alert">
          {error}{" "}
          <button
            className="text-button"
            onClick={() => {
              setError("");
              setQuiz(undefined);
              setAttempt((n) => n + 1);
            }}
          >
            {copy.reopen}
          </button>
        </div>
      ) : !quiz ? (
        <p role="status">{copy.loading}</p>
      ) : (
        <>
          {result ? (
            <div
              className="grid gap-2 rounded-xl bg-(--soft) p-5"
              role="status"
            >
              <h2 className="text-2xl font-bold text-(--primary-dark)">
                {copy.score} %{result.score}
              </h2>
              {result.topic_scores.map((row) => (
                <p key={row.topic.id}>
                  {row.topic.name} · {row.correct}/{row.total}
                </p>
              ))}
            </div>
          ) : (
            <p>{copy.instructions}</p>
          )}
          {quiz.questions.map((q, i) => {
            const graded = result?.questions.find(
              (row) => row.question_id === q.id,
            );
            const label = (optionId: string | null) =>
              q.options.find((option) => option.id === optionId)?.text ??
              copy.blank;
            return (
              <div
                key={q.id}
                className="rounded-xl border border-(--border) bg-(--surface) p-5"
              >
                <fieldset className="min-w-0" disabled={busy || !!result}>
                  <legend className="mb-2 font-bold">
                    <span className="mb-2 block text-sm text-(--primary-dark)">
                      {i + 1} / {quiz.questions.length} · {q.topic.name}
                    </span>
                    {q.text}
                  </legend>
                  {q.options.map((option) => (
                    <label
                      key={option.id}
                      className="flex min-h-11 items-center gap-3 py-2"
                    >
                      <input
                        className="size-5 shrink-0 accent-(--primary)"
                        type="radio"
                        name={q.id}
                        checked={
                          (graded
                            ? graded.selected_option_id
                            : answers[q.id]) === option.id
                        }
                        onChange={() =>
                          setAnswers({ ...answers, [q.id]: option.id })
                        }
                      />
                      {option.text}
                    </label>
                  ))}
                </fieldset>
                {graded && (
                  <div className="mt-3 border-t border-(--border) pt-3">
                    <p>
                      {copy.answer} · {label(graded.selected_option_id)}
                    </p>
                    <strong>
                      {copy.correct} · {label(graded.correct_option_id)}
                    </strong>
                    {graded.citation ? (
                      <Citation citation={graded.citation} />
                    ) : (
                      <p>{copy.missing}</p>
                    )}
                  </div>
                )}
              </div>
            );
          })}
          {!result && (
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p>
                {copy.answered} · {Object.keys(answers).length}/
                {quiz.questions.length}
              </p>
              <button
                className="primary-button"
                disabled={busy}
                onClick={submit}
              >
                {busy ? copy.sending : copy.submit}
              </button>
            </div>
          )}
        </>
      )}
    </section>
  );
}

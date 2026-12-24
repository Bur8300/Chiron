import { useMaterialRequest } from "./useMaterialRequest";
import { lazy, Suspense, useEffect, useRef, useState } from "react";
import type { components } from "../api/generated/schema";
import { useAuth } from "../app/auth-context";
import { tr } from "../i18n/tr";

type Schema = components["schemas"];
const copy = tr.materials;

import { Citation } from "../components/Citation";
const StudyMarkdown = lazy(() => import("../components/StudyMarkdown"));

export function QuizPanel({ id, close }: { id: string; close: () => void }) {
  const { api } = useAuth();
  const [quiz, setQuiz] = useState<Schema["Quiz"]>();
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [attempt, setAttempt] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const score = useRef<HTMLHeadingElement>(null);
  const [sent, setSent] = useState(false);
  useEffect(() => {
    // The submit button is below the questions, and the score is above them.
    if (!sent) return;
    score.current?.focus({ preventScroll: true });
    score.current?.scrollIntoView?.({ block: "center" });
  }, [sent]);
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
      if (data) {
        setQuiz({ ...quiz, submitted: true, result: data });
        setSent(true);
      } else setError(error?.detail || copy.submissionError);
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
        <Suspense fallback={<p role="status">{copy.loading}</p>}>
          {result ? (
            <div
              className="grid gap-2 rounded-xl bg-(--soft) p-5"
              role="status"
            >
              <h2
                ref={score}
                tabIndex={-1}
                className="text-2xl font-bold text-(--primary-dark) outline-none"
              >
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
              <div key={q.id} className="study-panel p-5">
                <fieldset className="min-w-0" disabled={busy || !!result}>
                  <legend className="mb-2 font-bold">
                    <span className="mb-2 block text-sm text-(--primary-dark)">
                      {i + 1} / {quiz.questions.length} · {q.topic.name}
                    </span>
                    {graded && (
                      <span
                        className={
                          graded.is_correct
                            ? "mb-2 flex items-center gap-1 text-sm text-emerald-800"
                            : "mb-2 flex items-center gap-1 text-sm text-(--error)"
                        }
                      >
                        <svg
                          aria-hidden="true"
                          width="18"
                          height="18"
                          viewBox="0 0 20 20"
                          fill="none"
                          stroke="currentColor"
                          strokeWidth="2"
                          strokeLinecap="round"
                          strokeLinejoin="round"
                        >
                          <circle cx="10" cy="10" r="9" />
                          <path
                            d={
                              graded.is_correct
                                ? "m5.5 10 3 3 6-6"
                                : "m7 7 6 6 M13 7l-6 6"
                            }
                          />
                        </svg>
                        {graded.is_correct ? copy.right : copy.wrong}
                      </span>
                    )}
                    {q.difficulty && (
                      <span className="mb-2 block w-fit rounded-full bg-(--soft) px-2 text-sm">
                        {tr.studyUI.difficulty[q.difficulty]}
                      </span>
                    )}
                    <StudyMarkdown text={q.text} />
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
                      <StudyMarkdown text={option.text} />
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
        </Suspense>
      )}
    </section>
  );
}

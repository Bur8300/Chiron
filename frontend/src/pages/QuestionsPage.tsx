import { useEffect, useRef, useState } from "react";
import { useAuth } from "../app/auth-context";
import { ApiError } from "../api/problem";
import { tr } from "../i18n/tr";
import type { components } from "../api/generated/schema";

type Schema = components["schemas"];
type Answer = Schema["QuestionAnswer"];
const t = tr.qa;
const panel = "rounded-2xl border border-(--border) bg-white p-4 sm:p-6";
const field = "w-full rounded-xl border border-(--input-border) bg-white p-3";

function Citation({ item }: { item: Schema["Citation"] }) {
  const { api } = useAuth();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const { page, slide, heading } = item.location;
  const location = page
    ? t.page + " " + page
    : slide
      ? t.slide + " " + slide
      : heading;
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    const { signal } = controller;
    api.client
      .GET("/api/v1/passages/{passage_id}", {
        params: { path: { passage_id: item.passage_id } },
        signal,
      })
      .then(({ data }) => {
        if (!signal.aborted)
          setText(
            data &&
              data.source_id === item.source_id &&
              data.id === item.passage_id
              ? data.text
              : t.passageError,
          );
      })
      .catch(() => {
        if (!signal.aborted) setText(t.passageError);
      });
    return () => controller.abort();
  }, [open, api, item]);
  return (
    <div>
      <button
        className="min-h-11 text-left font-semibold text-(--primary) underline underline-offset-4"
        aria-expanded={open}
        onClick={() => {
          setText("");
          setOpen(!open);
        }}
      >
        [{item.marker}] {item.source_file_name} · {location}
        {open && " · " + t.close}
      </button>
      {open && (
        <blockquote
          role="status"
          aria-label={t.passage}
          className="whitespace-pre-wrap border-l-4 border-(--primary) bg-(--soft) p-3"
        >
          {text || t.loading}
        </blockquote>
      )}
    </div>
  );
}

function Exchange({ answer }: { answer: Answer }) {
  return (
    <article className="grid min-w-0 gap-3 wrap-anywhere">
      <h3 className="max-w-[90%] justify-self-end rounded-2xl rounded-tr-sm bg-(--soft) px-4 py-3">
        {answer.question}
      </h3>
      <div className={panel}>
        <p className="whitespace-pre-wrap">
          {answer.has_answer ? answer.answer : t.noAnswer}
        </p>
        {answer.has_answer &&
          answer.citations.map((c) => <Citation key={c.marker} item={c} />)}
      </div>
    </article>
  );
}

function CourseQuestions({ course }: { course: string }) {
  const { api } = useAuth();
  const [sources, setSources] = useState<Schema["Source"][]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [answers, setAnswers] = useState<Answer[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [reload, setReload] = useState(0);
  const [draft, setDraft] = useState("");
  const [partial, setPartial] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [older, setOlder] = useState<"idle" | "loading" | "error">("idle");
  const active = useRef<AbortController | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    active.current = controller;
    const { signal } = controller;
    const params = { path: { course_id: course } };
    Promise.all([
      api.client.GET("/api/v1/courses/{course_id}/sources", { params, signal }),
      api.client.GET("/api/v1/courses/{course_id}/questions", {
        params,
        signal,
      }),
    ])
      .then(([files, history]) => {
        if (signal.aborted) return;
        if (!files.data || !history.data) throw new Error();
        setSources(files.data.filter((s) => s.status === "ready"));
        setAnswers(history.data.items);
        setCursor(history.data.next_cursor);
      })
      .catch(() => {
        if (!signal.aborted) setFailed(true);
      })
      .finally(() => {
        if (!signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [api, course, reload]);

  async function more() {
    const signal = active.current?.signal;
    if (!cursor || !signal || signal.aborted || older === "loading") return;
    setOlder("loading");
    try {
      const { data } = await api.client.GET(
        "/api/v1/courses/{course_id}/questions",
        { params: { path: { course_id: course }, query: { cursor } }, signal },
      );
      if (signal.aborted) return;
      if (!data) throw new Error();
      setAnswers((current) => [
        ...current,
        ...data.items.filter(
          (a) => !current.some((existing) => existing.id === a.id),
        ),
      ]);
      setCursor(data.next_cursor);
      setOlder("idle");
    } catch {
      if (!signal.aborted) setOlder("error");
    }
  }

  const busy = partial !== null;
  const disabled = busy || selected.length === 0 || !draft.trim();
  async function send() {
    const signal = active.current?.signal;
    if (disabled || !signal || signal.aborted) return;
    setError("");
    setPartial("");
    try {
      for await (const event of api.askQuestion(
        course,
        { source_ids: selected, question: draft.trim() },
        signal,
      )) {
        if (signal.aborted) return;
        if (event.event === "answer.delta") {
          const chunk = event.data.text;
          setPartial((value) => (value ?? "") + chunk);
        }
        if (event.event === "answer.done") {
          const answer = event.data;
          setAnswers((list) => [
            answer,
            ...list.filter((a) => a.id !== answer.id),
          ]);
          setDraft("");
        }
      }
    } catch (reason) {
      if (signal.aborted) return;
      const problem = reason instanceof ApiError ? reason.problem : undefined;
      if (problem?.code === "token_limit_reached") {
        const date = new Date(problem.resets_at ?? "");
        setError(
          Number.isNaN(date.getTime())
            ? t.limit
            : t.limit +
                " " +
                t.reset +
                " " +
                date.toLocaleDateString("tr-TR", {
                  dateStyle: "long",
                  timeZone: "Europe/Istanbul",
                }),
        );
      } else if (
        problem?.code === "source_not_ready" ||
        problem?.code === "source_not_found"
      ) {
        setSelected([]);
        setLoading(true);
        setReload((n) => n + 1);
        setError(t.changed);
      } else setError(t.failed);
    } finally {
      if (!signal.aborted) setPartial(null);
    }
  }
  if (loading) return <p role="status">{t.loading}</p>;
  if (failed)
    return (
      <p role="alert">
        {t.loadError}{" "}
        <button
          className="text-button"
          onClick={() => {
            setLoading(true);
            setFailed(false);
            setReload((n) => n + 1);
          }}
        >
          {t.retry}
        </button>
      </p>
    );
  return (
    <div className="grid min-w-0 gap-5">
      <form
        className={panel + " grid min-w-0 gap-4"}
        onSubmit={(e) => {
          e.preventDefault();
          void send();
        }}
      >
        <fieldset disabled={busy} className="min-w-0">
          <legend className="font-semibold">{t.sources}</legend>
          <div className="mt-2 flex flex-wrap gap-2">
            {sources.map((s) => (
              <label
                key={s.id}
                className="flex min-h-11 min-w-0 cursor-pointer items-center gap-2 rounded-xl border border-(--border) px-3 has-checked:bg-(--soft)"
              >
                <input
                  className="size-4 shrink-0 accent-(--primary)"
                  type="checkbox"
                  checked={selected.includes(s.id)}
                  onChange={(e) =>
                    setSelected(
                      e.target.checked
                        ? [...selected, s.id]
                        : selected.filter((id) => id !== s.id),
                    )
                  }
                />
                <span className="wrap-anywhere">{s.file_name}</span>
              </label>
            ))}
          </div>
        </fieldset>
        {sources.length === 0 ? (
          <p role="status">{t.sourcesEmpty}</p>
        ) : (
          <>
            <label className="grid gap-2 font-semibold">
              {t.question}
              <textarea
                className={field + " font-normal"}
                rows={3}
                placeholder={t.placeholder}
                value={draft}
                disabled={busy}
                onChange={(e) => setDraft(e.target.value)}
              />
            </label>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <span className="text-sm text-(--muted)">
                {selected.length === 0 ? t.select : ""}
              </span>
              <button
                type="submit"
                className="primary-button"
                disabled={disabled}
              >
                {t.send}
              </button>
            </div>
          </>
        )}
        {error && <p role="alert">{error}</p>}
      </form>
      {busy && (
        <div className={panel + " wrap-anywhere"}>
          <p role="status">{t.pending}</p>
          {partial}
        </div>
      )}
      {answers.length > 0 && (
        <section aria-label={t.history} className="grid min-w-0 gap-5">
          <h2>{t.history}</h2>
          {answers.map((a) => (
            <Exchange key={a.id} answer={a} />
          ))}
        </section>
      )}
      {older === "error" && <p role="alert">{t.loadError}</p>}
      {cursor && (
        <button
          className="text-button"
          disabled={older === "loading"}
          onClick={() => void more()}
        >
          {older === "loading" ? t.loading : t.older}
        </button>
      )}
    </div>
  );
}

export function QuestionsPage() {
  const { api } = useAuth();
  const [courses, setCourses] = useState<Schema["CourseSummary"][]>();
  const [course, setCourse] = useState("");
  const [failed, setFailed] = useState(false);
  const [reload, setReload] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    api.client
      .GET("/api/v1/courses", { signal })
      .then(({ data }) => {
        if (signal.aborted) return;
        if (!Array.isArray(data)) throw new Error();
        setCourses(data);
        setCourse(data[0]?.id ?? "");
      })
      .catch(() => {
        if (!signal.aborted) setFailed(true);
      });
    return () => controller.abort();
  }, [api, reload]);
  return (
    <div className="page-content">
      <div className="page-heading">
        <h1 tabIndex={-1}>{tr.pages.questions.title}</h1>
        <p className="page-description">{tr.pages.questions.description}</p>
      </div>
      <div className="grid min-w-0 max-w-3xl gap-5">
        {failed ? (
          <p role="alert">
            {t.loadError}{" "}
            <button
              className="text-button"
              onClick={() => {
                setFailed(false);
                setReload((n) => n + 1);
              }}
            >
              {t.retry}
            </button>
          </p>
        ) : !courses ? (
          <p role="status">{t.loading}</p>
        ) : courses.length === 0 ? (
          <p>{t.coursesEmpty}</p>
        ) : (
          <>
            <label className="grid max-w-sm gap-2 font-semibold">
              {t.course}
              <select
                value={course}
                onChange={(e) => setCourse(e.target.value)}
                className={field}
              >
                {courses.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </label>
            <CourseQuestions key={course} course={course} />
          </>
        )}
      </div>
    </div>
  );
}

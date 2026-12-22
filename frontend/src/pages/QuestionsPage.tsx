import { Link } from "react-router";
import { useEffect, useRef, useState } from "react";
import { useAuth } from "../app/auth-context";
import { ApiError } from "../api/problem";
import { tr } from "../i18n/tr";
import type { components } from "../api/generated/schema";

type Schema = components["schemas"];
type Answer = Schema["QuestionAnswer"];
const t = tr.qa;
const panel = "leading-7";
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
          className="whitespace-pre-wrap rounded-lg bg-(--soft) p-3"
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
        const ready = files.data.filter((s) => s.status === "ready");
        setSources(ready);
        if (ready.length === 1 && !reload) setSelected([ready[0].id]);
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
        className="min-w-0 rounded-3xl border border-(--border) bg-white p-4 shadow-sm focus-within:border-(--primary) sm:p-5"
        onSubmit={(e) => {
          e.preventDefault();
          void send();
        }}
      >
        {selected.length > 0 && (
          <div className="mb-3 flex flex-wrap gap-2">
            {sources.filter((s) => selected.includes(s.id)).map((s) => (
              <button key={s.id} type="button" disabled={busy}
                title={s.file_name} aria-label={t.remove + " " + s.file_name}
                className="flex min-h-11 max-w-full items-center gap-2 rounded-xl bg-(--soft) px-3 text-sm text-(--primary)"
                onClick={() => setSelected(selected.filter((id) => id !== s.id))}>
                <svg aria-hidden="true" width="18" height="18" className="shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6"><path d="M5 2h9l5 5v15H5zM14 2v6h5M8 12h8m-8 4h6"/></svg>
                <span className="truncate">{s.file_name}</span>
                <span aria-hidden="true" className="text-lg">×</span>
              </button>
            ))}
          </div>
        )}
        {sources.length === 0 ? (
          <div className="grid gap-3">
            <p role="status">{t.sourcesEmpty}</p>
            <Link className="text-button" to={"/ogrenci/kaynaklar?course=" + encodeURIComponent(course)}>{t.manage}</Link>
          </div>
        ) : (
          <>
            <label>
              <span className="sr-only">{t.question}</span>
              <textarea
                className="block w-full resize-none bg-transparent px-1 py-2 text-base leading-7"
                rows={3} placeholder={t.placeholder} value={draft} disabled={busy}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault();
                    if (!disabled) e.currentTarget.form?.requestSubmit();
                  }
                }}
                onChange={(e) => setDraft(e.target.value)}
              />
            </label>
            <div className="mt-3 flex items-start justify-between gap-2">
              <details className="min-w-0 grow">
                <summary className="inline-flex min-h-11 cursor-pointer list-none items-center gap-2 rounded-full border border-(--border) px-4 text-sm font-semibold hover:bg-(--soft)">
                  <span aria-hidden="true" className="text-xl font-normal">+</span>
                  {selected.length ? selected.length + " " + t.selected : t.select}
                </summary>
                <fieldset disabled={busy} className="mt-3 max-h-56 min-w-0 overflow-auto">
                  <legend className="text-sm text-(--muted)">{t.sources}</legend>
                  {sources.map((s) => (
                    <label key={s.id} className="flex min-h-11 cursor-pointer items-center gap-3 text-sm">
                      <input className="size-4 shrink-0 accent-(--primary)" type="checkbox"
                        checked={selected.includes(s.id)}
                        onChange={(e) => setSelected(e.target.checked ? [...selected, s.id] : selected.filter((id) => id !== s.id))}
                      />
                      <span className="wrap-anywhere">{s.file_name}</span>
                    </label>
                  ))}
                </fieldset>
                <Link className="text-button" to={"/ogrenci/kaynaklar?course=" + encodeURIComponent(course)}>{t.manage}</Link>
              </details>
              <button type="submit" disabled={disabled} title={t.send} aria-label={t.send}
                className="grid size-11 shrink-0 place-items-center rounded-full bg-(--primary) text-white disabled:bg-(--soft) disabled:text-(--muted)">
                <svg aria-hidden="true" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M12 20V4m-7 7 7-7 7 7"/></svg>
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
    <div className="page-content mx-auto w-full max-w-3xl">
      <div className="page-heading">
        <h1 tabIndex={-1}>{tr.pages.questions.title}</h1>
        <p className="page-description">{tr.pages.questions.description}</p>
      </div>
      <div className="mt-7 grid min-w-0 gap-5">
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
            <label className="flex items-center gap-3 text-sm font-semibold">
              {t.course}
              <select
                value={course}
                onChange={(e) => setCourse(e.target.value)}
                className={field + " max-w-56"}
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

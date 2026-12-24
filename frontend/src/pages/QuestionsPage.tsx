import { registerBackHandler } from "../mobile/back-stack";
import { EmptyState } from "../components/EmptyState";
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


import { shortName } from "../components/short-name";
import { RichText, Budget } from "../components/StudyTools";
const ui = tr.studyUI;
function Exchange({ answer, course, sources }: { answer: Answer; course: string; sources: Schema["Source"][] }) {
  const [copied, setCopied] = useState(false);
  const [failed, setFailed] = useState(false);
  const query = "?course=" + encodeURIComponent(course);
  return (
    <article className="grid min-w-0 gap-4 wrap-anywhere">
      <h3 className="justify-self-end max-w-[90%] rounded-2xl bg-(--soft) p-4">
        {answer.question}
      </h3>
      <div className="answer">
        <RichText
          text={answer.has_answer ? answer.answer : t.noAnswer}
          ownedSourceIds={sources.filter((s) => !s.shared_by).map((s) => s.id)}
          citations={answer.has_answer ? answer.citations : []}
        />
        {answer.has_answer && (
          <div className="flex items-center gap-4 flex-wrap text-sm mt-4 text-(--primary-dark)">
            <button
              className="min-h-11"
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(answer.answer);
                  setCopied(true);
                  setFailed(false);
                } catch {
                  setFailed(true);
                }
              }}
            >
              {copied ? ui.copied : ui.copy}
            </button>
            <Link
              state={{ sourceIds: answer.source_ids }}
              to={"/ogrenci/ozetler" + query}
            >
              {ui.summary}
            </Link>
            <Link
              state={{ sourceIds: answer.source_ids }}
              to={"/ogrenci/sinavlar" + query}
            >
              {ui.quiz}
            </Link>
          </div>
        )}
        {failed && <p role="alert">{ui.copyFailed}</p>}
      </div>
    </article>
  );
}

function CourseQuestions({
  course,
  name,
  selector,
}: {
  course: string;
  name: string;
  selector: React.ReactNode;
}) {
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
  const [threads, setThreads] = useState<Schema["ConversationSummary"][]>([]);
  const [current, setCurrent] = useState<string>();
  const [historyTab, setHistoryTab] = useState(false);
  const [switching, setSwitching] = useState(false);
  const [legacy, setLegacy] = useState(false);
  const rail = useRef<HTMLDialogElement>(null);
  const [opened, setOpened] = useState(0);
  const thread = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const column = thread.current;
    if (!opened || !column || typeof ResizeObserver === "undefined") return;
    // Markdown, fonts and a new answer can change the height. Show the end above the question box.
    const observer = new ResizeObserver(() => {
      if (column.getBoundingClientRect().bottom > window.innerHeight)
        column.scrollIntoView({ block: "end" });
    });
    observer.observe(column);
    // Stop when the student scrolls up, away from the end. A tap or a key press does not stop it.
    let last = window.scrollY;
    const onScroll = () => {
      const up = window.scrollY < last;
      last = window.scrollY;
      if (up && column.getBoundingClientRect().bottom > window.innerHeight + 1)
        observer.disconnect();
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      observer.disconnect();
      window.removeEventListener("scroll", onScroll);
    };
  }, [opened]);
  const [mobileOpen, setMobileOpen] = useState(false);
  useEffect(() => {
    if (mobileOpen)
      return registerBackHandler(() => {
        rail.current?.close();
        return true;
      });
  }, [mobileOpen]);
  useEffect(() => {
    if (!mobileOpen) return;
    const query = window.matchMedia("(min-width:901px)");
    const close = () => rail.current?.close();
    query.addEventListener("change", close);
    return () => query.removeEventListener("change", close);
  }, [mobileOpen]);
  const active = useRef<AbortController | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    active.current = controller;
    const { signal } = controller;
    const params = { path: { course_id: course } };
    Promise.all([
      api.client.GET("/api/v1/courses/{course_id}/sources", { params, signal }),
      api.client.GET("/api/v1/courses/{course_id}/conversations", {
        params,
        signal,
      }),
    ])
      .then(async ([files, history]) => {
        if (signal.aborted) return;
        if (!files.data) throw new Error();
        const ready = files.data.filter((s) => s.status === "ready");
        setSources(ready);
        if (!reload) setSelected(ready.map((s) => s.id));
        if (Array.isArray(history.data)) {
          setThreads(history.data);
        } else if (
          history.response.status === 404 ||
          history.response.status === 405
        ) {
          const result = await api.client.GET(
            "/api/v1/courses/{course_id}/questions",
            { params, signal },
          );
          if (signal.aborted) return;
          if (!result.data) throw new Error();
          setLegacy(true);
          setAnswers(result.data.items);
          setCursor(result.data.next_cursor);
        } else throw new Error();
      })
      .catch(() => {
        if (!signal.aborted) setFailed(true);
      })
      .finally(() => {
        if (!signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [api, course, reload]);

  async function change(id?: string) {
    if (busy || switching || older === "loading") return;
    const signal = active.current?.signal;
    setSwitching(true);
    setError("");
    try {
      const data = id
        ? (
            await api.client.GET(
              "/api/v1/conversations/{conversation_id}/questions",
              { params: { path: { conversation_id: id } }, signal },
            )
          ).data
        : { items: [], next_cursor: null };
      if (!data) throw new Error();
      if (signal?.aborted) return;
      setAnswers(data.items);
      setCursor(data.next_cursor);
      setCurrent(id);
      setOpened((n) => (id ? n + 1 : 0));
      setHistoryTab(false);
      setDraft("");
      setOlder("idle");
      rail.current?.close();
    } catch {
      if (!signal?.aborted) setError(t.loadError);
    } finally {
      setSwitching(false);
    }
  }
  async function manage(row: Schema["ConversationSummary"], remove: boolean) {
    const title = remove ? "" : window.prompt(ui.rename, row.title)?.trim();
    if (remove ? !window.confirm(ui.confirm) : !title) return;
    const params = { path: { conversation_id: row.id } };
    const signal = active.current?.signal;
    setSwitching(true);
    try {
      if (remove) {
        const result = await api.client.DELETE(
          "/api/v1/conversations/{conversation_id}",
          { params, signal },
        );
        if (!result.response.ok) throw new Error();
        setThreads((rows) => rows.filter((x) => x.id !== row.id));
        if (row.id === current) {
          setAnswers([]);
          setCurrent(undefined);
          setCursor(null);
          setDraft("");
        }
      } else if (title) {
        const { data } = await api.client.PATCH(
          "/api/v1/conversations/{conversation_id}",
          { params, signal, body: { title } },
        );
        if (!data) throw new Error();
        setThreads((rows) => rows.map((x) => (x.id === row.id ? data : x)));
      }
    } catch {
      if (!signal?.aborted) setError(t.failed);
    } finally {
      setSwitching(false);
    }
  }
  async function more() {
    const signal = active.current?.signal;
    if (!cursor || !signal || signal.aborted || older === "loading") return;
    setOpened(0); // The student reads the start of the conversation now.
    setOlder("loading");
    try {
      const { data } = current
        ? await api.client.GET(
            "/api/v1/conversations/{conversation_id}/questions",
            {
              params: { path: { conversation_id: current }, query: { cursor } },
              signal,
            },
          )
        : await api.client.GET("/api/v1/courses/{course_id}/questions", {
            params: { path: { course_id: course }, query: { cursor } },
            signal,
          });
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

  const busy = partial !== null || switching;
  const disabled = busy || selected.length === 0 || !draft.trim();
  async function send() {
    const signal = active.current?.signal;
    if (disabled || !signal || signal.aborted) return;
    setError("");
    setPartial("");
    setOpened((n) => n + 1);
    try {
      for await (const event of api.askQuestion(
        course,
        {
          source_ids: selected,
          question: draft.trim(),
          ...(current ? { conversation_id: current } : {}),
        },
        signal,
      )) {
        if (signal.aborted) return;
        if (event.event === "answer.delta") {
          const chunk = event.data.text;
          setPartial((value) => (value ?? "") + chunk);
        }
        if (event.event === "answer.done") {
          const answer = event.data;
          if (answer.conversation_id) {
            setCurrent(answer.conversation_id);
            void api.client
              .GET("/api/v1/courses/{course_id}/conversations", {
                params: { path: { course_id: course } },
                signal,
              })
              .then(({ data }) => {
                if (!signal.aborted && data) setThreads(data);
              })
              .catch(() => {});
          }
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
  const controls = (
    <div className="grid gap-4 min-w-0">
      {selector}
      {!legacy && (
        <button
          disabled={busy}
          className="primary-button"
          onClick={() => void change()}
        >
          {ui.fresh}
        </button>
      )}
      <div className="flex gap-2">
        <button
          className="choice"
          aria-pressed={!historyTab}
          onClick={() => setHistoryTab(false)}
        >
          {ui.files}
        </button>
        {!legacy && (
          <button
            className="choice"
            aria-pressed={historyTab}
            onClick={() => setHistoryTab(true)}
          >
            {ui.threads}
          </button>
        )}
      </div>
      {historyTab ? (
        <fieldset
          disabled={busy || older === "loading"}
          className="grid gap-3 min-w-0"
        >
          {threads.map((row) => (
            <div
              key={row.id}
              className="grid gap-2 border-b border-(--border) pb-3"
            >
              <button
                className="text-left font-semibold wrap-anywhere"
                aria-pressed={current === row.id}
                onClick={() => void change(row.id)}
              >
                {row.title}
              </button>
              <div className="flex justify-between text-xs">
                <button
                  className="min-h-11"
                  onClick={() => void manage(row, false)}
                >
                  {ui.rename}
                </button>
                <button
                  className="min-h-11"
                  onClick={() => void manage(row, true)}
                >
                  {ui.erase}
                </button>
              </div>
            </div>
          ))}
          {!threads.length && <p>{ui.noThreads}</p>}
        </fieldset>
      ) : (
        <>
          <fieldset disabled={busy} className="grid gap-3 min-w-0">
            <legend className="font-semibold mb-2">{ui.files}</legend>
            {sources.length > 0 && (
              <button
                className="text-button justify-self-start"
                onClick={() =>
                  setSelected(
                    selected.length === sources.length
                      ? []
                      : sources.map((x) => x.id),
                  )
                }
              >
                {selected.length === sources.length ? ui.clear : ui.selectAll}
              </button>
            )}
            {[true, false].map((shared) => {
              const group = sources.filter(
                (f) => Boolean(f.shared_by) === shared,
              );
              return group.length ? (
                <div key={String(shared)}>
                  <strong>{shared ? ui.shared : ui.own}</strong>
                  {group.map((file) => (
                    <label
                      className="flex min-h-11 gap-2 items-center text-sm"
                      key={file.id}
                      title={file.file_name}
                    >
                      <input
                        type="checkbox"
                        checked={selected.includes(file.id)}
                        onChange={(e) =>
                          setSelected(
                            e.target.checked
                              ? [...selected, file.id]
                              : selected.filter((id) => id !== file.id),
                          )
                        }
                      />
                      <span className="wrap-anywhere">
                        {shortName(file.file_name)}
                      </span>
                    </label>
                  ))}
                </div>
              ) : null;
            })}
          </fieldset>
          <Link
            className="text-button"
            to={"/ogrenci/kaynaklar?course=" + encodeURIComponent(course)}
          >
            {ui.upload}
          </Link>
        </>
      )}
    </div>
  );
  return (
    <div className="study-workspace">
      <aside className="study-rail">{controls}</aside>
      <dialog
        className="study-drawer"
        ref={rail}
        onClose={() => setMobileOpen(false)}
        aria-label={ui.files}
      >
        <form method="dialog">
          <button className="choice mb-3">{ui.done}</button>
        </form>
        {mobileOpen && controls}
      </dialog>
      <div ref={thread} className="min-w-0 grid gap-5 content-start">
        <button
          className="choice study-mobile"
          onClick={() => {
            setMobileOpen(true);
            rail.current?.showModal();
          }}
        >
          {ui.files} {legacy ? "" : "· " + ui.threads}
        </button>
        {cursor && (
          <button
            className="text-button"
            disabled={busy || older === "loading"}
            onClick={() => void more()}
          >
            {t.older}
          </button>
        )}
        {older === "error" && <p role="alert">{t.loadError}</p>}
        {!answers.length && sources.length > 0 && !busy && (
          <div className="grid gap-3 py-6">
            <h2 className="text-2xl font-semibold">{name}</h2>
            {ui.prompts(name).map((q) => (
              <button
                className="choice text-left"
                key={q}
                onClick={() => {
                  setDraft(q);
                  document.getElementById("question-text")?.focus();
                }}
              >
                {q}
              </button>
            ))}
          </div>
        )}
        <section aria-label={t.history} className="grid min-w-0 gap-6">
          {[...answers]
            .sort((a, b) => Date.parse(a.created_at) - Date.parse(b.created_at))
            .map((a) => (
              <Exchange sources={sources} key={a.id} answer={a} course={course} />
            ))}
        </section>
        {partial !== null && (
          <div className={panel + " wrap-anywhere"}>
            <p role="status">{t.pending}</p>
            {partial}
          </div>
        )}
        <form
          className="sticky bottom-[calc(0.5rem+var(--inset-bottom))] min-w-0 rounded-3xl border border-(--border) bg-white p-4 shadow-sm focus-within:border-(--primary) sm:p-5"
          onSubmit={(e) => {
            e.preventDefault();
            void send();
          }}
        >
          {sources.length === 0 ? (
            <EmptyState title={t.sourcesEmpty} description={tr.library.limits}>
              <Link
                className="text-button"
                to={"/ogrenci/kaynaklar?course=" + encodeURIComponent(course)}
              >
                {t.manage}
              </Link>
            </EmptyState>
          ) : (
            <>
              <label>
                <span className="sr-only">{t.question}</span>
                <textarea
                  id="question-text"
                  maxLength={2000}
                  className="block w-full resize-none bg-transparent px-1 py-2 text-base leading-7"
                  rows={2}
                  placeholder={t.placeholder}
                  value={draft}
                  disabled={busy}
                  onKeyDown={(e) => {
                    if (
                      e.key === "Enter" &&
                      !e.shiftKey &&
                      !e.nativeEvent.isComposing
                    ) {
                      e.preventDefault();
                      if (!disabled) e.currentTarget.form?.requestSubmit();
                    }
                  }}
                  onChange={(e) => setDraft(e.target.value)}
                />
              </label>
              <div className="mt-3 flex items-start justify-between gap-2">
                <div className="grow">
                  <span className="text-sm">
                    {selected.length} {t.selected}
                  </span>
                  <Budget revision={answers.length} />
                </div>
                <button
                  type="submit"
                  disabled={disabled}
                  title={t.send}
                  aria-label={t.send}
                  className="grid size-11 shrink-0 place-items-center rounded-full bg-(--primary) text-white disabled:bg-(--soft) disabled:text-(--muted)"
                >
                  <svg
                    aria-hidden="true"
                    width="22"
                    height="22"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  >
                    <path d="M12 20V4m-7 7 7-7 7 7" />
                  </svg>
                </button>
              </div>
            </>
          )}
          {error && <p role="alert">{error}</p>}
        </form>
      </div>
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
    <div className="page-content mx-auto w-full">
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
            <CourseQuestions
              key={course}
              course={course}
              name={courses.find((c) => c.id === course)?.name ?? ""}
              selector={
                <label className="grid gap-2 text-sm font-semibold">
                  {t.course}
                  <select
                    value={course}
                    onChange={(e) => setCourse(e.target.value)}
                    className={field + " max-w-56"}
                  >
                    {courses.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                        {c.class_name && " · " + c.class_name}
                      </option>
                    ))}
                  </select>
                </label>
              }
            />
          </>
        )}
      </div>
    </div>
  );
}

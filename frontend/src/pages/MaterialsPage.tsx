import { useMaterialRequest } from "./useMaterialRequest";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router";
import type { components } from "../api/generated/schema";
import { useAuth } from "../app/auth-context";
import { tr } from "../i18n/tr";
import { NativeFileOpenError } from "../mobile/files";
import { QuizPanel } from "./QuizPanel";

type Schema = components["schemas"];
type Item = Schema["Summary"] | Schema["QuizSummary"];
type Page = "summaries" | "quizzes";
const copy = tr.materials;
const date = new Intl.DateTimeFormat("tr-TR", {
  dateStyle: "medium",
  timeStyle: "short",
});
const panel = "grid min-w-0 gap-4 source-picker p-6";

export function MaterialsPage({ page }: { page: Page }) {
  const { api } = useAuth();
  const [params, setParams] = useSearchParams();
  const [courses, setCourses] = useState<Schema["CourseSummary"][]>();
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    api.client
      .GET("/api/v1/courses", { signal })
      .then(({ data }) => {
        if (signal.aborted) return;
        if (Array.isArray(data)) setCourses(data);
        else setError(true);
      })
      .catch(() => {
        if (!signal.aborted) setError(true);
      });
    return () => controller.abort();
  }, [api, attempt]);
  const course =
    courses?.find((c) => c.id === params.get("course")) ?? courses?.[0];
  const title = tr.pages[page];
  return (
    <div className="page-content wrap-anywhere">
      <div className="page-heading">
        <h1 tabIndex={-1}>{title.title}</h1>
        <p className="page-description">{title.description}</p>
      </div>
      <div className="mt-7 grid gap-6">
        {error ? (
          <div role="alert">
            {copy.loadError}{" "}
            <button
              className="text-button"
              onClick={() => {
                setError(false);
                setAttempt(attempt + 1);
              }}
            >
              {copy.retry}
            </button>
          </div>
        ) : !courses ? (
          <p role="status">{copy.loading}</p>
        ) : !course ? (
          <p>{copy.noCourses}</p>
        ) : (
          <>
            <label className="grid max-w-md gap-2 font-semibold">
              {copy.course}
              <select
                className="min-w-0 study-control border border-(--input-border) p-3"
                value={course.id}
                onChange={(e) =>
                  setParams({ course: e.target.value }, { replace: true })
                }
              >
                {courses.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} · {c.class_name}
                  </option>
                ))}
              </select>
            </label>
            <Workspace
              key={page + course.id}
              courseId={course.id}
              page={page}
            />
          </>
        )}
      </div>
    </div>
  );
}

function Workspace({ courseId, page }: { courseId: string; page: Page }) {
  const { api } = useAuth();
  const { state } = useLocation();
  const quiz = page === "quizzes";
  const ui = tr.studyUI;
  const [tab, setTab] = useState<boolean>();
  const [style, setStyle] = useState<keyof typeof ui.styles>("detailed");
  const [instructions, setInstructions] = useState("");
  const [topics, setTopics] = useState<Schema["Topic"][]>([]);
  const [topicIds, setTopicIds] = useState<string[]>([]);
  useEffect(() => {
    if (quiz) return;
    const c = new AbortController();
    api.client
      .GET("/api/v1/courses/{course_id}", {
        params: { path: { course_id: courseId } },
        signal: c.signal,
      })
      .then(({ data }) => {
        if (!c.signal.aborted && data)
          setTopics(data.units.flatMap((unit) => unit.topics));
      })
      .catch(() => {});
    return () => c.abort();
  }, [api, courseId, quiz]);
  const [items, setItems] = useState<Item[]>();
  const [sources, setSources] = useState<Schema["Source"][]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [active, setActive] = useState<string>();
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState(false);
  const startRequest = useMaterialRequest();
  const path = { course_id: courseId };
  const endpoint = quiz
    ? "/api/v1/courses/{course_id}/quizzes"
    : "/api/v1/courses/{course_id}/summaries";
  useEffect(() => {
    const load = new AbortController();
    const options = {
      params: { path: { course_id: courseId } },
      signal: load.signal,
    };
    Promise.all([
      api.client.GET("/api/v1/courses/{course_id}/sources", options),
      api.client.GET(endpoint, options),
    ])
      .then(([files, history]) => {
        if (load.signal.aborted) return;
        if (!files.data || !history.data) {
          setError(
            files.error?.detail || history.error?.detail || copy.loadError,
          );
          return;
        }
        setSources(files.data);
        if (!attempt && Array.isArray(state?.sourceIds))
          setSelected(
            files.data
              .filter(
                (file) =>
                  file.status === "ready" && state.sourceIds.includes(file.id),
              )
              .map((file) => file.id),
          );
        setItems(history.data);
      })
      .catch(() => {
        if (!load.signal.aborted) setError(copy.loadError);
      });
    return () => load.abort();
  }, [api, courseId, endpoint, attempt, state]);
  const ready = sources.filter((s) => s.status === "ready");
  const assigned =
    items?.filter((item) => "submitted" in item && item.assignment_id) ?? [];
  const pending = assigned.filter(
    (item) => "submitted" in item && !item.submitted,
  ).length;
  const shared = tab ?? (quiz && assigned.length > 0);
  const archive =
    items?.filter(
      (item) =>
        ("submitted" in item ? !!item.assignment_id : !!item.is_shared) ===
        shared,
    ) ?? [];
  function refresh() {
    setSelected([]);
    setItems(undefined);
    setError("");
    setAttempt((n) => n + 1);
  }
  async function create() {
    if (!selected.length || busy) return;
    setBusy(true);
    setError("");
    try {
      const { data, error } = await api.client.POST(endpoint, {
        params: { path },
        body: {
          source_ids: selected,
          ...(!quiz
            ? {
                style,
                ...(topicIds.length ? { topic_ids: topicIds } : {}),
                ...(instructions.trim()
                  ? { custom_prompt: instructions.trim() }
                  : {}),
              }
            : {}),
        },
        signal: startRequest(),
      });
      if (!data) {
        setError(error?.detail || copy.failed);
        return;
      }
      setTab(false);
      setItems((rows) => [data, ...(rows ?? [])]);
      setSelected([]);
    } catch {
      setError(copy.uncertain);
    } finally {
      setBusy(false);
    }
  }
  if (active)
    return (
      <QuizPanel
        id={active}
        close={() => {
          setActive(undefined);
          refresh();
        }}
      />
    );
  if (!items && !error) return <p role="status">{copy.loading}</p>;
  return (
    <div className="grid items-start gap-10 lg:grid-cols-[2fr_3fr]">
      {error && (
        <div role="alert" className="col-span-full text-(--error)">
          {error}{" "}
          <button className="text-button" disabled={busy} onClick={refresh}>
            {copy.refresh}
          </button>
        </div>
      )}
      {items && (
        <>
          <section className={panel}>
            <fieldset className="min-w-0" disabled={busy}>
              <legend className="text-xl font-bold">{copy.selection}</legend>
              <p className="mt-2 mb-3 text-sm text-(--muted)">
                {ready.length
                  ? quiz
                    ? copy.quizHint
                    : copy.summaryHint
                  : copy.noSources}
              </p>
              {ready.map((s) => (
                <label
                  key={s.id}
                  className="flex min-h-11 cursor-pointer items-center gap-3 border-b border-(--border) py-2"
                >
                  <input
                    className="size-5 shrink-0 accent-(--primary)"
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
                  {s.file_name}
                </label>
              ))}
            </fieldset>
            {!quiz && (
              <fieldset className="grid gap-3 min-w-0" disabled={busy}>
                {topics.length > 0 && (
                  <>
                    <strong>{ui.topics}</strong>
                    <div className="flex flex-wrap gap-2">
                      {topics.map((t) => (
                        <button
                          className="choice"
                          key={t.id}
                          aria-pressed={topicIds.includes(t.id)}
                          onClick={() =>
                            setTopicIds(
                              topicIds.includes(t.id)
                                ? topicIds.filter((id) => id !== t.id)
                                : [...topicIds, t.id],
                            )
                          }
                        >
                          {t.name}
                        </button>
                      ))}
                    </div>
                  </>
                )}
                <strong>{ui.style}</strong>
                {Object.entries(ui.styles).map(([id, label]) => (
                  <button
                    className="choice text-left"
                    key={id}
                    aria-pressed={style === id}
                    onClick={() => setStyle(id as keyof typeof ui.styles)}
                  >
                    {style === id ? "✓ " : ""}
                    {label}
                  </button>
                ))}
                <label>
                  {ui.instruction}
                  <textarea
                    rows={3}
                    className="mt-2 w-full rounded-lg border bg-white p-3"
                    value={instructions}
                    onChange={(e) =>
                      setInstructions(
                        Array.from(e.target.value).slice(0, 800).join(""),
                      )
                    }
                  />
                </label>
                <small className="text-right">
                  {Array.from(instructions).length} / 800
                </small>
              </fieldset>
            )}
            <button
              className="primary-button"
              onClick={create}
              disabled={busy || !selected.length || error === copy.uncertain}
            >
              {busy
                ? copy.sending
                : quiz
                  ? copy.createQuiz
                  : copy.createSummary}
            </button>
            <Link
              className="text-center text-(--primary-dark) underline"
              to={"/ogrenci/kaynaklar?course=" + encodeURIComponent(courseId)}
            >
              {copy.sources}
            </Link>
          </section>
          <section className="work-list min-w-0">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-xl font-bold">
                {quiz ? copy.quizArchive : copy.summaryArchive}
              </h2>
              <button className="text-button" disabled={busy} onClick={refresh}>
                {copy.refresh}
              </button>
            </div>
            <div className="flex flex-wrap gap-2 my-3">
              {(quiz ? [true, false] : [false, true]).map((flag) => (
                <button
                  key={String(flag)}
                  className="choice"
                  aria-pressed={shared === flag}
                  onClick={() => setTab(flag)}
                >
                  {quiz
                    ? flag
                      ? ui.assigned
                      : ui.practice
                    : flag
                      ? ui.teacher
                      : ui.mine}
                  {quiz && flag && pending > 0 && (
                    <span className="ml-2 inline-block rounded-full bg-(--brand-hover) px-2 text-sm text-white">
                      <span aria-hidden="true">{pending}</span>
                      <span className="sr-only">
                        {copy.pendingCount(pending)}
                      </span>
                    </span>
                  )}
                </button>
              ))}
            </div>
            {!archive.length && <p className="text-(--muted)">{copy.empty}</p>}
            {archive.map((item) => (
              <JobRow
                key={item.id}
                item={item}
                files={item.source_ids
                  .map(
                    (id) =>
                      sources.find((s) => s.id === id)?.file_name ??
                      copy.missing,
                  )
                  .join(", ")}
                open={() => setActive(item.id)}
              />
            ))}
          </section>
        </>
      )}
    </div>
  );
}

function JobRow({
  item,
  files,
  open,
}: {
  item: Item;
  files: string;
  open: () => void;
}) {
  const { api, mobile } = useAuth();
  const [job, setJob] = useState(item.job);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [resumeTick, setResumeTick] = useState(0);
  const pollNow = useRef(false);
  const startRequest = useMaterialRequest();
  useEffect(() => {
    const onResume = () => {
      if (job.status !== "done" && job.status !== "failed") {
        setError("");
        pollNow.current = true;
        setResumeTick((n) => n + 1);
      }
    };
    window.addEventListener("chiron:resume", onResume);
    window.addEventListener("chiron:reconnect", onResume);
    return () => {
      window.removeEventListener("chiron:resume", onResume);
      window.removeEventListener("chiron:reconnect", onResume);
    };
  }, [job.status]);
  useEffect(() => {
    if (error || job.status === "done" || job.status === "failed") return;
    const controller = new AbortController();
    const { signal } = controller;
    const delay = pollNow.current ? 0 : 2000;
    pollNow.current = false;
    const timer = setTimeout(async () => {
      try {
        const { data } = await api.client.GET("/api/v1/jobs/{job_id}", {
          params: { path: { job_id: job.id } },
          signal,
        });
        if (!signal.aborted && data) setJob(data);
        else if (!signal.aborted) setError(copy.loadError);
      } catch {
        if (!signal.aborted) setError(copy.loadError);
      }
    }, delay);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [api, job, error, resumeTick]);
  async function act() {
    setBusy(true);
    setError("");
    try {
      if (job.status === "failed") {
        const { data, error } = await api.client.POST(
          "/api/v1/jobs/{job_id}/retry",
          { params: { path: { job_id: job.id } }, signal: startRequest() },
        );
        if (data) setJob(data);
        else setError(error?.detail || copy.failed);
      } else {
        const signal = startRequest();
        const { data } = await api.downloadSummary(item.id, signal);
        if (signal.aborted) return;
        if (!data) {
          setError(copy.failed);
          return;
        }
        if (mobile.files) {
          await mobile.files.openSummaryPdf(item.id, data);
        } else {
          const link = document.createElement("a");
          link.href = URL.createObjectURL(data);
          link.download = "Chiron-" + item.id + ".pdf";
          link.click();
          setTimeout(() => URL.revokeObjectURL(link.href), 1000);
        }
      }
    } catch (err) {
      if (err instanceof NativeFileOpenError && err.code === "no_viewer") {
        setError(tr.mobile.noPdfViewer);
      } else {
        setError(copy.failed);
      }
    } finally {
      setBusy(false);
    }
  }
  return (
    <article className="work-row grid gap-2 border-t border-(--border) py-5">
      <h3 className="font-semibold">{files || copy.missing}</h3>
      <div className="flex flex-wrap justify-between gap-2 text-sm">
        {"assignment_id" in item &&
          item.assignment_id &&
          "due_at" in item &&
          typeof item.due_at === "string" &&
          Number.isFinite(Date.parse(item.due_at)) && (
            <time className="choice" dateTime={item.due_at}>
              {tr.studyUI.due} · {date.format(new Date(item.due_at))}
            </time>
          )}
        <time className="text-(--muted)" dateTime={item.created_at}>
          {date.format(new Date(item.created_at))}
        </time>
        <strong role="status">{copy.status[job.status]}</strong>
      </div>
      {error && (
        <p role="alert" className="text-(--error)">
          {error}
        </p>
      )}
      {job.status === "failed" && (
        <p className="text-(--error)">{job.error_message || copy.failed}</p>
      )}
      {job.status === "done" && "submitted" in item ? (
        <button className="primary-button" onClick={open}>
          {item.submitted ? copy.review : copy.solve}
        </button>
      ) : (
        (job.status === "done" || job.status === "failed") && (
          <button className="primary-button" disabled={busy} onClick={act}>
            {job.status === "failed" ? copy.retry : copy.pdf}
          </button>
        )
      )}
    </article>
  );
}

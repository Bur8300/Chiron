import { useEffect, useState } from "react";
import type { components } from "../../api/generated/schema";
import { useAuth } from "../../app/auth-context";
import { Dialog } from "../../components/Dialog";
import { tr } from "../../i18n/tr";
import { NativeFileOpenError } from "../../mobile/files";
import { useMaterialRequest } from "../useMaterialRequest";
import { QuizPreview } from "./QuizPreview";
import { TargetPicker } from "./TargetPicker";
import { resolveTarget, type StudentRow, type TargetValue } from "./target";

type TeacherCourse = components["schemas"]["TeacherCourse"];
type Source = components["schemas"]["Source"];
type Summary = components["schemas"]["Summary"];
type TeacherQuizDraft = components["schemas"]["TeacherQuizDraft"];
type DifficultyProfile = components["schemas"]["DifficultyProfile"];
type QuizAssignmentSummary = components["schemas"]["QuizAssignmentSummary"];

const copy = tr.mentor;
const QUESTION_COUNTS = [5, 6, 7, 8, 9, 10] as const;

type MaterialDialogProps = {
  open: boolean;
  courses: TeacherCourse[];
  students: StudentRow[];
  onClose: () => void;
};

export function MaterialDialog(props: MaterialDialogProps) {
  if (!props.open) return null;
  return <MaterialDialogContent {...props} />;
}

function MaterialDialogContent({
  open,
  courses,
  students,
  onClose,
}: MaterialDialogProps) {
  const { api, mobile } = useAuth();
  const startPdfRequest = useMaterialRequest();
  const [tab, setTab] = useState<"quiz" | "summary">("quiz");
  const [courseId, setCourseId] = useState(courses[0]?.id ?? "");
  const [sources, setSources] = useState<Source[] | null>(null);
  const [selectedSources, setSelectedSources] = useState<string[]>([]);
  const [summaries, setSummaries] = useState<Summary[]>([]);

  // Quiz form + draft state
  const [profile, setProfile] = useState<DifficultyProfile>("balanced");
  const [questionCount, setQuestionCount] = useState<number>(6);
  const [quizTitle, setQuizTitle] = useState("");
  const [quizDueAtLocal, setQuizDueAtLocal] = useState("");
  const [quizTarget, setQuizTarget] = useState<TargetValue>({
    mode: courses[0]?.classes.length ? "class" : "students",
    classId: courses[0]?.classes[0]?.id ?? "",
    studentIds: [],
  });
  const [quizJob, setQuizJob] = useState<{ quizId: string; jobId: string } | null>(
    null,
  );
  const [startingQuiz, setStartingQuiz] = useState(false);
  const [draft, setDraft] = useState<TeacherQuizDraft | null>(null);
  const [published, setPublished] = useState<QuizAssignmentSummary | null>(null);

  // Summary form + job state
  const [style, setStyle] = useState<"quick_review" | "detailed" | "exam_prep">(
    "detailed",
  );
  const [customPrompt, setCustomPrompt] = useState("");
  const [summaryTarget, setSummaryTarget] = useState<TargetValue>({
    mode: courses[0]?.classes.length ? "class" : "students",
    classId: courses[0]?.classes[0]?.id ?? "",
    studentIds: [],
  });
  const [summaryJob, setSummaryJob] = useState<{
    summaryId: string;
    jobId: string;
  } | null>(null);
  const [readySummaryId, setReadySummaryId] = useState<string>("");

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const activeCourse = courses.find((c) => c.id === courseId) ?? courses[0];
  const readySources = (sources ?? []).filter((s) => s.status === "ready");

  useEffect(() => {
    if (!courseId) return;
    const controller = new AbortController();
    const { signal } = controller;

    api.client
      .GET("/api/v1/teacher/courses/{course_id}/sources", {
        params: { path: { course_id: courseId } },
        signal,
      })
      .then(({ data }) => {
        if (signal.aborted) return;
        if (Array.isArray(data)) {
          setSources(data);
          setSelectedSources(
            data.filter((s) => s.status === "ready").map((s) => s.id),
          );
        } else {
          setError(copy.loadError);
        }
      })
      .catch(() => {
        if (!signal.aborted) setError(copy.loadError);
      });

    api.client
      .GET("/api/v1/teacher/courses/{course_id}/summaries", {
        params: { path: { course_id: courseId } },
        signal,
      })
      .then(({ data }) => {
        if (!signal.aborted && Array.isArray(data)) setSummaries(data);
      })
      .catch(() => {
        // Non-critical archive list.
      });

    return () => controller.abort();
  }, [api, courseId]);

  // Poll quiz generation job until done/failed, then fetch TeacherQuizDraft.
  useEffect(() => {
    if (!quizJob) return;
    const controller = new AbortController();
    const { signal } = controller;
    let active = true;

    async function poll() {
      if (!quizJob || signal.aborted) return;
      try {
        const { data } = await api.client.GET("/api/v1/jobs/{job_id}", {
          params: { path: { job_id: quizJob.jobId } },
          signal,
        });
        if (!active || signal.aborted) return;
        if (!data) {
          setError(copy.jobFailed);
          setQuizJob(null);
          return;
        }
        if (data.status === "done") {
          const preview = await api.client.GET(
            "/api/v1/teacher/quizzes/{quiz_id}",
            {
              params: { path: { quiz_id: quizJob.quizId } },
              signal,
            },
          );
          if (!active || signal.aborted) return;
          if (preview.data) {
            setDraft(preview.data);
          } else {
            setError(copy.loadError);
          }
          setQuizJob(null);
          return;
        }
        if (data.status === "failed") {
          setError(data.error_message || copy.jobFailed);
          setQuizJob(null);
          return;
        }
      } catch {
        if (!active || signal.aborted) return;
        setError(copy.jobFailed);
        setQuizJob(null);
        return;
      }
      timer = setTimeout(poll, 1500);
    }

    let timer = setTimeout(poll, 1200);
    return () => {
      active = false;
      clearTimeout(timer);
      controller.abort();
    };
  }, [api, quizJob]);

  // Poll summary generation job until done/failed.
  useEffect(() => {
    if (!summaryJob) return;
    const controller = new AbortController();
    const { signal } = controller;
    let active = true;

    async function poll() {
      if (!summaryJob || signal.aborted) return;
      try {
        const { data } = await api.client.GET("/api/v1/jobs/{job_id}", {
          params: { path: { job_id: summaryJob.jobId } },
          signal,
        });
        if (!active || signal.aborted) return;
        if (!data) {
          setError(copy.jobFailed);
          setSummaryJob(null);
          return;
        }
        if (data.status === "done") {
          setReadySummaryId(summaryJob.summaryId);
          setNotice(copy.summarySharedNotice);
          setSummaries((prev) =>
            prev.map((s) =>
              s.id === summaryJob.summaryId ? { ...s, job: data } : s,
            ),
          );
          setSummaryJob(null);
          return;
        }
        if (data.status === "failed") {
          setError(data.error_message || copy.jobFailed);
          setSummaryJob(null);
          return;
        }
      } catch {
        if (!active || signal.aborted) return;
        setError(copy.jobFailed);
        setSummaryJob(null);
        return;
      }
      timer = setTimeout(poll, 1500);
    }

    let timer = setTimeout(poll, 1200);
    return () => {
      active = false;
      clearTimeout(timer);
      controller.abort();
    };
  }, [api, summaryJob]);

  // True also while the request that starts the quiz is on its way.
  const quizAtRisk = Boolean(quizJob || startingQuiz || (draft && !published));

  function mayDiscardQuiz() {
    return !quizAtRisk || window.confirm(copy.discardDraft);
  }

  function handleCourseChange(nextId: string) {
    if (!mayDiscardQuiz()) return;
    const nextCourse = courses.find((c) => c.id === nextId);
    setCourseId(nextId);
    setSources(null);
    setSelectedSources([]);
    setSummaries([]);
    setQuizJob(null);
    setSummaryJob(null);
    setDraft(null);
    setPublished(null);
    setQuizTitle("");
    setQuizDueAtLocal("");
    setQuizTarget({
      mode: nextCourse?.classes.length ? "class" : "students",
      classId: nextCourse?.classes[0]?.id ?? "",
      studentIds: [],
    });
    setReadySummaryId("");
    setError("");
    setNotice("");
    setSummaryTarget({
      mode: nextCourse?.classes.length ? "class" : "students",
      classId: nextCourse?.classes[0]?.id ?? "",
      studentIds: [],
    });
  }

  async function handleGenerateQuiz() {
    setError("");
    setNotice("");
    if (!selectedSources.length) {
      setError(copy.sourceRequired);
      return;
    }
    setBusy(true);
    setStartingQuiz(true);
    setDraft(null);
    setPublished(null);
    try {
      const { data, error: err, response } = await api.client.POST(
        "/api/v1/teacher/courses/{course_id}/quizzes",
        {
          params: { path: { course_id: courseId } },
          body: {
            source_ids: selectedSources,
            difficulty_profile: profile,
            question_count: questionCount,
          },
        },
      );
      if (data) {
        if (data.job.status === "done") {
          const preview = await api.client.GET(
            "/api/v1/teacher/quizzes/{quiz_id}",
            { params: { path: { quiz_id: data.id } } },
          );
          if (preview.data) setDraft(preview.data);
        } else {
          setQuizJob({ quizId: data.id, jobId: data.job.id });
        }
      } else if (response.status === 429) {
        setError(copy.tokenLimit);
      } else {
        setError(err?.detail || copy.jobFailed);
      }
    } catch {
      setError(copy.jobFailed);
    } finally {
      setStartingQuiz(false);
      setBusy(false);
    }
  }

  async function handleRemoveQuestion(questionId: string) {
    if (!draft || busy) return;
    setBusy(true);
    setError("");
    try {
      const { response, error: err } = await api.client.DELETE(
        "/api/v1/teacher/quizzes/{quiz_id}/questions/{question_id}",
        {
          params: { path: { quiz_id: draft.id, question_id: questionId } },
        },
      );
      if (response.ok) {
        setDraft((prev) =>
          prev
            ? {
                ...prev,
                questions: prev.questions.filter((q) => q.id !== questionId),
              }
            : null,
        );
      } else {
        setError(err?.detail || copy.loadError);
      }
    } catch {
      setError(copy.loadError);
    } finally {
      setBusy(false);
    }
  }

  async function handlePublishQuiz(payload: {
    title: string | null;
    due_at: string | null;
    class_id?: string;
    student_ids?: string[];
  }) {
    if (!draft || busy) return;
    setBusy(true);
    setError("");
    try {
      const { data, error: err } = await api.client.POST(
        "/api/v1/teacher/quizzes/{quiz_id}/publish",
        {
          params: { path: { quiz_id: draft.id } },
          body: payload,
        },
      );
      if (data) {
        setPublished(data);
      } else {
        setError(err?.detail || copy.loadError);
      }
    } catch {
      setError(copy.loadError);
    } finally {
      setBusy(false);
    }
  }

  async function handleGenerateSummary() {
    setError("");
    setNotice("");
    setReadySummaryId("");
    if (!selectedSources.length) {
      setError(copy.sourceRequired);
      return;
    }
    const resolved = resolveTarget(summaryTarget);
    if (!resolved) {
      setError(copy.targetRequired);
      return;
    }
    setBusy(true);
    try {
      const trimmedPrompt = customPrompt.trim();
      const { data, error: err, response } = await api.client.POST(
        "/api/v1/teacher/courses/{course_id}/summaries",
        {
          params: { path: { course_id: courseId } },
          body: {
            source_ids: selectedSources,
            style,
            ...(trimmedPrompt ? { custom_prompt: trimmedPrompt } : {}),
            ...resolved,
          },
        },
      );
      if (data) {
        setSummaries((prev) => [data, ...prev]);
        if (data.job.status === "done") {
          setReadySummaryId(data.id);
          setNotice(copy.summarySharedNotice);
        } else {
          setSummaryJob({ summaryId: data.id, jobId: data.job.id });
        }
      } else if (response.status === 429) {
        setError(copy.tokenLimit);
      } else {
        setError(err?.detail || copy.jobFailed);
      }
    } catch {
      setError(copy.jobFailed);
    } finally {
      setBusy(false);
    }
  }

  async function handleDownloadPdf(summaryId: string) {
    const signal = startPdfRequest();
    setError("");
    try {
      const { data } = await api.downloadTeacherSummary(summaryId, signal);
      if (signal.aborted) return;
      if (!data) {
        setError(copy.pdfError);
        return;
      }
      if (mobile.files) {
        await mobile.files.openSummaryPdf(summaryId, data);
      } else {
        const url = URL.createObjectURL(data);
        const link = document.createElement("a");
        link.href = url;
        link.download = "ogretmen-ozeti.pdf";
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      }
    } catch (err) {
      if (signal.aborted) return;
      if (err instanceof NativeFileOpenError && err.code === "no_viewer") {
        setError(tr.mobile.noPdfViewer);
      } else {
        setError(copy.pdfError);
      }
    }
  }

  const generating = Boolean(quizJob || summaryJob);

  function handleClose() {
    if (mayDiscardQuiz()) onClose();
  }

  return (
    <Dialog
      open={open}
      title={copy.materialTitle}
      closeLabel={copy.close}
      onClose={handleClose}
    >
      {!courses.length ? (
        <p className="text-sm text-(--muted)">{copy.noCourses}</p>
      ) : (
        <div className="grid min-w-0 max-w-full gap-5">
          <div className="flex flex-wrap gap-2" role="tablist">
            {(
              [
                ["quiz", copy.quizTab],
                ["summary", copy.summaryTab],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={tab === key}
                className="min-h-11 rounded-lg border border-(--border) bg-(--surface) px-4 text-sm font-semibold aria-selected:bg-(--ink) aria-selected:text-white"
                disabled={generating}
                onClick={() => {
                  setTab(key);
                  setError("");
                  setNotice("");
                }}
              >
                {label}
              </button>
            ))}
          </div>

          <label className="grid min-w-0 max-w-full gap-1 text-sm font-semibold">
            {copy.course}
            <select
              className="study-control w-full min-w-0 max-w-full min-h-11 border border-(--input-border) px-3 font-normal"
              value={courseId}
              disabled={busy || generating}
              onChange={(e) => handleCourseChange(e.target.value)}
            >
              {courses.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </label>

          <div className="grid min-w-0 max-w-full gap-2">
            <span className="text-sm font-bold">{copy.selectSources}</span>
            {sources === null ? (
              <p role="status" className="text-sm text-(--muted)">
                {copy.loading}
              </p>
            ) : !readySources.length ? (
              <p className="rounded-lg border border-(--border) bg-(--canvas) p-3 text-sm text-(--muted)">
                {copy.noReadySources}
              </p>
            ) : (
              <ul className="grid max-h-40 min-w-0 max-w-full gap-1 overflow-x-hidden overflow-y-auto rounded-lg border border-(--border) p-2">
                {readySources.map((src) => {
                  const checked = selectedSources.includes(src.id);
                  return (
                    <li key={src.id} className="min-w-0 max-w-full">
                      <label className="flex min-h-11 min-w-0 max-w-full cursor-pointer items-center gap-2.5 overflow-hidden rounded-md px-2 text-sm hover:bg-(--canvas)">
                        <input
                          type="checkbox"
                          className="h-4 w-4 shrink-0"
                          checked={checked}
                          disabled={busy || generating}
                          onChange={() =>
                            setSelectedSources((prev) =>
                              checked
                                ? prev.filter((id) => id !== src.id)
                                : [...prev, src.id],
                            )
                          }
                        />
                        <span className="min-w-0 flex-1 truncate font-medium">
                          {src.file_name}
                        </span>
                      </label>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>

          {tab === "quiz" ? (
            <div className="grid min-w-0 max-w-full gap-4">
              <div className="grid min-w-0 max-w-full gap-3 sm:grid-cols-2">
                <label className="grid min-w-0 max-w-full gap-1 text-sm font-semibold">
                  {copy.difficultyProfile}
                  <select
                    className="study-control w-full min-w-0 max-w-full min-h-11 border border-(--input-border) px-3 font-normal"
                    value={profile}
                    disabled={busy || generating}
                    onChange={(e) =>
                      setProfile(e.target.value as DifficultyProfile)
                    }
                  >
                    {(
                      ["balanced", "easy", "medium", "hard"] as const
                    ).map((key) => (
                      <option key={key} value={key}>
                        {copy.profiles[key]}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="grid min-w-0 max-w-full gap-1 text-sm font-semibold">
                  {copy.questionCount}
                  <select
                    className="study-control w-full min-w-0 max-w-full min-h-11 border border-(--input-border) px-3 font-normal"
                    value={questionCount}
                    disabled={busy || generating}
                    onChange={(e) => setQuestionCount(Number(e.target.value))}
                  >
                    {QUESTION_COUNTS.map((n) => (
                      <option key={n} value={n}>
                        {n}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              {!draft && (
                <div className="flex justify-end">
                  <button
                    type="button"
                    className="primary-button"
                    disabled={busy || generating || !readySources.length}
                    onClick={handleGenerateQuiz}
                  >
                    {busy || quizJob ? copy.generating : copy.generateQuiz}
                  </button>
                </div>
              )}

              {quizJob && (
                <p role="status" className="text-sm text-(--muted)">
                  {copy.generating}
                </p>
              )}

              {draft && (
                <QuizPreview
                  draft={draft}
                  classes={activeCourse?.classes ?? []}
                  students={students}
                  title={quizTitle}
                  dueAtLocal={quizDueAtLocal}
                  target={quizTarget}
                  busy={busy || generating}
                  published={published}
                  onTitleChange={setQuizTitle}
                  onDueAtChange={setQuizDueAtLocal}
                  onTargetChange={setQuizTarget}
                  onRemoveQuestion={handleRemoveQuestion}
                  onRegenerate={handleGenerateQuiz}
                  onPublish={handlePublishQuiz}
                />
              )}
            </div>
          ) : (
            <div className="grid min-w-0 max-w-full gap-4">
              <label className="grid min-w-0 max-w-full gap-1 text-sm font-semibold">
                {copy.summaryStyle}
                <select
                  className="study-control w-full min-w-0 max-w-full min-h-11 border border-(--input-border) px-3 font-normal"
                  value={style}
                  disabled={busy || generating}
                  onChange={(e) =>
                    setStyle(
                      e.target.value as
                        | "quick_review"
                        | "detailed"
                        | "exam_prep",
                    )
                  }
                >
                  {(["quick_review", "detailed", "exam_prep"] as const).map(
                    (key) => (
                      <option key={key} value={key}>
                        {copy.styles[key]}
                      </option>
                    ),
                  )}
                </select>
              </label>

              <label className="grid min-w-0 max-w-full gap-1 text-sm font-semibold">
                {copy.customPrompt}
                <textarea
                  rows={3}
                  maxLength={800}
                  className="study-control w-full min-w-0 max-w-full min-h-24 border border-(--input-border) p-3 font-normal"
                  placeholder={copy.customPromptPlaceholder}
                  value={customPrompt}
                  disabled={busy || generating}
                  onChange={(e) => setCustomPrompt(e.target.value)}
                />
                <span className="text-right text-xs font-normal text-(--muted)">
                  {[...customPrompt].length} / 800
                </span>
              </label>

              <TargetPicker
                classes={activeCourse?.classes ?? []}
                students={students}
                value={summaryTarget}
                disabled={busy || generating}
                onChange={setSummaryTarget}
              />

              <div className="flex justify-end">
                <button
                  type="button"
                  className="primary-button"
                  disabled={busy || generating || !readySources.length}
                  onClick={handleGenerateSummary}
                >
                  {busy || summaryJob ? copy.generating : copy.generateSummary}
                </button>
              </div>

              {summaryJob && (
                <p role="status" className="text-sm text-(--muted)">
                  {copy.generating}
                </p>
              )}

              {readySummaryId && (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#173e32]/30 bg-[#e8eee2] p-3 text-sm text-[#173e32]">
                  <span className="min-w-0 break-words font-semibold">
                    {notice}
                  </span>
                  <button
                    type="button"
                    className="min-h-11 rounded-lg bg-(--ink) px-4 text-xs font-bold text-white"
                    onClick={() => handleDownloadPdf(readySummaryId)}
                  >
                    {copy.downloadPdf}
                  </button>
                </div>
              )}

              {summaries.length > 0 && (
                <div className="grid min-w-0 max-w-full gap-2 border-t border-(--border) pt-3">
                  <h3 className="text-sm font-bold">{copy.recentSummaries}</h3>
                  <ul className="min-w-0 max-w-full divide-y divide-(--border) rounded-lg border border-(--border)">
                    {summaries.slice(0, 6).map((item) => (
                      <li
                        key={item.id}
                        className="flex flex-wrap items-center justify-between gap-2 p-2.5 text-xs"
                      >
                        <span className="min-w-0 break-words">
                          {copy.styles[item.style ?? "detailed"]} ·{" "}
                          {tr.materials.status[item.job.status]}
                        </span>
                        {item.job.status === "done" && (
                          <button
                            type="button"
                            className="text-button text-xs"
                            onClick={() => handleDownloadPdf(item.id)}
                          >
                            {copy.downloadPdf}
                          </button>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}

          {error && (
            <p role="alert" className="text-sm font-semibold text-(--error)">
              {error}
            </p>
          )}
        </div>
      )}
    </Dialog>
  );
}

import { useEffect, useState } from "react";
import type { components } from "../../api/generated/schema";
import { useAuth } from "../../app/auth-context";
import { Dialog } from "../../components/Dialog";
import { tr } from "../../i18n/tr";
import { TargetPicker } from "./TargetPicker";
import { resolveTarget, type StudentRow, type TargetValue } from "./target";

type TeacherCourse = components["schemas"]["TeacherCourse"];
type Source = components["schemas"]["Source"];

const copy = tr.mentor;
const lib = tr.library;
const MAX_SOURCES = 20;
const MAX_BYTES = 32_000_000;

type ShareSourceDialogProps = {
  open: boolean;
  courses: TeacherCourse[];
  students: StudentRow[];
  onClose: () => void;
};

export function ShareSourceDialog(props: ShareSourceDialogProps) {
  if (!props.open) return null;
  return <ShareSourceContent {...props} />;
}

function ShareSourceContent({
  open,
  courses,
  students,
  onClose,
}: ShareSourceDialogProps) {
  const { api } = useAuth();
  const [courseId, setCourseId] = useState(courses[0]?.id ?? "");
  const [sources, setSources] = useState<Source[] | null>(null);
  const [reloadTick, setReloadTick] = useState(0);
  const [file, setFile] = useState<File | null>(null);
  const [target, setTarget] = useState<TargetValue>({
    mode: courses[0]?.classes.length ? "class" : "students",
    classId: courses[0]?.classes[0]?.id ?? "",
    studentIds: [],
  });
  const [busy, setBusy] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState<string>("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const activeCourse = courses.find((c) => c.id === courseId) ?? courses[0];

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
        if (Array.isArray(data)) setSources(data);
        else setError(copy.loadError);
      })
      .catch(() => {
        if (!signal.aborted) setError(copy.loadError);
      });
    return () => controller.abort();
  }, [api, courseId, reloadTick]);

  // Poll processing sources by refreshing the teacher source list every 2s.
  useEffect(() => {
    const hasProcessing = sources?.some((s) => s.status === "processing");
    if (!hasProcessing || !courseId) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const { data } = await api.client.GET(
          "/api/v1/teacher/courses/{course_id}/sources",
          {
            params: { path: { course_id: courseId } },
            signal: controller.signal,
          },
        );
        if (!controller.signal.aborted && Array.isArray(data)) setSources(data);
      } catch {
        // Retry on next manual refresh or course switch.
      }
    }, 2000);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [api, courseId, sources]);

  function handleCourseChange(nextId: string) {
    const nextCourse = courses.find((c) => c.id === nextId);
    setCourseId(nextId);
    setSources(null);
    setError("");
    setNotice("");
    setConfirmDelete("");
    setTarget({
      mode: nextCourse?.classes.length ? "class" : "students",
      classId: nextCourse?.classes[0]?.id ?? "",
      studentIds: [],
    });
  }

  function handleFile(next?: File) {
    setFile(null);
    setError("");
    setNotice("");
    if (!next) return;
    if (!/\.(pdf|docx|pptx)$/i.test(next.name)) setError(lib.invalid);
    else if (next.size > MAX_BYTES) setError(lib.large);
    else if (next.size === 0) setError(lib.empty);
    else setFile(next);
  }

  async function handleUpload() {
    if (!courseId || !file || busy) return;
    const resolved = resolveTarget(target);
    if (!resolved) {
      setError(copy.targetRequired);
      return;
    }
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const { data, error: err, response } = await api.uploadTeacherSource(
        courseId,
        file,
        resolved,
      );
      if (data) {
        setSources((prev) => (prev ? [data, ...prev] : [data]));
        setFile(null);
        setNotice(copy.uploadSuccess);
      } else if (
        response.status === 409 &&
        err?.code === "source_limit_reached"
      ) {
        setError(copy.sourceLimitReached);
      } else if (response.status === 413) {
        setError(lib.large);
      } else if (response.status === 415) {
        setError(lib.invalid);
      } else {
        setError(err?.detail || lib.uploadError);
      }
    } catch {
      setError(lib.uncertain);
      setReloadTick((n) => n + 1);
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete(sourceId: string) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const { response, error: err } = await api.client.DELETE(
        "/api/v1/teacher/sources/{source_id}",
        { params: { path: { source_id: sourceId } } },
      );
      if (response.ok) {
        setSources((prev) => prev?.filter((s) => s.id !== sourceId) ?? null);
        setConfirmDelete("");
      } else {
        setError(err?.detail || lib.deleteError);
      }
    } catch {
      setError(lib.deleteError);
    } finally {
      setBusy(false);
    }
  }

  const full = (sources?.length ?? 0) >= MAX_SOURCES;

  return (
    <Dialog
      open={open}
      title={copy.shareTitle}
      closeLabel={copy.close}
      onClose={onClose}
    >
      {!courses.length ? (
        <p className="text-sm text-(--muted)">{copy.noCourses}</p>
      ) : (
        <div className="grid min-w-0 max-w-full gap-5">
          <div className="flex min-w-0 max-w-full flex-wrap items-end justify-between gap-3">
            <label className="grid min-w-0 max-w-full flex-1 gap-1 text-sm font-semibold">
              {copy.course}
              <select
                className="study-control w-full min-w-0 max-w-full min-h-11 border border-(--input-border) px-3 font-normal"
                value={courseId}
                disabled={busy}
                onChange={(e) => handleCourseChange(e.target.value)}
              >
                {courses.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </label>
            {sources && (
              <span className="shrink-0 rounded-full bg-(--soft) px-3 py-1 text-xs font-bold text-(--primary-dark)">
                {copy.sourceLimit(sources.length)}
              </span>
            )}
          </div>

          <div className="grid min-w-0 max-w-full gap-4 rounded-xl border border-(--border) bg-(--canvas) p-4">
            <label className="grid min-w-0 max-w-full gap-1 text-sm font-semibold">
              {copy.pickFile}
              <input
                type="file"
                accept=".pdf,.docx,.pptx"
                disabled={busy || full}
                className="min-h-11 w-full min-w-0 max-w-full cursor-pointer overflow-hidden rounded-lg border border-(--input-border) bg-(--surface) p-2 text-sm font-normal"
                onChange={(e) => handleFile(e.target.files?.[0])}
              />
              <span className="min-w-0 break-words text-xs font-normal text-(--muted)">
                {full ? copy.sourceLimitReached : copy.fileHint}
              </span>
            </label>

            <TargetPicker
              classes={activeCourse?.classes ?? []}
              students={students}
              value={target}
              disabled={busy || full}
              onChange={setTarget}
            />

            <div className="flex justify-end">
              <button
                type="button"
                className="primary-button"
                disabled={busy || full || !file}
                onClick={handleUpload}
              >
                {busy ? copy.uploading : copy.uploadAndShare}
              </button>
            </div>
          </div>

          {error && (
            <p role="alert" className="min-w-0 break-words text-sm font-semibold text-(--error)">
              {error}
            </p>
          )}
          {notice && (
            <p role="status" className="min-w-0 break-words text-sm font-semibold text-(--primary-dark)">
              {notice}
            </p>
          )}

          <div className="grid min-w-0 max-w-full gap-2">
            <h3 className="text-sm font-bold">{lib.files}</h3>
            {sources === null ? (
              <p role="status" className="text-sm text-(--muted)">
                {copy.loading}
              </p>
            ) : !sources.length ? (
              <p className="text-sm text-(--muted)">{copy.noTeacherSources}</p>
            ) : (
              <ul className="min-w-0 max-w-full divide-y divide-(--border) rounded-lg border border-(--border)">
                {sources.map((src) => (
                  <li
                    key={src.id}
                    className="grid min-w-0 max-w-full gap-2 p-3 text-sm sm:flex sm:items-center sm:justify-between"
                  >
                    <div className="grid min-w-0 max-w-full gap-0.5">
                      <span className="truncate font-semibold">
                        {src.file_name}
                      </span>
                      <span className="min-w-0 break-words text-xs text-(--muted)">
                        {lib.status[src.status]}
                        {src.failure_message ? ` · ${src.failure_message}` : ""}
                      </span>
                    </div>
                    {confirmDelete === src.id ? (
                      <div className="flex flex-wrap items-center gap-3">
                        <span className="text-xs text-(--muted)">
                          {copy.deleteSourceNote}
                        </span>
                        <button
                          type="button"
                          className="text-button text-xs"
                          disabled={busy}
                          onClick={() => setConfirmDelete("")}
                        >
                          {copy.cancel}
                        </button>
                        <button
                          type="button"
                          className="text-button text-xs text-(--error)"
                          disabled={busy}
                          onClick={() => handleDelete(src.id)}
                        >
                          {copy.deleteSourceConfirm}
                        </button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        className="text-button w-fit shrink-0 text-xs text-(--error)"
                        disabled={busy}
                        onClick={() => setConfirmDelete(src.id)}
                      >
                        {copy.deleteSource}
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </Dialog>
  );
}

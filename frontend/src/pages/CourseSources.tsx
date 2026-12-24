import { useEffect, useRef, useState } from "react";
import type { components } from "../api/generated/schema";
import { useAuth } from "../app/auth-context";
import { Icon } from "../components/Icon";
import { tr } from "../i18n/tr";
import { registerBackHandler } from "../mobile/back-stack";
import {
  contentTypeForFileName,
  NativeFileOpenError,
} from "../mobile/files";

type Source = components["schemas"]["Source"];
import { shortName } from "../components/short-name";
const copy = tr.library;
const maxSources = 20;
const fileSize = new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 1 });
function size(bytes: number) {
  return bytes >= 1_000_000
    ? fileSize.format(bytes / 1_000_000) + " MB"
    : fileSize.format(bytes / 1000) + " KB";
}

export function CourseSources({
  courseId,
  manage,
}: {
  courseId: string;
  manage: boolean;
}) {
  const { api, mobile } = useAuth();
  const [sources, setSources] = useState<Source[]>();
  const [attempt, setAttempt] = useState(0);
  const [offline, setOffline] = useState(false);
  const [message, setMessage] = useState("");
  const [file, setFile] = useState<File>();
  const [busy, setBusy] = useState<"upload" | "delete" | "download">();
  const [confirm, setConfirm] = useState<string>();
  const controller = useRef<AbortController | null>(null);
  const [shared, setShared] = useState(false);
  const visible = sources?.filter((s) => Boolean(s.shared_by) === shared) ?? [];
  const full = (sources?.filter((s) => !s.shared_by).length ?? 0) >= maxSources;

  useEffect(() => {
    const current = new AbortController();
    controller.current = current;
    const { signal } = current;
    api.client
      .GET("/api/v1/courses/{course_id}/sources", {
        params: { path: { course_id: courseId } },
        signal,
      })
      .then(({ data }) => {
        if (signal.aborted) return;
        if (Array.isArray(data)) setSources(data);
        else setOffline(true);
      })
      .catch(() => {
        if (!signal.aborted) setOffline(true);
      });
    return () => current.abort();
  }, [api, courseId, attempt]);

  useEffect(() => {
    if (!confirm) return;
    return registerBackHandler(() => {
      setConfirm(undefined);
      return true;
    });
  }, [confirm]);

  useEffect(() => {
    const onSync = () => {
      if (offline || sources?.some((s) => s.status === "processing")) {
        setOffline(false);
        setAttempt((n) => n + 1);
      }
    };
    window.addEventListener("chiron:reconnect", onSync);
    window.addEventListener("chiron:resume", onSync);
    return () => {
      window.removeEventListener("chiron:reconnect", onSync);
      window.removeEventListener("chiron:resume", onSync);
    };
  }, [offline, sources]);

  function reload() {
    setSources(undefined);
    setOffline(false);
    setConfirm(undefined);
    setAttempt((n) => n + 1);
  }

  useEffect(() => {
    const pending = sources?.filter((s) => s.status === "processing");
    if (!pending?.length || offline || busy) return;
    const poll = new AbortController();
    const { signal } = poll;
    const timer = setTimeout(async () => {
      try {
        const updates = await Promise.all(
          pending.map(async (s) => {
            const result = await api.client.GET("/api/v1/sources/{source_id}", {
              params: { path: { source_id: s.id } },
              signal,
            });
            if (!result.data) throw new Error("Missing source");
            return result.data;
          }),
        );
        if (!signal.aborted)
          setSources((rows) =>
            rows?.map((row) => updates.find((u) => u.id === row.id) ?? row),
          );
      } catch {
        if (!signal.aborted) setOffline(true);
      }
    }, 2000);
    return () => {
      clearTimeout(timer);
      poll.abort();
    };
  }, [api, sources, offline, busy]);

  function choose(next?: File) {
    setFile(undefined);
    setMessage("");
    if (!next) return;
    if (!/\.(pdf|docx|pptx)$/i.test(next.name)) setMessage(copy.invalid);
    else if (next.size > 32_000_000) setMessage(copy.large);
    else if (!next.size) setMessage(copy.empty);
    else setFile(next);
  }

  async function upload() {
    if (!file || busy || full || !sources) return;
    setBusy("upload");
    setMessage("");
    const signal = controller.current?.signal;
    try {
      const { data, error, response } = await api.uploadSource(
        courseId,
        file,
        signal,
      );
      if (signal?.aborted) return;
      if (data) {
        setSources([data, ...sources]);
        setFile(undefined);
      } else {
        setMessage(error?.detail || error?.title || copy.uploadError);
        if (response.status === 409 || response.status >= 500) {
          setFile(undefined);
          reload();
        }
      }
    } catch {
      if (signal?.aborted) return;
      setMessage(copy.uncertain);
      setFile(undefined);
      reload();
    } finally {
      setBusy(undefined);
    }
  }

  async function remove(id: string) {
    setBusy("delete");
    setMessage("");
    try {
      const result = await api.client.DELETE("/api/v1/sources/{source_id}", {
        params: { path: { source_id: id } },
        signal: controller.current?.signal,
      });
      if (result.response.ok || result.response.status === 404) {
        setSources((rows) => rows?.filter((row) => row.id !== id));
        setConfirm(undefined);
      } else setMessage(copy.deleteError);
    } catch {
      setMessage(copy.deleteError);
    } finally {
      setBusy(undefined);
    }
  }

  async function download(source: Source) {
    setBusy("download");
    setMessage("");
    const signal = controller.current?.signal;
    try {
      const { data } = await api.downloadSource(source.id, signal);
      if (signal?.aborted) return;
      if (!data) {
        setMessage(copy.downloadError);
        return;
      }
      if (mobile.files) {
        await mobile.files.openDownloadedFile(
          source.file_name,
          contentTypeForFileName(source.file_name),
          data,
        );
      } else {
        const link = document.createElement("a");
        link.href = URL.createObjectURL(data);
        link.download = source.file_name;
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 1000);
      }
    } catch (err) {
      if (err instanceof NativeFileOpenError && err.code === "no_viewer") {
        setMessage(tr.mobile.noPdfViewer);
      } else {
        setMessage(copy.downloadError);
      }
    } finally {
      setBusy(undefined);
    }
  }

  return (
    <section className="grid min-w-0 gap-5 study-panel p-4 sm:p-6">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-xl font-bold">{copy.files}</h2>
        {sources && (
          <span className="shrink-0 rounded-full bg-(--soft) px-3 py-1 text-sm font-semibold text-(--primary-dark)">
            {sources.filter((s) => !s.shared_by).length} / {maxSources}
          </span>
        )}
      </div>
      {message && (
        <p role="alert" className="text-(--error)">
          {message}
        </p>
      )}
      {offline ? (
        <div role="alert">
          {copy.unavailable}{" "}
          <button className="text-button" onClick={reload}>
            {copy.retry}
          </button>
        </div>
      ) : !sources ? (
        <p role="status">{copy.loading}</p>
      ) : (
        <>
          <div className="flex flex-wrap gap-2">
            {[false, true].map((flag) => (
              <button
                key={String(flag)}
                className="choice"
                aria-pressed={flag === shared}
                onClick={() => setShared(flag)}
              >
                {flag ? tr.studyUI.shared : tr.studyUI.own}
              </button>
            ))}
          </div>
          {manage && !shared && (
            <div
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault();
                if (!busy && !full) choose(e.dataTransfer.files[0]);
              }}
              className="upload-band border-2 border-dashed border-(--input-border) flex flex-wrap items-center gap-4 p-5"
            >
              <div className="grid min-w-0 flex-1 basis-48 gap-1">
                <label className="flex min-h-11 w-fit cursor-pointer items-center gap-2 rounded-lg border border-(--primary) bg-white px-4 py-2 font-bold text-(--primary-dark) focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-(--primary) hover:bg-(--soft) has-disabled:cursor-not-allowed has-disabled:opacity-60">
                  <Icon name="file" />
                  {copy.pick}
                  <input
                    className="sr-only"
                    type="file"
                    accept=".pdf,.docx,.pptx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.presentationml.presentation"
                    disabled={full || !!busy}
                    onChange={(e) => {
                      choose(e.target.files?.[0]);
                      e.target.value = "";
                    }}
                  />
                </label>
                <span className="text-sm text-(--muted)">
                  {tr.studyUI.drop}
                </span>
                {file && (
                  <strong>
                    {file.name} · {size(file.size)}
                  </strong>
                )}
                <p className="text-sm text-(--muted)">
                  {full ? copy.full : copy.limits}
                </p>
              </div>
              <button
                className="primary-button disabled:opacity-60"
                disabled={!file || full || !!busy}
                onClick={upload}
              >
                {busy === "upload" ? copy.uploading : copy.upload}
              </button>
            </div>
          )}
          <div aria-live="polite">
            {!visible.length ? (
              <p className="text-(--muted)">
                {shared ? copy.noSharedFiles : copy.noFiles}
              </p>
            ) : (
              <ul className="divide-y divide-(--border)">
                {visible.map((s) => (
                  <li
                    key={s.id}
                    className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3"
                  >
                    <div className="min-w-0 flex-1 basis-44">
                      <strong title={s.file_name} className="wrap-anywhere">
                        {shortName(s.file_name)}
                      </strong>
                      <div className="mt-1 flex flex-wrap items-center gap-3 text-sm text-(--muted)">
                        {size(s.size_bytes)}
                        <span
                          className={
                            s.status === "failed"
                              ? "font-semibold text-(--error)"
                              : s.status === "ready"
                                ? "font-semibold text-emerald-800"
                                : "font-semibold text-(--primary-dark)"
                          }
                        >
                          {copy.status[s.status]}
                        </span>
                      </div>
                      {s.status === "failed" && (
                        <p className="mt-1 text-sm">
                          {s.failure_message || copy.failed}
                        </p>
                      )}
                    </div>
                    {manage &&
                      !s.shared_by &&
                      (confirm === s.id ? (
                        <dialog
                          aria-label={copy.confirm}
                          ref={(node) => {
                            if (node && !node.open) node.showModal();
                          }}
                          onCancel={() => setConfirm(undefined)}
                          className="m-auto max-w-sm rounded-xl bg-white p-6 backdrop:bg-black/40"
                        >
                          <p>{copy.confirm}</p>
                          <div className="flex flex-wrap gap-4">
                            <button
                              className="text-button"
                              disabled={!!busy}
                              onClick={() => setConfirm(undefined)}
                            >
                              {copy.cancel}
                            </button>
                            <button
                              className="text-button text-(--error)"
                              disabled={!!busy}
                              onClick={() => remove(s.id)}
                            >
                              {copy.delete}
                            </button>
                          </div>
                        </dialog>
                      ) : (
                        <div className="flex gap-4">
                          <button
                            className="text-button"
                            disabled={!!busy}
                            onClick={() => download(s)}
                          >
                            {copy.download}
                          </button>
                          <button
                            className="text-button text-(--error)"
                            aria-label={copy.removeLabel(s.file_name)}
                            disabled={!!busy}
                            onClick={() => setConfirm(s.id)}
                          >
                            {copy.remove}
                          </button>
                        </div>
                      ))}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </>
      )}
    </section>
  );
}

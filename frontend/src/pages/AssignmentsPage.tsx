import { useEffect, useState } from "react";
import { useAuth } from "../app/auth-context";
import type { components } from "../api/generated/schema";
import { AccessCodeDialog, type CodeTarget } from "../components/AccessCodeDialog";
import { tr } from "../i18n/tr";
import { registerBackHandler } from "../mobile/back-stack";
type Tree = components["schemas"]["AssignmentTree"];
type Person = { id: string; full_name: string };
const c = tr.assignments;
const select =
  "min-h-11 w-full min-w-0 study-control border border-(--input-border) p-2";

export function AssignmentsPage() {
  const { api } = useAuth();
  const [tree, setTree] = useState<Tree>();
  const [attempt, setAttempt] = useState(0);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [teachers, setTeachers] = useState(false);
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState<Person>();
  const [codes, setCodes] = useState<CodeTarget>();
  const [job, setJob] = useState<components["schemas"]["Job"]>();
  useEffect(() => {
    const abort = new AbortController();
    api.client
      .GET("/api/v1/admin/assignments", { signal: abort.signal })
      .then(({ data }) => {
        if (abort.signal.aborted) return;
        if (data && Array.isArray(data.teachers)) setTree(data);
        else setError(c.error);
      })
      .catch(() => {
        if (!abort.signal.aborted) setError(c.error);
      });
    return () => abort.abort();
  }, [api, attempt]);
  useEffect(() => {
    if (!job || ["done", "failed"].includes(job.status)) return;
    const abort = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const { data } = await api.client.GET("/api/v1/jobs/{job_id}", {
          params: { path: { job_id: job.id } },
          signal: abort.signal,
        });
        if (abort.signal.aborted) return;
        if (data) {
          setJob(data);
          if (data.status === "done") {setTree(undefined);setAttempt(n=>n+1);}
        } else setError(c.error);
      } catch {
        if (!abort.signal.aborted) setError(c.error);
      }
    }, 2000);
    return () => {
      clearTimeout(timer);
      abort.abort();
    };
    // A failed check stops here. `reload` changes `attempt`, and this starts the check again.
  }, [api, job, attempt]);
  useEffect(() => {
    if (!confirm) return;
    return registerBackHandler(() => {
      setConfirm(undefined);
      return true;
    });
  }, [confirm]);
  function reload() {
    setTree(undefined);
    setError("");
    setConfirm(undefined);
    setAttempt((n) => n + 1);
  }
  async function perform(
    request: () => Promise<{ response: Response; error?: { detail?: string } }>,
    success: string,
  ) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await request();
      if (result.response.ok) {
        setNotice(success);
        reload();
      } else setError(result.error?.detail || c.error);
    } catch {
      setError(c.unknown);
      setTree(undefined);
    } finally {
      setBusy(false);
    }
  }
  const people = new Map<string, Person>();
  tree?.teachers.forEach((t) => t.students.forEach((s) => people.set(s.id, s)));
  tree?.unassigned_students.forEach((s) => people.set(s.id, s));
  const panel =
    "grid min-w-0 gap-4 study-panel p-5";
  const listed: Person[] = teachers ? (tree?.teachers ?? []) : [...people.values()];
  return (
    <div className="page-content wrap-anywhere">
      {codes && (
        <AccessCodeDialog target={codes} onClose={() => setCodes(undefined)} />
      )}
      <div className="page-heading">
        <h1 tabIndex={-1}>{tr.pages.accounts.title}</h1>
        <p className="page-description">{tr.pages.accounts.description}</p>
      </div>
      <div className="mt-7 grid gap-5">
        <section className={panel}>
          <p>{c.importNote}</p>
          <button
            className="primary-button w-fit"
            disabled={
              busy || (!!job && ["waiting", "running"].includes(job.status))
            }
            onClick={async () => {
              setBusy(true);
              setError("");
              try {
                const { data } = await api.client.POST(
                  "/api/v1/admin/imports",
                  {},
                );
                if (data) setJob(data);
                else setError(c.importError);
              } catch {
                setError(c.unknown);
              } finally {
                setBusy(false);
              }
            }}
          >
            {c.import}
          </button>
          {job && (
            <p role="status">
              {c.importStatus[job.status]} {job.error_message}
            </p>
          )}
        </section>
        {error && (
          <p role="alert">
            {error}{" "}
            <button className="text-button" onClick={reload}>
              {c.reload}
            </button>
          </p>
        )}
        {notice && <p role="status">{notice}</p>}
        {!tree ? (
          !error && <p role="status">{c.loading}</p>
        ) : (
          <>
            <div
              className="account-switch flex gap-3"
              role="tablist"
              aria-label={tr.pages.accounts.label}
            >
              {[false, true].map((value) => (
                <button
                  key={String(value)}
                  role="tab"
                  aria-selected={teachers === value}
                  className="min-h-11 rounded-lg border border-(--border) bg-(--surface) px-4 aria-selected:bg-(--ink) aria-selected:text-white"
                  onClick={() => {
                    setTeachers(value);
                    setConfirm(undefined);
                  }}
                >
                  {value ? c.teachers : c.students}
                </button>
              ))}
            </div>
            {teachers && <p>{c.warning}</p>}
            {listed.length > 0 && (
              <button
                type="button"
                className="choice w-fit"
                onClick={() =>
                  setCodes({
                    kind: "group",
                    ids: listed.map((person) => person.id),
                    name: teachers
                      ? tr.accessCodes.allTeachers
                      : tr.accessCodes.allStudents,
                  })
                }
              >
                {tr.accessCodes.openBulk}
              </button>
            )}
            {listed.map((person) => (
              <section className="person-row grid min-w-0 gap-4 py-5" key={person.id}>
                <h2 id={"person-" + person.id} className="text-xl font-bold">
                  {person.full_name}
                </h2>
                <button
                  type="button"
                  className="choice w-fit"
                  aria-describedby={"person-" + person.id}
                  onClick={() =>
                    setCodes({ kind: "user", id: person.id, name: person.full_name })
                  }
                >
                  {tr.accessCodes.open}
                </button>
                {!teachers &&
                  [
                    ...new Map(
                      tree.teachers
                        .filter((t) =>
                          t.students.some((s) => s.id === person.id),
                        )
                        .map((t) => [t.subject.id, t.subject]),
                    ).values(),
                    ...(tree.unassigned_students
                      .find((s) => s.id === person.id)
                      ?.subjects.map((s) => s.subject) ?? []),
                  ]
                    .filter(
                      (s, i, all) => all.findIndex((t) => t.id === s.id) === i,
                    )
                    .map((subject) => (
                      <Assignment
                        key={subject.id}
                        label={
                          c.teacher +
                          " · " +
                          person.full_name +
                          " · " +
                          subject.name
                        }
                        current={
                          tree.teachers.find(
                            (t) =>
                              t.subject.id === subject.id &&
                              t.students.some((s) => s.id === person.id),
                          )?.id ?? ""
                        }
                        options={tree.teachers.filter(
                          (t) => t.subject.id === subject.id,
                        )}
                        busy={busy}
                        save={(id) =>
                          perform(
                            () =>
                              api.client.PUT(
                                "/api/v1/admin/students/{student_id}/teacher",
                                {
                                  params: { path: { student_id: person.id } },
                                  body: { teacher_id: id },
                                },
                              ),
                            c.saved,
                          )
                        }
                      />
                    ))}
                <Assignment
                  label={c.admin + " · " + person.full_name}
                  options={tree.administrators}
                  busy={busy}
                  save={(id) =>
                    perform(
                      () =>
                        teachers
                          ? api.client.PUT(
                              "/api/v1/admin/teachers/{teacher_id}/administrator",
                              {
                                params: { path: { teacher_id: person.id } },
                                body: { administrator_id: id },
                              },
                            )
                          : api.client.PUT(
                              "/api/v1/admin/students/{student_id}/administrator",
                              {
                                params: { path: { student_id: person.id } },
                                body: { administrator_id: id },
                              },
                            ),
                      c.saved,
                    )
                  }
                />
                {confirm?.id === person.id ? (
                  <div
                    role="group"
                    aria-label={c.deleteLabel(person.full_name)}
                  >
                    <p>
                      {teachers
                        ? c.deleteTeacherNote(person.full_name)
                        : c.deleteNote(person.full_name)}
                    </p>
                    <div className="mt-2 flex flex-wrap gap-5">
                      <button
                        className="text-button"
                        disabled={busy}
                        onClick={() => setConfirm(undefined)}
                      >
                        {c.cancel}
                      </button>
                      <button
                        className="text-button text-(--error)"
                        disabled={busy}
                        onClick={() =>
                          perform(
                            () =>
                              api.client.DELETE(
                                "/api/v1/admin/users/{user_id}",
                                { params: { path: { user_id: person.id } } },
                              ),
                            c.deleted,
                          )
                        }
                      >
                        {c.confirm}
                      </button>
                    </div>
                  </div>
                ) : (
                  <button
                    className="text-button w-fit text-(--error)"
                    aria-label={c.deleteLabel(person.full_name)}
                    disabled={busy}
                    onClick={() => setConfirm(person)}
                  >
                    {c.deleteLabel(person.full_name)}
                  </button>
                )}
              </section>
            ))}
            {!listed.length && <p>{c.empty}</p>}
          </>
        )}
      </div>
    </div>
  );
}
function Assignment({
  label,
  current = "",
  options,
  busy,
  save,
}: {
  label: string;
  current?: string;
  options: Person[];
  busy: boolean;
  save: (id: string) => void;
}) {
  const [value, setValue] = useState(current);
  return (
    <div className="flex flex-wrap items-end gap-3">
      <label className="grid min-w-0 flex-1 gap-1 font-semibold">
        {label}
        <select
          className={select}
          value={value}
          disabled={busy}
          onChange={(e) => setValue(e.target.value)}
        >
          <option value="">{c.choose}</option>
          {options.map((p) => (
            <option key={p.id} value={p.id}>
              {p.full_name}
            </option>
          ))}
        </select>
      </label>
      {value && value !== current && (
        <button
          className="primary-button"
          disabled={busy}
          onClick={() => save(value)}
        >
          {c.save}
        </button>
      )}
    </div>
  );
}

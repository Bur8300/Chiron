import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import type { components } from "../api/generated/schema";
import { useAuth } from "../app/auth-context";
import { AccessCodeDialog, type CodeTarget } from "../components/AccessCodeDialog";
import { Icon } from "../components/Icon";
import { tr } from "../i18n/tr";
import { registerBackHandler } from "../mobile/back-stack";
import { MentorSection, type MentorModal } from "./mentor/MentorSection";

type Student = components["schemas"]["StudentPerformance"];
const copy = tr.dashboard;
const number = new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 2 });
const control =
  "min-h-11 min-w-0 study-control border border-(--input-border) px-3 font-normal";
const panel =
  "min-w-0 study-panel p-4 sm:p-6";

const arrows = { up: "↑", down: "↓", flat: "→" } as const;

function Topics({ topics }: { topics: Student["topics"] }) {
  if (!topics.length)
    return <span className="text-(--muted)">{copy.noGrades}</span>;
  return (
    <ul className="grid gap-4">
      {topics.map(({ topic, subject, success_rate, trend }) => (
        <li
          key={topic.id}
          className="grid gap-1 sm:grid-cols-[1fr_minmax(9rem,40%)] sm:items-center sm:gap-4"
        >
          <span>
            <span className="text-(--muted)">{subject.name} · </span>
            {topic.name}
          </span>
          <span className="flex items-center gap-2">
            <span
              aria-hidden="true"
              className="rate-strip h-2 flex-1 overflow-hidden bg-(--soft)"
            >
              <span
                className="block h-full bg-(--primary)"
                style={{ width: success_rate + "%" }}
              />
            </span>
            <strong className="w-16 text-right tabular-nums">
              %{number.format(success_rate)}
            </strong>
            <span className="w-4 text-center" title={trend && copy.trend[trend]}>
              {trend && (
                <>
                  <span aria-hidden="true">{arrows[trend]}</span>
                  <span className="sr-only">{copy.trend[trend]}</span>
                </>
              )}
            </span>
          </span>
        </li>
      ))}
    </ul>
  );
}

function Detail({
  id,
  subject,
  back,
  onAddNote,
}: {
  id: string;
  subject: string;
  back: () => void;
  onAddNote?: (studentId: string) => void;
}) {
  const { api } = useAuth();
  const [data, setData] = useState<Student>();
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const button = useRef<HTMLButtonElement>(null);
  const left = useRef(false);
  function leave() {
    // The list opens a moment later. A second press must not go back one more step.
    if (!left.current) back();
    left.current = true;
  }
  const goBack = useRef(leave);
  useEffect(() => {
    goBack.current = leave;
  });
  useEffect(() => {
    button.current?.focus();
    return registerBackHandler(() => {
      goBack.current();
      return true;
    });
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    api.client
      .GET("/api/v1/dashboard/students/{student_id}", {
        params: { path: { student_id: id } },
        signal,
      })
      .then(({ data, response }) => {
        if (signal.aborted) return;
        if (data && data.student.id === id) setData(data);
        else
          setError(
            [403, 404].includes(response.status) ? copy.denied : copy.error,
          );
      })
      .catch(() => {
        if (!signal.aborted) setError(copy.error);
      });
    return () => controller.abort();
  }, [api, id, attempt]);
  return (
    <section className={panel}>
      <button ref={button} className="text-button" onClick={leave}>
        {copy.back}
      </button>
      {error ? (
        <p role="alert">
          {error}{" "}
          {error === copy.error && (
            <button
              className="text-button"
              onClick={() => {
                setError("");
                setAttempt((n) => n + 1);
              }}
            >
              {copy.retry}
            </button>
          )}
        </p>
      ) : data ? (
        <>
          <div className="my-4 flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-xl font-bold">
              {data.student.full_name} ·{" "}
              {data.student.class_name || copy.unclassified}
            </h2>
            {onAddNote && (
              <button
                type="button"
                className="min-h-11 rounded-lg border border-(--border) bg-(--canvas) px-4 text-sm font-semibold hover:bg-(--soft)"
                onClick={() => onAddNote(data.student.id)}
              >
                {tr.mentor.planNoteBtn}
              </button>
            )}
          </div>
          <Topics
            topics={data.topics.filter(
              (t) => !subject || t.subject.id === subject,
            )}
          />
        </>
      ) : (
        <p role="status">{copy.loading}</p>
      )}
    </section>
  );
}

export function DashboardPage() {
  const { api, session } = useAuth();
  const [students, setStudents] = useState<Student[]>();
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [group, setGroup] = useState("");
  const [filter, setFilter] = useState("");
  // The open student is a step in the browser history, so Back returns to the list (FR-41).
  const location = useLocation();
  const navigate = useNavigate();
  const active: string = location.state?.student ?? "";
  const [mentorModal, setMentorModal] = useState<MentorModal>(null);
  const [codes, setCodes] = useState<CodeTarget>();
  const returnTo = useRef("");
  function openMentor(next: Exclude<MentorModal, null>) {
    setCodes(undefined);
    setMentorModal(next);
  }
  function openCodes(target: CodeTarget) {
    setMentorModal(null);
    setCodes(target);
  }
  const [shown, setShown] = useState(active);
  if (shown !== active) {
    setShown(active);
    // The code dialog stays open, because it shows the codes only once.
    setMentorModal(null);
  }
  const opening = useRef(false);
  useEffect(() => {
    opening.current = false;
    if (active) returnTo.current = active;
  }, [active, location.key]);
  function openStudent(student: string) {
    // The detail opens a moment later. A second tap must not add one more step.
    if (opening.current) return;
    opening.current = true;
    void navigate(location, { state: { student } });
  }
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    api.client
      .GET("/api/v1/dashboard/students", { signal })
      .then(({ data }) => {
        if (signal.aborted) return;
        if (Array.isArray(data)) setStudents(data);
        else setFailed(true);
      })
      .catch(() => {
        if (!signal.aborted) setFailed(true);
      });
    return () => controller.abort();
  }, [api, attempt]);
  if (session.status !== "authenticated") return null;
  const teacher = session.user.role === "teacher";
  const subject = teacher ? session.user.subject?.id : filter;
  if (failed || (teacher && !subject))
    return (
      <div role="alert">
        {copy.error}{" "}
        <button
          className="text-button"
          onClick={() => {
            setFailed(false);
            setAttempt((n) => n + 1);
          }}
        >
          {copy.retry}
        </button>
      </div>
    );
  if (!students) return <p role="status">{copy.loading}</p>;
  if (!students.length)
    return (
      <p className="mt-6" role="status">
        {copy.noStudents}
      </p>
    );
  const groups = [
    ...new Set(
      students.map((row) => row.student.class_name || copy.unclassified),
    ),
  ].sort((a, b) => a.localeCompare(b, "tr", { numeric: true }));
  const subjects = new Map(
    students.flatMap((row) =>
      row.topics.map((t) => [t.subject.id, t.subject.name] as const),
    ),
  );
  const members = students.filter(
    (row) => !group || (row.student.class_name || copy.unclassified) === group,
  );
  const rows = members
    .map((row) => ({
      ...row,
      topics: row.topics.filter((t) => !subject || t.subject.id === subject),
    }))
    .filter((row) => teacher || !filter || row.topics.length);
  return (
    <div className="register mt-10 grid min-w-0 items-start gap-9 wrap-anywhere">
      {teacher && (
        <MentorSection
          students={students}
          modal={codes ? null : mentorModal}
          hideToolbar={Boolean(active)}
          onOpen={openMentor}
          onClose={() => setMentorModal(null)}
        />
      )}
      {codes && (
        <AccessCodeDialog target={codes} onClose={() => setCodes(undefined)} />
      )}
      {active && (
        <Detail
          key={location.key}
          id={active}
          subject={subject ?? ""}
          back={() => void navigate(-1)}
          onAddNote={
            teacher
              ? (studentId) => openMentor({ kind: "note", studentId })
              : undefined
          }
        />
      )}
      {!active && (
        <section className="min-w-0">
          <div className="mb-5 flex flex-wrap items-end justify-between gap-4">
            <div>
              <h2 className="text-xl font-bold">{copy.performance}</h2>
              <p className="mt-1 text-sm text-(--muted)" role="status">
                {teacher && session.user.subject?.name + " · "}
                {rows.length} {copy.students}
              </p>
            </div>
            <div className="flex min-w-0 flex-wrap gap-3">
              {!teacher && (
                <label className="grid min-w-0 flex-1 gap-1 text-sm font-semibold max-sm:basis-32">
                  {copy.subject}
                  <select
                    className={control}
                    value={filter}
                    onChange={(e) => setFilter(e.target.value)}
                  >
                    <option value="">{copy.subjects}</option>
                    {[...subjects].map(([id, name]) => (
                      <option key={id} value={id}>
                        {name}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <label className="grid min-w-0 flex-1 gap-1 text-sm font-semibold max-sm:basis-32">
                {copy.group}
                <select
                  className={control}
                  value={group}
                  onChange={(e) => setGroup(e.target.value)}
                >
                  <option value="">{copy.groups}</option>
                  {groups.map((name) => (
                    <option key={name}>{name}</option>
                  ))}
                </select>
              </label>
              <button
                type="button"
                className="choice self-end"
                disabled={!members.length}
                onClick={() =>
                  openCodes({
                    kind: "group",
                    ids: members.map((row) => row.student.id),
                    name: group || tr.accessCodes.allStudents,
                  })
                }
              >
                {tr.accessCodes.openBulk}
              </button>
            </div>
          </div>
          {rows.length ? (
            <table
              className="roster w-full table-fixed text-left text-sm"
              aria-label={copy.performance}
            >
              <thead className="bg-(--canvas) text-(--muted)">
                <tr>
                  <th scope="col" className="w-1/3 p-2 sm:w-1/4 sm:p-3">
                    {copy.student}
                  </th>
                  <th scope="col" className="p-2 sm:p-3">
                    {copy.topic} · {copy.rate}
                  </th>
                  <th scope="col" className="w-24 p-2 text-right sm:w-32 sm:p-3">
                    {copy.assignedQuiz}
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-(--border)">
                {rows.map(({ student, topics, assigned_quiz_average }) => (
                  <tr key={student.id}>
                    <th scope="row" className="py-3 pr-2 max-sm:align-top sm:p-3">
                      <button
                        id={"student-" + student.id}
                        className="min-h-11 cursor-pointer text-left font-bold text-(--primary-dark) hover:underline"
                        ref={(button) => {
                          if (button && returnTo.current === student.id) {
                            button.focus();
                            returnTo.current = "";
                          }
                        }}
                        onClick={() => openStudent(student.id)}
                      >
                        {student.full_name}{" "}
                        <span className="sr-only">{copy.details}</span>
                        <Icon name="arrow" className="hidden sm:inline-block" />
                      </button>
                      <span className="block font-normal text-(--muted)">
                        {student.class_name || copy.unclassified}
                      </span>
                      <button
                        type="button"
                        className="text-button min-h-11 text-sm"
                        aria-describedby={"student-" + student.id}
                        onClick={() =>
                          openCodes({
                            kind: "user",
                            id: student.id,
                            name: student.full_name,
                          })
                        }
                      >
                        {tr.accessCodes.open}
                      </button>
                    </th>
                    <td className="px-2 py-5 sm:px-3">
                      <Topics topics={topics} />
                    </td>
                    <td className="p-2 text-right font-semibold tabular-nums max-sm:pt-5 max-sm:align-top sm:p-3">
                      {assigned_quiz_average == null
                        ? copy.none
                        : "%" + number.format(assigned_quiz_average)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p>{copy.noMatch}</p>
          )}
        </section>
      )}
    </div>
  );
}

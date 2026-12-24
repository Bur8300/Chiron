// UI-10 AI Token Analitiği (#194; FR-34, FR-07, NFR-15). Layout from the Stitch design of
// the product package; the teacher view and the table view from its HTML prototype.
import { useEffect, useRef, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { components } from "../api/generated/schema";
import { useAuth } from "../app/auth-context";
import { tr } from "../i18n/tr";
import { NativeFileOpenError } from "../mobile/files";

type Report = components["schemas"]["TokenAnalyticsReport"];
type Purpose = Report["by_purpose"][number]["purpose"];
type Preset = keyof typeof copy.presets;
type Query = {
  from: string;
  to: string;
  class_id?: string;
  course_id?: string;
  student_id?: string;
  purpose?: Purpose;
  role?: "student" | "teacher";
};
type SortKey = "name" | "tokens" | "quota";

const copy = tr.analytics;
const URL_PATH = "/api/v1/dashboard/token-analytics";
const number = new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 2 });
const dayLabel = new Intl.DateTimeFormat("tr-TR", { day: "numeric", month: "short", timeZone: "UTC" });
// Categorical series colors, in a fixed order; the usage without a course is gray.
const COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"];
const NO_COURSE = "#878787";
const QUOTA_WARNING = 80; // ≥%80, product package decision (Kota Uyarısı).
// The purposes in the report of a teacher: student usage with a course (review of #210).
const TEACHER_PURPOSES: string[] = ["question", "summary", "quiz"];
const control = "min-h-11 min-w-0 study-control border border-(--input-border) px-3 font-normal";
const panel = "min-w-0 study-panel p-4 sm:p-6";

function today() {
  return new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Europe/Istanbul",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
}

function shift(day: string, days: number) {
  return new Date(Date.parse(day) + days * 86_400_000).toISOString().slice(0, 10);
}

function presetPeriod(preset: Exclude<Preset, "custom">) {
  const to = today();
  const from = {
    today: to,
    week: shift(to, -6),
    days30: shift(to, -29),
    month: to.slice(0, 8) + "01",
  }[preset];
  return { from, to };
}

function Select({
  label,
  all,
  value,
  options,
  onChange,
}: {
  label: string;
  all?: string;
  value?: string;
  options: [string, string][];
  onChange: (value: string | undefined) => void;
}) {
  return (
    <label className="grid min-w-0 flex-1 basis-36 gap-1 text-sm font-semibold">
      {label}
      <select className={control} value={value ?? ""} onChange={(e) => onChange(e.target.value || undefined)}>
        {all && <option value="">{all}</option>}
        {options.map(([id, name]) => (
          <option key={id} value={id}>
            {name}
          </option>
        ))}
      </select>
    </label>
  );
}

export function TokenAnalyticsPage() {
  const { api, session, mobile } = useAuth();
  const [preset, setPreset] = useState<Preset>("days30");
  const [query, setQuery] = useState<Query>(() => presetPeriod("days30"));
  const [draft, setDraft] = useState({ from: query.from, to: query.to });
  const [invalid, setInvalid] = useState(false);
  const [report, setReport] = useState<Report>();
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [tables, setTables] = useState(false);
  const [sort, setSort] = useState<{ key: SortKey; up: boolean }>({ key: "tokens", up: false });
  const [csvError, setCsvError] = useState("");
  // A CSV that arrives after the page closed or after the log out must not open.
  const csvRequest = useRef<AbortController | null>(null);
  useEffect(() => () => csvRequest.current?.abort(), []);
  // Filter options from every report of this role, so a filter does not hide the others.
  const [options, setOptions] = useState({
    classes: new Map<string, string>(),
    courses: new Map<string, string>(),
    people: new Map<string, string>(),
  });

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    api.client
      .GET(URL_PATH, { params: { query }, signal })
      .then(({ data }) => {
        if (signal.aborted) return;
        if (!data || typeof data !== "object") return setFailed(true);
        setReport(data);
        setOptions((old) => ({
          classes: new Map([...old.classes, ...data.by_class.map((c) => [c.class_id, c.class_name] as [string, string])]),
          courses: new Map([
            ...old.courses,
            ...data.by_course.flatMap((c) => (c.course_id ? [[c.course_id, c.course_name] as [string, string]] : [])),
          ]),
          people: new Map([...old.people, ...data.by_student.map((s) => [s.student.id, s.student.full_name] as [string, string])]),
        }));
      })
      .catch(() => {
        if (!signal.aborted) setFailed(true);
      });
    return () => controller.abort();
  }, [api, query, attempt]);

  if (session.status !== "authenticated") return null;
  const teacher = session.user.role === "teacher";
  const teachersShown = query.role === "teacher";

  function change(next: Partial<Query>) {
    setReport(undefined);
    setFailed(false);
    setQuery((old) => ({ ...old, ...next }));
  }
  function choose(next: Preset) {
    setPreset(next);
    setInvalid(false);
    if (next !== "custom") {
      const period = presetPeriod(next);
      setDraft(period);
      change(period);
    }
  }
  async function download() {
    setCsvError("");
    csvRequest.current?.abort();
    csvRequest.current = new AbortController();
    const { signal } = csvRequest.current;
    const { data } = await api.client
      .GET(URL_PATH, { params: { query: { ...query, format: "csv" } }, parseAs: "blob", signal })
      .catch(() => ({ data: undefined }));
    if (signal.aborted) return;
    if (!data) return setCsvError(copy.csvError);
    const fileName = `token-analitigi-${query.from}-${query.to}.csv`;
    if (mobile.files) {
      // The WebView of the phone cannot save a file from a link.
      try {
        await mobile.files.openDownloadedFile(fileName, "text/csv", data as Blob);
      } catch (error) {
        setCsvError(error instanceof NativeFileOpenError ? copy.csvOpenError : copy.csvError);
      }
      return;
    }
    const link = document.createElement("a");
    link.href = URL.createObjectURL(data as Blob);
    link.download = fileName;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href));
  }

  const course = (id: string | null) => report?.by_course.find((c) => c.course_id === id)?.course_name ?? "";
  const color = (id: string | null) =>
    id === null ? NO_COURSE : COLORS[[...options.courses.keys()].indexOf(id) % COLORS.length] ?? NO_COURSE;
  const active = report?.by_student.filter((s) => s.total_tokens > 0).length ?? 0;
  const days = report?.daily_series.map((d) => ({
    day: dayLabel.format(new Date(d.date)),
    total: d.total_tokens,
    ...Object.fromEntries(d.by_course.map((c) => [c.course_id ?? "none", c.total_tokens])),
  }));
  // Both roles compare the classes: the class averages and the school line cover the same
  // courses (all courses, or the own subject of a teacher).
  const compare = (report?.by_class ?? []).map((c) => ({ name: c.class_name, average: c.average_tokens }));
  const people = [...(report?.by_student ?? [])].sort((a, b) => {
    const order =
      sort.key === "name"
        ? a.student.full_name.localeCompare(b.student.full_name, "tr")
        : sort.key === "tokens"
          ? a.total_tokens - b.total_tokens
          : a.monthly_quota_percent - b.monthly_quota_percent;
    return sort.up ? order : -order;
  });
  const personLabel = teachersShown ? copy.teacher : copy.student;
  const sortable = (key: SortKey, label: string, className = "") => (
    <th
      scope="col"
      className={`p-2 sm:p-3 ${className}`}
      aria-sort={sort.key === key ? (sort.up ? "ascending" : "descending") : undefined}
    >
      <button
        className="min-h-11 cursor-pointer font-semibold uppercase hover:underline"
        onClick={() => setSort({ key, up: sort.key === key ? !sort.up : key === "name" })}
      >
        {label}
        <span aria-hidden="true">{sort.key === key ? (sort.up ? " ↑" : " ↓") : " ↕"}</span>
      </button>
    </th>
  );

  return (
    <div className="page-content">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="page-heading">
          <h1 tabIndex={-1}>{tr.pages.analytics.title}</h1>
          <p className="page-description">
            {teacher ? copy.teacherDescription(session.user.subject?.name ?? "") : copy.adminDescription}
          </p>
        </div>
        <button className="text-button min-h-11" onClick={download}>
          {copy.csv}
        </button>
      </div>
      {csvError && (
        <p className="mt-2 text-(--error)" role="alert">
          {csvError}
        </p>
      )}

      <section className={`register mt-8 ${panel}`} aria-label={copy.period}>
        <div className="flex flex-wrap gap-2" role="group" aria-label={copy.period}>
          {(Object.keys(copy.presets) as Preset[]).map((key) => (
            <button
              key={key}
              className={preset === key ? "primary-button min-h-11" : "text-button min-h-11 px-3"}
              aria-pressed={preset === key}
              onClick={() => choose(key)}
            >
              {copy.presets[key]}
            </button>
          ))}
        </div>
        {preset === "custom" && (
          <form
            className="period-form mt-4 grid items-end gap-3"
            onSubmit={(e) => {
              e.preventDefault();
              if (draft.from > draft.to) return setInvalid(true);
              setInvalid(false);
              change(draft);
            }}
          >
            {(["from", "to"] as const).map((key) => (
              <label className="grid min-w-0 gap-1 text-sm font-semibold" key={key}>
                {copy[key]}
                <input
                  className={control}
                  type="date"
                  required
                  value={draft[key]}
                  aria-invalid={invalid}
                  onChange={(e) => {
                    setInvalid(false);
                    setDraft({ ...draft, [key]: e.target.value });
                  }}
                />
              </label>
            ))}
            <button className="primary-button" type="submit">
              {copy.apply}
            </button>
          </form>
        )}
        {invalid && (
          <p className="mt-3 text-(--error)" role="alert">
            {copy.invalid}
          </p>
        )}
        <div className="mt-4 flex flex-wrap gap-3">
          {/* Teachers have no class, so the API ignores class_id with role=teacher. */}
          {!teachersShown && (
            <Select label={copy.group} all={copy.groups} value={query.class_id} options={[...options.classes]} onChange={(class_id) => change({ class_id })} />
          )}
          <Select label={copy.course} all={copy.courses} value={query.course_id} options={[...options.courses]} onChange={(course_id) => change({ course_id })} />
          <Select
            label={personLabel}
            all={copy.students}
            value={query.student_id}
            options={[...options.people]}
            onChange={(student_id) => change({ student_id })}
          />
          <Select
            label={copy.purpose}
            all={copy.purposes}
            value={query.purpose}
            // The report of a teacher has only student usage with a course.
            options={Object.entries(copy.purposeNames).filter(([p]) => !teacher || TEACHER_PURPOSES.includes(p))}
            onChange={(purpose) => change({ purpose: purpose as Purpose | undefined })}
          />
          {!teacher && (
            <Select
              label={copy.role}
              value={query.role ?? "student"}
              options={Object.entries(copy.roles)}
              onChange={(role) => {
                // Students and teachers are different people: start the person options again.
                setOptions((old) => ({ ...old, people: new Map() }));
                change({ role: role === "teacher" ? "teacher" : undefined, student_id: undefined });
              }}
            />
          )}
        </div>
      </section>

      {failed ? (
        <div className="mt-6" role="alert">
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
      ) : !report ? (
        <p className="mt-6" role="status">
          {copy.loading}
        </p>
      ) : (
        <div className="register mt-6 grid min-w-0 gap-6">
          <ul className="grid grid-cols-[repeat(auto-fit,minmax(min(11rem,100%),1fr))] gap-4" aria-label={copy.summary}>
            <li className={panel}>
              <p className="text-sm text-(--muted)">{copy.total}</p>
              <p className="text-2xl font-bold tabular-nums">{number.format(report.total_tokens)}</p>
              <p className="text-sm text-(--muted)">{copy.requestsOf(number.format(report.request_count))}</p>
            </li>
            <li className={panel}>
              <p className="text-sm text-(--muted)">{copy.average}</p>
              <p className="text-2xl font-bold tabular-nums">
                {number.format(active ? report.total_tokens / active : 0)}
              </p>
              <p className="text-sm text-(--muted)">
                {report.global_average_tokens == null
                  ? copy.noSchool
                  : copy.school(number.format(report.global_average_tokens))}
              </p>
            </li>
            <li className={panel}>
              <p className="text-sm text-(--muted)">{copy.quota}</p>
              <p className="text-2xl font-bold tabular-nums">
                {copy.quotaCount(
                  report.by_student.filter((s) => s.monthly_quota_percent >= QUOTA_WARNING).length,
                  teachersShown,
                )}
              </p>
            </li>
            <li className={panel}>
              <p className="text-sm text-(--muted)">{copy.active}</p>
              <p className="text-2xl font-bold tabular-nums">
                {active} / {report.by_student.length}
              </p>
              <p className="text-sm text-(--muted)">{copy.activeNote}</p>
            </li>
          </ul>

          <div className="flex justify-end">
            <button className="text-button min-h-11" onClick={() => setTables(!tables)}>
              {tables ? copy.chartView : copy.tableView}
            </button>
          </div>

          {!report.total_tokens && <p role="status">{copy.empty}</p>}

          <div className="grid min-w-0 gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
            <section className={panel}>
              <h2 className="text-xl font-bold">{copy.daily}</h2>
              {tables ? (
                <table className="mt-4 w-full text-left text-sm" aria-label={copy.daily}>
                  <thead className="text-(--muted)">
                    <tr>
                      <th scope="col" className="p-2">{copy.day}</th>
                      {report.by_course.map((c) => (
                        <th key={c.course_id ?? "none"} scope="col" className="p-2 text-right">{c.course_name}</th>
                      ))}
                      <th scope="col" className="p-2 text-right">{copy.sum}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-(--border)">
                    {report.daily_series.map((d) => (
                      <tr key={d.date}>
                        <th scope="row" className="p-2 font-normal">{dayLabel.format(new Date(d.date))}</th>
                        {report.by_course.map((c) => (
                          <td key={c.course_id ?? "none"} className="p-2 text-right">
                            {number.format(d.by_course.find((x) => x.course_id === c.course_id)?.total_tokens ?? 0)}
                          </td>
                        ))}
                        <td className="p-2 text-right font-semibold">{number.format(d.total_tokens)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <>
                  <ul className="mt-3 flex flex-wrap gap-4 text-sm text-(--muted)" aria-hidden="true">
                    {report.by_course.map((c) => (
                      <li key={c.course_id ?? "none"} className="flex items-center gap-2">
                        <span className="inline-block size-3 rounded-sm" style={{ background: color(c.course_id) }} />
                        {c.course_name}
                      </li>
                    ))}
                  </ul>
                  <div className="mt-4 h-64" aria-hidden="true">
                    <ResponsiveContainer>
                      <BarChart data={days} accessibilityLayer={false}>
                        <CartesianGrid vertical={false} stroke="#e7e7e7" />
                        <XAxis dataKey="day" tickLine={false} fontSize={12} />
                        <YAxis tickFormatter={(v: number) => number.format(v)} width={64} fontSize={12} />
                        <Tooltip formatter={(v) => number.format(Number(v))} />
                        {report.by_course.map((c) => (
                          <Bar
                            key={c.course_id ?? "none"}
                            dataKey={c.course_id ?? "none"}
                            name={course(c.course_id)}
                            stackId="day"
                            fill={color(c.course_id)}
                            maxBarSize={28}
                            isAnimationActive={false}
                          />
                        ))}
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </>
              )}
            </section>

            <section className={panel}>
              <h2 className="text-xl font-bold">{copy.split}</h2>
              <ul className="mt-4 grid gap-4" aria-label={copy.split}>
                {report.by_purpose.map((p) => {
                  const percent = report.total_tokens ? Math.round((p.total_tokens * 100) / report.total_tokens) : 0;
                  return (
                    <li key={p.purpose}>
                      <div className="flex justify-between gap-3 text-sm">
                        <span>{copy.purposeNames[p.purpose]}</span>
                        <span className="font-semibold tabular-nums">%{percent}</span>
                      </div>
                      <span aria-hidden="true" className="mt-1 block h-2 overflow-hidden bg-(--soft)">
                        <span className="block h-full bg-(--primary)" style={{ width: percent + "%" }} />
                      </span>
                    </li>
                  );
                })}
              </ul>
            </section>
          </div>

          {/* The comparison is by class, and teachers have no class. */}
          {!teachersShown && (
            <section className={panel}>
              <h2 className="text-xl font-bold">{copy.compare}</h2>
              {tables ? (
                <table className="mt-4 w-full text-left text-sm" aria-label={copy.compare}>
                  <thead className="text-(--muted)">
                    <tr>
                      <th scope="col" className="p-2">{copy.name}</th>
                      <th scope="col" className="p-2 text-right">{copy.average}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-(--border)">
                    {compare.map((row) => (
                      <tr key={row.name}>
                        <th scope="row" className="p-2 font-normal">{row.name}</th>
                        <td className="p-2 text-right">{number.format(row.average)}</td>
                      </tr>
                    ))}
                    {report.global_average_tokens != null && (
                      <tr>
                        <th scope="row" className="p-2 font-normal">{copy.schoolLine}</th>
                        <td className="p-2 text-right">{number.format(report.global_average_tokens)}</td>
                      </tr>
                    )}
                  </tbody>
                </table>
              ) : (
                <div className="mt-4 h-64" aria-hidden="true">
                  <ResponsiveContainer>
                    <BarChart data={compare} accessibilityLayer={false}>
                      <CartesianGrid vertical={false} stroke="#e7e7e7" />
                      <XAxis dataKey="name" tickLine={false} fontSize={12} />
                      <YAxis tickFormatter={(v: number) => number.format(v)} width={64} fontSize={12} />
                      <Tooltip formatter={(v) => number.format(Number(v))} />
                      <Bar dataKey="average" name={copy.average} fill={COLORS[0]} maxBarSize={48} isAnimationActive={false} />
                      {report.global_average_tokens != null && (
                        <ReferenceLine
                          y={report.global_average_tokens}
                          stroke="#565c69"
                          strokeDasharray="6 4"
                          ifOverflow="extendDomain"
                          label={{ value: copy.schoolLine, position: "insideTopRight", fontSize: 12 }}
                        />
                      )}
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </section>
          )}

          {/* A small screen scrolls the table, not the page; the region is reachable by keyboard. */}
          <section
            className={`${panel} overflow-x-auto`}
            tabIndex={0}
            aria-label={teachersShown ? copy.teacherTable : copy.studentTable}
          >
            <table
              className="w-full min-w-xl text-left text-sm"
              aria-label={teachersShown ? copy.teacherTable : copy.studentTable}
            >
              <thead className="text-(--muted)">
                <tr>
                  {sortable("name", personLabel, "w-1/3")}
                  <th scope="col" className="p-2 sm:p-3">{copy.topCourse}</th>
                  {sortable("tokens", copy.tokens, "text-right")}
                  <th scope="col" className="p-2 text-right sm:p-3">{copy.requests}</th>
                  {sortable("quota", copy.quotaColumn, "text-right")}
                </tr>
              </thead>
              <tbody className="divide-y divide-(--border)">
                {people.map((row) => {
                  const near = row.monthly_quota_percent >= QUOTA_WARNING;
                  return (
                    <tr key={row.student.id}>
                      <th scope="row" className="p-2 sm:p-3">
                        {row.student.full_name}
                        <span className="block font-normal text-(--muted)">{row.student.class_name}</span>
                      </th>
                      <td className="p-2 sm:p-3">{row.top_course_name ?? copy.none}</td>
                      <td className="p-2 text-right font-semibold tabular-nums sm:p-3">{number.format(row.total_tokens)}</td>
                      <td className="p-2 text-right tabular-nums sm:p-3">{number.format(row.request_count)}</td>
                      <td className="p-2 text-right sm:p-3">
                        <span
                          className={`inline-block rounded px-2 py-0.5 tabular-nums ${near ? "bg-[#fdecc8] text-[#6b3d00]" : "bg-(--soft) text-(--primary-dark)"}`}
                        >
                          %{number.format(row.monthly_quota_percent)}
                          {near && " · " + copy.near}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </section>
        </div>
      )}
    </div>
  );
}

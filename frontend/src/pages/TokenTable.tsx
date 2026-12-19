import { useEffect, useState } from "react";
import type { components } from "../api/generated/schema";
import { useAuth } from "../app/auth-context";
import { tr } from "../i18n/tr";

type Schema = components["schemas"];
const copy = tr.dashboard;
const number = new Intl.NumberFormat("tr-TR");
const dateStyle = new Intl.DateTimeFormat("tr-TR", {
  dateStyle: "medium",
  timeZone: "UTC",
});
const field =
  "min-w-0 w-full min-h-11 rounded-lg border border-(--input-border) bg-(--surface) px-3 font-normal";

function currentPeriod() {
  const to = new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Europe/Istanbul",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
  return { from: to.slice(0, 8) + "01", to };
}

export function TokenTable({ members }: { members: Schema["StudentRef"][] }) {
  const { api } = useAuth();
  const [period, setPeriod] = useState(currentPeriod);
  const [draft, setDraft] = useState(period);
  const [invalid, setInvalid] = useState(false);
  const [data, setData] = useState<Schema["StudentTokenUsage"][]>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    api.client
      .GET("/api/v1/dashboard/token-usage", {
        params: { query: period },
        signal,
      })
      .then(({ data }) => {
        if (signal.aborted) return;
        if (Array.isArray(data)) setData(data);
        else setFailed(true);
      })
      .catch(() => {
        if (!signal.aborted) setFailed(true);
      });
    return () => controller.abort();
  }, [api, period]);
  function load(range: typeof period) {
    setFailed(false);
    setData(undefined);
    setPeriod({ ...range });
  }
  const usage = new Map(data?.map((row) => [row.student.id, row]));
  return (
    <section className="min-w-0 rounded-2xl border border-(--border) bg-(--surface) p-4 sm:p-6">
      <h2 className="text-xl font-bold">{copy.usage}</h2>
      <p className="mt-1 text-sm text-(--muted)">{copy.period}</p>
      <form
        className="my-5 grid items-end gap-3 sm:grid-cols-[1fr_1fr_auto]"
        onSubmit={(e) => {
          e.preventDefault();
          if (draft.from > draft.to) {
            setInvalid(true);
            return;
          }
          setInvalid(false);
          load(draft);
        }}
      >
        {(["from", "to"] as const).map((key) => (
          <label className="grid min-w-0 gap-1 text-sm font-semibold" key={key}>
            {copy[key]}
            <input
              className={field}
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
      {invalid && (
        <p className="mb-3 text-(--error)" role="alert">
          {copy.invalid}
        </p>
      )}
      {failed ? (
        <div role="alert">
          {copy.error}{" "}
          <button className="text-button" onClick={() => load(period)}>
            {copy.retry}
          </button>
        </div>
      ) : !data ? (
        <p role="status">{copy.loading}</p>
      ) : (
        <table
          className="w-full table-fixed text-left text-sm"
          aria-label={copy.usage}
        >
          <caption className="pb-3 text-left text-(--muted)">
            {dateStyle.formatRange(new Date(period.from), new Date(period.to))}
          </caption>
          <thead className="bg-(--canvas) text-(--muted)">
            <tr>
              <th className="w-1/2 p-2 sm:p-3" scope="col">
                {copy.student}
              </th>
              <th className="p-2 text-right sm:p-3" scope="col">
                {copy.tokens}
              </th>
              <th className="p-2 text-right sm:p-3" scope="col">
                {copy.requests}
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-(--border)">
            {members.map((student) => {
              const row = usage.get(student.id);
              return (
                <tr key={student.id}>
                  <th scope="row" className="p-2 sm:p-3">
                    <span>{student.full_name}</span>{" "}
                    <span className="block font-normal text-(--muted) sm:inline">
                      {student.class_name}
                    </span>
                  </th>
                  <td className="p-2 text-right font-semibold tabular-nums sm:p-3">
                    {row ? number.format(row.total_tokens) : copy.missing}
                  </td>
                  <td className="p-2 text-right tabular-nums sm:p-3">
                    {row ? number.format(row.request_count) : copy.missing}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </section>
  );
}

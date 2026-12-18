import { useEffect, useState } from "react";
import { Link } from "react-router";
import type { components } from "../api/generated/schema";
import { useAuth } from "../app/auth-context";
import { Icon } from "../components/Icon";
import { tr } from "../i18n/tr";

type Plan = components["schemas"]["StudyPlan"];
type Item = components["schemas"]["StudyPlanItem"];
const copy = tr.plan;
const date = new Intl.DateTimeFormat("tr-TR", {
  dateStyle: "long",
  timeZone: "UTC",
});
const snapshot = new Intl.DateTimeFormat("tr-TR", {
  dateStyle: "long",
  timeStyle: "short",
  timeZone: "Europe/Istanbul",
});
const rate = new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 2 });

function weekRange(start: string) {
  const monday = new Date(start + "T00:00:00Z");
  const sunday = new Date(monday);
  sunday.setUTCDate(monday.getUTCDate() + 6);
  return date.formatRange(monday, sunday);
}

function Topic({ item }: { item: Item }) {
  const course = "?course=" + encodeURIComponent(item.course_id);
  const steps = item.steps.length
    ? item.steps
    : [
        { kind: "review_topic", text: copy.review },
        { kind: "practice_questions", text: copy.practice },
      ];
  return (
    <article className="grid min-w-0 gap-4 rounded-2xl border border-(--border) bg-(--surface) p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <h2 className="text-xl font-bold">{item.topic.name}</h2>
        <span className="rounded-full bg-(--soft) px-3 py-1 text-sm font-bold text-(--primary-dark)">
          {item.hours} {copy.hours}
        </span>
      </div>
      <div className="flex flex-wrap gap-x-3 gap-y-1 text-sm text-(--muted)">
        <strong className="text-(--ink)">
          {copy.rate} %{rate.format(item.success_rate)}
        </strong>
        {item.reason === "below_threshold" ? (
          <span>{copy.threshold}</span>
        ) : (
          item.class_average !== null && (
            <span>
              {copy.average} %{rate.format(item.class_average)}
            </span>
          )
        )}
      </div>
      <ol className="divide-y divide-(--border) border-y border-(--border)">
        {steps.map((step, index) => (
          <li key={index}>
            <Link
              className="flex min-h-12 items-center gap-3 py-3 hover:text-(--primary-dark) hover:underline"
              to={"/ogrenci/kaynaklar" + course}
            >
              <span className="font-bold text-(--primary)" aria-hidden="true">
                {index + 1}.
              </span>
              <span className="flex-1">
                {step.text}
                <span className="sr-only"> · {copy.sources}</span>
              </span>
              <Icon name="arrow" className="shrink-0 text-(--primary)" />
            </Link>
          </li>
        ))}
      </ol>
      <Link
        className="inline-flex min-h-11 w-fit items-center gap-2 font-semibold text-(--primary-dark) hover:underline"
        to={"/ogrenci/sinavlar" + course}
      >
        <Icon name="quiz" />
        {copy.quiz}
        <span className="sr-only"> · {item.topic.name}</span>
      </Link>
    </article>
  );
}

function Week({ plan }: { plan: Plan }) {
  const ready = plan.status === "ready";
  const hours = plan.items.reduce((sum, item) => sum + item.hours, 0);
  return (
    <>
      <section className="flex flex-wrap items-center justify-between gap-4 rounded-2xl bg-(--navigation) p-5 text-white sm:p-6">
        <div className="grid gap-2">
          <h2 className="flex items-center gap-3 text-lg font-bold">
            <Icon name="calendar" className="shrink-0" />
            {weekRange(plan.week_start)}
          </h2>
          {plan.grades_read_at && (
            <p className="text-sm text-(--navigation-muted)">
              {copy.grades} ·{" "}
              <time dateTime={plan.grades_read_at}>
                {snapshot.format(new Date(plan.grades_read_at))}
              </time>
            </p>
          )}
        </div>
        {ready && (
          <strong className="text-lg">
            {plan.items.length} {copy.topic} · {hours} {copy.hours}
          </strong>
        )}
      </section>
      {ready ? (
        <div className="grid items-start gap-5 xl:grid-cols-2">
          {plan.items.map((item) => (
            <Topic key={item.course_id + item.topic.id} item={item} />
          ))}
        </div>
      ) : (
        <section className="grid justify-items-start gap-3 rounded-2xl border border-(--border) bg-(--surface) p-6">
          <h2 className="text-xl font-bold">
            {plan.status === "no_grades" ? copy.noGrades : copy.strong}
          </h2>
          <p className="text-(--muted)">
            {plan.status === "no_grades" ? copy.noGradesNote : copy.strongNote}
          </p>
          {plan.status === "no_weak_topics" && (
            <Link className="primary-button" to="/ogrenci/sinavlar">
              {copy.quiz}
            </Link>
          )}
        </section>
      )}
    </>
  );
}

export function StudyPlanPage() {
  const { api } = useAuth();
  const [state, setState] = useState<Plan | "loading" | "pending" | "error">(
    "loading",
  );
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    api.client
      .GET("/api/v1/study-plans/current", { signal })
      .then(({ data, error, response }) => {
        if (signal.aborted) return;
        if (data && Array.isArray(data.items)) setState(data);
        else
          setState(
            response.status === 404 && error?.code === "plan_not_created"
              ? "pending"
              : "error",
          );
      })
      .catch(() => {
        if (!signal.aborted) setState("error");
      });
    return () => controller.abort();
  }, [api, attempt]);
  return (
    <div className="page-content wrap-anywhere">
      <div className="page-heading">
        <h1 tabIndex={-1}>{tr.pages.planner.title}</h1>
        <p className="page-description">{tr.pages.planner.description}</p>
      </div>
      <div className="mt-7 grid gap-5">
        {typeof state === "object" ? (
          <Week plan={state} />
        ) : state === "loading" ? (
          <p role="status">{copy.loading}</p>
        ) : (
          <div className="grid justify-items-start gap-4 rounded-xl border border-(--border) bg-(--surface) p-5">
            <p role={state === "error" ? "alert" : "status"}>
              {state === "error" ? copy.failed : copy.pending}
            </p>
            <button
              className="primary-button"
              onClick={() => {
                setState("loading");
                setAttempt((n) => n + 1);
              }}
            >
              {state === "error" ? copy.retry : copy.refresh}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

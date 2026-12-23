import { Link } from "react-router";
import { Icon } from "../../components/Icon";
import { tr } from "../../i18n/tr";
import type { PlanItem, PlanStep } from "./useStudyPlan";

const copy = tr.plan;
const rateFmt = new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 2 });

type TopicCardProps = {
  item: PlanItem;
  courseName?: string;
  pendingSteps: Record<string, boolean>;
  onToggleStep: (stepId: string, completed: boolean) => void;
};

export function TopicCard({
  item,
  courseName,
  pendingSteps,
  onToggleStep,
}: TopicCardProps) {
  const courseQuery = "?course=" + encodeURIComponent(item.course_id);
  const steps: PlanStep[] = item.steps.length
    ? item.steps
    : [
        { kind: "review_topic", text: copy.review },
        { kind: "practice_questions", text: copy.practice },
      ];

  return (
    <article className="study-panel grid min-w-0 gap-4 p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="grid min-w-0 gap-1.5">
          {courseName && (
            <span className="w-fit rounded-full bg-(--academic-blue-soft) px-2.5 py-0.5 text-xs font-semibold text-(--primary-dark)">
              {courseName}
            </span>
          )}
          <h3 className="text-xl font-bold">{item.topic.name}</h3>
        </div>
        <span className="shrink-0 rounded-full bg-(--soft) px-3 py-1 text-sm font-bold text-(--primary-dark)">
          {item.hours} {copy.hours}
        </span>
      </div>

      <div className="flex flex-wrap gap-x-3 gap-y-1 text-sm text-(--muted)">
        <strong className="text-(--ink)">
          {copy.rate} %{rateFmt.format(item.success_rate)}
        </strong>
        {item.reason === "maintenance" ? (
          <span>{copy.maintenanceReason}</span>
        ) : item.reason === "below_threshold" ? (
          <span>{copy.threshold}</span>
        ) : (
          item.class_average !== null && (
            <span>
              {copy.average} %{rateFmt.format(item.class_average)}
            </span>
          )
        )}
      </div>

      <ol className="divide-y divide-(--border) border-y border-(--border)">
        {steps.map((step, index) => {
          const stepId = step.id;
          const isDone = Boolean(step.completed_at);
          const isPending = Boolean(stepId && pendingSteps[stepId]);
          const labelId = stepId
            ? `step-label-${stepId}`
            : `step-label-${item.topic.id}-${index}`;

          return (
            <li key={stepId ?? index} className="flex items-center gap-3 py-2">
              {stepId ? (
                <span className="flex min-h-11 min-w-11 shrink-0 items-center justify-center">
                  <input
                    type="checkbox"
                    className="h-5 w-5 cursor-pointer"
                    checked={isDone}
                    disabled={isPending}
                    aria-labelledby={labelId}
                    onChange={(e) => onToggleStep(stepId, e.target.checked)}
                  />
                </span>
              ) : (
                <span
                  className="font-bold text-(--primary)"
                  aria-hidden="true"
                >
                  {index + 1}.
                </span>
              )}
              <Link
                id={labelId}
                className={
                  "flex min-h-11 min-w-0 flex-1 items-center gap-3 py-1 hover:text-(--primary-dark) hover:underline" +
                  (isDone ? " text-(--muted) line-through" : "")
                }
                to={"/ogrenci/kaynaklar" + courseQuery}
              >
                <span className="min-w-0 flex-1">
                  {step.text}
                  <span className="sr-only"> · {copy.sources}</span>
                </span>
                <Icon name="arrow" className="shrink-0 text-(--primary)" />
              </Link>
            </li>
          );
        })}
      </ol>

      <Link
        className="inline-flex min-h-11 w-fit items-center gap-2 font-semibold text-(--primary-dark) hover:underline"
        to={"/ogrenci/sinavlar" + courseQuery}
      >
        <Icon name="quiz" />
        {copy.quiz}
        <span className="sr-only"> · {item.topic.name}</span>
      </Link>
    </article>
  );
}

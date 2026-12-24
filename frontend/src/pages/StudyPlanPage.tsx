import { Link } from "react-router";
import { tr } from "../i18n/tr";
import { DeferredBacklog, TeacherNotesSection } from "./plan/PlanNotes";
import { TopicCard } from "./plan/TopicCard";
import { useStudyPlan, type Plan } from "./plan/useStudyPlan";
import { WeekBanner } from "./plan/WeekBanner";

const copy = tr.plan;

function PlanBody({
  plan,
  courses,
  pendingSteps,
  onToggleStep,
}: {
  plan: Plan;
  courses: Record<string, string>;
  pendingSteps: Record<string, boolean>;
  onToggleStep: (stepId: string, completed: boolean) => void;
}) {
  const activeItems = plan.items.filter((item) => !item.is_deferred);
  const deferredItems = plan.items.filter((item) => item.is_deferred);
  const notes = plan.notes ?? [];
  const isMaintenance = plan.plan_mode === "maintenance";

  if (plan.status === "no_grades") {
    return (
      <>
        <TeacherNotesSection notes={notes} courses={courses} />
        <section className="study-panel grid justify-items-start gap-3 p-6">
          <h2 className="text-xl font-bold">{copy.noGrades}</h2>
          <p className="text-(--muted)">{copy.noGradesNote}</p>
        </section>
      </>
    );
  }

  if (plan.status === "no_weak_topics" && activeItems.length === 0) {
    return (
      <>
        <TeacherNotesSection notes={notes} courses={courses} />
        <section className="study-panel grid justify-items-start gap-3 p-6">
          <h2 className="text-xl font-bold">{copy.strong}</h2>
          <p className="text-(--muted)">{copy.strongNote}</p>
          <Link className="primary-button" to="/ogrenci/sinavlar">
            {copy.quiz}
          </Link>
        </section>
      </>
    );
  }

  return (
    <>
      {isMaintenance && (
        <section className="study-panel grid gap-1.5 border-(--primary)/25 bg-(--academic-blue-soft) p-4 text-sm">
          <strong className="font-bold text-(--primary-dark)">
            {copy.maintenanceTitle}
          </strong>
          <p className="text-(--ink)">{copy.maintenanceNote}</p>
        </section>
      )}
      <TeacherNotesSection notes={notes} courses={courses} />
      <div className="grid items-start gap-6 lg:grid-cols-2">
        {activeItems.map((item) => (
          <TopicCard
            key={item.course_id + item.topic.id}
            item={item}
            courseName={courses[item.course_id]}
            pendingSteps={pendingSteps}
            onToggleStep={onToggleStep}
          />
        ))}
      </div>
      <DeferredBacklog items={deferredItems} courses={courses} />
    </>
  );
}

export function StudyPlanPage() {
  const state = useStudyPlan();

  return (
    <div className="page-content wrap-anywhere">
      <div className="page-heading">
        <h1 tabIndex={-1}>{tr.pages.planner.title}</h1>
        <p className="page-description">{tr.pages.planner.description}</p>
      </div>
      <div className="mt-7 grid min-w-0 gap-6">
        {typeof state.current === "object" ? (
          <>
            <WeekBanner
              plan={state.activePlan}
              fallbackPlan={state.current}
              viewMode={state.viewMode}
              history={state.history}
              historyLoading={state.historyLoading}
              historyError={state.historyError}
              nextCursor={state.nextCursor}
              selectedWeek={state.selectedWeek}
              onSelectWeek={state.setSelectedWeek}
              onOpenCurrent={state.openCurrent}
              onOpenHistory={state.openHistory}
              onLoadMore={state.loadMoreHistory}
              onRetryHistory={state.reloadHistory}
              savedCap={state.savedCap}
              capBusy={state.capBusy}
              capMessage={state.capMessage}
              capError={state.capError}
              onSaveCap={state.saveHourCap}
            />

            {state.stepError && (
              <p role="alert" className="text-sm font-semibold text-(--error)">
                {state.stepError}
              </p>
            )}

            {state.activePlan && (
              <PlanBody
                plan={state.activePlan}
                courses={state.courses}
                pendingSteps={state.pendingSteps}
                onToggleStep={state.toggleStep}
              />
            )}
          </>
        ) : state.current === "loading" ? (
          <p role="status">{copy.loading}</p>
        ) : (
          <div className="study-panel grid justify-items-start gap-4 p-5">
            <p role={state.current === "error" ? "alert" : "status"}>
              {state.current === "error" ? copy.failed : copy.pending}
            </p>
            <button className="primary-button" onClick={state.reload}>
              {state.current === "error" ? copy.retry : copy.refresh}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

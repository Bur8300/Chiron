import { AssignmentsPage } from "./AssignmentsPage";
import { CoursesPage } from "./CoursesPage";
import { Link } from "react-router";
import { pageRoutes, type PageRoute } from "../app/routes";
import { EmptyState } from "../components/EmptyState";
import { MaterialsPage } from "./MaterialsPage";
import { Icon } from "../components/Icon";
import { StudyPlanPage } from "./StudyPlanPage";
import { tr } from "../i18n/tr";
import { DashboardPage } from "./DashboardPage";

export function StudyPage({ route }: { route: PageRoute }) {
  if (route.page === "accounts") return <AssignmentsPage />;
  if (route.page === "courses" || route.page === "sources") {
    return <CoursesPage page={route.page} />;
  }
  const copy = tr.pages[route.page];
  if (route.page === "summaries" || route.page === "quizzes") {
    return <MaterialsPage page={route.page} />;
  }
  const shortcuts = pageRoutes
    .filter((item) => item.role === route.role && item.page !== route.page)
    .slice(0, 3);
  if (route.page === "planner") return <StudyPlanPage />;
  return (
    <div className="page-content">
      <div className="page-heading">
        <h1 tabIndex={-1}>{copy.title}</h1>
        <p className="page-description">{copy.description}</p>
      </div>
      {route.page === "teacher" || route.page === "admin" ? (
        <DashboardPage />
      ) : (
        <>
          <EmptyState title={copy.empty} description={copy.hint} />
          {shortcuts.length > 0 && (
            <section className="next-section" aria-labelledby="next-heading">
              <div className="section-heading">
                <h2 id="next-heading">
                  {route.role === "student" ? tr.explore : tr.staff.explore}
                </h2>
                <p>
                  {route.role === "student"
                    ? tr.exploreNote
                    : tr.staff.exploreNote}
                </p>
              </div>
              <div className="grid gap-2">
                {shortcuts.map((item) => (
                  <Link
                    className="shortcut-card"
                    key={item.path}
                    to={item.path}
                  >
                    <span className="shortcut-icon">
                      <Icon name={item.icon} />
                    </span>
                    <div className="shortcut-copy">
                      <h3>{tr.pages[item.page].label}</h3>
                      <p>{tr.pages[item.page].description}</p>
                    </div>
                    <span className="card-action">
                      {tr.open}
                      <Icon name="arrow" />
                    </span>
                  </Link>
                ))}
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
}

import { StudyPlanPage } from "./StudyPlanPage";
import { MaterialsPage } from "./MaterialsPage";
import { CoursesPage } from "./CoursesPage";
import { AssignmentsPage } from "./AssignmentsPage";
import { Link } from "react-router";
import { type PageRoute } from "../app/routes";
import { DashboardPage } from "./DashboardPage";
import { Icon } from "../components/Icon";
import { tr } from "../i18n/tr";

export function StudyPage({ route }: { route: PageRoute }) {
  if (route.page === "courses" || route.page === "sources") return <CoursesPage page={route.page}/>;
  if (route.page === "summaries" || route.page === "quizzes") return <MaterialsPage page={route.page}/>;
  if (route.page === "planner") return <StudyPlanPage/>;
  if (route.page === "accounts") return <AssignmentsPage />;
  const copy = tr.pages[route.page];
  return (
    <div className="page-content">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="page-heading">
          <h1 tabIndex={-1}>{copy.title}</h1>
          <p className="page-description">{copy.description}</p>
        </div>
        {route.page === "admin" && <Link className="manage-link" to="/yonetici/hesaplar">{tr.pages.accounts.label}<Icon name="arrow"/></Link>}
      </div>
      <DashboardPage />
    </div>
  );
}

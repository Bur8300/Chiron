import { useEffect } from "react";
import {
  Link,
  Navigate,
  Outlet,
  Route,
  Routes,
  useLocation,
} from "react-router";
import { AppShell } from "./app/AppShell";
import { uiRole } from "./app/useSession";
import { useAuth } from "./app/auth-context";
import { AuthProvider } from "./app/AuthProvider";
import { pageRoutes, roleHome, type Role } from "./app/routes";
import { tr } from "./i18n/tr";
import { EntryPage } from "./pages/EntryPage";
import { AccountPage } from "./pages/AccountPage";
import { StudyPage } from "./pages/StudyPage";
import { QuestionsPage } from "./pages/QuestionsPage";

function SessionGate({ role }: { role?: Role }) {
  const { session, restore } = useAuth();
  if (session.status === "loading")
    return (
      <main id="main-content" className="not-found">
        <p role="status">{tr.auth.loading}</p>
      </main>
    );
  if (session.status === "unavailable")
    return (
      <main id="main-content" className="not-found">
        <h1 tabIndex={-1}>{tr.auth.unavailable}</h1>
        <button className="primary-button" onClick={() => void restore()}>
          {tr.auth.retry}
        </button>
      </main>
    );
  if (session.status === "anonymous") return <Navigate to="/giris" replace />;
  if (role && role !== uiRole(session.user))
    return (
      <main id="main-content" className="not-found">
        <h1 tabIndex={-1}>{tr.auth.denied}</h1>
        <Link className="primary-button" to={roleHome[uiRole(session.user)]}>
          {tr.auth.home}
        </Link>
      </main>
    );
  return <Outlet />;
}
function AccountShell() {
  const { session } = useAuth();
  return session.status === "authenticated" ? (
    <AppShell role={uiRole(session.user)} />
  ) : null;
}
function AppRoutes() {
  const { pathname } = useLocation();
  const { session } = useAuth();
  useEffect(() => {
    const route = pageRoutes.find((item) => item.path === pathname);
    const title =
      pathname === "/hesabim"
        ? tr.account.title
        : route
          ? tr.pages[route.page].label
          : pathname === "/hesap-etkinlestir"
            ? tr.login.activate
            : pathname === "/giris" || pathname === "/"
              ? tr.login.submit
              : tr.notFound.title;
    document.title = `${title} · ${tr.brand}`;
    document.querySelector<HTMLElement>("h1")?.focus({ preventScroll: true });
    window.scrollTo?.(0, 0);
  }, [pathname, session.status]);
  return (
    <Routes>
      <Route
        path="/"
        element={
          <Navigate
            to={
              session.status === "authenticated"
                ? roleHome[uiRole(session.user)]
                : "/giris"
            }
            replace
          />
        }
      />
      <Route path="/giris" element={<EntryPage key="login" />} />
      <Route
        path="/hesap-etkinlestir"
        element={<EntryPage key="activate" activate />}
      />
      <Route path="/onizleme/*" element={<Navigate to="/giris" replace />} />
      {(["student", "teacher", "admin"] as Role[]).map((role) => (
        <Route key={role} element={<SessionGate role={role} />}>
          <Route element={<AppShell role={role} />}>
            {pageRoutes
              .filter((route) => route.role === role)
              .map((route) => (
                <Route
                  key={route.path}
                  path={route.path}
                  element={
                    route.page === "questions" ? (
                      <QuestionsPage />
                    ) : (
                      <StudyPage route={route} />
                    )
                  }
                />
              ))}
          </Route>
        </Route>
      ))}
      <Route element={<SessionGate />}>
        <Route element={<AccountShell />}>
          <Route path="/hesabim" element={<AccountPage />} />
        </Route>
      </Route>
      <Route
        path="*"
        element={
          <main id="main-content" className="not-found">
            <p className="eyebrow">{tr.brand}</p>
            <h1 tabIndex={-1}>{tr.notFound.title}</h1>
            <p>{tr.notFound.description}</p>
            <Link className="primary-button" to="/">
              {tr.notFound.action}
            </Link>
          </main>
        }
      />
    </Routes>
  );
}
export default function App({
  fetch,
}: {
  fetch?: (request: Request) => Promise<Response>;
}) {
  return (
    <AuthProvider fetch={fetch}>
      <AppRoutes />
    </AuthProvider>
  );
}

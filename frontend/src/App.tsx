import { useEffect, useRef, useState } from "react";
import {
  Link,
  Navigate,
  Outlet,
  Route,
  Routes,
  useLocation,
  useNavigate,
  useNavigationType,
} from "react-router";
import { AppShell } from "./app/AppShell";
import { uiRole } from "./app/useSession";
import { useAuth } from "./app/auth-context";
import { AuthProvider } from "./app/AuthProvider";
import { pageRoutes, roleHome, type Role } from "./app/routes";
import { tr } from "./i18n/tr";
import { runBackHandlers } from "./mobile/back-stack";
import { isAndroidWebViewOutdated } from "./mobile/platform";
import type { MobileRuntime } from "./mobile/runtime";
import { EntryPage } from "./pages/EntryPage";
import { AccountPage } from "./pages/AccountPage";
import { StudyPage } from "./pages/StudyPage";
import { QuestionsPage } from "./pages/QuestionsPage";

const rootPaths = new Set<string>([
  "/",
  "/giris",
  "/hesap-etkinlestir",
  ...Object.values(roleHome),
]);

function MobileBanners() {
  const { mobile, session, restore } = useAuth();
  const [offline, setOffline] = useState(false);
  const wasOffline = useRef(false);
  const outdatedWebView = isAndroidWebViewOutdated(
    mobile.platform,
    mobile.userAgent,
  );

  useEffect(() => {
    let active = true;
    void mobile.getNetworkConnected().then((connected) => {
      if (!active) return;
      wasOffline.current = !connected;
      setOffline(!connected);
    });
    const unsubscribe = mobile.onNetworkChange((connected) => {
      if (!active) return;
      const reconnected = wasOffline.current && connected;
      wasOffline.current = !connected;
      setOffline(!connected);
      if (reconnected) {
        window.dispatchEvent(new Event("chiron:reconnect"));
      }
    });
    return () => {
      active = false;
      unsubscribe();
    };
  }, [mobile]);

  useEffect(() => {
    const onReconnect = () => {
      if (session.status === "unavailable") void restore();
    };
    window.addEventListener("chiron:reconnect", onReconnect);
    return () => window.removeEventListener("chiron:reconnect", onReconnect);
  }, [session.status, restore]);

  if (!offline && !outdatedWebView) return null;

  return (
    <div className="grid gap-2 px-4 pt-3">
      {outdatedWebView && (
        <div
          role="alert"
          className="rounded-xl border border-(--border) bg-(--soft) px-4 py-3 text-sm"
        >
          {tr.mobile.webviewOutdated}
        </div>
      )}
      {offline && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-(--border) bg-(--soft) px-4 py-3 text-sm"
        >
          <span>{tr.mobile.offline}</span>
          <button
            type="button"
            className="text-button"
            onClick={() => {
              if (session.status === "unavailable") void restore();
              else window.dispatchEvent(new Event("chiron:reconnect"));
            }}
          >
            {tr.mobile.retry}
          </button>
        </div>
      )}
    </div>
  );
}

function MobileLifecycle() {
  const { mobile, session } = useAuth();
  const { pathname } = useLocation();
  const navigationType = useNavigationType();
  const navigate = useNavigate();
  const stateRef = useRef({
    pathname,
    depth: 0,
    lastStatus: session.status,
  });

  useEffect(() => {
    const current = stateRef.current;
    if (
      current.lastStatus !== session.status &&
      (session.status === "authenticated" || session.status === "anonymous")
    ) {
      current.depth = 0;
    } else if (rootPaths.has(pathname)) {
      current.depth = 0;
    } else if (navigationType === "PUSH") {
      current.depth += 1;
    } else if (navigationType === "POP") {
      current.depth = Math.max(0, current.depth - 1);
    }
    current.pathname = pathname;
    current.lastStatus = session.status;
  }, [pathname, navigationType, session.status]);

  useEffect(() => {
    const stopBack = mobile.onBackButton(() => {
      if (runBackHandlers()) return;
      const { pathname: currentPath, depth } = stateRef.current;
      if (rootPaths.has(currentPath) || depth <= 0) {
        void mobile.minimizeApp();
        return;
      }
      void navigate(-1);
    });
    const stopResume = mobile.onResume(() => {
      window.dispatchEvent(new Event("chiron:resume"));
    });
    return () => {
      stopBack();
      stopResume();
    };
  }, [mobile, navigate]);

  return null;
}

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
  mobile,
}: {
  fetch?: (request: Request) => Promise<Response>;
  mobile?: MobileRuntime;
}) {
  return (
    <AuthProvider fetch={fetch} mobile={mobile}>
      <MobileLifecycle />
      <MobileBanners />
      <AppRoutes />
    </AuthProvider>
  );
}

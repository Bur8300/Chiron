import { Budget } from "../components/StudyTools";
import { useEffect, useState } from "react";
import { uiRole } from "../app/useSession";
import { useAuth } from "../app/auth-context";
import { tr } from "../i18n/tr";
export function AccountPage() {
  const { session, logout, api } = useAuth();
  const [classes, setClasses] = useState<string[]>([]);
  useEffect(() => {
    if (session.status !== "authenticated" || session.user.role !== "student")
      return;
    const c = new AbortController();
    api.client
      .GET("/api/v1/courses", { signal: c.signal })
      .then(({ data }) => {
        if (!c.signal.aborted && data)
          setClasses([
            ...new Set(data.map((x) => x.class_name).filter(Boolean)),
          ]);
      })
      .catch(() => {});
    return () => c.abort();
  }, [session, api]);
  if (session.status !== "authenticated") return null;
  const { user } = session;
  return (
    <section className="account-page">
      <h1 tabIndex={-1}>{tr.account.title}</h1>
      <p>{tr.account.description}</p>
      <dl className="account-details">
        <div>
          <dt>{tr.account.name}</dt>
          <dd>{user.full_name}</dd>
        </div>
        <div>
          <dt>{tr.login.portalId}</dt>
          <dd>{user.portal_id}</dd>
        </div>
        <div>
          <dt>{tr.account.role}</dt>
          <dd>{tr.roles[uiRole(user)]}</dd>
        </div>
        {user.role === "teacher" && user.subject && (
          <div>
            <dt>{tr.account.subject}</dt>
            <dd>{user.subject.name}</dd>
          </div>
        )}
        {classes.length > 0 && (
          <div>
            <dt>{tr.studyUI.group}</dt>
            <dd>{classes.join(", ")}</dd>
          </div>
        )}
      </dl>
      {user.role === "student" && <Budget />}
      <p>{tr.account.readOnly}</p>
      <button className="primary-button" onClick={() => void logout()}>
        {tr.auth.logout}
      </button>
    </section>
  );
}

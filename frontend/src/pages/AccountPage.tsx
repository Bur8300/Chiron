import { uiRole } from "../app/useSession";
import { useAuth } from "../app/auth-context";
import { tr } from "../i18n/tr";
export function AccountPage() {
  const { session, logout } = useAuth();
  if (session.status !== "authenticated") return null;
  const { user } = session;
  return (
    <section className="account-page">
      <p className="eyebrow">{tr.brand}</p>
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
      </dl>
      <p>{tr.account.readOnly}</p>
      <button className="primary-button" onClick={() => void logout()}>
        {tr.auth.logout}
      </button>
    </section>
  );
}

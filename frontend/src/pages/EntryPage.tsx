import { Print } from "../components/Print";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, Navigate } from "react-router";
import { uiRole } from "../app/useSession";
import { useAuth } from "../app/auth-context";
import { roleHome } from "../app/routes";
import { Brand } from "../components/Brand";
import { Field } from "../components/Field";
import { Icon } from "../components/Icon";
import { tr } from "../i18n/tr";

type Errors = Partial<
  Record<"activation-code" | "portal-id" | "password" | "confirm-password", string>
>;
export function EntryPage({
  activate: activation = false,
}: {
  activate?: boolean;
}) {
  const [reset, setReset] = useState(false);
  const [code, setCode] = useState("");
  const activate = activation || reset;
  const ui = tr.studyUI;
  const copy = tr.login;
  const { session, authenticate, notice, logoutState, logout, restore } =
    useAuth();
  const [portalId, setPortalId] = useState("");
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [show, setShow] = useState(false);
  const [errors, setErrors] = useState<Errors>({});
  const [message, setMessage] = useState("");
  const [pending, setPending] = useState(false);
  const [retryAt, setRetryAt] = useState(0);
  const [remaining, setRemaining] = useState(0);
  const summary = useRef<HTMLDivElement>(null);
  const flight = useRef(false);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  useEffect(() => {
    if (message || Object.keys(errors).length) summary.current?.focus();
  }, [errors, message]);
  useEffect(() => {
    if (!retryAt) return;
    const update = () =>
      setRemaining(Math.max(0, Math.ceil((retryAt - Date.now()) / 1000)));
    update();
    const timer = window.setInterval(update, 1000);
    return () => window.clearInterval(timer);
  }, [retryAt]);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (flight.current || remaining || logoutState !== "idle") return;
    const next: Errors = {};
    if (!portalId.trim()) next["portal-id"] = tr.auth.portalRequired;
    const trimmedCode = code.trim();
    if (activate && !reset && !trimmedCode)
      next["activation-code"] = tr.auth.codeRequired;
    else if (activate && !/^[A-Za-z0-9]{4}-[A-Za-z0-9]{4}$/.test(trimmedCode))
      next["activation-code"] = ui.invalidCode;
    if (!password) next.password = tr.auth.passwordRequired;
    else if (
      activate &&
      (Array.from(password).length < 8 ||
        Array.from(password).length > 128 ||
        password === portalId.trim())
    )
      next.password = tr.auth.passwordRule;
    if (activate && password !== confirmation)
      next["confirm-password"] = tr.auth.mismatch;
    setErrors(next);
    setMessage("");
    if (Object.keys(next).length) return;
    flight.current = true;
    setPending(true);
    try {
      const result = await authenticate(
        portalId.trim(),
        password,
        activate ? trimmedCode : undefined,
        reset,
      );
      if (!alive.current || result.data) return;
      if (result.response.status === 429) {
        const header = result.response.headers.get("Retry-After");
        const seconds = header && /^\d+$/.test(header) ? Number(header) : null;
        const until =
          seconds !== null
            ? Date.now() + seconds * 1000
            : header
              ? Date.parse(header)
              : NaN;
        if (Number.isFinite(until) && until > Date.now()) {
          setRetryAt(until);
          setRemaining(Math.ceil((until - Date.now()) / 1000));
        }
        setMessage(tr.auth.limited);
      } else if (
        result.response.status === 422 &&
        activate &&
        result.error?.code === "weak_password"
      ) {
        setErrors({ password: tr.auth.weakPassword });
      } else if (result.response.status >= 500) setMessage(tr.auth.network);
      else
        setMessage(
          reset
            ? ui.resetFailed
            : activate
              ? tr.auth.activationFailed
              : tr.auth.loginFailed,
        );
    } catch {
      if (alive.current) setMessage(tr.auth.network);
    } finally {
      flight.current = false;
      if (alive.current) setPending(false);
    }
  }
  if (session.status === "authenticated")
    return <Navigate to={roleHome[uiRole(session.user)]} replace />;
  const blocked =
    pending ||
    remaining > 0 ||
    logoutState !== "idle" ||
    session.status === "loading";
  return (
    <div className="entry-page">
      <a className="skip-link" href="#main-content">
        {tr.skip}
      </a>
      <header className="entry-header">
        <Link className="brand-link" to="/giris">
          <Brand />
        </Link>
      </header>
      <main id="main-content" tabIndex={-1} className="entry-main">
        <section className="entry-intro">
          <Print variant={2} />
          <p className="eyebrow">{copy.eyebrow}</p>
          <h1 tabIndex={-1}>
            {reset ? ui.forgot : activate ? copy.activateTitle : copy.title}
          </h1>
          <p className="entry-description">
            {reset ? ui.resetInfo : activate ? copy.activateNote : copy.intro}
          </p>
          <div className="entry-benefits">
            <div>
              <Icon name="chat" />
              <h2>{copy.sources}</h2>
              <p>{copy.sourcesNote}</p>
            </div>
            <div>
              <Icon name="calendar" />
              <h2>{copy.pace}</h2>
              <p>{copy.paceNote}</p>
            </div>
          </div>
        </section>
        <section className="entry-card" aria-labelledby="entry-form-title">
          <span className="form-emblem">
            <Icon name="book" />
          </span>
          <h2 id="entry-form-title">
            {reset ? ui.reset : activate ? copy.activate : copy.panelTitle}
          </h2>
          {!reset && <p>{activate ? copy.activateFormNote : copy.panelNote}</p>}
          {session.status === "loading" && (
            <p role="status">{tr.auth.loading}</p>
          )}
          {session.status === "unavailable" && (
            <div className="auth-notice" role="status">
              <p>{tr.auth.unavailable}</p>
              <button
                className="text-button"
                disabled={pending}
                onClick={() => void restore()}
              >
                {tr.auth.retry}
              </button>
            </div>
          )}
          {notice && (
            <p className="auth-notice" role="status">
              {notice}
            </p>
          )}
          {logoutState === "pending" && (
            <p role="status">{tr.auth.loggingOut}</p>
          )}
          {logoutState === "failed" && (
            <div className="auth-notice" role="alert">
              <p>{tr.auth.logoutFailed}</p>
              <button className="text-button" onClick={() => void logout()}>
                {tr.auth.retryLogout}
              </button>
            </div>
          )}
          <form
            noValidate
            onSubmit={(event) => void submit(event)}
            aria-busy={pending}
          >
            {(message || Object.keys(errors).length > 0) && (
              <div
                className="error-summary"
                ref={summary}
                tabIndex={-1}
                role="alert"
              >
                <strong>{tr.auth.errorTitle}</strong>
                {message && <p>{message}</p>}
                {Object.entries(errors).length > 0 && (
                  <ul>
                    {Object.entries(errors).map(([id, error]) => (
                      <li key={id}>
                        <a
                          href={`#${id}`}
                          onClick={(event) => {
                            event.preventDefault();
                            document.getElementById(id)?.focus();
                          }}
                        >
                          {error}
                        </a>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
            <div className="entry-fields">
              <Field
                id="portal-id"
                name="username"
                label={copy.portalId}
                autoComplete="username"
                autoCapitalize="none"
                autoCorrect="off"
                spellCheck={false}
                required
                value={portalId}
                onChange={(e) => setPortalId(e.target.value)}
                error={errors["portal-id"]}
                readOnly={pending}
              />
              {activate && (
                <Field
                  id="activation-code"
                  name={reset ? "reset-code" : "activation-code"}
                  hint={reset ? undefined : copy.codeHint}
                  autoCapitalize="characters"
                  spellCheck={false}
                  label={reset ? ui.resetCode : copy.code}
                  required
                  readOnly={pending}
                  className="font-mono tracking-wider"
                  autoComplete="one-time-code"
                  placeholder="XXXX-XXXX"
                  error={errors["activation-code"]}
                  value={code}
                  onChange={(e) => {
                    const raw = e.target.value
                      .replace(/[^A-Za-z0-9]/g, "")
                      .slice(0, 8);
                    setCode(
                      raw.length > 4
                        ? raw.slice(0, 4) + "-" + raw.slice(4)
                        : raw,
                    );
                  }}
                />
              )}
              <Field
                id="password"
                name="password"
                label={activate ? copy.newPassword : copy.password}
                type={show ? "text" : "password"}
                autoCapitalize="none"
                autoCorrect="off"
                spellCheck={false}
                autoComplete={activate ? "new-password" : "current-password"}
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                error={errors.password}
                hint={activate ? tr.auth.passwordRule : undefined}
                readOnly={pending}
              />
              {activate && (
                <Field
                  id="confirm-password"
                  name="confirm-password"
                  label={tr.auth.confirm}
                  type={show ? "text" : "password"}
                  autoCapitalize="none"
                  autoCorrect="off"
                  spellCheck={false}
                  autoComplete="new-password"
                  required
                  value={confirmation}
                  onChange={(e) => setConfirmation(e.target.value)}
                  error={errors["confirm-password"]}
                  readOnly={pending}
                />
              )}
            </div>
            <button
              type="button"
              className="text-button password-toggle"
              aria-pressed={show}
              onClick={() => setShow(!show)}
            >
              {show ? tr.auth.hide : tr.auth.show}
            </button>
            <button type="submit" className="primary-button" disabled={blocked}>
              {pending
                ? tr.auth.pending
                : reset
                  ? ui.reset
                  : activate
                    ? copy.activate
                    : copy.submit}
              <Icon name="arrow" />
            </button>
            {remaining > 0 && (
              <p className="entry-notice" role="status" aria-live="off">
                {tr.auth.wait(remaining)}
              </p>
            )}
          </form>
          {!activation && (
            <button
              className="text-button mt-4"
              disabled={blocked}
              onClick={() => {
                setReset(!reset);
                setPassword("");
                setConfirmation("");
                setCode("");
                setMessage("");
                setErrors({});
                setShow(false);
              }}
            >
              {reset ? copy.returnToLogin : ui.forgot}
            </button>
          )}
          {!reset && (
            <p className="entry-switch">
              {activate ? copy.existing : copy.firstTime}{" "}
              <Link to={activate ? "/giris" : "/hesap-etkinlestir"}>
                {activate ? copy.returnToLogin : copy.activate}
              </Link>
            </p>
          )}
        </section>
      </main>
    </div>
  );
}

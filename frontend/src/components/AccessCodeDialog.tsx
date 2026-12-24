import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { components } from "../api/generated/schema";
import { useAuth } from "../app/auth-context";
import { tr } from "../i18n/tr";
import { registerBackHandler } from "../mobile/back-stack";
import { isNativePlatform } from "../mobile/platform";

type Schema = components["schemas"];
type Purpose = Schema["AccessCodePurpose"];
export type CodeTarget =
  | { kind: "user"; id: string; name: string }
  | { kind: "group"; ids: string[]; name: string };

const c = tr.accessCodes;
const purposes: Purpose[] = ["activation", "password_reset"];
// A request that stalls must not lock the dialog.
const REQUEST_LIMIT_MS = 60_000;
const date = new Intl.DateTimeFormat("tr-TR", {
  dateStyle: "long",
  timeStyle: "short",
  timeZone: "Europe/Istanbul",
});

/**
 * Issues one-time codes for one person or for a group (FR-02, UI-08, UI-09).
 * The API shows a code only once, so the codes stay only in the state of this dialog.
 */
export function AccessCodeDialog({
  target,
  onClose,
}: {
  target: CodeTarget;
  onClose: () => void;
}) {
  const { api } = useAuth();
  const dialog = useRef<HTMLDialogElement>(null);
  const title = useRef<HTMLHeadingElement>(null);
  const [purpose, setPurpose] = useState<Purpose>("activation");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [codes, setCodes] = useState<Schema["IssuedAccessCode"][]>();
  const [copy, setCopy] = useState("");
  const group = target.kind === "group";
  const shown = !!codes?.length;
  // The server makes the codes also when the user leaves, and the old codes stop. The API
  // shows the codes only once. So only the close button closes the dialog when it shows codes.
  const locked = busy || shown;
  const closing = useRef(false);
  // The WebView of the native application does not support window.print().
  const canPrint = !isNativePlatform();

  useEffect(() => {
    const element = dialog.current;
    if (element && !element.open) element.showModal();
    return registerBackHandler(() => {
      if (!locked) element?.close();
      return true;
    });
  }, [locked]);

  // The button that had the focus is gone when the codes arrive.
  useEffect(() => {
    if (codes) title.current?.focus();
  }, [codes]);

  async function issue() {
    setBusy(true);
    setError("");
    const signal = AbortSignal.timeout(REQUEST_LIMIT_MS);
    try {
      const { data, error } =
        target.kind === "group"
          ? await api.client.POST("/api/v1/users/access-codes/bulk", {
              body: { purpose, user_ids: target.ids },
              signal,
            })
          : await api.client.POST("/api/v1/users/{user_id}/access-codes", {
              params: { path: { user_id: target.id } },
              body: { purpose },
              signal,
            });
      if (data) setCodes(Array.isArray(data) ? data : [data]);
      else setError(error?.detail || c.error);
    } catch {
      // The server can have made the codes, but nobody can read them now.
      setError(c.unknown);
    } finally {
      setBusy(false);
    }
  }

  async function copyCodes() {
    try {
      await navigator.clipboard.writeText(
        (codes ?? [])
          .map((row) => [row.full_name, row.portal_id, row.code].join("\t"))
          .join("\n"),
      );
      setCopy(c.copied);
    } catch {
      setCopy(c.copyFailed(canPrint));
    }
  }

  return createPortal(
    <dialog
      ref={dialog}
      className="code-dialog"
      aria-labelledby="code-dialog-title"
      onCancel={(event) => locked && event.preventDefault()}
      // A browser can close the dialog by force after a second Escape.
      onClose={() =>
        locked && !closing.current ? dialog.current?.showModal() : onClose()
      }
    >
      <h2
        ref={title}
        id="code-dialog-title"
        tabIndex={-1}
        className="text-xl font-bold outline-none"
      >
        {group ? c.bulkTitle : c.title}
      </h2>
      <p className="mt-2 wrap-anywhere">
        <strong>{target.name}</strong>
        {group && " · " + c.people(target.ids.length)}
      </p>

      {!codes && (
        <>
          {!group && (
            <fieldset className="mt-4 grid gap-1" disabled={busy}>
              <legend className="font-semibold">{c.purpose}</legend>
              {purposes.map((value) => (
                <label key={value} className="flex min-h-11 items-center gap-3">
                  <input
                    type="radio"
                    name="code-purpose"
                    checked={purpose === value}
                    onChange={() => {
                      setPurpose(value);
                      setError("");
                    }}
                  />
                  {c.purposes[value]}
                </label>
              ))}
            </fieldset>
          )}
          <p className="mt-4 text-sm text-(--muted)">
            {group ? c.bulkNote : c.note}
          </p>
        </>
      )}

      {error && (
        <p role="alert" className="mt-4 text-(--error)">
          {error}
        </p>
      )}

      {codes && !codes.length && (
        <p role="status" className="mt-4">
          {c.empty}
        </p>
      )}
      {shown && (
        <>
          {group && <p className="mt-2">{c.issued(codes.length, target.ids.length)}</p>}
          <p role="status" className="code-actions mt-4 font-semibold">
            {c.once(canPrint)}
          </p>
          <table className="code-table mt-4 w-full text-left text-sm">
            <thead>
              <tr>
                <th scope="col">{c.person}</th>
                <th scope="col">{c.portalId}</th>
                <th scope="col">{c.code}</th>
              </tr>
            </thead>
            <tbody>
              {codes.map((row) => (
                <tr key={row.user_id}>
                  <th scope="row" className="wrap-anywhere">
                    {row.full_name}
                  </th>
                  <td className="sm:whitespace-nowrap">{row.portal_id}</td>
                  <td>
                    <code>{row.code}</code>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-3 text-sm text-(--muted)">
            {c.purposes[codes[0].purpose]} ·{" "}
            {c.expires(date.format(new Date(codes[0].expires_at)))}
          </p>
          <p role="status" className="code-actions mt-2 text-sm">
            {copy}
          </p>
        </>
      )}

      <div className="code-actions mt-5 flex flex-wrap justify-end gap-3">
        <button
          type="button"
          className="choice"
          disabled={busy}
          onClick={() => {
            closing.current = true;
            dialog.current?.close();
          }}
        >
          {c.close}
        </button>
        {shown && (
          <>
            {canPrint && (
              <button type="button" className="choice" onClick={() => window.print()}>
                {c.print}
              </button>
            )}
            <button type="button" className="primary-button" onClick={copyCodes}>
              {c.copy}
            </button>
          </>
        )}
        {!codes && (
          <button
            type="button"
            className="primary-button"
            disabled={busy}
            onClick={issue}
          >
            {busy ? c.issuing : group ? c.issueBulk : c.issue}
          </button>
        )}
      </div>
    </dialog>,
    document.body,
  );
}

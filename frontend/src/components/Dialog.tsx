import { useEffect, useId, useRef, type ReactNode } from "react";
import { registerBackHandler } from "../mobile/back-stack";

type DialogProps = {
  open: boolean;
  title: string;
  closeLabel: string;
  onClose: () => void;
  children: ReactNode;
};

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

export function Dialog({
  open,
  title,
  closeLabel,
  onClose,
  children,
}: DialogProps) {
  const titleId = useId();
  const panelRef = useRef<HTMLDivElement>(null);
  const previousFocus = useRef<HTMLElement | null>(null);
  const onCloseRef = useRef(onClose);

  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    if (!open) return;
    previousFocus.current =
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
    panelRef.current?.focus();

    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        onCloseRef.current();
        return;
      }
      if (event.key !== "Tab" || !panelRef.current) return;
      const nodes = [...panelRef.current.querySelectorAll<HTMLElement>(FOCUSABLE)].filter(
        (el) => el.offsetParent !== null || el === document.activeElement,
      );
      if (!nodes.length) {
        event.preventDefault();
        panelRef.current.focus();
        return;
      }
      const first = nodes[0];
      const last = nodes[nodes.length - 1];
      const active = document.activeElement;
      if (event.shiftKey) {
        if (active === first || active === panelRef.current || !panelRef.current.contains(active)) {
          event.preventDefault();
          last.focus();
        }
      } else if (active === last || !panelRef.current.contains(active)) {
        event.preventDefault();
        first.focus();
      }
    }

    const unregisterBack = registerBackHandler(() => {
      onCloseRef.current();
      return true;
    });

    window.addEventListener("keydown", onKeyDown);
    return () => {
      unregisterBack();
      window.removeEventListener("keydown", onKeyDown);
      previousFocus.current?.focus();
    };
  }, [open]);

  if (!open) return null;

  return (
    <div
      className="dialog-backdrop fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-3 pt-[calc(0.75rem+var(--inset-top))] pb-[calc(0.75rem+var(--inset-bottom))] sm:p-6 sm:pt-[calc(1.5rem+var(--inset-top))] sm:pb-[calc(1.5rem+var(--inset-bottom))]"
      onClick={(event) => {
        if (event.target === event.currentTarget) onCloseRef.current();
      }}
    >
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        className="dialog-surface flex max-h-[min(90vh,100%)] w-full max-w-2xl flex-col overflow-hidden rounded-xl border border-(--border) bg-(--surface) text-(--ink) shadow-2xl"
      >
        <div className="no-print flex items-center justify-between gap-3 border-b border-(--border) px-4 py-3 sm:px-6 sm:py-4">
          <h2 id={titleId} className="min-w-0 text-lg font-bold">
            {title}
          </h2>
          <button
            type="button"
            className="inline-flex min-h-11 min-w-11 shrink-0 items-center justify-center rounded-lg border border-(--border) bg-(--canvas) px-3 text-sm font-semibold hover:bg-(--soft)"
            onClick={() => onCloseRef.current()}
          >
            {closeLabel}
          </button>
        </div>
        <div
          className="dialog-body min-h-0 min-w-0 flex-1 overflow-x-hidden overflow-y-auto px-4 py-4 sm:px-6 sm:py-5"
          tabIndex={0}
          role="region"
          aria-label={title}
        >
          {children}
        </div>
      </div>
    </div>
  );
}

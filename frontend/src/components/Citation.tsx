import { registerBackHandler } from "../mobile/back-stack";
import { createPortal } from "react-dom";
import { useState, useEffect } from "react";
import { useAuth } from "../app/auth-context";
import type { components } from "../api/generated/schema";
import { tr } from "../i18n/tr";
type Schema = components["schemas"];
const t = tr.qa;
export function Citation({
  citation: item,
  inline = false,
  allowDownload = false,
}: {
  citation: Schema["Citation"];
  inline?: boolean;
  allowDownload?: boolean;
}) {
  const { api } = useAuth();
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (open)
      return registerBackHandler(() => {
        setOpen(false);
        return true;
      });
  }, [open]);
  const [text, setText] = useState("");
  const { page, slide, heading } = item.location;
  const location = page
    ? t.page + " " + page
    : slide
      ? t.slide + " " + slide
      : heading;
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    const { signal } = controller;
    api.client
      .GET("/api/v1/passages/{passage_id}", {
        params: { path: { passage_id: item.passage_id } },
        signal,
      })
      .then(({ data }) => {
        if (!signal.aborted)
          setText(
            data &&
              data.source_id === item.source_id &&
              data.id === item.passage_id
              ? data.text
              : t.passageError,
          );
      })
      .catch(() => {
        if (!signal.aborted) setText(t.passageError);
      });
    return () => controller.abort();
  }, [open, api, item]);
  const ui = tr.studyUI;
  const [pdf, setPdf] = useState("");
  useEffect(() => {
    if (
      !allowDownload ||
      !open ||
      !page ||
      !item.source_file_name.toLowerCase().endsWith(".pdf")
    )
      return;
    const c = new AbortController();
    let url = "";
    api
      .downloadSource(item.source_id, c.signal)
      .then(async ({ data }) => {
        if (
          !data ||
          !["application/pdf", "application/octet-stream"].includes(data.type)
        )
          return;
        const header = await data.slice(0, 5).text();
        if (!c.signal.aborted && header === "%PDF-") {
          url = URL.createObjectURL(
            data.slice(0, data.size, "application/pdf"),
          );
          setPdf(url + "#page=" + page);
        }
      })
      .catch(() => {});
    return () => {
      c.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [open, api, item, page, allowDownload]);
  const label = item.source_file_name + " · " + (location || t.passage);
  return (
    <>
      <button
        type="button"
        aria-label={"[" + item.marker + "] " + label}
        className="cite"
        aria-expanded={open}
        onClick={() => {
          setText("");
          setPdf("");
          setOpen(true);
        }}
      >
        {inline ? "[" + item.marker + "]" : "[" + item.marker + "] " + label}
      </button>
      {open &&
        createPortal(
          <dialog
            className="study-drawer"
            aria-label={t.passage}
            ref={(el) => {
              if (el && !el.open) el.showModal();
            }}
            onClose={() => setOpen(false)}
          >
            <form method="dialog">
              <button className="choice float-right">{ui.close}</button>
            </form>
            <h3 className="font-bold">{t.passage}</h3>
            <p className="mt-4 text-sm wrap-anywhere">{label}</p>
            <blockquote className="my-5 whitespace-pre-wrap wrap-anywhere">
              {text || t.loading}
            </blockquote>
            {pdf && (
              <a
                href={pdf}
                target="_blank"
                rel="noopener noreferrer"
                className="text-button"
              >
                {ui.open}
              </a>
            )}
          </dialog>,
          document.body,
        )}
    </>
  );
}

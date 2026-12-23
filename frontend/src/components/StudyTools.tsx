import { useEffect, useState, lazy, Suspense } from "react";
import { useAuth } from "../app/auth-context";
import { tr } from "../i18n/tr";
import type { components } from "../api/generated/schema";
const StudyMarkdown = lazy(() => import("./StudyMarkdown"));
export function RichText(props: {
  text: string;
  ownedSourceIds?: string[];
  citations?: components["schemas"]["Citation"][];
}) {
  return (
    <Suspense fallback={<span>{props.text}</span>}>
      <StudyMarkdown {...props} />
    </Suspense>
  );
}
export function Budget({ revision = 0 }: { revision?: number }) {
  const { api } = useAuth();
  const [usage, setUsage] = useState<components["schemas"]["TokenBudget"]>();
  useEffect(() => {
    const controller = new AbortController();
    api.client
      .GET("/api/v1/me/token-usage", { signal: controller.signal })
      .then(({ data }) => {
        if (!controller.signal.aborted) setUsage(data);
      })
      .catch(() => {});
    return () => controller.abort();
  }, [api, revision]);
  if (!usage?.limit_tokens) return null;
  return (
    <label className="grid gap-1 text-xs text-(--muted)">
      {tr.studyUI.quota} · {usage.used_tokens.toLocaleString("tr-TR")} /{" "}
      {usage.limit_tokens.toLocaleString("tr-TR")}
      <progress
        className="quota-bar w-full h-2"
        max={usage.limit_tokens}
        value={usage.used_tokens}
      />
    </label>
  );
}

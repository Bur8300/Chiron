import { useState } from "react";
import { Icon } from "../../components/Icon";
import { tr } from "../../i18n/tr";
import { computeAdherence, type Plan } from "./useStudyPlan";

const copy = tr.plan;
const dateFmt = new Intl.DateTimeFormat("tr-TR", {
  dateStyle: "long",
  timeZone: "UTC",
});
const snapshotFmt = new Intl.DateTimeFormat("tr-TR", {
  dateStyle: "long",
  timeStyle: "short",
  timeZone: "Europe/Istanbul",
});
const pctFmt = new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 0 });

function weekRange(start: string) {
  const monday = new Date(start + "T00:00:00Z");
  const sunday = new Date(monday);
  sunday.setUTCDate(monday.getUTCDate() + 6);
  return dateFmt.formatRange(monday, sunday);
}

type WeekBannerProps = {
  plan: Plan | null;
  fallbackPlan: Plan;
  viewMode: "current" | "history";
  history: Plan[];
  historyLoading: boolean;
  historyError: string;
  nextCursor: string | null;
  selectedWeek: string;
  onSelectWeek: (week: string) => void;
  onOpenCurrent: () => void;
  onOpenHistory: () => void;
  onLoadMore: () => void;
  onRetryHistory: () => void;
  savedCap: number | null;
  capBusy: boolean;
  capMessage: string;
  capError: string;
  onSaveCap: (hours: number) => void;
};

const HOUR_OPTIONS = Array.from({ length: 24 }, (_, idx) => idx + 2); // 2..25

export function WeekBanner({
  plan,
  fallbackPlan,
  viewMode,
  history,
  historyLoading,
  historyError,
  nextCursor,
  selectedWeek,
  onSelectWeek,
  onOpenCurrent,
  onOpenHistory,
  onLoadMore,
  onRetryHistory,
  savedCap,
  capBusy,
  capMessage,
  capError,
  onSaveCap,
}: WeekBannerProps) {
  const displayed = plan ?? fallbackPlan;
  const activeItems = plan ? plan.items.filter((item) => !item.is_deferred) : [];
  const activeHours = activeItems.reduce((sum, item) => sum + item.hours, 0);
  const adherence = plan ? computeAdherence(plan) : null;
  const isMaintenance = plan?.plan_mode === "maintenance";
  const showTopicsMeta = activeItems.length > 0;

  const initialCap = savedCap ?? fallbackPlan.weekly_hour_cap ?? 10;
  const [draftCap, setDraftCap] = useState<number | null>(null);
  const capValue = draftCap ?? initialCap;

  return (
    <section className="week-strip grid gap-5 bg-(--ink) p-5 text-white sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="grid gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="flex items-center gap-3 text-lg font-bold">
              <Icon name="calendar" className="shrink-0" />
              {plan ? weekRange(plan.week_start) : copy.pastWeeks}
            </h2>
            {isMaintenance && (
              <span className="rounded-full bg-white/15 px-3 py-0.5 text-xs font-semibold text-white">
                {copy.maintenanceTitle}
              </span>
            )}
          </div>
          {plan && displayed.grades_read_at && (
            <p className="text-sm text-(--navigation-muted)">
              {copy.grades} ·{" "}
              <time dateTime={displayed.grades_read_at}>
                {snapshotFmt.format(new Date(displayed.grades_read_at))}
              </time>
            </p>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-3">
          {showTopicsMeta && (
            <strong className="text-lg tabular-nums">
              {activeItems.length} {copy.topic} · {activeHours} {copy.hours}
            </strong>
          )}
        </div>
      </div>

      {adherence !== null && (
        <div className="grid gap-1.5">
          <div className="flex items-center justify-between gap-3 text-sm">
            <span className="text-(--navigation-muted)">{copy.adherence}</span>
            <strong className="tabular-nums">%{pctFmt.format(adherence)}</strong>
          </div>
          <div
            className="h-2.5 w-full overflow-hidden rounded-full bg-white/20"
            role="progressbar"
            aria-label={copy.adherence}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.round(adherence)}
          >
            <div
              className="h-full rounded-full bg-[#e8eee2] transition-all duration-200"
              style={{ width: `${Math.min(100, Math.max(0, adherence))}%` }}
            />
          </div>
        </div>
      )}

      <div className="flex flex-wrap items-end justify-between gap-4 border-t border-white/15 pt-4">
        <div
          className="flex flex-wrap gap-2"
          role="tablist"
          aria-label={copy.selectWeek}
        >
          <button
            type="button"
            role="tab"
            aria-selected={viewMode === "current"}
            className="min-h-11 rounded-lg border border-white/25 px-4 text-sm font-semibold transition-colors aria-selected:bg-white aria-selected:text-(--ink)"
            onClick={onOpenCurrent}
          >
            {copy.thisWeek}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={viewMode === "history"}
            className="min-h-11 rounded-lg border border-white/25 px-4 text-sm font-semibold transition-colors aria-selected:bg-white aria-selected:text-(--ink)"
            onClick={onOpenHistory}
          >
            {copy.pastWeeks}
          </button>
        </div>

        {viewMode === "current" && (
          <div className="flex flex-wrap items-end gap-2">
            <label className="grid gap-1 text-xs font-semibold text-(--navigation-muted)">
              {copy.hourCap} ({copy.hours})
              <select
                className="min-h-11 rounded-lg border border-white/30 bg-white px-3 text-sm font-semibold text-(--ink)"
                value={capValue}
                disabled={capBusy}
                onChange={(e) => setDraftCap(Number(e.target.value))}
              >
                {HOUR_OPTIONS.map((h) => (
                  <option key={h} value={h}>
                    {h}
                  </option>
                ))}
              </select>
            </label>
            {capValue !== initialCap && (
              <button
                type="button"
                className="min-h-11 rounded-lg bg-white px-4 text-sm font-bold text-(--ink) hover:bg-(--soft)"
                disabled={capBusy}
                onClick={() => {
                  onSaveCap(capValue);
                  setDraftCap(null);
                }}
              >
                {copy.saveCap}
              </button>
            )}
          </div>
        )}
      </div>

      {capMessage && (
        <p role="status" className="text-sm text-[#e8eee2]">
          {capMessage}
        </p>
      )}
      {capError && (
        <p role="alert" className="text-sm font-semibold text-[#ffd1cc]">
          {capError}
        </p>
      )}

      {viewMode === "history" && (
        <div className="grid gap-3 border-t border-white/15 pt-3">
          {historyLoading && !history.length ? (
            <p role="status" className="text-sm text-(--navigation-muted)">
              {copy.loading}
            </p>
          ) : historyError ? (
            <p role="alert" className="text-sm text-[#ffd1cc]">
              {historyError}{" "}
              <button
                type="button"
                className="underline"
                onClick={onRetryHistory}
              >
                {copy.retry}
              </button>
            </p>
          ) : !history.length ? (
            <p role="status" className="text-sm text-(--navigation-muted)">
              {copy.noPastWeeks}
            </p>
          ) : (
            <div className="flex flex-wrap items-end gap-3">
              <label className="grid min-w-0 flex-1 gap-1 text-xs font-semibold text-(--navigation-muted) sm:max-w-md">
                {copy.selectWeek}
                <select
                  className="min-h-11 w-full rounded-lg border border-white/30 bg-white px-3 text-sm font-semibold text-(--ink)"
                  value={selectedWeek}
                  onChange={(e) => onSelectWeek(e.target.value)}
                >
                  {history.map((item) => {
                    const adh = computeAdherence(item);
                    const suffix =
                      adh !== null
                        ? ` · %${pctFmt.format(adh)} ${copy.adherence.toLowerCase()}`
                        : "";
                    return (
                      <option key={item.week_start} value={item.week_start}>
                        {weekRange(item.week_start)}
                        {suffix}
                      </option>
                    );
                  })}
                </select>
              </label>
              {nextCursor && (
                <button
                  type="button"
                  className="min-h-11 rounded-lg border border-white/30 px-4 text-sm font-semibold hover:bg-white/10"
                  disabled={historyLoading}
                  onClick={onLoadMore}
                >
                  {copy.loadMoreWeeks}
                </button>
              )}
            </div>
          )}
        </div>
      )}
    </section>
  );
}

import { useCallback, useEffect, useState } from "react";
import type { components } from "../../api/generated/schema";
import { useAuth } from "../../app/auth-context";
import { tr } from "../../i18n/tr";

export type Plan = components["schemas"]["StudyPlan"];
export type PlanItem = components["schemas"]["StudyPlanItem"];
export type PlanStep = components["schemas"]["StudyStep"];
export type PlanNote = components["schemas"]["StudyPlanNote"];

const copy = tr.plan;

export function computeAdherence(plan: Plan): number | null {
  const activeItems = plan.items.filter((item) => !item.is_deferred);
  const steps = activeItems.flatMap((item) => item.steps);
  const trackable = steps.filter((step) => Boolean(step.id));
  if (!trackable.length) {
    return typeof plan.adherence_rate === "number" ? plan.adherence_rate : null;
  }
  const done = trackable.filter((step) => Boolean(step.completed_at)).length;
  return Math.round((done / trackable.length) * 10000) / 100;
}

function updateStepInPlan(
  plan: Plan,
  stepId: string,
  completedAt: string | null,
): Plan {
  let touched = false;
  const items = plan.items.map((item) => {
    const steps = item.steps.map((step) => {
      if (step.id !== stepId) return step;
      touched = true;
      return { ...step, completed_at: completedAt };
    });
    return touched ? { ...item, steps } : item;
  });
  if (!touched) return plan;
  const next: Plan = { ...plan, items };
  return { ...next, adherence_rate: computeAdherence(next) };
}

export function useStudyPlan() {
  const { api } = useAuth();
  const [current, setCurrent] = useState<
    Plan | "loading" | "pending" | "error"
  >("loading");
  const [attempt, setAttempt] = useState(0);
  const [courses, setCourses] = useState<Record<string, string>>({});

  // History state (lazy loaded when opening "Önceki haftalar")
  const [viewMode, setViewMode] = useState<"current" | "history">("current");
  const [history, setHistory] = useState<Plan[]>([]);
  const [historyLoaded, setHistoryLoaded] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState("");
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [selectedWeek, setSelectedWeek] = useState<string>("");

  // Step mutation state (pessimistic per step ID)
  const [pendingSteps, setPendingSteps] = useState<Record<string, boolean>>({});
  const [stepError, setStepError] = useState("");

  // Weekly hour cap preference state
  const [savedCap, setSavedCap] = useState<number | null>(null);
  const [capBusy, setCapBusy] = useState(false);
  const [capMessage, setCapMessage] = useState("");
  const [capError, setCapError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    api.client
      .GET("/api/v1/study-plans/current", { signal })
      .then(({ data, error, response }) => {
        if (signal.aborted) return;
        if (data && Array.isArray(data.items)) setCurrent(data);
        else
          setCurrent(
            response.status === 404 && error?.code === "plan_not_created"
              ? "pending"
              : "error",
          );
      })
      .catch(() => {
        if (!signal.aborted) setCurrent("error");
      });

    api.client
      .GET("/api/v1/me/study-preferences", { signal })
      .then(({ data }) => {
        // A slow answer must not replace a value that the student saved in the meantime.
        if (!signal.aborted && data) setSavedCap((prev) => prev ?? data.weekly_hour_cap);
      })
      .catch(() => {
        // The banner falls back to the cap of the current plan.
      });

    // Optional course lookup for topic card course badges; fails silently in legacy mocks.
    api.client
      .GET("/api/v1/courses", { signal })
      .then(({ data }) => {
        if (signal.aborted || !Array.isArray(data)) return;
        const map: Record<string, string> = {};
        for (const course of data) {
          if (course?.id && course?.name) map[course.id] = course.name;
        }
        setCourses(map);
      })
      .catch(() => {
        // Ignore if courses endpoint is unavailable in isolated unit tests.
      });

    return () => controller.abort();
  }, [api, attempt]);

  const reload = useCallback(() => {
    setCurrent("loading");
    setStepError("");
    setCapError("");
    setCapMessage("");
    setAttempt((n) => n + 1);
  }, []);

  const loadHistory = useCallback(
    async (cursor?: string) => {
      setHistoryLoading(true);
      setHistoryError("");
      try {
        const { data } = await api.client.GET("/api/v1/study-plans", {
          params: { query: { limit: 12, ...(cursor ? { cursor } : {}) } },
        });
        if (data && Array.isArray(data.items)) {
          setHistory((prev) => {
            const merged = cursor ? [...prev, ...data.items] : data.items;
            const seen = new Set<string>();
            return merged.filter((p) => {
              if (seen.has(p.week_start)) return false;
              seen.add(p.week_start);
              return true;
            });
          });
          setNextCursor(data.next_cursor ?? null);
          setHistoryLoaded(true);
          if (!cursor && data.items.length > 0) {
            const currentWeek =
              typeof current === "object" ? current.week_start : "";
            const firstPast =
              data.items.find((p) => p.week_start !== currentWeek) ??
              data.items[0];
            setSelectedWeek((prev) => prev || firstPast.week_start);
          }
        } else {
          setHistoryError(copy.historyError);
        }
      } catch {
        setHistoryError(copy.historyError);
      } finally {
        setHistoryLoading(false);
      }
    },
    [api, current],
  );

  const openHistory = useCallback(() => {
    setViewMode("history");
    if (!historyLoaded && !historyLoading) {
      void loadHistory();
    }
  }, [historyLoaded, historyLoading, loadHistory]);

  const openCurrent = useCallback(() => {
    setViewMode("current");
  }, []);

  const toggleStep = useCallback(
    async (stepId: string, completed: boolean) => {
      if (pendingSteps[stepId]) return;
      setStepError("");
      setPendingSteps((prev) => ({ ...prev, [stepId]: true }));
      try {
        const { data } = await api.client.PATCH(
          "/api/v1/study-plans/steps/{step_id}",
          {
            params: { path: { step_id: stepId } },
            body: { completed },
          },
        );
        if (data) {
          const completedAt = data.completed_at ?? null;
          setCurrent((prev) =>
            typeof prev === "object"
              ? updateStepInPlan(prev, stepId, completedAt)
              : prev,
          );
          setHistory((prev) =>
            prev.map((plan) => updateStepInPlan(plan, stepId, completedAt)),
          );
        } else {
          setStepError(copy.stepError);
        }
      } catch {
        setStepError(copy.stepError);
      } finally {
        setPendingSteps((prev) => {
          const next = { ...prev };
          delete next[stepId];
          return next;
        });
      }
    },
    [api, pendingSteps],
  );

  const saveHourCap = useCallback(
    async (weeklyHourCap: number) => {
      if (!Number.isInteger(weeklyHourCap) || weeklyHourCap < 2 || weeklyHourCap > 25) {
        setCapError(copy.hourCapError);
        return;
      }
      setCapBusy(true);
      setCapError("");
      setCapMessage("");
      try {
        const { data } = await api.client.PUT("/api/v1/me/study-preferences", {
          body: { weekly_hour_cap: weeklyHourCap },
        });
        if (data) {
          setSavedCap(data.weekly_hour_cap);
          setCapMessage(copy.hourCapSaved);
        } else {
          setCapError(copy.hourCapError);
        }
      } catch {
        setCapError(copy.hourCapError);
      } finally {
        setCapBusy(false);
      }
    },
    [api],
  );

  const activePlan =
    viewMode === "history"
      ? (history.find((p) => p.week_start === selectedWeek) ??
        history[0] ??
        null)
      : typeof current === "object"
        ? current
        : null;

  return {
    current,
    activePlan,
    courses,
    viewMode,
    history,
    historyLoading,
    historyError,
    nextCursor,
    selectedWeek,
    setSelectedWeek,
    openHistory,
    openCurrent,
    loadMoreHistory: () => {
      if (nextCursor) void loadHistory(nextCursor);
    },
    reloadHistory: () => {
      void loadHistory();
    },
    reload,
    pendingSteps,
    stepError,
    toggleStep,
    savedCap,
    capBusy,
    capMessage,
    capError,
    saveHourCap,
  };
}

import { useCallback, useEffect, useRef, useState } from "react";
import { createWebApi } from "../api/client";
import type { components } from "../api/generated/schema";
import { tr } from "../i18n/tr";
import {
  createDefaultMobileRuntime,
  type MobileRuntime,
} from "../mobile/runtime";
import type { Role } from "./routes";

type User = components["schemas"]["User"];
type Session =
  | { status: "loading" }
  | { status: "anonymous" }
  | { status: "unavailable" }
  | { status: "authenticated"; user: User };
type RequestFetch = (request: Request) => Promise<Response>;
export const uiRole = (user: User): Role =>
  user.role === "administrator" ? "admin" : user.role;
function validUser(user: User | undefined): user is User {
  return (
    !!user &&
    ["student", "teacher", "administrator"].includes(user.role) &&
    typeof user.full_name === "string" &&
    typeof user.portal_id === "string"
  );
}
export function useSession(
  fetch?: RequestFetch,
  mobileOverride?: MobileRuntime,
) {
  const [mobile] = useState<MobileRuntime>(
    () => mobileOverride ?? createDefaultMobileRuntime(),
  );
  const [session, setSession] = useState<Session>({ status: "loading" });
  const [notice, setNotice] = useState("");
  const [logoutState, setLogoutState] = useState<"idle" | "pending" | "failed">(
    "idle",
  );
  const control = useRef({
    generation: 0,
    request: null as AbortController | null,
    logoutFlight: false,
  });
  // This callback runs only after a network response, never during render.
  // oxlint-disable-next-line react/refs
  const [api] = useState(() =>
    createWebApi({
      baseUrl: mobile.apiBaseUrl,
      fetch,
      client: mobile.native ? "mobile" : "web",
      refreshTokenStore: mobile.refreshTokenStore,
      onLogoutCleanup: mobile.files
        ? () => mobile.files!.clearSummaryCache()
        : undefined,
      onSessionExpired() {
        control.current.generation++;
        control.current.request?.abort();
        setSession({ status: "anonymous" });
        setNotice(tr.auth.expired);
      },
    }),
  );
  const restore = useCallback(async () => {
    const started = ++control.current.generation;
    control.current.request?.abort();
    const controller = new AbortController();
    control.current.request = controller;
    setSession({ status: "loading" });
    try {
      const refreshed = await api.refresh();
      if (started !== control.current.generation) return;
      if (!refreshed) {
        setSession({ status: "anonymous" });
        return;
      }
      const result = await api.client.GET("/api/v1/me", {
        signal: controller.signal,
      });
      if (started !== control.current.generation) return;
      if (!validUser(result.data)) throw new Error("Invalid account response");
      setSession({ status: "authenticated", user: result.data });
    } catch {
      if (started === control.current.generation)
        setSession({ status: "unavailable" });
    }
  }, [api, control]);
  useEffect(() => {
    const lifecycle = control.current;
    let active = true;
    queueMicrotask(() => {
      if (active) void restore();
    });
    return () => {
      active = false;
      lifecycle.generation++;
      lifecycle.request?.abort();
    };
  }, [restore, control]);
  async function authenticate(
    portal_id: string,
    password: string,
    activation_code?: string,
    reset = false,
  ) {
    const started = ++control.current.generation;
    control.current.request?.abort();
    const controller = new AbortController();
    control.current.request = controller;
    const result = await (activation_code === undefined
      ? api.login({ portal_id, password }, controller.signal)
      : reset
        ? api.resetPassword({ portal_id, password, reset_code: activation_code }, controller.signal)
        : api.activate(
          { portal_id, activation_code, password },
          controller.signal,
        ));
    if (started !== control.current.generation)
      throw new DOMException("Session changed", "AbortError");
    if (!result.data) return result;
    try {
      const profile = await api.client.GET("/api/v1/me", {
        signal: controller.signal,
      });
      if (started !== control.current.generation) return result;
      if (!validUser(profile.data)) throw new Error("Invalid account response");
      setNotice("");
      setSession({ status: "authenticated", user: profile.data });
    } catch {
      if (started === control.current.generation)
        setSession({ status: "unavailable" });
    }
    return result;
  }
  async function logout() {
    if (control.current.logoutFlight) return;
    control.current.logoutFlight = true;
    control.current.generation++;
    control.current.request?.abort();
    setSession({ status: "anonymous" });
    setNotice("");
    setLogoutState("pending");
    try {
      const result = await api.logout();
      if (!result.response.ok) throw new Error("Logout failed");
      setLogoutState("idle");
    } catch {
      setLogoutState("failed");
    } finally {
      control.current.logoutFlight = false;
    }
  }
  return {
    session,
    api,
    mobile,
    authenticate,
    logout,
    logoutState,
    notice,
    restore,
  };
}

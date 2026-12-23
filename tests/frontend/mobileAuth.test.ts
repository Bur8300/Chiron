import { afterEach, expect, test, vi } from "vitest";
import { createWebApi } from "../../frontend/src/api/client";
import {
  isAndroidWebViewOutdated,
  resolveApiBaseUrl,
} from "../../frontend/src/mobile/platform";
import type { RefreshTokenStore } from "../../frontend/src/mobile/secure-storage";

function memoryStore(initial?: string) {
  let token = initial;
  const writes: string[] = [];
  let clears = 0;
  const store: RefreshTokenStore = {
    async read() {
      return token;
    },
    async write(next: string) {
      token = next;
      writes.push(next);
    },
    async clear() {
      token = undefined;
      clears += 1;
    },
  };
  return { store, current: () => token, writes, clears: () => clears };
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

afterEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  vi.unstubAllEnvs();
  vi.restoreAllMocks();
});

test("MOB-01: mobile login sends client=mobile, credentials=omit, writes only to secure store", async () => {
  const mem = memoryStore();
  let seenBody: unknown;
  let seenCredentials: RequestCredentials | undefined;
  let seenAuthHeader: string | null = null;

  const api = createWebApi({
    baseUrl: "https://api.chiron.example",
    client: "mobile",
    refreshTokenStore: mem.store,
    fetch: async (req) => {
      if (req.url.endsWith("/api/v1/auth/login")) {
        seenCredentials = req.credentials;
        seenBody = await req.json();
        return Response.json({
          access_token: "access-1",
          refresh_token: "refresh-1",
          token_type: "bearer",
          expires_in: 900,
        });
      }
      if (req.url.endsWith("/api/v1/me")) {
        seenCredentials = req.credentials;
        seenAuthHeader = req.headers.get("Authorization");
        return Response.json({
          id: "u1",
          portal_id: "OGR-1001",
          role: "student",
          full_name: "Elif Aksoy",
        });
      }
      return new Response(null, { status: 404 });
    },
  });

  const login = await api.login({ portal_id: "OGR-1001", password: "Password123!" });
  expect(login.data?.access_token).toBe("access-1");
  expect(seenCredentials).toBe("omit");
  expect(seenBody).toEqual({
    portal_id: "OGR-1001",
    password: "Password123!",
    client: "mobile",
  });
  expect(mem.current()).toBe("refresh-1");
  expect(localStorage.length).toBe(0);
  expect(sessionStorage.length).toBe(0);

  const me = await api.client.GET("/api/v1/me");
  expect(me.data?.portal_id).toBe("OGR-1001");
  expect(seenCredentials).toBe("omit");
  expect(seenAuthHeader).toBe("Bearer access-1");
});

test("MOB-02: cold start refresh posts stored token and rotates secure storage", async () => {
  const mem = memoryStore("refresh-old");
  let refreshPayload: unknown;

  const api = createWebApi({
    baseUrl: "https://api.chiron.example",
    client: "mobile",
    refreshTokenStore: mem.store,
    fetch: async (req) => {
      if (req.url.endsWith("/api/v1/auth/refresh")) {
        refreshPayload = await req.json();
        return Response.json({
          access_token: "access-2",
          refresh_token: "refresh-new",
          token_type: "bearer",
          expires_in: 900,
        });
      }
      return new Response(null, { status: 404 });
    },
  });

  const restored = await api.refresh();
  expect(restored).toBe(true);
  expect(refreshPayload).toEqual({ refresh_token: "refresh-old" });
  expect(mem.current()).toBe("refresh-new");
  expect(mem.writes).toEqual(["refresh-new"]);
});

test("MOB-03: revoked refresh token (401) clears secure storage and returns false", async () => {
  const mem = memoryStore("refresh-revoked");

  const api = createWebApi({
    baseUrl: "https://api.chiron.example",
    client: "mobile",
    refreshTokenStore: mem.store,
    fetch: async () =>
      Response.json(
        { type: "about:blank", title: "Unauthorized", status: 401 },
        { status: 401 },
      ),
  });

  expect(await api.refresh()).toBe(false);
  expect(mem.current()).toBeUndefined();
  expect(mem.clears()).toBe(1);
});

test("MOB-04: logout during in-flight refresh discards writeback, cleans cache, and supports failed logout retry", async () => {
  const mem = memoryStore("refresh-initial");
  const refreshGate = deferred<Response>();
  const cleanup = vi.fn(async () => {});
  const logoutPayloads: unknown[] = [];
  let failFirstLogout = true;

  const api = createWebApi({
    baseUrl: "https://api.chiron.example",
    client: "mobile",
    refreshTokenStore: mem.store,
    onLogoutCleanup: cleanup,
    fetch: async (req) => {
      if (req.url.endsWith("/api/v1/auth/refresh")) {
        return refreshGate.promise;
      }
      if (req.url.endsWith("/api/v1/auth/logout")) {
        logoutPayloads.push(await req.json());
        if (failFirstLogout) {
          failFirstLogout = false;
          return Response.json(
            { type: "about:blank", title: "Service Unavailable", status: 503 },
            { status: 503 },
          );
        }
        return new Response(null, { status: 204 });
      }
      return new Response(null, { status: 404 });
    },
  });

  const pendingRefresh = api.refresh();
  await Promise.resolve();
  const pendingLogout = api.logout();

  refreshGate.resolve(
    Response.json({
      access_token: "stale-access",
      refresh_token: "refresh-rotated",
      token_type: "bearer",
      expires_in: 900,
    }),
  );

  expect(await pendingRefresh).toBe(false);
  const firstLogout = await pendingLogout;
  expect(firstLogout.response.status).toBe(503);
  expect(cleanup).toHaveBeenCalledTimes(1);
  // Late refresh token must NOT be written back to secure storage.
  expect(mem.current()).toBeUndefined();
  expect(mem.writes).toEqual([]);
  // Logout must revoke the newly rotated token rather than the already-rotated one.
  expect(logoutPayloads).toEqual([{ refresh_token: "refresh-rotated" }]);

  // Retrying logout after a 503 still revokes the pending token while storage stays cleared.
  const retryLogout = await api.logout();
  expect(retryLogout.response.status).toBe(204);
  expect(logoutPayloads).toEqual([
    { refresh_token: "refresh-rotated" },
    { refresh_token: "refresh-rotated" },
  ]);
  expect(mem.current()).toBeUndefined();
});

test("MOB-05: offline failure during refresh preserves stored token for reconnect retry", async () => {
  const mem = memoryStore("refresh-keep");
  let offline = true;

  const api = createWebApi({
    baseUrl: "https://api.chiron.example",
    client: "mobile",
    refreshTokenStore: mem.store,
    fetch: async () => {
      if (offline) throw new TypeError("Failed to fetch");
      return Response.json({
        access_token: "access-after-reconnect",
        refresh_token: "refresh-after-reconnect",
        token_type: "bearer",
        expires_in: 900,
      });
    },
  });

  await expect(api.refresh()).rejects.toThrow("Failed to fetch");
  expect(mem.current()).toBe("refresh-keep");
  expect(mem.clears()).toBe(0);

  offline = false;
  expect(await api.refresh()).toBe(true);
  expect(mem.current()).toBe("refresh-after-reconnect");
});

test("platform helpers enforce HTTPS API origin on native and Android WebView >= Chrome 111", () => {
  expect(resolveApiBaseUrl(true, "https://api.chiron.example")).toBe(
    "https://api.chiron.example",
  );
  expect(resolveApiBaseUrl(false, undefined)).toBeUndefined();
  expect(() => resolveApiBaseUrl(true, "http://api.chiron.example")).toThrow(
    /HTTPS/,
  );
  expect(() =>
    resolveApiBaseUrl(true, "https://api.chiron.example/api/v1"),
  ).toThrow(/without a path/);

  const oldAndroidUa =
    "Mozilla/5.0 (Linux; Android 10; Pixel) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/108.0.5359.128 Mobile Safari/537.36";
  const modernAndroidUa =
    "Mozilla/5.0 (Linux; Android 10; Pixel) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/111.0.5563.116 Mobile Safari/537.36";
  expect(isAndroidWebViewOutdated("android", oldAndroidUa)).toBe(true);
  expect(isAndroidWebViewOutdated("android", modernAndroidUa)).toBe(false);
  expect(isAndroidWebViewOutdated("ios", oldAndroidUa)).toBe(false);
  expect(isAndroidWebViewOutdated("web", oldAndroidUa)).toBe(false);
});

test("resolveApiBaseUrl reads import.meta.env.VITE_API_BASE_URL by default", () => {
  vi.stubEnv("VITE_API_BASE_URL", "https://api.chiron.example");
  expect(resolveApiBaseUrl(true)).toBe("https://api.chiron.example");
});

test("MOB-04: logout rejects and keeps local access blocked when secure storage rejects reads and clears, then succeeds on retry", async () => {
  let storedToken: string | undefined = "refresh-locked";
  let storageBroken = false;
  const logoutPayloads: unknown[] = [];
  let seenAuthAfterFailedLogout: string | null = null;

  const store: RefreshTokenStore = {
    async read() {
      if (storageBroken) throw new Error("Keystore read failed");
      return storedToken;
    },
    async write(next: string) {
      storedToken = next;
    },
    async clear() {
      if (storageBroken) throw new Error("Keystore clear failed");
      storedToken = undefined;
    },
  };

  const api = createWebApi({
    baseUrl: "https://api.chiron.example",
    client: "mobile",
    refreshTokenStore: store,
    fetch: async (req) => {
      if (req.url.endsWith("/api/v1/auth/login")) {
        return Response.json({
          access_token: "access-live",
          refresh_token: "refresh-locked",
          token_type: "bearer",
          expires_in: 900,
        });
      }
      if (req.url.endsWith("/api/v1/me")) {
        seenAuthAfterFailedLogout = req.headers.get("Authorization");
        return Response.json(
          { type: "about:blank", title: "Unauthorized", status: 401 },
          { status: 401 },
        );
      }
      if (req.url.endsWith("/api/v1/auth/logout")) {
        logoutPayloads.push(await req.json());
        return new Response(null, { status: 204 });
      }
      return new Response(null, { status: 404 });
    },
  });

  await api.login({ portal_id: "OGR-1001", password: "Password123!" });
  storageBroken = true;

  await expect(api.logout()).rejects.toThrow(/Keystore/);
  expect(logoutPayloads).toEqual([]);
  // Local access stays blocked even though storage failed.
  expect(await api.refresh()).toBe(false);
  await api.client.GET("/api/v1/me");
  expect(seenAuthAfterFailedLogout).toBeNull();

  // Once secure storage recovers, retrying logout revokes and clears the token.
  storageBroken = false;
  const retry = await api.logout();
  expect(retry.response.status).toBe(204);
  expect(logoutPayloads).toEqual([{ refresh_token: "refresh-locked" }]);
  expect(storedToken).toBeUndefined();
});

test("MOB-04: logout does not wipe an unread token when only secure storage reads fail", async () => {
  let storedToken: string | undefined = "refresh-unread";
  let failRead = true;
  const logoutPayloads: unknown[] = [];

  const store: RefreshTokenStore = {
    async read() {
      if (failRead) throw new Error("Keystore read failed");
      return storedToken;
    },
    async write(next: string) {
      storedToken = next;
    },
    async clear() {
      storedToken = undefined;
    },
  };

  const api = createWebApi({
    baseUrl: "https://api.chiron.example",
    client: "mobile",
    refreshTokenStore: store,
    fetch: async (req) => {
      if (req.url.endsWith("/api/v1/auth/logout")) {
        logoutPayloads.push(await req.json());
        return new Response(null, { status: 204 });
      }
      return new Response(null, { status: 404 });
    },
  });

  await expect(api.logout()).rejects.toThrow("Keystore read failed");
  expect(storedToken).toBe("refresh-unread");
  expect(logoutPayloads).toEqual([]);

  // Once reads recover, retrying logout sends the preserved token to the server and clears it.
  failRead = false;
  const retry = await api.logout();
  expect(retry.response.status).toBe(204);
  expect(logoutPayloads).toEqual([{ refresh_token: "refresh-unread" }]);
  expect(storedToken).toBeUndefined();
});

test("MOB-04: cache cleanup failure surfaces for retry without blocking server token revocation", async () => {
  const mem = memoryStore("refresh-cleanup");
  const logoutPayloads: unknown[] = [];
  let failCleanup = true;
  const cleanup = vi.fn(async () => {
    if (failCleanup) throw new Error("Cache removal denied");
  });

  const api = createWebApi({
    baseUrl: "https://api.chiron.example",
    client: "mobile",
    refreshTokenStore: mem.store,
    onLogoutCleanup: cleanup,
    fetch: async (req) => {
      if (req.url.endsWith("/api/v1/auth/logout")) {
        logoutPayloads.push(await req.json());
        return new Response(null, { status: 204 });
      }
      return new Response(null, { status: 404 });
    },
  });

  await expect(api.logout()).rejects.toThrow("Cache removal denied");
  // Server revocation still ran and storage was cleared despite cleanup failing.
  expect(logoutPayloads).toEqual([{ refresh_token: "refresh-cleanup" }]);
  expect(mem.current()).toBeUndefined();
  expect(cleanup).toHaveBeenCalledTimes(1);

  // Retrying logout completes cleanup without re-revoking an already cleared token.
  failCleanup = false;
  const retry = await api.logout();
  expect(retry.response.status).toBe(204);
  expect(cleanup).toHaveBeenCalledTimes(2);
  expect(logoutPayloads).toEqual([{ refresh_token: "refresh-cleanup" }]);
});

test("MOB-04: clear-only secure storage failure still revokes server token, blocks local access, and succeeds on retry", async () => {
  let storedToken: string | undefined = "refresh-clear-fail";
  let failClear = true;
  const logoutPayloads: unknown[] = [];

  const store: RefreshTokenStore = {
    async read() {
      return storedToken;
    },
    async write(next: string) {
      storedToken = next;
    },
    async clear() {
      if (failClear) throw new Error("Keystore clear failed");
      storedToken = undefined;
    },
  };

  const api = createWebApi({
    baseUrl: "https://api.chiron.example",
    client: "mobile",
    refreshTokenStore: store,
    fetch: async (req) => {
      if (req.url.endsWith("/api/v1/auth/logout")) {
        logoutPayloads.push(await req.json());
        return new Response(null, { status: 204 });
      }
      return new Response(null, { status: 404 });
    },
  });

  await expect(api.logout()).rejects.toThrow("Keystore clear failed");
  expect(logoutPayloads).toEqual([{ refresh_token: "refresh-clear-fail" }]);
  expect(await api.refresh()).toBe(false);
  expect(storedToken).toBe("refresh-clear-fail");

  failClear = false;
  const retry = await api.logout();
  expect(retry.response.status).toBe(204);
  expect(storedToken).toBeUndefined();
});

test("mobile password reset stores the refresh token without cookies", async () => {
  const mem = memoryStore();
  const body = {
    portal_id: "OGR-1001",
    reset_code: "ABCD-1234",
    password: "test-password",
  };
  const api = createWebApi({
    baseUrl: "https://api.chiron.example",
    client: "mobile",
    refreshTokenStore: mem.store,
    fetch: async (req) => {
      expect(new URL(req.url).pathname).toBe("/api/v1/auth/reset-password");
      expect(req.credentials).toBe("omit");
      expect(await req.json()).toEqual({ ...body, client: "mobile" });
      return Response.json({
        access_token: "access-reset",
        refresh_token: "refresh-reset",
        token_type: "bearer",
        expires_in: 900,
      });
    },
  });
  const result = await api.resetPassword(body);
  expect(result.data?.access_token).toBe("access-reset");
  expect(mem.current()).toBe("refresh-reset");
});

import "./dialog";
import { act, cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, expect, test, vi } from "vitest";
import App from "../../frontend/src/App";
import type { MobileRuntime } from "../../frontend/src/mobile/runtime";
import type { RefreshTokenStore } from "../../frontend/src/mobile/secure-storage";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function createInteractiveRuntime(options?: {
  initialToken?: string;
  initialConnected?: boolean;
  userAgent?: string;
}) {
  let token: string | undefined = options?.initialToken;
  let connected = options?.initialConnected ?? true;
  const backListeners = new Set<() => void>();
  const networkListeners = new Set<(online: boolean) => void>();
  const minimizeApp = vi.fn(async () => {});

  const refreshTokenStore: RefreshTokenStore = {
    async read() {
      return token;
    },
    async write(next) {
      token = next;
    },
    async clear() {
      token = undefined;
    },
  };

  const runtime: MobileRuntime = {
    native: true,
    platform: "android",
    apiBaseUrl: "https://api.chiron.example",
    refreshTokenStore,
    userAgent: options?.userAgent ?? "Chrome/124.0.0.0",
    minimizeApp,
    onBackButton(listener) {
      backListeners.add(listener);
      return () => backListeners.delete(listener);
    },
    onResume: () => () => {},
    async getNetworkConnected() {
      return connected;
    },
    onNetworkChange(listener) {
      networkListeners.add(listener);
      return () => networkListeners.delete(listener);
    },
  };

  return {
    runtime,
    minimizeApp,
    token: () => token,
    pressBack() {
      act(() => {
        for (const listener of backListeners) listener();
      });
    },
    setConnected(next: boolean) {
      connected = next;
      act(() => {
        for (const listener of networkListeners) listener(next);
      });
    },
  };
}

function studentFetch(options?: { failRefresh?: () => boolean }) {
  return vi.fn(async (req: Request) => {
    const path = new URL(req.url).pathname;
    if (path === "/api/v1/auth/refresh") {
      if (options?.failRefresh?.()) throw new TypeError("Offline");
      return Response.json({
        access_token: "access-1",
        refresh_token: "rt-rotated",
        token_type: "bearer",
        expires_in: 900,
      });
    }
    if (path === "/api/v1/auth/logout") {
      return new Response(null, { status: 204 });
    }
    if (path === "/api/v1/me") {
      return Response.json({
        id: "u1",
        portal_id: "OGR-1001",
        role: "student",
        full_name: "Elif Aksoy",
      });
    }
    if (path === "/api/v1/courses") {
      return Response.json([{ id: "c1", name: "Kimya 10", class_name: "10-A" }]);
    }
    if (path === "/api/v1/courses/c1/curriculum") {
      return Response.json({ units: [] });
    }
    if (path === "/api/v1/courses/c1/sources") {
      return Response.json([
        {
          id: "s1",
          course_id: "c1",
          file_name: "Notlar.pdf",
          size_bytes: 1024,
          status: "ready",
          created_at: "2026-12-19T12:00:00Z",
        },
      ]);
    }
    return new Response(null, { status: 404 });
  });
}

test("MOB-08: Android back button closes menu/dialog first, pops routes, and minimizes on start page or login", async () => {
  vi.stubGlobal("scrollTo", vi.fn());
  const harness = createInteractiveRuntime({ initialToken: "rt-1" });

  render(
    <MemoryRouter initialEntries={["/ogrenci/dersler"]}>
      <App fetch={studentFetch()} mobile={harness.runtime} />
    </MemoryRouter>,
  );

  await screen.findByRole("heading", { name: "Derslerim" });

  // 1. Open navigation drawer -> back closes menu without minimizing or navigating.
  const menuButton = screen.getByRole("button", { name: "Menüyü aç" });
  await userEvent.click(menuButton);
  expect(menuButton.getAttribute("aria-expanded")).toBe("true");
  harness.pressBack();
  expect(menuButton.getAttribute("aria-expanded")).toBe("false");
  expect(harness.minimizeApp).not.toHaveBeenCalled();

  // 2. Navigate to Kaynaklarım and open delete confirmation -> back closes confirmation first.
  await userEvent.click(screen.getByRole("link", { name: "Kaynaklarım" }));
  await screen.findByRole("heading", { name: "Kaynaklarım" });
  await userEvent.click(await screen.findByRole("button", { name: "Notlar.pdf dosyasını sil" }));
  expect(screen.getByRole("button", { name: "Silmeyi onayla" })).toBeTruthy();

  harness.pressBack();
  expect(screen.queryByRole("button", { name: "Silmeyi onayla" })).toBeNull();
  expect(screen.getByRole("heading", { name: "Kaynaklarım" })).toBeTruthy();
  expect(harness.minimizeApp).not.toHaveBeenCalled();

  // 3. Pressing back again pops back to role start page (Derslerim).
  harness.pressBack();
  await screen.findByRole("heading", { name: "Derslerim" });
  expect(harness.minimizeApp).not.toHaveBeenCalled();

  // 4. Pressing back on role start page minimizes app (never opens /giris).
  harness.pressBack();
  expect(harness.minimizeApp).toHaveBeenCalledTimes(1);

  // 5. After logout, pressing back on /giris minimizes app (never opens authenticated page).
  await userEvent.click(screen.getByRole("link", { name: "Hesabım" }));
  await userEvent.click(await screen.findByRole("button", { name: "Çıkış yap" }));
  await screen.findByRole("heading", { name: "Öğrenmeye yer aç." });
  harness.pressBack();
  expect(harness.minimizeApp).toHaveBeenCalledTimes(2);
  expect(screen.getByRole("heading", { name: "Öğrenmeye yer aç." })).toBeTruthy();
});

test("MOB-05 UI: cold start offline preserves refresh token, shows Turkish offline banner, and recovers on reconnect", async () => {
  vi.stubGlobal("scrollTo", vi.fn());
  let offline = true;
  const harness = createInteractiveRuntime({
    initialToken: "rt-offline",
    initialConnected: false,
  });

  render(
    <MemoryRouter initialEntries={["/ogrenci/dersler"]}>
      <App
        fetch={studentFetch({ failRefresh: () => offline })}
        mobile={harness.runtime}
      />
    </MemoryRouter>,
  );

  expect(
    await screen.findByText(
      "İnternet bağlantısı yok. Bağlantı geri geldiğinde devam edebilirsin.",
    ),
  ).toBeTruthy();
  expect(harness.token()).toBe("rt-offline");

  offline = false;
  harness.setConnected(true);

  await screen.findByRole("heading", { name: "Derslerim" });
  expect(harness.token()).toBe("rt-rotated");
});

test("Android WebView older than Chrome 111 shows Turkish update warning", async () => {
  vi.stubGlobal("scrollTo", vi.fn());
  const harness = createInteractiveRuntime({
    userAgent:
      "Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36 Chrome/109.0.0.0 Mobile Safari/537.36",
  });

  render(
    <MemoryRouter initialEntries={["/giris"]}>
      <App fetch={studentFetch()} mobile={harness.runtime} />
    </MemoryRouter>,
  );

  expect(
    await screen.findByText(/Android System WebView \(Chrome 111 veya üzeri\)/),
  ).toBeTruthy();
});

test("the phone back button returns from the student detail to the list (FR-41)", async () => {
  vi.stubGlobal("scrollTo", vi.fn());
  const harness = createInteractiveRuntime({ initialToken: "rt-1" });
  const row = {
    student: { id: "1", full_name: "Örnek Bir", class_name: "10-A" },
    assigned_quiz_average: null,
    topics: [],
  };
  const common = studentFetch();
  const fetch = vi.fn(async (req: Request) => {
    const path = new URL(req.url).pathname;
    if (path === "/api/v1/me")
      return Response.json({
        id: "t1",
        portal_id: "OGT-2001",
        role: "teacher",
        full_name: "Murat Ercan",
        subject: { id: "c", name: "Kimya" },
      });
    if (path === "/api/v1/dashboard/students") return Response.json([row]);
    if (path === "/api/v1/dashboard/students/1") return Response.json(row);
    return common(req);
  });
  render(
    <MemoryRouter initialEntries={["/ogretmen/ogrenciler"]}>
      <App fetch={fetch} mobile={harness.runtime} />
    </MemoryRouter>,
  );
  await userEvent.click(await screen.findByRole("button", { name: /Örnek Bir/ }));
  await screen.findByRole("button", { name: "Listeye dön" });
  harness.pressBack();
  await screen.findByRole("button", { name: /Örnek Bir/ });
  expect(harness.minimizeApp).not.toHaveBeenCalled();
  harness.pressBack();
  expect(harness.minimizeApp).toHaveBeenCalledTimes(1);
});

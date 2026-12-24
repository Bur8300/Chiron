import { Directory } from "@capacitor/filesystem";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, expect, test, vi } from "vitest";
import App from "../../frontend/src/App";
import {
  blobToBase64,
  createCapacitorFileBridge,
  NativeFileOpenError,
  SUMMARY_CACHE_DIR,
  type NativeFileBridge,
} from "../../frontend/src/mobile/files";
import type { MobileRuntime } from "../../frontend/src/mobile/runtime";
import type { RefreshTokenStore } from "../../frontend/src/mobile/secure-storage";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function createFakeRuntime(files: NativeFileBridge, initialToken = "rt-1"): MobileRuntime {
  let token: string | undefined = initialToken;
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
  return {
    native: true,
    platform: "android",
    apiBaseUrl: "https://api.chiron.example",
    refreshTokenStore,
    files,
    userAgent: "Chrome/124.0.0.0",
    async minimizeApp() {},
    onBackButton: () => () => {},
    onResume: () => () => {},
    async getNetworkConnected() {
      return true;
    },
    onNetworkChange: () => () => {},
  };
}

test("MOB-07 unit: Capacitor file bridge writes Base64 PDF to Directory.Cache with recursive=true, opens it, and clears cache", async () => {
  const writeFile = vi.fn(async () => ({ uri: "file:///cache/summaries/sum-1.pdf" }));
  const rmdir = vi.fn(async () => {});
  const open = vi.fn(async () => {});

  const bridge = createCapacitorFileBridge({ writeFile, rmdir, open });
  const pdf = new Blob(["%PDF-1.4 hello"], { type: "application/pdf" });

  await bridge.openSummaryPdf("sum-1", pdf);

  expect(writeFile).toHaveBeenCalledWith({
    path: `${SUMMARY_CACHE_DIR}/sum-1.pdf`,
    data: btoa("%PDF-1.4 hello"),
    directory: Directory.Cache,
    recursive: true,
  });
  expect(open).toHaveBeenCalledWith({
    filePath: "file:///cache/summaries/sum-1.pdf",
    contentType: "application/pdf",
  });

  await bridge.clearSummaryCache();
  expect(rmdir).toHaveBeenCalledWith({
    path: SUMMARY_CACHE_DIR,
    directory: Directory.Cache,
    recursive: true,
  });

  // The codes of the plugin: "8" is FILE_NOT_SUPPORTED (no viewer), "9" is FILE_NOT_FOUND.
  open.mockRejectedValueOnce({
    code: "8",
    message: "Activity not found: No Activity found to handle Intent",
  });
  await expect(bridge.openSummaryPdf("sum-2", pdf)).rejects.toMatchObject({
    name: "NativeFileOpenError",
    code: "no_viewer",
  });
  open.mockRejectedValueOnce({ code: "9", message: "File not found" });
  await expect(bridge.openSummaryPdf("sum-3", pdf)).rejects.not.toMatchObject({
    code: "no_viewer",
  });
});

test("MOB-07 unit: clearSummaryCache ignores missing directory errors and surfaces real deletion failures", async () => {
  const writeFile = vi.fn(async () => ({ uri: "file:///cache/summaries/sum-1.pdf" }));
  const rmdir = vi.fn<() => Promise<void>>();
  const open = vi.fn(async () => {});
  const bridge = createCapacitorFileBridge({ writeFile, rmdir, open });

  // Missing cache directory (Android/iOS/ENOENT shapes) is ignored cleanly.
  rmdir.mockRejectedValueOnce({
    code: "OS-PLUG-FILE-0008",
    message: "The directory does not exist",
  });
  await expect(bridge.clearSummaryCache()).resolves.toBeUndefined();

  rmdir.mockRejectedValueOnce(Object.assign(new Error("ENOENT: no such file"), { code: "ENOENT" }));
  await expect(bridge.clearSummaryCache()).resolves.toBeUndefined();

  // Real I/O or permission failures (including unrelated Capacitor error codes) are surfaced.
  rmdir.mockRejectedValueOnce(Object.assign(new Error("Permission denied"), { code: "EACCES" }));
  await expect(bridge.clearSummaryCache()).rejects.toThrow("Permission denied");

  rmdir.mockRejectedValueOnce({
    code: "OS-PLUG-FILE-0013",
    message: "Storage provider not found",
  });
  await expect(bridge.clearSummaryCache()).rejects.toMatchObject({ code: "OS-PLUG-FILE-0013" });
});

test("MOB-07 UI: opening a ready summary on mobile uses native file opener and shows Turkish message if no viewer exists", async () => {
  vi.stubGlobal("scrollTo", vi.fn());
  const openSummaryPdf = vi
    .fn<NativeFileBridge["openSummaryPdf"]>()
    .mockResolvedValueOnce(undefined)
    .mockRejectedValueOnce(new NativeFileOpenError("no_viewer"));
  const clearSummaryCache = vi.fn(async () => {});
  const files: NativeFileBridge = {
    openSummaryPdf,
    openDownloadedFile: vi.fn(async () => {}),
    clearSummaryCache,
  };
  const mobile = createFakeRuntime(files);

  const summary = {
    id: "sum-42",
    course_id: "c1",
    source_ids: ["s1"],
    created_at: "2026-12-19T12:00:00Z",
    job: { id: "j1", status: "done" },
  };
  let seenAuth: string | null = null;

  const fetch = vi.fn(async (req: Request) => {
    const url = new URL(req.url).pathname;
    if (url === "/api/v1/auth/refresh") {
      return Response.json({
        access_token: "mobile-access",
        refresh_token: "rt-2",
        token_type: "bearer",
        expires_in: 900,
      });
    }
    if (url === "/api/v1/me") {
      return Response.json({
        id: "u1",
        portal_id: "OGR-1001",
        role: "student",
        full_name: "Elif Aksoy",
      });
    }
    if (url === "/api/v1/courses") {
      return Response.json([{ id: "c1", name: "Kimya 10", class_name: "10-A" }]);
    }
    if (url === "/api/v1/courses/c1/sources") {
      return Response.json([
        {
          id: "s1",
          course_id: "c1",
          file_name: "Atom.pdf",
          size_bytes: 2048,
          status: "ready",
          created_at: "2026-12-19T11:00:00Z",
        },
      ]);
    }
    if (url === "/api/v1/courses/c1/summaries") {
      return Response.json([summary]);
    }
    if (url === "/api/v1/summaries/sum-42/pdf") {
      seenAuth = req.headers.get("Authorization");
      return new Response("%PDF-1.4 summary", {
        headers: { "Content-Type": "application/pdf" },
      });
    }
    if (url === "/api/v1/auth/logout") {
      return new Response(null, { status: 204 });
    }
    return new Response(null, { status: 404 });
  });

  render(
    <MemoryRouter initialEntries={["/ogrenci/ozetler"]}>
      <App fetch={fetch} mobile={mobile} />
    </MemoryRouter>,
  );

  const button = await screen.findByRole("button", { name: "PDF indir" });
  await userEvent.click(button);

  expect(seenAuth).toBe("Bearer mobile-access");
  expect(openSummaryPdf).toHaveBeenCalledTimes(1);
  expect(openSummaryPdf.mock.calls[0][0]).toBe("sum-42");

  // Second click triggers missing-viewer error and shows clear Turkish feedback.
  await userEvent.click(button);
  expect(
    await screen.findByText("Cihazında PDF açabilen bir uygulama bulunamadı."),
  ).toBeTruthy();

  // Logging out deletes cached summary PDFs (MOB-04 / NFR-04).
  await userEvent.click(screen.getByRole("link", { name: "Hesabım" }));
  await userEvent.click(await screen.findByRole("button", { name: "Çıkış yap" }));
  expect(clearSummaryCache).toHaveBeenCalledTimes(1);
});

function openTokenAnalytics(files: NativeFileBridge, csv: () => Promise<Response>) {
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  const fetch = vi.fn(async (req: Request) => {
    const url = new URL(req.url);
    if (url.pathname.endsWith("/auth/refresh"))
      return Response.json({
        access_token: "mobile-access",
        refresh_token: "rt-2",
        token_type: "bearer",
        expires_in: 900,
      });
    if (url.pathname.endsWith("/me"))
      return Response.json({
        id: "a1",
        portal_id: "YON-3001",
        role: "administrator",
        full_name: "Test",
      });
    if (url.searchParams.get("format") === "csv") return csv();
    // The report itself is not needed for the CSV button.
    return new Response(null, { status: 503 });
  });
  return render(
    <MemoryRouter initialEntries={["/yonetici/token-analitigi"]}>
      <App fetch={fetch} mobile={createFakeRuntime(files)} />
    </MemoryRouter>,
  );
}

const csvResponse = async () =>
  new Response("\ufeffÖğrenci\n", { headers: { "Content-Type": "text/csv" } });

test("CSV indir on mobile opens the file with the native file opener (FR-34)", async () => {
  const writeFile = vi.fn(async () => ({ uri: "file:///cache/summaries/token.csv" }));
  const open = vi
    .fn()
    .mockResolvedValueOnce(undefined)
    // The Android plugin rejects with this code and message when no application opens CSV.
    .mockRejectedValueOnce(Object.assign(new Error("Activity not found: x"), { code: "8" }));
  const files = createCapacitorFileBridge({ writeFile, open, rmdir: vi.fn(async () => {}) });
  openTokenAnalytics(files, csvResponse);

  const button = await screen.findByRole("button", { name: "CSV indir" }, { timeout: 5000 });
  await userEvent.click(button);
  await vi.waitFor(() =>
    expect(open).toHaveBeenCalledWith({
      filePath: "file:///cache/summaries/token.csv",
      contentType: "text/csv",
    }),
  );
  expect(writeFile).toHaveBeenCalledWith(
    expect.objectContaining({
      path: expect.stringMatching(/^summaries\/token-analitigi-.*\.csv$/),
      data: await blobToBase64(await (await csvResponse()).blob()),
    }),
  );
  expect(screen.queryByText(/^CSV dosyası/)).toBeNull();

  await userEvent.click(button);
  await screen.findByText(/CSV dosyası açılamadı\. .*Google E-Tablolar/);
});

test("a CSV that arrives after the page closed does not open", async () => {
  let send!: (response: Response) => void;
  const csv = vi.fn(() => new Promise<Response>((resolve) => (send = resolve)));
  const openDownloadedFile = vi.fn(async () => {});
  const { unmount } = openTokenAnalytics(
    { openSummaryPdf: vi.fn(async () => {}), openDownloadedFile, clearSummaryCache: vi.fn(async () => {}) },
    csv,
  );
  await userEvent.click(
    await screen.findByRole("button", { name: "CSV indir" }, { timeout: 5000 }),
  );
  await vi.waitFor(() => expect(csv).toHaveBeenCalled());
  unmount();
  send(await csvResponse());
  await new Promise((resolve) => setTimeout(resolve, 25));
  expect(openDownloadedFile).not.toHaveBeenCalled();
});

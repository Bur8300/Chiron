import { Capacitor } from "@capacitor/core";

declare global {
  interface ImportMetaEnv {
    readonly VITE_API_BASE_URL?: string;
  }

  interface ImportMeta {
    readonly env: ImportMetaEnv;
  }
}

export type PlatformKind = "android" | "ios" | "web";

export const MIN_ANDROID_WEBVIEW_CHROME = 111;

export function isNativePlatform(): boolean {
  return Capacitor.isNativePlatform();
}

export function getPlatform(): PlatformKind {
  const platform = Capacitor.getPlatform();
  if (platform === "android" || platform === "ios") return platform;
  return "web";
}

/**
 * Let the page use the full screen in the iOS application, so that `env(safe-area-inset-*)`
 * gives the size of the status bar and the Dynamic Island. index.css keeps the content clear.
 *
 * Do not write `viewport-fit=cover` in index.html: the Android application reads the same tag.
 * With it, Capacitor (SystemBars.java) stops moving the page below the status bar.
 */
export function coverIosScreen(platform: PlatformKind = getPlatform()): void {
  if (platform !== "ios") return;
  const viewport = document.querySelector<HTMLMetaElement>("meta[name=viewport]");
  if (!viewport || viewport.content.includes("viewport-fit")) return;
  viewport.content += ", viewport-fit=cover";
}

function envApiBaseUrl(): string | undefined {
  // Direct static access so Vite replaces import.meta.env.VITE_API_BASE_URL at build time.
  return import.meta.env.VITE_API_BASE_URL;
}

/**
 * Resolve the API origin for the mobile build (docs/design/mobile.md section 4.3).
 * Web builds omit VITE_API_BASE_URL and call `/api/v1` on their own origin.
 * Mobile builds must configure an HTTPS origin with no path.
 */
export function resolveApiBaseUrl(
  native: boolean,
  configured: string | undefined = envApiBaseUrl(),
): string | undefined {
  const raw = configured?.trim();
  if (!raw) return undefined;
  const parsed = new URL(raw);
  if (
    parsed.pathname !== "/" ||
    parsed.search ||
    parsed.hash ||
    parsed.username ||
    parsed.password
  ) {
    throw new Error(
      "VITE_API_BASE_URL must be an origin without a path or credentials",
    );
  }
  if (native && parsed.protocol !== "https:") {
    throw new Error("Mobile builds require an HTTPS VITE_API_BASE_URL");
  }
  return parsed.origin;
}

/**
 * Extract the Chrome/WebView major version from navigator.userAgent.
 * Returns null if no Chrome version token is present.
 */
export function parseChromeMajor(userAgent: string): number | null {
  const match = /\bChrome\/(\d+)\./i.exec(userAgent);
  if (!match) return null;
  const major = Number(match[1]);
  return Number.isFinite(major) ? major : null;
}

/**
 * Android System WebView must be Chrome 111 or later (docs/design/mobile.md section 4.2).
 */
export function isAndroidWebViewOutdated(
  platform: PlatformKind,
  userAgent: string,
): boolean {
  if (platform !== "android") return false;
  const major = parseChromeMajor(userAgent);
  return major !== null && major < MIN_ANDROID_WEBVIEW_CHROME;
}

import { App as CapacitorApp } from "@capacitor/app";
import { Network } from "@capacitor/network";
import { createCapacitorFileBridge, type NativeFileBridge } from "./files";
import {
  getPlatform,
  isNativePlatform,
  resolveApiBaseUrl,
  type PlatformKind,
} from "./platform";
import {
  createCapacitorRefreshTokenStore,
  type RefreshTokenStore,
} from "./secure-storage";

export interface MobileRuntime {
  native: boolean;
  platform: PlatformKind;
  apiBaseUrl?: string;
  refreshTokenStore?: RefreshTokenStore;
  files?: NativeFileBridge;
  userAgent: string;
  minimizeApp(): Promise<void>;
  onBackButton(listener: () => void): () => void;
  onResume(listener: () => void): () => void;
  getNetworkConnected(): Promise<boolean>;
  onNetworkChange(listener: (connected: boolean) => void): () => void;
}

function subscribeAsync(
  subscribe: () => Promise<{ remove: () => Promise<void> }>,
): () => void {
  let cancelled = false;
  let handle: { remove: () => Promise<void> } | undefined;
  void subscribe().then((created) => {
    if (cancelled) void created.remove();
    else handle = created;
  });
  return () => {
    cancelled = true;
    void handle?.remove();
  };
}

export function createDefaultMobileRuntime(): MobileRuntime {
  const native = isNativePlatform();
  const platform = getPlatform();
  const apiBaseUrl = resolveApiBaseUrl(native);
  const userAgent =
    typeof navigator !== "undefined" ? navigator.userAgent : "";

  if (!native) {
    return {
      native: false,
      platform: "web",
      apiBaseUrl,
      userAgent,
      async minimizeApp() {},
      onBackButton: () => () => {},
      onResume: () => () => {},
      async getNetworkConnected() {
        return typeof navigator === "undefined" ? true : navigator.onLine;
      },
      onNetworkChange(listener) {
        if (typeof window === "undefined") return () => {};
        const online = () => listener(true);
        const offline = () => listener(false);
        window.addEventListener("online", online);
        window.addEventListener("offline", offline);
        return () => {
          window.removeEventListener("online", online);
          window.removeEventListener("offline", offline);
        };
      },
    };
  }

  return {
    native: true,
    platform,
    apiBaseUrl,
    refreshTokenStore: createCapacitorRefreshTokenStore(),
    files: createCapacitorFileBridge(),
    userAgent,
    async minimizeApp() {
      await CapacitorApp.minimizeApp();
    },
    onBackButton(listener) {
      return subscribeAsync(() =>
        CapacitorApp.addListener("backButton", () => listener()),
      );
    },
    onResume(listener) {
      return subscribeAsync(() =>
        CapacitorApp.addListener("appStateChange", ({ isActive }) => {
          if (isActive) listener();
        }),
      );
    },
    async getNetworkConnected() {
      const status = await Network.getStatus();
      return status.connected;
    },
    onNetworkChange(listener) {
      return subscribeAsync(() =>
        Network.addListener("networkStatusChange", ({ connected }) => {
          listener(connected);
        }),
      );
    },
  };
}

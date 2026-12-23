import { SecureStorage } from "@aparajita/capacitor-secure-storage";

/** Key used in iOS Keychain and Android Keystore (docs/design/mobile.md section 4.4). */
export const REFRESH_TOKEN_KEY = "chiron.refresh_token";

/**
 * Narrow persistence seam for mobile refresh tokens (FR-40).
 * Production mobile mode uses @aparajita/capacitor-secure-storage;
 * unit tests inject an in-memory store.
 */
export interface RefreshTokenStore {
  read(): Promise<string | undefined>;
  write(token: string): Promise<void>;
  clear(): Promise<void>;
}

export function createCapacitorRefreshTokenStore(): RefreshTokenStore {
  return {
    async read() {
      const value = await SecureStorage.getItem(REFRESH_TOKEN_KEY);
      return value && value.length > 0 ? value : undefined;
    },
    async write(token: string) {
      await SecureStorage.setItem(REFRESH_TOKEN_KEY, token);
    },
    async clear() {
      await SecureStorage.removeItem(REFRESH_TOKEN_KEY);
    },
  };
}

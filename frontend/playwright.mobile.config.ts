import { defineConfig, devices } from "@playwright/test";
import base from "./playwright.config";

// Phone tests of the main flows (WBS-12.2, NFR-13). The API answers are mocks.
// The profiles emulate touch, the screen and the user agent. They are not real phones.
export default defineConfig({
  ...base,
  testDir: "../tests/mobile/browser",
  tsconfig: "../tests/mobile/tsconfig.json",
  outputDir: "../tests/mobile/browser-results",
  timeout: 60_000,
  forbidOnly: !!process.env.CI,
  use: {
    baseURL: base.use?.baseURL,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    {
      name: "android",
      use: {
        ...devices["Galaxy S24"],
        // The narrowest supported screen (NFR-13).
        viewport: { width: 360, height: 780 },
        launchOptions: {
          executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH,
        },
      },
    },
    // WebKit on Windows can read Shift from the real keyboard, and links ignore Shift + tap.
    // Do not type during a local run on Windows.
    { name: "iphone", use: { ...devices["iPhone SE (3rd gen)"] } },
  ],
});

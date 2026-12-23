import { defineConfig } from "@playwright/test";
import base from "./playwright.config";

// End-to-end tests of the main flows (WBS-10.5): the production image with a real API, database
// and worker. Only EVREN is a fake. tests/e2e/README.md has the steps.
export default defineConfig({
  ...base,
  testDir: "../tests/e2e",
  tsconfig: "../tests/e2e/tsconfig.json",
  testMatch: "**/*.e2e.ts",
  outputDir: "../tests/e2e/results/playwright",
  globalSetup: "../tests/e2e/global-setup.ts",
  globalTeardown: "../tests/e2e/global-teardown.ts",
  // The flows use one school, so they run one after the other.
  workers: 1,
  forbidOnly: !!process.env.CI,
  webServer: undefined,
  use: {
    ...base.use,
    // `localhost` and not 127.0.0.1: the refresh cookie is `Secure`.
    baseURL: `http://localhost:${process.env.E2E_PORT ?? 8091}`,
    screenshot: "only-on-failure",
  },
});

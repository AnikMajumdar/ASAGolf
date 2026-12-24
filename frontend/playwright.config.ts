import path from "node:path";

import { defineConfig, devices } from "@playwright/test";

/**
 * End-to-end tests run the real API and a production build of the dashboard.
 * - By default the API reads a SQLite database built from the repository's sources
 *   (`uv run python scripts/build_e2e_db.py .e2e/asa.db`), so CI needs no credentials.
 * - Set E2E_API_URL to test against an API that is already running (for example on the Neon data).
 * - Locally a server already listening on a port is reused, even another project's: if 3100 or 8765 is taken, choose
 *   free ports with E2E_WEB_PORT and E2E_API_PORT.
 */
const API_PORT = Number(process.env.E2E_API_PORT ?? 8765);
const WEB_PORT = Number(process.env.E2E_WEB_PORT ?? 3100);
const externalApi = process.env.E2E_API_URL;
export const API_URL = externalApi ?? `http://127.0.0.1:${API_PORT}`;
const database = process.env.E2E_DATABASE_URL ?? `sqlite:///${path.resolve(process.cwd(), "../.e2e/asa.db")}`;

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  // Pages stream their data in after the shell; a cold server under parallel load can take more than the default 5 s.
  expect: { timeout: 10_000 },
  use: { baseURL: `http://127.0.0.1:${WEB_PORT}`, trace: "retain-on-failure" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } },
    { name: "tablet", use: { ...devices["Desktop Chrome"], viewport: { width: 820, height: 1180 }, hasTouch: true }, grep: /@responsive/ },
    { name: "mobile", use: { ...devices["Pixel 7"] }, grep: /@responsive/ },
  ],
  webServer: [
    ...(externalApi ? [] : [{
      command: `uv run python -m asa_golf.api --port ${API_PORT}`,
      cwd: "..",
      url: `${API_URL}/api/v1/health`,
      // The suite sends many parallel requests as the one local developer; rate limits have their own API tests.
      env: { ASA_GOLF_API_DATABASE_URL: database, ASA_GOLF_AUTH_MODE: "local", ASA_GOLF_RATE_LIMIT_ENABLED: "false" },
      reuseExistingServer: !process.env.CI,
      timeout: 120_000,
    }]),
    {
      // CI builds in its own step first and sets E2E_SKIP_BUILD.
      command: `${process.env.E2E_SKIP_BUILD ? "" : "npm run build && "}npm run start -- --port ${WEB_PORT} --hostname 127.0.0.1`,
      url: `http://127.0.0.1:${WEB_PORT}`,
      env: { ASA_GOLF_API_URL: API_URL },
      reuseExistingServer: !process.env.CI,
      timeout: 300_000,
    },
  ],
});

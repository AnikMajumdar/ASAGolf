import path from "node:path";

import { defineConfig, devices } from "@playwright/test";

/**
 * Sign-in tests with real Clerk (a development instance) and the API in oidc mode: who can reach which page, and
 * that no token or secret reaches the browser. They need the Clerk keys in .env.local (git-ignored) and the network.
 * - Locally (default): starts the API in oidc mode on the repository's SQLite database (or E2E_DATABASE_URL), and a
 *   production build of the dashboard in "clerk" mode on http://localhost:3200.
 * - Against a deployment: set E2E_BASE_URL (the dashboard) and E2E_API_URL (the API); nothing is started.
 * Run: npm run e2e:auth
 */
try {
  process.loadEnvFile(".env.local");
} catch {
  // Keys can come from the environment instead.
}

const API_PORT = 8766;
const WEB_PORT = 3200;
const deployed = process.env.E2E_BASE_URL;
export const AUTH_API_URL = process.env.E2E_API_URL ?? `http://127.0.0.1:${API_PORT}`;
/** The API's default roles (ASA_GOLF_OIDC_DEFAULT_ROLE): the local API gets them, and the tests expect them. Against a
 * deployment, set E2E_DEFAULT_ROLES to the deployment's value (production: member,admin since 2026-12-24). */
export const DEFAULT_ROLES = process.env.E2E_DEFAULT_ROLES ?? "member";
const database = process.env.E2E_DATABASE_URL ?? `sqlite:///${path.resolve(process.cwd(), "../.e2e/asa.db")}`;

/** Clerk's Frontend API (the token issuer) is encoded in the publishable key: pk_test_<base64("<host>$")>. */
function clerkIssuer(): string {
  const key = process.env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY ?? "";
  const host = Buffer.from(key.replace(/^pk_(test|live)_/, ""), "base64").toString("utf8").replace(/\$$/, "");
  return host ? `https://${host}` : "";
}

export default defineConfig({
  testDir: "./e2e-auth",
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never", outputFolder: "playwright-report-auth" }]] : "list",
  globalSetup: "./e2e-auth/global-setup.ts",
  timeout: 60_000,
  expect: { timeout: 10_000 },
  use: { baseURL: deployed ?? `http://localhost:${WEB_PORT}`, trace: "retain-on-failure" },
  projects: [{ name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } }],
  webServer: deployed ? [] : [
    {
      command: `uv run python -m asa_golf.api --port ${API_PORT}`,
      cwd: "..",
      url: `${AUTH_API_URL}/api/v1/livez`,
      env: {
        ASA_GOLF_API_DATABASE_URL: database,
        ASA_GOLF_AUTH_MODE: "oidc",
        ASA_GOLF_OIDC_ISSUER: clerkIssuer(),
        ASA_GOLF_OIDC_AUDIENCE: "asa-golf-api",
        ASA_GOLF_OIDC_JWKS_URL: `${clerkIssuer()}/.well-known/jwks.json`,
        ASA_GOLF_OIDC_DEFAULT_ROLE: DEFAULT_ROLES,
      },
      reuseExistingServer: !process.env.CI,
      timeout: 120_000,
    },
    {
      command: `${process.env.E2E_SKIP_BUILD ? "" : "npm run build && "}npm run start -- --port ${WEB_PORT} --hostname localhost`,
      url: `http://localhost:${WEB_PORT}/sign-in`,
      env: { ASA_GOLF_API_URL: AUTH_API_URL, ASA_GOLF_DASHBOARD_AUTH: "clerk" },
      reuseExistingServer: !process.env.CI,
      timeout: 300_000,
    },
  ],
});

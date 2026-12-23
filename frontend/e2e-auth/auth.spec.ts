import { clerk, setupClerkTestingToken } from "@clerk/testing/playwright";
import { expect, type Page, test } from "@playwright/test";

import { AUTH_API_URL } from "../playwright.auth.config";

/**
 * Test identities in the Clerk development instance. "+clerk_test" addresses never receive email. The coach has
 * public metadata {"roles": ["coach"]}; the other account has no role.
 */
const COACH = process.env.E2E_COACH_EMAIL ?? "asa-golf-coach+clerk_test@example.com";
const NO_ROLE = process.env.E2E_NO_ROLE_EMAIL ?? "asa-golf-norole+clerk_test@example.com";

async function signIn(page: Page, emailAddress: string) {
  await setupClerkTestingToken({ page });
  await page.goto("/sign-in");
  await clerk.signIn({ page, emailAddress });
}

test("a signed-out visitor is sent to sign-in and sees no data", async ({ page }) => {
  // A real browser, without the testing token's request interception: on a deployed development instance Clerk
  // first redirects through its handshake, then to the sign-in page.
  for (const path of ["/", "/players", "/tournaments", "/historical"]) {
    await page.goto(path);
    await expect(page).toHaveURL(/\/sign-in/);
  }
  await expect(page.getByText("A new account sees no data")).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Main" })).toHaveCount(0);
});

test("anyone can open the sign-up form; the new account starts without access", async ({ page }) => {
  await page.goto("/sign-up");
  await expect(page.getByLabel(/email address/i)).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText("A new account sees no data")).toBeVisible();
  // A fresh account has no role: "an account without a role sees no golf data" below checks what it then sees.
});

test("robots.txt is readable without signing in, and turns crawlers away", async ({ request }) => {
  const robots = await request.get("/robots.txt");
  expect(robots.status()).toBe(200);
  expect(await robots.text()).toContain("Disallow: /");
  expect(robots.headers()["x-robots-tag"]).toBe("noindex, nofollow");
});

test("the API answers nothing without a token, except its probes", async ({ request }) => {
  for (const path of ["/seasons", "/team/timeline", "/players", "/historical/events", "/me"]) {
    const response = await request.get(`${AUTH_API_URL}/api/v1${path}`);
    expect(response.status(), path).toBe(401);
    expect((await response.json()).error.code).toBe("not_authenticated");
  }
  const forged = await request.get(`${AUTH_API_URL}/api/v1/seasons`, { headers: { authorization: "Bearer not-a-token" } });
  expect(forged.status()).toBe(401);
  expect((await request.get(`${AUTH_API_URL}/api/v1/livez`)).status()).toBe(200);
});

test("a coach signs in, reads the team's results, and signs out", async ({ page }) => {
  await signIn(page, COACH);
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1, name: "Team overview" })).toBeVisible();
  await expect(page.getByTestId("viewer-status")).toContainText("coach");
  await expect(page.getByRole("complementary").getByTestId("account-button")).toContainText("Test Coach");

  const nav = page.getByRole("navigation", { name: "Main" });
  await nav.getByRole("link", { name: "Tournaments" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Tournaments" })).toBeVisible();
  await page.getByRole("link", { name: /Big West/ }).first().click();
  await expect(page.getByText("UC Davis players")).toBeVisible();

  await nav.getByRole("link", { name: "Players" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Players" })).toBeVisible();

  await clerk.signOut({ page });
  await page.goto("/");
  await expect(page).toHaveURL(/\/sign-in/);
});

test("an account without a role sees no golf data", async ({ page }) => {
  await signIn(page, NO_ROLE);
  await page.goto("/");
  await expect(page.getByRole("alert").filter({ hasText: "No access" })).toContainText("coach or analyst role");
  await expect(page.getByTestId("viewer-status")).toContainText("No access to golf data");
  await expect(page.getByRole("navigation", { name: "Main" }).first().getByRole("link")).toHaveCount(0);
  await expect(page.getByText("Team results over time")).toHaveCount(0);
});

test("no API token, secret or internal address reaches the browser", async ({ page, baseURL }) => {
  const bodies: string[] = [];
  page.on("response", async (response) => {
    if (!response.url().startsWith(baseURL ?? "")) return;
    const type = response.headers()["content-type"] ?? "";
    if (/text|javascript|json|x-component/.test(type)) bodies.push(await response.text().catch(() => ""));
  });
  await signIn(page, COACH);
  for (const path of ["/", "/tournaments", "/players", "/historical"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  }
  const all = bodies.join("\n");
  expect(all).not.toMatch(/sk_(test|live)_[A-Za-z0-9]{10,}/);
  expect(all).not.toMatch(/postgres(ql)?(\+psycopg)?:\/\//);
  expect(all).not.toContain(new URL(AUTH_API_URL).host);
  // The API's tokens (audience asa-golf-api) stay on the dashboard's server.
  for (const jwt of all.match(/eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+/g) ?? []) {
    const payload = JSON.parse(Buffer.from(jwt.split(".")[1], "base64url").toString("utf8"));
    expect(payload.aud).not.toBe("asa-golf-api");
  }
});

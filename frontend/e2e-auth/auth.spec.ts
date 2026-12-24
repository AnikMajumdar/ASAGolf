import { clerk, setupClerkTestingToken } from "@clerk/testing/playwright";
import { type APIRequestContext, expect, type Page, test } from "@playwright/test";

import { AUTH_API_URL, DEFAULT_ROLES } from "../playwright.auth.config";
import { createUser, deleteUser, findUser, strongPassword, uniqueEmail } from "./clerk-backend";

/**
 * Sign-in, registration and access with real Clerk (a development instance) and the API in oidc mode with its default
 * roles (E2E_DEFAULT_ROLES: "member", or "member,admin" while everyone is an administrator). Fixed test identities:
 * the coach has public metadata {"roles": ["coach"]}; the other account has no role in Clerk, so it reads the data as
 * every new account does. Temporary accounts are created and deleted here (`clerk-backend.ts`). "+clerk_test"
 * addresses never receive email and accept the code 424242.
 */
const COACH = process.env.E2E_COACH_EMAIL ?? "asa-golf-coach+clerk_test@example.com";
const NO_ROLE = process.env.E2E_NO_ROLE_EMAIL ?? "asa-golf-norole+clerk_test@example.com";
const TEST_CODE = "424242";
const OPEN_ACCESS_TEXT = "Anyone can create an account";
/** What every signed-in account is given by the API, sorted as /me reports it, and the role the account panel then
 * shows (the most specific one: admin when everyone is an administrator). */
const DEFAULTS = DEFAULT_ROLES.split(",").map((role) => role.trim().toLowerCase()).filter(Boolean).sort();
const EVERYONE_ADMIN = DEFAULTS.includes("admin");
const SHOWN_ROLE = EVERYONE_ADMIN ? "admin" : "member";

async function signIn(page: Page, emailAddress: string) {
  await setupClerkTestingToken({ page });
  await page.goto("/sign-in");
  await clerk.signIn({ page, emailAddress });
}

/** A token from the asa-golf-api template, as any signed-in user can mint one in her own browser. */
async function browserToken(page: Page): Promise<string> {
  type ClerkWindow = { Clerk?: { session?: { getToken(o: object): Promise<string> } | null } };
  await page.waitForFunction(() => Boolean((window as unknown as ClerkWindow).Clerk?.session));
  return page.evaluate(async () => {
    const session = (window as unknown as ClerkWindow).Clerk!.session!;
    return session.getToken({ template: "asa-golf-api", skipCache: true });
  });
}

async function api(request: APIRequestContext, path: string, token: string) {
  return request.get(`${AUTH_API_URL}/api/v1${path}`, { headers: { authorization: `Bearer ${token}` } });
}

/** Clicks what makes Clerk send a one-time code, waits until Clerk has sent it, then enters the test code. Entering
 * it earlier is refused ("You need to send a verification code before attempting to verify"). */
async function requestAndEnterTestCode(page: Page, sendCode: () => Promise<void>) {
  const sent = page.waitForResponse((r) => /\/prepare_(first_factor|verification)/.test(r.url()) && r.ok(), { timeout: 30_000 });
  await sendCode();
  await sent;
  await page.getByRole("textbox", { name: /verification code/i }).pressSequentially(TEST_CODE);
}

async function expectTeamOverview(page: Page) {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1, name: "Team overview" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Main" }).first().getByRole("link")).toHaveCount(4);
}

test("a signed-out visitor is sent to sign-in and sees no data", async ({ page }) => {
  // A real browser, without the testing token's request interception: on a deployed development instance Clerk
  // first redirects through its handshake, then to the sign-in page.
  for (const path of ["/", "/players", "/tournaments", "/historical"]) {
    await page.goto(path);
    await expect(page).toHaveURL(/\/sign-in/);
  }
  await expect(page.getByText(OPEN_ACCESS_TEXT)).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Main" })).toHaveCount(0);
});

test("anyone can open the sign-up form, without an invitation", async ({ page }) => {
  await page.goto("/sign-up");
  await expect(page.getByLabel(/email address/i)).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText(OPEN_ACCESS_TEXT)).toBeVisible();
});

test("robots.txt is readable without signing in, and turns crawlers away", async ({ request }) => {
  const robots = await request.get("/robots.txt");
  expect(robots.status()).toBe(200);
  expect(await robots.text()).toContain("Disallow: /");
  expect(robots.headers()["x-robots-tag"]).toBe("noindex, nofollow");
});

test("the API answers nothing without a valid token, except its probes", async ({ request }) => {
  for (const path of ["/seasons", "/team/timeline", "/players", "/historical/events", "/me", "/admin/runtime"]) {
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
  await expectTeamOverview(page);
  await expect(page.getByTestId("viewer-status")).toContainText("coach");
  await expect(page.getByRole("complementary").getByTestId("account-button")).toContainText("Test Coach");

  // Each page render asks Clerk for a fresh API token, so allow for a slow answer from Clerk.
  const nav = page.getByRole("navigation", { name: "Main" });
  await nav.getByRole("link", { name: "Tournaments" }).click();
  await page.waitForURL(/\/tournaments$/);
  await expect(page.getByRole("heading", { level: 1, name: "Tournaments" })).toBeVisible({ timeout: 20_000 });
  await page.getByRole("link", { name: /Big West/ }).first().click();
  await expect(page.getByText("UC Davis players")).toBeVisible();

  await nav.getByRole("link", { name: "Players" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Players" })).toBeVisible();

  await clerk.signOut({ page });
  await page.goto("/");
  await expect(page).toHaveURL(/\/sign-in/);
});

test("an account with no role in Clerk reads the golf data with the default roles", async ({ page }) => {
  await signIn(page, NO_ROLE);
  await expectTeamOverview(page);
  await expect(page.getByTestId("viewer-status")).toContainText(SHOWN_ROLE);
  await page.goto("/historical");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.getByRole("table").first()).toBeVisible();
  await expect(page.getByText("No access")).toHaveCount(0);
});

test.describe.serial("a new club member", () => {
  const email = uniqueEmail("member", true);
  const password = strongPassword();
  const newPassword = strongPassword();

  test.afterAll(async () => {
    const user = await findUser(email);
    if (user) await deleteUser(user.id);
  });

  test("registers without an invitation and reads the golf data at once", async ({ page }) => {
    await setupClerkTestingToken({ page });
    await page.goto("/sign-up");
    await page.getByLabel(/email address/i).fill(email);
    await page.getByLabel(/^password/i).fill(password);
    await requestAndEnterTestCode(page, () => page.getByRole("button", { name: "Continue", exact: true }).click());
    await page.waitForURL((url) => !url.pathname.startsWith("/sign-up"), { timeout: 30_000 });
    await expectTeamOverview(page);
    await expect(page.getByTestId("viewer-status")).toContainText(SHOWN_ROLE);

    const user = await findUser(email);
    expect(user?.public_metadata.roles).toBeUndefined();  // the API, not Clerk, gives the default role
  });

  test("stays signed in across reloads and new tabs", async ({ page, context }) => {
    await signIn(page, email);
    await expectTeamOverview(page);
    await page.reload();
    await expect(page.getByTestId("viewer-status")).toContainText(SHOWN_ROLE);
    const second = await context.newPage();
    await second.goto("/players");
    await expect(second.getByRole("heading", { level: 1, name: "Players" })).toBeVisible();
  });

  test("is refused with a wrong password, and the form says so", async ({ page }) => {
    await setupClerkTestingToken({ page });
    await page.goto("/sign-in");
    await page.getByLabel(/email address/i).fill(email);
    await page.getByRole("button", { name: "Continue", exact: true }).click();
    await page.getByLabel(/^password/i).fill(`${password}-wrong`);
    await page.getByRole("button", { name: "Continue", exact: true }).click();
    await expect(page.getByTestId("form-feedback-error").filter({ hasText: /password is incorrect/i })).toBeVisible();
    await page.goto("/");
    await expect(page).toHaveURL(/\/sign-in/);
  });

  test("resets a forgotten password by email code and signs in with the new one", async ({ page }) => {
    await setupClerkTestingToken({ page });
    await page.goto("/sign-in");
    await page.getByLabel(/email address/i).fill(email);
    await page.getByRole("button", { name: "Continue", exact: true }).click();
    await page.getByRole("link", { name: /forgot password/i }).click();
    await requestAndEnterTestCode(page, () => page.getByRole("button", { name: /reset your password/i }).click());
    await page.getByLabel(/^new password/i).fill(newPassword);
    await page.getByLabel(/^confirm password/i).fill(newPassword);
    await page.getByRole("button", { name: /reset password/i }).click();
    await page.waitForURL((url) => !url.pathname.startsWith("/sign-in"), { timeout: 30_000 });
    await expectTeamOverview(page);

    await clerk.signOut({ page });
    await setupClerkTestingToken({ page });
    await page.goto("/sign-in");
    await clerk.signIn({ page, signInParams: { strategy: "password", identifier: email, password: newPassword } });
    await expectTeamOverview(page);
  });

  test("cannot give herself a role beyond the defaults", async ({ page, request }) => {
    await signIn(page, email);
    await expectTeamOverview(page);
    await page.waitForFunction(() => Boolean((window as unknown as { Clerk?: { user?: object | null } }).Clerk?.user));
    await page.evaluate(async () => {
      type User = { update(p: object): Promise<unknown>; reload(): Promise<unknown> };
      const user = (window as unknown as { Clerk: { user: User } }).Clerk.user;
      await user.update({ publicMetadata: { roles: ["admin", "coach"] } }).catch(() => undefined);  // not writable by users
      await user.update({ unsafeMetadata: { roles: ["admin", "coach"] } });  // writable, but never read for roles
      await user.reload();
    });
    expect((await findUser(email))?.public_metadata.roles).toBeUndefined();

    const token = await browserToken(page);
    const me = await (await api(request, "/me", token)).json();
    expect(me.roles).toEqual(DEFAULTS);  // nothing she wrote herself (no coach; admin only if everyone has it)
    expect((await api(request, "/seasons", token)).status()).toBe(200);
    const adminStatus = EVERYONE_ADMIN ? 200 : 403;
    expect((await api(request, "/admin/runtime", token)).status()).toBe(adminStatus);
    // Headers never add a role (query parameters neither: tests/test_api_access.py; an unknown one is refused with 422).
    const withHeader = await request.get(`${AUTH_API_URL}/api/v1/admin/runtime`, {
      headers: { authorization: `Bearer ${token}`, "x-roles": "admin", "x-role": "coach" },
    });
    expect(withHeader.status()).toBe(adminStatus);
  });

  test("is refused once her API token expires", async ({ page, request }) => {
    test.setTimeout(180_000);
    await signIn(page, email);
    const token = await browserToken(page);
    expect((await api(request, "/me", token)).status()).toBe(200);
    // The template's tokens live 60 seconds and the API allows 30 seconds of clock skew.
    await page.waitForTimeout(95_000);
    const expired = await api(request, "/me", token);
    expect(expired.status()).toBe(401);
    expect((await expired.json()).error.code).toBe("invalid_token");
  });
});

test("an administrator keeps administrative access and reads the golf data", async ({ page, request }) => {
  // No real account is changed: a temporary account gets the admin role, is checked, and is deleted. Its address is
  // not a "+clerk_test" one, so the test code cannot sign in to it.
  const email = uniqueEmail("admin", false);
  const id = await createUser(email, { roles: ["admin"] });
  try {
    await signIn(page, email);
    await expectTeamOverview(page);
    await expect(page.getByTestId("viewer-status")).toContainText("admin");
    const token = await browserToken(page);
    expect((await (await api(request, "/me", token)).json()).roles).toEqual(["admin", "member"]);
    expect((await api(request, "/admin/runtime", token)).status()).toBe(200);
  } finally {
    await deleteUser(id);
  }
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

import { expect, test } from "@playwright/test";

import { API_URL } from "../playwright.config";

test("the main navigation reaches every section and marks the current one", async ({ page }) => {
  await page.goto("/");
  const nav = page.getByRole("navigation", { name: "Main" });
  for (const [label, heading] of [["Players", "Players"], ["Tournaments", "Tournaments"], ["Historical", "Historical results"], ["Overview", "Team overview"]]) {
    await nav.getByRole("link", { name: label }).click();
    await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
    await expect(nav.getByRole("link", { name: label })).toContainText("(current section)");
  }
});

test("an unknown record shows a not-found page, not an error", async ({ page }) => {
  for (const path of ["/players/99999", "/tournaments/999999", "/historical/2019-01-01-no-such-event"]) {
    await page.goto(path);
    await expect(page.getByText("There is nothing at this address.")).toBeVisible();
  }
});

test("the sidebar says who the API takes the viewer to be", async ({ page, request }) => {
  const me = await (await request.get(`${API_URL}/api/v1/me`)).json();
  expect(me).toMatchObject({ id: "local-development", auth_method: "local", roles: ["admin", "analyst"] });
  await page.goto("/");
  const account = page.getByTestId("viewer-status");
  await expect(account).toContainText("Local development");
  await expect(account).toContainText("This machine only");
});

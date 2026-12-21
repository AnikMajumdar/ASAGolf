import { expect, test } from "@playwright/test";

const PAGES = ["/", "/players", "/players/4", "/tournaments", "/tournaments/232994", "/historical", "/historical/2022-02-28-gunrock-invitational"];

test("no page scrolls sideways, and the navigation stays reachable @responsive", async ({ page }) => {
  for (const path of PAGES) {
    await page.goto(path);
    await expect(page.locator("main h1")).toBeVisible();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow, `${path} overflows by ${overflow}px`).toBeLessThanOrEqual(1);
    await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
  }
});

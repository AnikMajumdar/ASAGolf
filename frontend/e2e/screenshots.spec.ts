import { test } from "@playwright/test";

/** Screenshots for the docs and pull requests: `SCREENSHOTS=1 npx playwright test screenshots`. */
const SHOTS: Array<[string, string]> = [
  ["overview", "/"], ["players", "/players"], ["player", "/players/4"], ["tournaments", "/tournaments"],
  ["tournament", "/tournaments/232994"], ["historical", "/historical"], ["historical-event", "/historical/2022-02-28-gunrock-invitational"],
];

test.describe("screenshots @responsive", () => {
  test.skip(!process.env.SCREENSHOTS, "set SCREENSHOTS=1 to capture");
  for (const [name, path] of SHOTS) {
    test(name, async ({ page }, info) => {
      if (info.project.name !== "desktop" && name !== "overview" && name !== "tournament") test.skip();
      await page.goto(path);
      await page.locator("main h1").waitFor();
      await page.waitForTimeout(800);
      await page.screenshot({ path: `../docs/screenshots/${name}-${info.project.name}.png`, fullPage: true, scale: "css" });
    });
  }
});

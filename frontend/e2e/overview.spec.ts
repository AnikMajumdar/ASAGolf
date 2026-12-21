import { expect, test } from "@playwright/test";

import { apiData } from "./helpers";

type Timeline = { events: Array<{ name: string; dataset: string }>; overall: { n_events: number; best_finish: string | null; wins: number } };

test("the key figures are the API's figures", async ({ page, request }) => {
  const timeline = await apiData<Timeline>(request, "/team/timeline?limit=500");
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1, name: "Team overview" })).toBeVisible();
  await expect(page.getByRole("group", { name: "Events" })).toContainText(String(timeline.overall.n_events));
  await expect(page.getByRole("group", { name: "Best finish" })).toContainText(timeline.overall.best_finish ?? "—");
  await expect(page.getByRole("figure", { name: "UC Davis team results over time" })).toBeVisible();
});

test("the season filter narrows the figures and lives in the URL", async ({ page, request }) => {
  const season = await apiData<Timeline>(request, "/team/timeline?season=2024-25");
  await page.goto("/");
  await page.getByRole("navigation", { name: "Season filter" }).getByRole("link", { name: "2024-25" }).click();
  await expect(page).toHaveURL(/season=2024-25/);
  await expect(page.getByRole("group", { name: "Events" })).toContainText(String(season.overall.n_events));
  // Two events cannot give an interval: the dashboard says so instead of drawing one.
  await expect(page.getByRole("group", { name: "Avg finish percentile" })).toContainText("Limited sample");
  await expect(page.getByRole("group", { name: "Avg finish percentile" })).not.toContainText("CI");
});

test("seasons without data are shown as missing, not as zero", async ({ page, request }) => {
  const status = await apiData<{ coverage: { missing_seasons: string[] } }>(request, "/dataset");
  await page.goto("/");
  for (const label of status.coverage.missing_seasons) await expect(page.getByText(label, { exact: true }).first()).toBeVisible();
  await expect(page.getByText("Shown as missing, not as zero.").first()).toBeVisible();
  await page.goto("/?season=2023-24");
  await expect(page.getByRole("status")).toHaveCount(1); // one clear empty state, not a page of empty panels
  await expect(page.getByRole("status")).toContainText("No tournament data for 2023-24");
});

test("the switch between chart metrics works", async ({ page }) => {
  await page.goto("/");
  const metric = page.getByRole("radiogroup", { name: "Metric" });
  await metric.getByRole("radio", { name: "Strokes vs field" }).click();
  await expect(metric.getByRole("radio", { name: "Strokes vs field" })).toHaveAttribute("aria-checked", "true");
  await expect(page.getByText("Below zero is better.")).toBeVisible();
});

import { expect, test } from "@playwright/test";

import { apiData } from "./helpers";

test("every event of both datasets is listed newest first, and the data filter works", async ({ page, request }) => {
  const timeline = await apiData<{ events: Array<{ name: string }> }>(request, "/team/timeline?order=desc&limit=500");
  await page.goto("/tournaments");
  const rows = page.locator("tbody tr");
  await expect(rows).toHaveCount(timeline.events.length);
  await expect(rows.first()).toContainText(timeline.events[0].name);
  await page.getByRole("navigation", { name: "Data filter" }).getByRole("link", { name: "Round totals" }).click();
  await expect(page).toHaveURL(/data=round_totals/);
  const totals = await apiData<{ events: unknown[] }>(request, "/team/timeline?dataset=round_totals&limit=500");
  await expect(rows).toHaveCount(totals.events.length);
});

test("a hole-by-hole tournament shows the field at team level and its documented yardage note", async ({ page, request }) => {
  const cards = await apiData<Array<{ player_id: number }>>(request, "/tournaments/232994/scorecards");
  await page.goto("/tournaments/232994");
  await expect(page.getByRole("note")).toContainText("6,013");
  await expect(page.getByText("5,993 yards")).toBeVisible(); // the stored value is shown unchanged
  await expect(page.getByRole("row", { name: /UC Davis/ }).first()).toBeVisible();
  const players = page.getByRole("table").last().locator("tbody tr");
  await expect(players).toHaveCount(new Set(cards.map((c) => c.player_id)).size);
});

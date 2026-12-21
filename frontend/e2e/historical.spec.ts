import { expect, test } from "@playwright/test";

import { apiData, HELD } from "./helpers";

test("Gunrock 2022 keeps Sacramento State's printed total and shows that its rounds add up to 865", async ({ page }) => {
  await page.goto("/historical/2022-02-28-gunrock-invitational");
  await expect(page.getByRole("note")).toContainText("printed total 866");
  await expect(page.getByRole("note")).toContainText("865");
  const row = page.getByRole("row", { name: /Sacramento State/ });
  await expect(row).toContainText("866");
  await expect(row).toContainText("Rounds sum 865");
});

test("held identities appear only as held entries, never as players", async ({ page }) => {
  await page.goto("/historical/2021-09-19-badger-invitational");
  const held = page.locator("section", { has: page.getByRole("heading", { name: "Results with identity held" }) });
  await expect(held.getByText("Identity held", { exact: true })).toHaveCount(2);
  const players = page.locator("section", { has: page.getByRole("heading", { name: "UC Davis players" }) });
  await expect(players.locator("tbody tr")).not.toHaveCount(0);
  for (const name of HELD) await expect(players).not.toContainText(name);
  for (const path of ["/players", "/historical", "/"]) {
    await page.goto(path);
    for (const name of HELD) await expect(page.locator("main")).not.toContainText(name);
  }
});

test("the historical summary per player is the API's", async ({ page, request }) => {
  const players = await apiData<Array<{ player_id: number; name: string; summary: { n_events: number; n_rounds: number } }>>(request, "/historical/players");
  const danner = players.find((p) => p.name === "Naomi Danner");
  expect(danner).toBeDefined();
  await page.goto(`/players/${danner!.player_id}`);
  await expect(page.getByRole("heading", { level: 1, name: "Naomi Danner" })).toBeVisible();
  await expect(page.getByRole("group", { name: "Events" })).toContainText(String(danner!.summary.n_events));
  await expect(page.getByRole("group", { name: "Events" })).toContainText(`${danner!.summary.n_rounds} recorded rounds`);
});

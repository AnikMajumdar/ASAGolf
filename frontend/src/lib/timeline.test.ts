import { describe, expect, it } from "vitest";

import type { Schemas } from "./api";
import { eventHref, timelinePoints } from "./timeline";

const event = (id: string, season: string, date: string, dataset: "hole_level" | "round_totals" = "round_totals") =>
  ({ event_id: id, season, start_date: date, end_date: date, name: id, dataset, finish_label: "2", field_size: 9,
     finish_percentile: 0.875, average_strokes_vs_field: -2 }) as unknown as Schemas["TimelineEvent"];

const coverage = {
  first_season_with_data: "2021-22", latest_season_with_data: "2024-25", current_season: "2025-26", missing_seasons: ["2022-23", "2023-24", "2025-26"],
  seasons: ["2021-22", "2022-23", "2023-24", "2024-25", "2025-26"].map((label) => ({ label, in_database: true,
    data_granularity: label === "2021-22" ? "round_totals" : label === "2024-25" ? "hole_level" : "none" })),
} as Schemas["Coverage"];

describe("timeline points", () => {
  it("orders events by date and inserts a gap for every season without data", () => {
    const points = timelinePoints([event("b", "2024-25", "2025-04-13", "hole_level"), event("a", "2021-22", "2021-09-19")], coverage);
    expect(points.map((p) => p.key)).toEqual(["a", "gap-2022-23", "b", "gap-2025-26"]);
    const gap = points[1];
    expect([gap.name, gap.percentile, gap.vsField]).toEqual([null, null, null]); // a gap is never a zero
    expect([gap.season, gap.tick, points[3].tick]).toEqual(["2022-23 to 2023-24", "22–24", "25–26"]); // consecutive seasons share one gap
  });

  it("links each event to its own dataset's page", () => {
    expect(eventHref({ dataset: "hole_level", event_id: "234273" })).toBe("/tournaments/234273");
    expect(eventHref({ dataset: "round_totals", event_id: "2022-02-28-gunrock-invitational" })).toBe("/historical/2022-02-28-gunrock-invitational");
  });
});

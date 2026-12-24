import { describe, expect, it } from "vitest";

import { dateRange, fixed, percent, reviewDecisions, shortSeason, signed, toPar, tone } from "./format";

describe("format", () => {
  it("writes scores to par the way golf does", () => {
    expect([toPar(0), toPar(3), toPar(-2), toPar(null)]).toEqual(["E", "+3", "−2", "—"]);
  });

  it("signs differences and never invents a value", () => {
    expect([signed(-2.29), signed(1.04), signed(0.01), signed(undefined), signed(Number.NaN)]).toEqual(["−2.3", "+1.0", "0.0", "—", "—"]);
    expect([fixed(72.456), fixed(null)]).toEqual(["72.5", "—"]);
    expect([percent(0.625), percent(null)]).toEqual(["63%", "—"]);
  });

  it("formats date ranges without time-zone drift", () => {
    expect(dateRange("2025-03-24", "2025-03-26")).toBe("Mar 24–26, 2025");
    expect(dateRange("2022-02-28", "2022-03-01")).toBe("Feb 28 – Mar 1, 2022");
    expect(dateRange("2023-02-27", "2023-02-27")).toBe("Feb 27, 2023");
  });

  it("colours lower-is-better values", () => {
    expect([tone(-1.2), tone(3), tone(0.01), tone(null)]).toEqual(["better", "worse", "neutral", "neutral"]);
    expect(shortSeason("2021-22")).toBe("21–22");
  });

  it("shows review decisions without their internal codes, and keeps text it cannot read", () => {
    const note = "rounds_sum_mismatch: keep_as_printed (project manager, 2026-12-18). Printed total 866; rounds add up to 865. | "
      + "fewer_rounds_than_scheduled_days: accept (project manager, 2026-12-18). Weather shortened it to one round.";
    expect(reviewDecisions(note)).toEqual([
      { text: "Printed total 866; rounds add up to 865.", decidedOn: "2026-12-18" },
      { text: "Weather shortened it to one round.", decidedOn: "2026-12-18" },
    ]);
    expect(reviewDecisions("A note in another form.")).toEqual([{ text: "A note in another form.", decidedOn: null }]);
  });
});

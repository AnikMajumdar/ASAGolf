import { describe, expect, it } from "vitest";

import { ApiError } from "./api";
import { attempt, seasonParam } from "./load";

describe("page loading", () => {
  it("accepts only well-formed season labels from the URL", () => {
    expect([seasonParam("2024-25"), seasonParam(["2021-22", "x"]), seasonParam("2025"), seasonParam("'; drop"), seasonParam(undefined)])
      .toEqual(["2024-25", "2021-22", undefined, undefined, undefined]);
  });

  it("turns API failures into values a page can render, and rethrows anything else", async () => {
    expect(await attempt(async () => 5)).toEqual({ ok: true, data: 5 });
    expect(await attempt(async () => { throw new ApiError(503, "database_unavailable", "down"); }))
      .toEqual({ ok: false, error: { status: 503, code: "database_unavailable", message: "down" } });
    await expect(attempt(async () => { throw new RangeError("bug"); })).rejects.toThrow("bug");
  });
});

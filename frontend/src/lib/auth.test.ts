import { describe, expect, it } from "vitest";

import { accessToken, dashboardAuth } from "./auth";

describe("dashboard authentication", () => {
  it("reads the mode strictly, defaulting to none", () => {
    expect(dashboardAuth(undefined)).toBe("none");
    expect(dashboardAuth(" Clerk ")).toBe("clerk");
    expect(() => dashboardAuth("password")).toThrow("ASA_GOLF_DASHBOARD_AUTH");
  });

  it("sends no token in none mode, and fails closed while Clerk is not wired", async () => {
    await expect(accessToken("none")).resolves.toBeUndefined();
    await expect(accessToken("clerk")).rejects.toMatchObject({ name: "ApiError", status: 401, code: "sign_in_not_configured" });
  });
});

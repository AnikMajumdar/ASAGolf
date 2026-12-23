import { afterEach, describe, expect, it, vi } from "vitest";

import { accessToken } from "./auth";
import { clerkEnabled, clerkKeysPresent, dashboardAuth } from "./auth-mode";

const KEYS = { NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY: "pk_test_x", CLERK_SECRET_KEY: "sk_test_x" };

afterEach(() => vi.unstubAllEnvs());

describe("dashboard authentication mode", () => {
  it("reads the mode strictly, defaulting to none", () => {
    expect(dashboardAuth(undefined)).toBe("none");
    expect(dashboardAuth(" Clerk ")).toBe("clerk");
    expect(() => dashboardAuth("password")).toThrow("ASA_GOLF_DASHBOARD_AUTH");
  });

  it("turns Clerk on only in clerk mode with both keys", () => {
    expect(clerkKeysPresent(KEYS)).toBe(true);
    expect(clerkKeysPresent({ NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY: "pk_test_x", CLERK_SECRET_KEY: " " })).toBe(false);
    expect(clerkEnabled({ ...KEYS, ASA_GOLF_DASHBOARD_AUTH: "clerk" })).toBe(true);
    expect(clerkEnabled({ ...KEYS, ASA_GOLF_DASHBOARD_AUTH: "none" })).toBe(false);
    expect(clerkEnabled({ ASA_GOLF_DASHBOARD_AUTH: "clerk" })).toBe(false);
  });
});

describe("the token seam", () => {
  it("sends no token in none mode and never asks Clerk", async () => {
    const fetchToken = vi.fn();
    await expect(accessToken("none", fetchToken)).resolves.toBeUndefined();
    expect(fetchToken).not.toHaveBeenCalled();
  });

  it("fails closed in clerk mode without keys, instead of starting Clerk", async () => {
    vi.stubEnv("NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY", "");
    vi.stubEnv("CLERK_SECRET_KEY", "");
    const fetchToken = vi.fn();
    await expect(accessToken("clerk", fetchToken)).rejects.toMatchObject({ name: "ApiError", status: 503, code: "sign_in_not_configured" });
    expect(fetchToken).not.toHaveBeenCalled();
  });

  it("returns the user's template token, and refuses to go on without one", async () => {
    vi.stubEnv("NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY", KEYS.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY);
    vi.stubEnv("CLERK_SECRET_KEY", KEYS.CLERK_SECRET_KEY);
    await expect(accessToken("clerk", async () => "jwt-123")).resolves.toBe("jwt-123");
    await expect(accessToken("clerk", async () => null)).rejects.toMatchObject({ status: 401, code: "not_signed_in" });
  });
});

import { describe, expect, it } from "vitest";

import { allowedSections, viewerSummary } from "./access";
import type { Schemas } from "./api";

const me = (over: Partial<Schemas["Me"]>): Schemas["Me"] =>
  ({ id: "user_1", auth_method: "oidc", roles: [], permissions: [], athlete_access: "disabled", player_id: null, ...over });

describe("access", () => {
  it("offers only the sections the permissions open", () => {
    expect(allowedSections(["read:operations", "read:players", "read:team"])).toEqual(["/", "/players", "/tournaments", "/historical"]);
    expect(allowedSections(["read:team"])).toEqual(["/", "/tournaments", "/historical"]);
    expect(allowedSections(["read:operations", "admin"])).toEqual([]);
    expect(allowedSections(["read:own_player"])).toEqual([]);
  });

  it("says who the viewer is and why nothing is available", () => {
    expect(viewerSummary(me({ auth_method: "local", roles: ["admin", "analyst"], permissions: ["read:team"] })))
      .toEqual({ title: "Local development", detail: "This machine only" });
    expect(viewerSummary(me({ roles: ["coach"], permissions: ["read:team", "read:players"] }))).toEqual({ title: "coach", detail: "Signed in" });
    expect(viewerSummary(me({ roles: ["member"], permissions: ["read:team", "read:players"] }))).toEqual({ title: "member", detail: "Signed in" });
    expect(viewerSummary(me({ roles: ["coach", "member"], permissions: ["read:team"] })).title).toBe("coach");
    expect(viewerSummary(me({ roles: ["admin", "member"], permissions: ["admin", "read:team"] })).title).toBe("admin");
    expect(viewerSummary(me({ roles: ["athlete"] })).detail).toBe("Athlete access is not enabled yet");
    expect(viewerSummary(me({ roles: ["athlete"], athlete_access: "enabled" })).detail).toBe("Not linked to a player record");
    expect(viewerSummary(me({ roles: ["admin"], permissions: ["read:operations", "admin"] })).detail).toBe("No access to golf data");
    expect(viewerSummary(me({})).title).toBe("No role");
  });
});

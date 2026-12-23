/**
 * What the shell offers a viewer, from the API's /me. The API enforces every permission on every route; this only
 * avoids offering links that would answer 403, and says why when nothing is available.
 */
import type { Schemas } from "./api";

export type Section = "/" | "/players" | "/tournaments" | "/historical";

const NEEDS: Record<Section, string> = {
  "/": "read:team",
  "/players": "read:players",
  "/tournaments": "read:team",
  "/historical": "read:team",
};

export function allowedSections(permissions: readonly string[]): Section[] {
  return (Object.keys(NEEDS) as Section[]).filter((section) => permissions.includes(NEEDS[section]));
}

export function viewerSummary(me: Schemas["Me"]): { title: string; detail: string } {
  const roles = me.roles.length ? me.roles.join(" · ") : "No role";
  if (me.auth_method === "local") return { title: "Local development", detail: "This machine only" };
  if (me.permissions.some((p) => p.startsWith("read:team") || p.startsWith("read:players"))) return { title: roles, detail: "Signed in" };
  if (me.roles.includes("athlete")) {
    return { title: roles, detail: me.athlete_access === "disabled" ? "Athlete access is not enabled yet" : "Not linked to a player record" };
  }
  return { title: roles, detail: "No access to golf data" };
}

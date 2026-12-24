/**
 * How the dashboard's server authenticates to the API. The API checks every request itself; this module only supplies
 * the signed-in user's access token. Read on the server only.
 *
 * ASA_GOLF_DASHBOARD_AUTH:
 * - "none" (default): no token. Only for the API's local mode, which answers this machine only.
 * - "clerk": the user's Clerk token from the `asa-golf-api` JWT template. Not wired yet, because the Clerk application
 *   does not exist; until it is (frontend/README.md, "Clerk"), this mode fails closed and every page asks for sign-in.
 */
import { ApiError } from "./api/errors";

export type DashboardAuth = "none" | "clerk";
export const CLERK_TEMPLATE = "asa-golf-api";

export function dashboardAuth(value: string | undefined = process.env.ASA_GOLF_DASHBOARD_AUTH): DashboardAuth {
  const mode = (value ?? "none").trim().toLowerCase() || "none";
  if (mode === "none" || mode === "clerk") return mode;
  throw new Error("ASA_GOLF_DASHBOARD_AUTH must be 'none' or 'clerk'");
}

/** The bearer token to send to the API, or undefined in "none" mode. */
export async function accessToken(mode: DashboardAuth = dashboardAuth()): Promise<string | undefined> {
  if (mode === "none") return undefined;
  // Once Clerk is set up: `const { getToken } = await auth(); return (await getToken({ template: CLERK_TEMPLATE })) ?? undefined;`
  // (auth from "@clerk/nextjs/server"). A missing token must stay an error, never a request without one.
  throw new ApiError(401, "sign_in_not_configured", "Sign-in is not set up yet: the dashboard's Clerk application does not exist.");
}

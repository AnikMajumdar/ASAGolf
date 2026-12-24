/**
 * The token seam: the one place that supplies the signed-in user's access token for the API. The API checks every
 * request itself; this module only obtains the token, on the server. The mode is in ./auth-mode.
 */
import { ApiError } from "./api/errors";
import { CLERK_TEMPLATE, clerkKeysPresent, dashboardAuth, type DashboardAuth } from "./auth-mode";

export { CLERK_TEMPLATE, dashboardAuth, type DashboardAuth } from "./auth-mode";

export type TokenFetcher = () => Promise<string | null | undefined>;

/** The user's token from the `asa-golf-api` JWT template (60 seconds; audience `asa-golf-api`; roles from public
 * metadata). Loaded lazily, so the "none" mode never loads Clerk. */
async function clerkTemplateToken(): Promise<string | null> {
  const { auth } = await import("@clerk/nextjs/server");
  const { getToken } = await auth();
  return getToken({ template: CLERK_TEMPLATE });
}

/**
 * The bearer token to send to the API, or undefined in "none" mode. In "clerk" mode a missing token is an error,
 * never a request without one: unconfigured keys answer 503 `sign_in_not_configured`, and no signed-in user 401.
 */
export async function accessToken(mode: DashboardAuth = dashboardAuth(),
                                  fetchToken: TokenFetcher = clerkTemplateToken): Promise<string | undefined> {
  if (mode === "none") return undefined;
  if (!clerkKeysPresent()) {
    throw new ApiError(503, "sign_in_not_configured", "Sign-in is not configured on this dashboard.");
  }
  const token = await fetchToken();
  if (!token) throw new ApiError(401, "not_signed_in", "Sign in to see this page.");
  return token;
}

/**
 * How the dashboard signs users in. Read on the server only; it holds no secrets and imports nothing from Clerk, so
 * error states and layouts can use it without loading the sign-in code.
 *
 * ASA_GOLF_DASHBOARD_AUTH:
 * - "none" (default): no sign-in and no token. Only for the API's local mode, which answers this machine only.
 * - "clerk": Clerk sign-in. Every page needs a signed-in user, and the dashboard's server sends the user's token from
 *   the `asa-golf-api` JWT template to the API. Needs NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY and CLERK_SECRET_KEY; without
 *   them the dashboard fails closed instead of starting Clerk's keyless mode.
 *
 * Set the same values when building and when running: layouts read the mode while they prerender.
 */
export type DashboardAuth = "none" | "clerk";

export const CLERK_TEMPLATE = "asa-golf-api";
export const SIGN_IN_PATH = "/sign-in";
export const SIGN_UP_PATH = "/sign-up";

type Env = Record<string, string | undefined>;

export function dashboardAuth(value: string | undefined = process.env.ASA_GOLF_DASHBOARD_AUTH): DashboardAuth {
  const mode = (value ?? "none").trim().toLowerCase() || "none";
  if (mode === "none" || mode === "clerk") return mode;
  throw new Error("ASA_GOLF_DASHBOARD_AUTH must be 'none' or 'clerk'");
}

/** Clerk can run only with both keys. Checked on every use, so a deployment without them asks no one to sign in. */
export function clerkKeysPresent(env: Env = process.env): boolean {
  return Boolean(env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY?.trim() && env.CLERK_SECRET_KEY?.trim());
}

/** Clerk sign-in is on and configured. */
export function clerkEnabled(env: Env = process.env): boolean {
  return dashboardAuth(env.ASA_GOLF_DASHBOARD_AUTH) === "clerk" && clerkKeysPresent(env);
}

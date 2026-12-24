import { randomBytes } from "node:crypto";

/**
 * Clerk's Backend API, used only by the sign-in tests to create and remove their temporary accounts (on the test
 * runner, never in the browser). It needs CLERK_SECRET_KEY, which the tests already need for Clerk's testing token.
 * Every temporary account's email address starts with E2E_PREFIX and ends with @example.com, so leftovers from an
 * interrupted run can be found and removed (`deleteLeftoverTestUsers`) without touching anyone else's account.
 */
const BACKEND_API = "https://api.clerk.com/v1";
export const E2E_PREFIX = "asa-golf-e2e-";

type ClerkUser = { id: string; email_addresses: { email_address: string }[]; public_metadata: Record<string, unknown> };

async function backend<T>(path: string, init: { method?: string; body?: unknown } = {}): Promise<T> {
  const key = process.env.CLERK_SECRET_KEY;
  if (!key) throw new Error("the sign-in tests need CLERK_SECRET_KEY (frontend/.env.local)");
  const response = await fetch(`${BACKEND_API}${path}`, {
    method: init.method ?? "GET",
    headers: { authorization: `Bearer ${key}`, "content-type": "application/json" },
    body: init.body === undefined ? undefined : JSON.stringify(init.body),
  });
  if (!response.ok) throw new Error(`Clerk Backend API ${init.method ?? "GET"} ${path.split("?")[0]} answered ${response.status}`);
  return (await response.json()) as T;
}

/** A fresh address. `testAddress` adds "+clerk_test": Clerk then sends no email and accepts the code 424242
 * (development instances only), which the sign-up and password-reset tests need. */
export function uniqueEmail(kind: string, testAddress: boolean): string {
  const id = `${Date.now().toString(36)}${randomBytes(4).toString("hex")}`;
  return `${E2E_PREFIX}${kind}-${id}${testAddress ? "+clerk_test" : ""}@example.com`;
}

/** 24 random characters: above the instance's 15-character minimum and never in a breach list. */
export function strongPassword(): string {
  return randomBytes(18).toString("base64url");
}

export async function createUser(email: string, publicMetadata: Record<string, unknown> = {}): Promise<string> {
  const user = await backend<ClerkUser>("/users", {
    method: "POST", body: { email_address: [email], password: strongPassword(), public_metadata: publicMetadata },
  });
  return user.id;
}

export async function findUser(email: string): Promise<ClerkUser | undefined> {
  const users = await backend<ClerkUser[]>(`/users?email_address=${encodeURIComponent(email)}`);
  return users[0];
}

export async function deleteUser(id: string): Promise<void> {
  await backend(`/users/${id}`, { method: "DELETE" });
}

export async function deleteLeftoverTestUsers(): Promise<number> {
  const users = await backend<ClerkUser[]>(`/users?limit=100&query=${encodeURIComponent(E2E_PREFIX)}`);
  const leftovers = users.filter((user) => user.email_addresses.length > 0 && user.email_addresses.every(
    ({ email_address: address }) => address.startsWith(E2E_PREFIX) && address.endsWith("@example.com")));
  for (const user of leftovers) await deleteUser(user.id);
  return leftovers.length;
}

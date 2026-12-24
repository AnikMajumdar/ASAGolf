import { clerkSetup } from "@clerk/testing/playwright";

import { deleteLeftoverTestUsers } from "./clerk-backend";

/** Fetches a Clerk testing token (needs CLERK_SECRET_KEY), so automated browsers pass Clerk's bot protection, and
 * removes temporary accounts that an interrupted earlier run left behind. */
export default async function globalSetup() {
  await clerkSetup();
  await deleteLeftoverTestUsers();
}

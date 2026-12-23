import { clerkSetup } from "@clerk/testing/playwright";

/** Fetches a Clerk testing token (needs CLERK_SECRET_KEY), so automated browsers pass Clerk's bot protection. */
export default async function globalSetup() {
  await clerkSetup();
}

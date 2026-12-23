/**
 * Runs before every page request. In "clerk" mode every page except sign-in and sign-up needs a signed-in user:
 * Clerk redirects anyone else to the sign-in page. In "none" mode (local development against the API's local mode)
 * it does nothing, and Clerk is never started. Roles are enforced by the API on every request, not here.
 */
import { clerkMiddleware, createRouteMatcher } from "@clerk/nextjs/server";
import { type NextFetchEvent, type NextMiddleware, type NextRequest, NextResponse } from "next/server";

import { clerkKeysPresent, dashboardAuth, SIGN_IN_PATH, SIGN_UP_PATH } from "@/lib/auth-mode";

// robots.txt stays readable to crawlers that are not signed in, so they can be told to stay away.
const isPublic = createRouteMatcher([`${SIGN_IN_PATH}(.*)`, `${SIGN_UP_PATH}(.*)`, "/robots.txt"]);

let clerk: NextMiddleware | undefined;

export default function proxy(request: NextRequest, event: NextFetchEvent) {
  if (dashboardAuth() !== "clerk") return NextResponse.next();
  // Without keys Clerk would fall back to keyless mode; the pages report the missing configuration instead.
  if (!clerkKeysPresent()) return NextResponse.next();
  clerk ??= clerkMiddleware(async (auth, req) => {
    if (!isPublic(req)) await auth.protect();
  }, { signInUrl: SIGN_IN_PATH, signUpUrl: SIGN_UP_PATH });
  return clerk(request, event);
}

export const config = {
  matcher: [
    // Every page, but not Next.js internals or static files.
    "/((?!_next|[^?]*\\.(?:html?|css|js(?!on)|jpe?g|webp|png|gif|svg|ttf|woff2?|ico|csv|docx?|xlsx?|zip|webmanifest)).*)",
  ],
};

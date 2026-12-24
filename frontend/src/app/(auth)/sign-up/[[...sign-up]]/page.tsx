import { SignUp } from "@clerk/nextjs";
import type { Metadata } from "next";
import { Suspense } from "react";

import { Skeleton } from "@/components/ui/states";
import { clerkEnabled } from "@/lib/auth-mode";
import { clerkAppearance } from "@/lib/clerk-appearance";

import { LocalModeNotice } from "../../local-mode";

export const metadata: Metadata = { title: "Create account" };

/** Anyone may create an account (Clerk sign-up is open; invitations link here too). The API gives every signed-in
 * account the standard "member" role, so a new account reads the golf data at once; roles beyond it (admin) are set
 * only in Clerk's dashboard or backend. */
export default function SignUpPage() {
  if (!clerkEnabled()) return <LocalModeNotice />;
  // Clerk's form reads the URL, so it streams in after the static shell.
  return <Suspense fallback={<Skeleton className="h-[420px] w-full max-w-[400px]" />}><SignUp appearance={clerkAppearance} /></Suspense>;
}

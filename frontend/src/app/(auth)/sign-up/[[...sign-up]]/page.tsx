import { SignUp } from "@clerk/nextjs";
import type { Metadata } from "next";
import { Suspense } from "react";

import { Skeleton } from "@/components/ui/states";
import { clerkEnabled } from "@/lib/auth-mode";
import { clerkAppearance } from "@/lib/clerk-appearance";

import { LocalModeNotice } from "../../local-mode";

export const metadata: Metadata = { title: "Create account" };

/** Anyone may create an account (Clerk sign-up is open; invitations link here too). A new account has no role, so
 * the API shows it no data until someone with Clerk access sets its role. */
export default function SignUpPage() {
  if (!clerkEnabled()) return <LocalModeNotice />;
  // Clerk's form reads the URL, so it streams in after the static shell.
  return <Suspense fallback={<Skeleton className="h-[420px] w-full max-w-[400px]" />}><SignUp appearance={clerkAppearance} /></Suspense>;
}

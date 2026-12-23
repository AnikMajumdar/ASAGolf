import { SignUp } from "@clerk/nextjs";
import type { Metadata } from "next";
import { Suspense } from "react";

import { Skeleton } from "@/components/ui/states";
import { clerkEnabled } from "@/lib/auth-mode";
import { clerkAppearance } from "@/lib/clerk-appearance";

import { LocalModeNotice } from "../../local-mode";

export const metadata: Metadata = { title: "Accept invitation" };

/** Sign-up is restricted to invitations in Clerk: the invitation email links here with its ticket. */
export default function SignUpPage() {
  if (!clerkEnabled()) return <LocalModeNotice />;
  // Clerk's form reads the URL, so it streams in after the static shell.
  return <Suspense fallback={<Skeleton className="h-[420px] w-full max-w-[400px]" />}><SignUp appearance={clerkAppearance} /></Suspense>;
}

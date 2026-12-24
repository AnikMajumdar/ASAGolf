import { SignIn } from "@clerk/nextjs";
import type { Metadata } from "next";
import { Suspense } from "react";

import { Skeleton } from "@/components/ui/states";
import { clerkEnabled } from "@/lib/auth-mode";
import { clerkAppearance } from "@/lib/clerk-appearance";

import { LocalModeNotice } from "../../local-mode";

export const metadata: Metadata = { title: "Sign in" };

export default function SignInPage() {
  if (!clerkEnabled()) return <LocalModeNotice />;
  // Clerk's form reads the URL, so it streams in after the static shell.
  return <Suspense fallback={<Skeleton className="h-[420px] w-full max-w-[400px]" />}><SignIn appearance={clerkAppearance} /></Suspense>;
}

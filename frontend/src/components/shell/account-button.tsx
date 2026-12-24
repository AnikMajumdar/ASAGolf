"use client";

import { UserButton } from "@clerk/nextjs";

import { clerkAppearance } from "@/lib/clerk-appearance";

/** The signed-in user's name and menu (manage account, sign out). Rendered only in "clerk" mode. */
export function AccountButton({ showName = true }: { showName?: boolean }) {
  return (
    <div data-testid="account-button" className="flex min-h-8 items-center">
      <UserButton showName={showName} appearance={{ ...clerkAppearance, elements: { userButtonOuterIdentifier: "text-[12.5px] text-text" } }} />
    </div>
  );
}

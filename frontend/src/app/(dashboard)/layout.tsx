import { Suspense } from "react";

import { AccountButton } from "@/components/shell/account-button";
import { DataStatus, DataStatusSkeleton } from "@/components/shell/data-status";
import { MobileNav, Sidebar } from "@/components/shell/nav";
import { ViewerStatus, ViewerStatusSkeleton } from "@/components/shell/viewer-status";
import { clerkEnabled } from "@/lib/auth-mode";

/** The dashboard shell: navigation, the account and data status, and the page. */
export default function DashboardLayout({ children }: LayoutProps<"/">) {
  const account = clerkEnabled() ? <Suspense fallback={<div className="h-8" />}><AccountButton /></Suspense> : null;
  return (
    <div className="flex min-h-screen">
      <Sidebar account={account} status={
        <div className="flex flex-col gap-3">
          <Suspense fallback={<ViewerStatusSkeleton />}><ViewerStatus /></Suspense>
          <Suspense fallback={<DataStatusSkeleton />}><DataStatus /></Suspense>
        </div>
      } />
      <div className="flex min-w-0 flex-1 flex-col">
        <MobileNav account={account} />
        <main className="mx-auto w-full max-w-[1240px] flex-1 px-5 pb-16 pt-8 sm:px-8 lg:px-10 lg:pt-10">{children}</main>
        <footer className="mx-auto w-full max-w-[1240px] px-5 pb-8 text-[11.5px] leading-5 text-text-faint sm:px-8 lg:px-10">
          UC Davis women’s golf only. Other schools appear as teams, never as players. Missing data is shown as missing, never estimated.
        </footer>
      </div>
    </div>
  );
}

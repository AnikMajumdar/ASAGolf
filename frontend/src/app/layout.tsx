import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import { Suspense } from "react";

import { DataStatus, DataStatusSkeleton } from "@/components/shell/data-status";
import { MobileNav, Sidebar } from "@/components/shell/nav";
import { ViewerStatus, ViewerStatusSkeleton } from "@/components/shell/viewer-status";

import "./globals.css";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: { default: "ASA Golf", template: "%s · ASA Golf" },
  description: "Performance analytics for UC Davis Women’s Golf.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${geistSans.variable} ${geistMono.variable} antialiased`}>
      <body className="backdrop-glow min-h-screen">
        <div className="flex min-h-screen">
          <Sidebar status={
            <div className="flex flex-col gap-3">
              <Suspense fallback={<ViewerStatusSkeleton />}><ViewerStatus /></Suspense>
              <Suspense fallback={<DataStatusSkeleton />}><DataStatus /></Suspense>
            </div>
          } />
          <div className="flex min-w-0 flex-1 flex-col">
            <MobileNav />
            <main className="mx-auto w-full max-w-[1240px] flex-1 px-5 pb-16 pt-8 sm:px-8 lg:px-10 lg:pt-10">{children}</main>
            <footer className="mx-auto w-full max-w-[1240px] px-5 pb-8 text-[11.5px] leading-5 text-text-faint sm:px-8 lg:px-10">
              UC Davis women’s golf only. Other schools appear as teams, never as players. Missing data is shown as missing, never estimated.
            </footer>
          </div>
        </div>
      </body>
    </html>
  );
}

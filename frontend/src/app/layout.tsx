import { ClerkProvider } from "@clerk/nextjs";
import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";

import { clerkEnabled, SIGN_IN_PATH, SIGN_UP_PATH } from "@/lib/auth-mode";
import { clerkAppearance } from "@/lib/clerk-appearance";

import "./globals.css";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: { default: "ASA Golf", template: "%s · ASA Golf" },
  description: "Performance analytics for UC Davis Women’s Golf.",
  // A sign-in-only club tool: never in search results.
  robots: { index: false, follow: false },
};

/** The document. Clerk wraps it only in "clerk" mode with both keys present (lib/auth-mode). */
export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${geistSans.variable} ${geistMono.variable} antialiased`}>
      <body className="backdrop-glow min-h-screen">
        {clerkEnabled() ? (
          <ClerkProvider signInUrl={SIGN_IN_PATH} signUpUrl={SIGN_UP_PATH} afterSignOutUrl={SIGN_IN_PATH} appearance={clerkAppearance}>
            {children}
          </ClerkProvider>
        ) : children}
      </body>
    </html>
  );
}

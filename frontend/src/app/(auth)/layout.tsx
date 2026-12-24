import Link from "next/link";

import { BrandMark } from "@/components/shell/nav";

/** Sign-in and sign-up: the brand and Clerk's form, without the dashboard's navigation. */
export default function AuthLayout({ children }: LayoutProps<"/">) {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-8 px-5 py-12">
      <Link href="/" className="flex items-center gap-3">
        <BrandMark className="h-10 w-10" id="brand-auth" />
        <span className="leading-tight">
          <span className="block text-[17px] font-semibold tracking-tight text-text">ASA Golf</span>
          <span className="block text-[12px] text-text-faint">UC Davis Women’s Golf</span>
        </span>
      </Link>
      {children}
      <p className="max-w-sm text-center text-[12px] leading-5 text-text-faint">
        For the UC Davis Women’s Golf club. Anyone can create an account, and every account can read the team’s results.
      </p>
    </main>
  );
}

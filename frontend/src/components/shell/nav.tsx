import { Flag, History, LayoutDashboard, Users } from "lucide-react";
import Link from "next/link";
import { type ReactNode, Suspense } from "react";

import { allowedSections } from "@/lib/access";
import { api } from "@/lib/api";
import { attempt } from "@/lib/load";

import { ActiveMarker } from "./active-marker";

export const NAV = [
  { href: "/", label: "Overview", icon: LayoutDashboard },
  { href: "/players", label: "Players", icon: Users },
  { href: "/tournaments", label: "Tournaments", icon: Flag },
  { href: "/historical", label: "Historical", icon: History },
] as const;

type NavItem = (typeof NAV)[number];

/** The sections the viewer's permissions open (from /me). If /me cannot be read, every section is offered and each
 * page shows its own error (sign-in, no access or API unavailable). The API enforces access either way. */
async function allowedNav(): Promise<readonly NavItem[]> {
  const loaded = await attempt(() => api.me());
  if (!loaded.ok) return NAV;
  const allowed = allowedSections(loaded.data.permissions);
  return NAV.filter((item) => allowed.includes(item.href));
}

function SidebarLinks({ items }: { items: readonly NavItem[] }) {
  return items.map(({ href, label, icon: Icon }) => (
    <Link key={href} href={href}
      className="group relative flex items-center gap-3 rounded-lg px-3 py-2 text-[13.5px] text-text-dim transition-colors duration-200 hover:bg-white/[0.03] hover:text-text has-data-active:bg-white/[0.06] has-data-active:text-text">
      <Suspense fallback={null}><ActiveMarker href={href} bar /></Suspense>
      <Icon aria-hidden className="h-4 w-4 text-text-faint group-hover:text-text-dim group-has-data-active:text-gold-400" strokeWidth={1.75} />
      {label}
    </Link>
  ));
}

function MobileLinks({ items }: { items: readonly NavItem[] }) {
  return items.map(({ href, label }) => (
    <Link key={href} href={href}
      className="whitespace-nowrap rounded-full px-3 py-1.5 text-[13px] text-text-dim transition-colors hover:text-text has-data-active:bg-white/[0.08] has-data-active:text-text">
      <Suspense fallback={null}><ActiveMarker href={href} /></Suspense>
      {label}
    </Link>
  ));
}

async function AllowedSidebarLinks() {
  return <SidebarLinks items={await allowedNav()} />;
}

async function AllowedMobileLinks() {
  return <MobileLinks items={await allowedNav()} />;
}

export function BrandMark({ className, id = "brand" }: { className?: string; id?: string }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden className={className}>
      <defs>
        <linearGradient id={id} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#ffd873" />
          <stop offset="1" stopColor="#c99600" />
        </linearGradient>
      </defs>
      <rect width="32" height="32" rx="9" fill="#0b1a33" />
      <rect x="0.5" y="0.5" width="31" height="31" rx="8.5" fill="none" stroke="rgba(255,255,255,0.08)" />
      <path d="M12 23.5V8.5" stroke={`url(#${id})`} strokeWidth="1.8" strokeLinecap="round" />
      <path d="M12.5 9l9 3.2-9 3.3z" fill={`url(#${id})`} />
      <ellipse cx="14" cy="23.5" rx="6" ry="1.4" fill="rgba(255,255,255,0.12)" />
    </svg>
  );
}

export function Sidebar({ status, account }: { status: ReactNode; account?: ReactNode }) {
  return (
    <aside className="sticky top-0 hidden h-screen w-[248px] shrink-0 flex-col border-r border-line bg-ink-950/50 px-4 py-6 backdrop-blur-xl lg:flex">
      <Link href="/" className="flex items-center gap-3 px-2">
        <BrandMark className="h-8 w-8" />
        <span className="leading-tight">
          <span className="block text-[15px] font-semibold tracking-tight text-text">ASA Golf</span>
          <span className="block text-[11.5px] text-text-faint">UC Davis Women’s Golf</span>
        </span>
      </Link>
      <nav aria-label="Main" className="mt-9 flex flex-col gap-0.5">
        <Suspense fallback={<SidebarLinks items={NAV} />}><AllowedSidebarLinks /></Suspense>
      </nav>
      <div className="mt-auto flex flex-col gap-3">
        {account ? <div className="px-2">{account}</div> : null}
        {status}
      </div>
    </aside>
  );
}

export function MobileNav({ account }: { account?: ReactNode }) {
  return (
    <div className="sticky top-0 z-20 border-b border-line bg-ink-950/80 backdrop-blur-xl lg:hidden">
      <div className="flex items-center gap-3 px-5 pt-3">
        <BrandMark className="h-7 w-7" id="brand-mobile" />
        <span className="text-[14px] font-semibold tracking-tight">ASA Golf</span>
        {account ? <div className="ml-auto">{account}</div> : null}
      </div>
      <nav aria-label="Main" className="flex gap-1 overflow-x-auto px-4 py-2.5">
        <Suspense fallback={<MobileLinks items={NAV} />}><AllowedMobileLinks /></Suspense>
      </nav>
    </div>
  );
}

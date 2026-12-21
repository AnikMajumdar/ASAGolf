"use client";

import { usePathname } from "next/navigation";

export function isActive(pathname: string, href: string): boolean {
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}

/**
 * Marks the link to the current section. It is the only part of the navigation that reads the URL, so the links
 * themselves prerender into the static shell; the parent link styles itself with `has-data-active:`.
 */
export function ActiveMarker({ href, bar = false }: { href: string; bar?: boolean }) {
  const pathname = usePathname();
  if (!isActive(pathname, href)) return null;
  return (
    <>
      <span data-active className="sr-only">(current section)</span>
      {bar ? <span data-active aria-hidden className="absolute inset-y-2 left-0 w-0.5 rounded-full bg-gold-500" /> : null}
    </>
  );
}

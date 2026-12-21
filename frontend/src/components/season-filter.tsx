import Link from "next/link";

import { cn } from "@/lib/cn";

/** Season pills as plain links: the filter lives in the URL, so every view is shareable and server-rendered. */
export function SeasonFilter({ seasons, current, basePath, params = {}, label = "Season" }: {
  seasons: string[];
  current?: string;
  basePath: string;
  params?: Record<string, string | undefined>;
  label?: string;
}) {
  const href = (season?: string) => {
    const query = new URLSearchParams();
    for (const [key, value] of Object.entries({ ...params, season })) if (value) query.set(key, value);
    const text = query.toString();
    return text ? `${basePath}?${text}` : basePath;
  };
  const options: Array<{ value?: string; label: string }> = [{ label: "All seasons" }, ...seasons.map((s) => ({ value: s, label: s }))];
  return (
    <nav aria-label={`${label} filter`} className="flex flex-wrap items-center gap-1 rounded-full border border-line bg-white/[0.02] p-1">
      {options.map((option) => {
        const active = option.value === current || (!option.value && !current);
        return (
          <Link key={option.label} href={href(option.value)} scroll={false} aria-current={active ? "page" : undefined}
            className={cn("num rounded-full px-3 py-1 text-[12.5px] transition-colors duration-200",
              active ? "bg-white/[0.09] text-text shadow-[inset_0_1px_0_rgba(255,255,255,0.06)]" : "text-text-dim hover:text-text")}>
            {option.label}
          </Link>
        );
      })}
    </nav>
  );
}

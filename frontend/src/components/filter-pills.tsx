import Link from "next/link";

import { cn } from "@/lib/cn";

/** Pills for one URL parameter; the other parameters are kept. */
export function FilterPills({ name, options, current, basePath, params, label }: {
  name: string;
  options: Array<{ value?: string; label: string }>;
  current?: string;
  basePath: string;
  params: Record<string, string | undefined>;
  label: string;
}) {
  const href = (value?: string) => {
    const query = new URLSearchParams();
    for (const [key, v] of Object.entries({ ...params, [name]: value })) if (v) query.set(key, v);
    const text = query.toString();
    return text ? `${basePath}?${text}` : basePath;
  };
  return (
    <nav aria-label={label} className="flex flex-wrap items-center gap-1 rounded-full border border-line bg-white/[0.02] p-1">
      {options.map((option) => {
        const active = option.value === current;
        return (
          <Link key={option.label} href={href(option.value)} scroll={false} aria-current={active ? "page" : undefined}
            className={cn("rounded-full px-3 py-1 text-[12.5px] transition-colors duration-200",
              active ? "bg-white/[0.09] text-text" : "text-text-dim hover:text-text")}>
            {option.label}
          </Link>
        );
      })}
    </nav>
  );
}

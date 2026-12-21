import type { ReactNode } from "react";

import { cn } from "@/lib/cn";

const TONES = {
  neutral: "bg-white/[0.05] text-text-dim ring-white/10",
  gold: "bg-gold-500/10 text-gold-300 ring-gold-500/25",
  green: "bg-fairway-500/10 text-fairway-300 ring-fairway-500/25",
  red: "bg-clay-400/10 text-clay-300 ring-clay-400/25",
  blue: "bg-sky-400/10 text-sky-300 ring-sky-400/25",
  amber: "bg-amber-300/10 text-amber-300 ring-amber-300/25",
} as const;

export type BadgeTone = keyof typeof TONES;

export function Badge({ tone = "neutral", title, className, children }: {
  tone?: BadgeTone;
  title?: string;
  className?: string;
  children: ReactNode;
}) {
  return (
    <span title={title} className={cn(
      "inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] font-medium normal-case tracking-normal ring-1 ring-inset",
      TONES[tone], className)}>
      {children}
    </span>
  );
}

export function DatasetBadge({ dataset }: { dataset: "hole_level" | "round_totals" }) {
  return dataset === "hole_level"
    ? <Badge tone="blue" title="Hole-by-hole scores (Clippd)">Hole-by-hole</Badge>
    : <Badge tone="neutral" title="Round totals only, from the official UC Davis result PDF">Round totals</Badge>;
}

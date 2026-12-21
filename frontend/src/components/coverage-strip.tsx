import type { Schemas } from "@/lib/api";
import { cn } from "@/lib/cn";
import { shortSeason } from "@/lib/format";

const KIND = {
  hole_level: { label: "Hole-by-hole", cell: "bg-sky-400/70" },
  round_totals: { label: "Round totals", cell: "bg-gold-500/55" },
  both: { label: "Both", cell: "bg-gradient-to-r from-gold-500/55 to-sky-400/70" },
  none: { label: "No data", cell: "bg-[repeating-linear-gradient(135deg,rgba(255,255,255,0.13)_0_3px,transparent_3px_7px)]" },
} as const;

/** One cell per season from the first with data to the current one. Seasons without data are shown, never hidden. */
export function CoverageStrip({ coverage }: { coverage: Schemas["Coverage"] }) {
  if (coverage.seasons.length === 0) return <p className="text-[13px] text-text-dim">No seasons have data yet.</p>;
  return (
    <div>
      <ol className="grid gap-1.5" style={{ gridTemplateColumns: `repeat(${coverage.seasons.length}, minmax(0, 1fr))` }}>
        {coverage.seasons.map((season) => (
          <li key={season.label} className="min-w-0" title={`${season.label}: ${KIND[season.data_granularity].label}`}>
            <div className={cn("h-2 rounded-full ring-1 ring-inset ring-white/5", KIND[season.data_granularity].cell)} />
            <p className={cn("num mt-1.5 truncate text-[11px]", season.data_granularity === "none" ? "text-text-faint" : "text-text-dim")}>
              {shortSeason(season.label)}
            </p>
          </li>
        ))}
      </ol>
      <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-[11.5px] text-text-faint">
        {(["round_totals", "hole_level", "none"] as const).map((kind) => (
          <li key={kind} className="flex items-center gap-1.5">
            <span className={cn("inline-block h-1.5 w-3 rounded-full", KIND[kind].cell)} />
            {KIND[kind].label}
          </li>
        ))}
      </ul>
    </div>
  );
}

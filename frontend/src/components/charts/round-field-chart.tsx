"use client";

import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { AXIS, COLORS, GRID, TooltipCard } from "./chart-kit";

export type RoundFieldPoint = { round: string; ucd: number | null; field: number | null; rank: number | null; teams: number };

function Tip({ active, payload }: { active?: boolean; payload?: Array<{ payload: RoundFieldPoint }> }) {
  const p = payload?.[0]?.payload;
  if (!active || !p) return null;
  const diff = p.ucd !== null && p.field !== null ? p.ucd - p.field : null;
  return (
    <TooltipCard title={p.round} rows={[
      ["UC Davis", p.ucd ?? "—"],
      ["Field average", p.field === null ? "—" : p.field.toFixed(1)],
      ["Difference", diff === null ? "—" : `${diff > 0 ? "+" : ""}${diff.toFixed(1)}`],
      ["Round rank", p.rank === null ? "—" : `${p.rank} of ${p.teams}`],
    ]} note="Team totals. The field average excludes UC Davis." />
  );
}

/** UC Davis team strokes against the other teams' average, round by round. */
export function RoundFieldChart({ points }: { points: RoundFieldPoint[] }) {
  const values = points.flatMap((p) => [p.ucd, p.field]).filter((v): v is number => v !== null);
  const low = values.length ? Math.floor((Math.min(...values) - 6) / 5) * 5 : 0;
  return (
    <figure aria-label="UC Davis strokes against the field by round" className="h-[220px] w-full">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={points} margin={{ top: 8, right: 8, bottom: 0, left: -8 }} barGap={6}>
          <CartesianGrid {...GRID} />
          <XAxis dataKey="round" {...AXIS} />
          <YAxis {...AXIS} width={44} domain={[low, "auto"]} allowDecimals={false} />
          <Tooltip content={<Tip />} cursor={{ fill: "rgba(255,255,255,0.03)" }} />
          <Bar dataKey="field" name="Field average" fill={COLORS.field} radius={[4, 4, 0, 0]} maxBarSize={34} isAnimationActive={false} />
          <Bar dataKey="ucd" name="UC Davis" fill={COLORS.ucd} radius={[4, 4, 0, 0]} maxBarSize={34} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </figure>
  );
}

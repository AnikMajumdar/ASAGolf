"use client";

import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { AXIS, COLORS, GRID, Segmented, TooltipCard } from "./chart-kit";

export type TimelinePoint = {
  key: string;
  tick: string;
  name: string | null; // null for a season without data
  season: string;
  date: string | null;
  dataset: "hole_level" | "round_totals" | null;
  finish: string | null;
  fieldSize: number | null;
  percentile: number | null;
  vsField: number | null;
};

type Metric = "percentile" | "vsField";

function Tip({ active, payload }: { active?: boolean; payload?: Array<{ payload: TimelinePoint }> }) {
  const point = payload?.[0]?.payload;
  if (!active || !point) return null;
  if (!point.name) return <TooltipCard title={`${point.season}: no data`} rows={[]} note="No tournament data exists for this season." />;
  return (
    <TooltipCard
      title={point.name}
      rows={[
        ["Date", point.date ?? "—"],
        ["Finish", point.finish ? `${point.finish} of ${point.fieldSize}` : "—"],
        ["Finish percentile", point.percentile === null ? "—" : `${Math.round(point.percentile * 100)}%`],
        ["Strokes vs field / rd", point.vsField === null ? "—" : `${point.vsField > 0 ? "+" : ""}${point.vsField.toFixed(1)}`],
      ]}
      note={point.dataset === "hole_level" ? "Hole-by-hole event" : "Round totals from the official PDF"}
    />
  );
}

function Dot(props: { cx?: number; cy?: number; payload?: TimelinePoint }) {
  const { cx, cy, payload } = props;
  if (cx === undefined || cy === undefined || !payload?.name || payload.percentile === null) return null;
  const hole = payload.dataset === "hole_level";
  return <circle cx={cx} cy={cy} r={hole ? 4.5 : 3.5} fill={hole ? COLORS.hole : "#0d1322"} stroke={hole ? COLORS.hole : COLORS.ucd} strokeWidth={1.75} />;
}

/** UC Davis team results over time (team level). Seasons without data appear as gaps, never as zeros. */
export function TeamTimelineChart({ points }: { points: TimelinePoint[] }) {
  const [metric, setMetric] = useState<Metric>("percentile");
  const gaps = points.filter((p) => p.name === null).map((p) => (
    <ReferenceLine key={p.key} x={p.key} stroke="rgba(255,255,255,0.14)" strokeDasharray="3 4"
      label={{ value: p.tick, position: "insideTop", fill: "#6d7b92", fontSize: 10 }} />
  ));
  return (
    <figure aria-label="UC Davis team results over time">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <figcaption className="text-[12px] text-text-faint">
          {metric === "percentile"
            ? "Finish percentile per event: 100% = won, 0% = last."
            : "Team strokes per round minus the other teams’ average. Below zero is better."}
        </figcaption>
        <Segmented label="Metric" value={metric} onChange={setMetric}
          options={[{ value: "percentile", label: "Finish percentile" }, { value: "vsField", label: "Strokes vs field" }]} />
      </div>
      <div className="mt-4 h-[280px] w-full">
        <ResponsiveContainer width="100%" height="100%">
          {metric === "percentile" ? (
            <LineChart data={points} margin={{ top: 8, right: 8, bottom: 0, left: -8 }}>
              <CartesianGrid {...GRID} />
              {/* Padding keeps a gap at either end (seasons without data) from sitting on the edge, where its label is cut. */}
              <XAxis dataKey="key" {...AXIS} padding={{ left: 12, right: 24 }} tickFormatter={(key: string) => points.find((p) => p.key === key)?.tick ?? ""} interval="preserveStartEnd" minTickGap={18} />
              <YAxis {...AXIS} domain={[0, 1]} ticks={[0, 0.25, 0.5, 0.75, 1]} tickFormatter={(v: number) => `${Math.round(v * 100)}%`} width={44} />
              {gaps}
              <Tooltip content={<Tip />} cursor={{ stroke: "rgba(255,255,255,0.12)" }} />
              <Line type="linear" dataKey="percentile" stroke={COLORS.ucd} strokeWidth={2} dot={<Dot />} activeDot={{ r: 5, fill: COLORS.ucd }} connectNulls={false} isAnimationActive={false} />
            </LineChart>
          ) : (
            <BarChart data={points} margin={{ top: 8, right: 8, bottom: 0, left: -8 }}>
              <CartesianGrid {...GRID} />
              <XAxis dataKey="key" {...AXIS} tickFormatter={(key: string) => points.find((p) => p.key === key)?.tick ?? ""} interval="preserveStartEnd" minTickGap={18} />
              <YAxis {...AXIS} width={44} tickFormatter={(v: number) => (v > 0 ? `+${v}` : `${v}`)} />
              <ReferenceLine y={0} stroke="rgba(255,255,255,0.18)" />
              {gaps}
              <Tooltip content={<Tip />} cursor={{ fill: "rgba(255,255,255,0.03)" }} />
              <Bar dataKey="vsField" radius={[3, 3, 3, 3]} maxBarSize={22} isAnimationActive={false}>
                {points.map((p) => <Cell key={p.key} fill={p.vsField !== null && p.vsField < 0 ? COLORS.better : COLORS.worse} fillOpacity={0.85} />)}
              </Bar>
            </BarChart>
          )}
        </ResponsiveContainer>
      </div>
      <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-[11.5px] text-text-faint">
        <span className="flex items-center gap-1.5"><span className="inline-block h-2 w-2 rounded-full border-[1.5px] border-gold-500" /> Round totals (2021–23)</span>
        <span className="flex items-center gap-1.5"><span className="inline-block h-2 w-2 rounded-full bg-sky-400" /> Hole-by-hole (2024–25)</span>
        <span>Gaps mark seasons with no data.</span>
      </div>
    </figure>
  );
}

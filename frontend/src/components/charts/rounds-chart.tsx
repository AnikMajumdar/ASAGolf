"use client";

import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { toPar } from "@/lib/format";

import { AXIS, COLORS, GRID, TooltipCard } from "./chart-kit";

const FORMATS = { strokes: (v: number) => String(Math.round(v)), toPar: (v: number) => toPar(v) } as const;

export type RoundPoint = { key: string; tick: string; title: string; value: number; detail: string };

function Tip({ active, payload, valueLabel }: { active?: boolean; payload?: Array<{ payload: RoundPoint }>; valueLabel: string }) {
  const point = payload?.[0]?.payload;
  if (!active || !point) return null;
  return <TooltipCard title={point.title} rows={[[valueLabel, point.detail]]} />;
}

/** A player's rounds in date order, with an optional reference line (par, or her average). */
export function RoundsChart({ points, valueLabel, reference, referenceLabel, format, invertTone = true }: {
  points: RoundPoint[];
  valueLabel: string;
  reference?: number | null;
  referenceLabel?: string;
  format: keyof typeof FORMATS;
  invertTone?: boolean;
}) {
  return (
    <figure aria-label={`${valueLabel} by round`} className="h-[240px] w-full">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={points} margin={{ top: 12, right: 12, bottom: 0, left: -8 }}>
          <CartesianGrid {...GRID} />
          <XAxis dataKey="key" {...AXIS} tickFormatter={(key: string) => points.find((p) => p.key === key)?.tick ?? ""} interval="preserveStartEnd" minTickGap={24} />
          <YAxis {...AXIS} width={44} domain={["auto", "auto"]} reversed={invertTone} tickFormatter={FORMATS[format]} allowDecimals={false} />
          {reference !== null && reference !== undefined ? (
            <ReferenceLine y={reference} stroke="rgba(255,255,255,0.2)" strokeDasharray="4 4"
              label={{ value: referenceLabel, position: "insideTopRight", fill: COLORS.faint, fontSize: 11 }} />
          ) : null}
          <Tooltip content={<Tip valueLabel={valueLabel} />} cursor={{ stroke: "rgba(255,255,255,0.12)" }} />
          <Line type="linear" dataKey="value" stroke={COLORS.ucd} strokeWidth={2} dot={{ r: 3, fill: "#0d1322", stroke: COLORS.ucd, strokeWidth: 1.5 }}
            activeDot={{ r: 5, fill: COLORS.ucd }} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
    </figure>
  );
}

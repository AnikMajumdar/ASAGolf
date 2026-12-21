"use client";

import type { ReactNode } from "react";

export const AXIS = { stroke: "transparent", tick: { fill: "#6d7b92", fontSize: 11 }, tickLine: false } as const;
export const GRID = { stroke: "rgba(255,255,255,0.05)", vertical: false } as const;
export const COLORS = {
  ucd: "#ffbf00",
  ucdSoft: "rgba(255,191,0,0.18)",
  field: "#5b6a84",
  better: "#4fdc98",
  worse: "#f2876b",
  hole: "#7cb3ff",
  totals: "#ffbf00",
  faint: "#6d7b92",
} as const;

export function TooltipCard({ title, rows, note }: { title: ReactNode; rows: Array<[ReactNode, ReactNode]>; note?: ReactNode }) {
  return (
    <div className="min-w-[200px] rounded-xl border border-line-strong bg-ink-850/95 px-3.5 py-3 shadow-2xl backdrop-blur-xl">
      <p className="text-[12.5px] font-medium text-text">{title}</p>
      <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-[12px]">
        {rows.map(([label, value], index) => (
          <div key={index} className="contents">
            <dt className="text-text-faint">{label}</dt>
            <dd className="num text-right text-text">{value}</dd>
          </div>
        ))}
      </dl>
      {note ? <p className="mt-2 border-t border-line pt-2 text-[11px] leading-4 text-text-faint">{note}</p> : null}
    </div>
  );
}

export function Segmented<T extends string>({ value, options, onChange, label }: {
  value: T;
  options: Array<{ value: T; label: string }>;
  onChange: (value: T) => void;
  label: string;
}) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex rounded-full border border-line bg-white/[0.02] p-0.5">
      {options.map((option) => (
        <button key={option.value} type="button" role="radio" aria-checked={value === option.value}
          onClick={() => onChange(option.value)}
          className={`rounded-full px-3 py-1 text-[12px] transition-colors duration-200 ${value === option.value ? "bg-white/[0.09] text-text" : "text-text-dim hover:text-text"}`}>
          {option.label}
        </button>
      ))}
    </div>
  );
}

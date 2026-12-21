import type { ReactNode } from "react";

import { cn } from "@/lib/cn";
import type { tone as toneOf } from "@/lib/format";

const TONE_CLASS = { better: "text-fairway-400", worse: "text-clay-400", neutral: "text-text" } as const;

export function Stat({ label, value, unit, detail, tone = "neutral", badge }: {
  label: string;
  value: ReactNode;
  unit?: string;
  detail?: ReactNode;
  tone?: ReturnType<typeof toneOf>;
  badge?: ReactNode;
}) {
  return (
    <div role="group" aria-label={label} className="surface flex min-w-0 flex-col rounded-2xl p-5">
      <div className="flex items-start justify-between gap-2">
        <p className="eyebrow">{label}</p>
        {badge}
      </div>
      <p className={cn("num mt-3 text-[28px] font-medium leading-none tracking-tight", TONE_CLASS[tone])}>
        {value}
        {unit ? <>{" "}<span className="ml-0.5 align-baseline font-sans text-[13px] font-normal text-text-faint">{unit}</span></> : null}
      </p>
      {detail ? <div className="mt-3 text-[12.5px] leading-5 text-text-dim">{detail}</div> : null}
    </div>
  );
}

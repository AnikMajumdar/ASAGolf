import type { ReactNode } from "react";

import { cn } from "@/lib/cn";

export function EmptyState({ title, children, className }: { title: string; children?: ReactNode; className?: string }) {
  return (
    <div role="status" className={cn("flex flex-col items-center justify-center rounded-xl border border-dashed border-line px-6 py-10 text-center", className)}>
      <p className="text-[14px] font-medium text-text">{title}</p>
      {children ? <div className="mt-1.5 max-w-md text-[13px] leading-5 text-text-dim">{children}</div> : null}
    </div>
  );
}

export function ApiErrorState({ status, code, message }: { status: number; code: string; message: string }) {
  const unreachable = code === "api_unreachable" || status === 503;
  return (
    <div role="alert" className="surface mx-auto mt-6 max-w-xl rounded-2xl p-6">
      <p className="eyebrow text-clay-300">{unreachable ? "API unavailable" : `Error ${status}`}</p>
      <p className="mt-2 text-[15px] font-medium text-text">{unreachable ? "The data could not be loaded." : message}</p>
      <p className="mt-2 text-[13px] leading-5 text-text-dim">
        {unreachable
          ? <>Start the API on this machine with <code className="num rounded bg-white/5 px-1.5 py-0.5 text-[12px]">uv run --env-file .env python -m asa_golf.api</code>, then reload.</>
          : <>Code <code className="num">{code}</code>.</>}
      </p>
      {unreachable ? <p className="mt-2 text-[12px] text-text-faint">{message}</p> : null}
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cn("animate-pulse rounded-xl bg-white/[0.045]", className)} />;
}

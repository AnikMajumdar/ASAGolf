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

function ErrorPanel({ eyebrow, title, children }: { eyebrow: string; title: string; children: ReactNode }) {
  return (
    <div role="alert" className="surface mx-auto mt-6 max-w-xl rounded-2xl p-6">
      <p className="eyebrow text-clay-300">{eyebrow}</p>
      <p className="mt-2 text-[15px] font-medium text-text">{title}</p>
      <div className="mt-2 text-[13px] leading-5 text-text-dim">{children}</div>
    </div>
  );
}

/** An API failure as the page's content: sign-in, access and rate-limit problems get their own explanation. */
export function ApiErrorState({ status, code, message, retryAfter }: { status: number; code: string; message: string; retryAfter?: number }) {
  if (status === 401) {
    return <ErrorPanel eyebrow="Sign-in required" title="Sign in to see this page.">{message}</ErrorPanel>;
  }
  if (status === 403 && code === "forbidden") {
    return <ErrorPanel eyebrow="No access" title="Your account cannot open this page.">{message}</ErrorPanel>;
  }
  if (status === 429) {
    return (
      <ErrorPanel eyebrow="Too many requests" title="Please wait a moment.">
        {retryAfter ? `Try again in ${retryAfter} seconds.` : "Try again shortly."}
      </ErrorPanel>
    );
  }
  if (code === "api_unreachable" || status === 503) {
    return (
      <ErrorPanel eyebrow="API unavailable" title="The data could not be loaded.">
        Start the API on this machine with <code className="num rounded bg-white/5 px-1.5 py-0.5 text-[12px]">uv run --env-file .env python -m asa_golf.api</code>, then reload.
        <p className="mt-2 text-[12px] text-text-faint">{message}</p>
      </ErrorPanel>
    );
  }
  return <ErrorPanel eyebrow={`Error ${status}`} title={message}>Code <code className="num">{code}</code>.</ErrorPanel>;
}

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cn("animate-pulse rounded-xl bg-white/[0.045]", className)} />;
}

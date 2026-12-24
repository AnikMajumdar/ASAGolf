import Link from "next/link";
import type { ReactNode } from "react";

import { dashboardAuth, type DashboardAuth, SIGN_IN_PATH } from "@/lib/auth-mode";
import { cn } from "@/lib/cn";

export function EmptyState({ title, children, className }: { title: string; children?: ReactNode; className?: string }) {
  return (
    <div role="status" className={cn("flex flex-col items-center justify-center rounded-xl border border-dashed border-line px-6 py-10 text-center", className)}>
      <p className="text-[14px] font-medium text-text">{title}</p>
      {children ? <div className="mt-1.5 max-w-md text-[13px] leading-5 text-text-dim">{children}</div> : null}
    </div>
  );
}

function ErrorPanel({ eyebrow, title, children, requestId }: { eyebrow: string; title: string; children: ReactNode; requestId?: string }) {
  return (
    <div role="alert" className="surface mx-auto mt-6 max-w-xl rounded-2xl p-6">
      <p className="eyebrow text-clay-300">{eyebrow}</p>
      <p className="mt-2 text-[15px] font-medium text-text">{title}</p>
      <div className="mt-2 text-[13px] leading-5 text-text-dim">{children}</div>
      {requestId ? <p className="mt-3 text-[11.5px] text-text-faint">Reference <code className="num">{requestId}</code></p> : null}
    </div>
  );
}

type ApiErrorProps = { status: number; code: string; message: string; retryAfter?: number; requestId?: string; mode?: DashboardAuth };

/** An API failure as the page's content: sign-in, access and rate-limit problems get their own explanation. Local
 * development gets instructions; a deployed dashboard ("clerk" mode) never shows commands or internal details. */
export function ApiErrorState({ status, code, message, retryAfter, requestId, mode = dashboardAuth() }: ApiErrorProps) {
  const deployed = mode === "clerk";
  if (code === "sign_in_not_configured") {
    return (
      <ErrorPanel eyebrow="Sign-in unavailable" title="Sign-in is not configured on this dashboard.">
        The dashboard needs its Clerk keys (NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY and CLERK_SECRET_KEY). Until they are set, no data is shown.
      </ErrorPanel>
    );
  }
  if (status === 401) {
    return (
      <ErrorPanel eyebrow="Sign-in required" title={deployed ? "Your session has ended." : "Sign in to see this page."}>
        {deployed
          ? <><Link href={SIGN_IN_PATH} className="text-gold-300 hover:text-gold-400">Sign in again</Link> to continue.</>
          : message}
      </ErrorPanel>
    );
  }
  if (status === 403 && code === "forbidden") {
    return (
      <ErrorPanel eyebrow="No access" title="Your account cannot open this page." requestId={requestId}>
        {deployed ? "Your account does not have access to this view. If you think it should, contact the club’s ASA Golf administrator." : message}
      </ErrorPanel>
    );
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
      <ErrorPanel eyebrow="API unavailable" title="The data could not be loaded." requestId={requestId}>
        {deployed ? (
          <>The ASA Golf data service is not answering. It may be starting after a quiet period: reload the page in a few seconds.</>
        ) : (
          <>
            Start the API on this machine with <code className="num rounded bg-white/5 px-1.5 py-0.5 text-[12px]">uv run --env-file .env python -m asa_golf.api</code>, then reload.
            <p className="mt-2 text-[12px] text-text-faint">{message}</p>
          </>
        )}
      </ErrorPanel>
    );
  }
  return (
    <ErrorPanel eyebrow={`Error ${status}`} title={deployed ? "The data could not be loaded." : message} requestId={requestId}>
      {deployed ? "Reload the page. If it happens again, send the reference below to the project team." : <>Code <code className="num">{code}</code>.</>}
    </ErrorPanel>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cn("animate-pulse rounded-xl bg-white/[0.045]", className)} />;
}

import Link from "next/link";

/** Shown at /sign-in and /sign-up when the dashboard runs without sign-in ("none" mode, local development). */
export function LocalModeNotice() {
  return (
    <div className="surface w-full max-w-md rounded-2xl p-6" role="status">
      <p className="eyebrow">Local development</p>
      <p className="mt-2 text-[15px] font-medium">Sign-in is off on this dashboard.</p>
      <p className="mt-2 text-[13px] leading-5 text-text-dim">
        It runs in the local mode (ASA_GOLF_DASHBOARD_AUTH=none) against an API on this machine, so there is nothing to sign in to.
      </p>
      <Link href="/" className="mt-4 inline-block text-[13px] text-gold-300 hover:text-gold-400">Open the dashboard</Link>
    </div>
  );
}

"use client";

export default function Error({ retry }: { error: unknown; retry: () => void }) {
  return (
    <div role="alert" className="surface mx-auto mt-10 max-w-lg rounded-2xl p-6">
      <p className="eyebrow text-clay-300">Something went wrong</p>
      <p className="mt-2 text-[15px] font-medium">This view could not be shown.</p>
      <p className="mt-2 text-[13px] text-text-dim">The error has been logged in the server console.</p>
      <button type="button" onClick={() => retry()}
        className="mt-4 rounded-full border border-line-strong px-4 py-1.5 text-[13px] text-text transition-colors hover:bg-white/[0.05]">
        Try again
      </button>
    </div>
  );
}

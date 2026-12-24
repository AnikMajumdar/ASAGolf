import Link from "next/link";

/** Any address that matches no page. Pages that cannot find a record use (dashboard)/not-found.tsx inside the shell. */
export default function NotFound() {
  return (
    <main className="flex min-h-screen items-center justify-center px-5">
      <div className="surface w-full max-w-lg rounded-2xl p-6">
        <p className="eyebrow">Not found</p>
        <p className="mt-2 text-[15px] font-medium">There is nothing at this address.</p>
        <p className="mt-2 text-[13px] text-text-dim">Check the link, or start from the overview.</p>
        <Link href="/" className="mt-4 inline-block text-[13px] text-gold-300 hover:text-gold-400">Back to the overview</Link>
      </div>
    </main>
  );
}

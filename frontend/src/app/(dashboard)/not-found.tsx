import Link from "next/link";

export default function NotFound() {
  return (
    <div className="surface mx-auto mt-10 max-w-lg rounded-2xl p-6">
      <p className="eyebrow">Not found</p>
      <p className="mt-2 text-[15px] font-medium">There is nothing at this address.</p>
      <p className="mt-2 text-[13px] text-text-dim">The player, tournament or event may not exist in the database.</p>
      <Link href="/" className="mt-4 inline-block text-[13px] text-gold-300 hover:text-gold-400">Back to the overview</Link>
    </div>
  );
}

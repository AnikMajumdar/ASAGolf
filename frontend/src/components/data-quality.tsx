import type { Schemas } from "@/lib/api";

/** Documented, unresolved data-quality notes from the API, shown next to the data they affect. */
export function DataQualityNotes({ notes }: { notes: Schemas["DataQualityNote"][] }) {
  if (notes.length === 0) return null;
  return (
    <div role="note" className="rounded-2xl border border-amber-300/20 bg-amber-300/[0.04] px-5 py-4">
      <p className="eyebrow text-amber-300">Data note</p>
      <ul className="mt-2 space-y-2">
        {notes.map((note) => (
          <li key={`${note.code}-${note.message}`} className="text-[13px] leading-5 text-text-dim">
            {note.message}
            {note.stored_value && note.reported_value ? (
              <span className="num ml-1 text-text-faint">(stored {note.stored_value}; reported {note.reported_value})</span>
            ) : null}
            <span className="ml-1 text-[11.5px] text-text-faint">Source: {note.reference}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

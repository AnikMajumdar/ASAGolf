/** Display formatting. Every function returns an em dash for a missing value instead of inventing one. */

export const DASH = "—";
const MINUS = "−";

export function toPar(value: number | null | undefined): string {
  if (value === null || value === undefined) return DASH;
  if (value === 0) return "E";
  return value > 0 ? `+${value}` : `${MINUS}${Math.abs(value)}`;
}

export function signed(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || Number.isNaN(value)) return DASH;
  const text = Math.abs(value).toFixed(digits);
  if (Number(text) === 0) return text;
  return value > 0 ? `+${text}` : `${MINUS}${text}`;
}

export function fixed(value: number | null | undefined, digits = 1): string {
  return value === null || value === undefined || Number.isNaN(value) ? DASH : value.toFixed(digits);
}

export function percent(value: number | null | undefined, digits = 0): string {
  return value === null || value === undefined ? DASH : `${(value * 100).toFixed(digits)}%`;
}

const MONTH = new Intl.DateTimeFormat("en-US", { month: "short", timeZone: "UTC" });

function parse(iso: string): Date {
  return new Date(`${iso.slice(0, 10)}T00:00:00Z`);
}

export function shortDate(iso: string): string {
  const d = parse(iso);
  return `${MONTH.format(d)} ${d.getUTCDate()}, ${d.getUTCFullYear()}`;
}

export function monthYear(iso: string): string {
  const d = parse(iso);
  return `${MONTH.format(d)} ’${String(d.getUTCFullYear()).slice(2)}`;
}

export function dateRange(start: string, end: string): string {
  const a = parse(start);
  const b = parse(end);
  const sameMonth = a.getUTCMonth() === b.getUTCMonth() && a.getUTCFullYear() === b.getUTCFullYear();
  if (start.slice(0, 10) === end.slice(0, 10)) return shortDate(start);
  if (sameMonth) return `${MONTH.format(a)} ${a.getUTCDate()}–${b.getUTCDate()}, ${b.getUTCFullYear()}`;
  return `${MONTH.format(a)} ${a.getUTCDate()} – ${MONTH.format(b)} ${b.getUTCDate()}, ${b.getUTCFullYear()}`;
}

export function dateTime(iso: string | null | undefined): string {
  if (!iso) return DASH;
  const d = new Date(iso);
  return new Intl.DateTimeFormat("en-US", {
    month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit", timeZone: "UTC", timeZoneName: "short",
  }).format(d);
}

/** Negative strokes or score to par is better: returns the tone to colour it with. */
export function tone(value: number | null | undefined): "better" | "worse" | "neutral" {
  if (value === null || value === undefined || Math.abs(value) < 0.05) return "neutral";
  return value < 0 ? "better" : "worse";
}

export function plural(n: number, one: string, many = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`;
}

/** "2021-22" -> "21–22", for tight labels. */
export function shortSeason(label: string): string {
  return /^\d{4}-\d{2}$/.test(label) ? `${label.slice(2, 4)}–${label.slice(5)}` : label;
}

/** A historical event's stored review note ("code: action (who, date). Why", decisions joined by " | ") as members
 * should read it: each decision's explanation and date. The codes stay in the data for developers. */
export function reviewDecisions(note: string): { text: string; decidedOn: string | null }[] {
  return note.split(" | ").map((part) => {
    const match = /^[a-z0-9_]+: [a-z_]+ \([^,()]+, (\d{4}-\d{2}-\d{2})\)\. ([\s\S]+)$/.exec(part.trim());
    return match ? { text: match[2], decidedOn: match[1] } : { text: part.trim(), decidedOn: null };
  });
}

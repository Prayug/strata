/* What a file was found to hold before anything of it is stored: one shape and one set of sentences for both forms of the Import part (one file,
   and a folder, an archive or a large file). Every number is the reader's own. */
import { plainFailure } from "@/lib/failure";
import { dateRange, int, listed, plural } from "@/pages/v12/format";

export interface Reading { example: string | null; first: string; last: string }
/** The dates of the files can be read two ways and nothing in them tells which. */
export interface Ask { example: string | null; readings: { mdy?: Reading; dmy?: Reading } }
export interface Before { days: number; same_days: number; first: string; last: string; closed: number }
export interface Found { kind: string; symbols: string[]; rows: number; read: number; days: number; first: string | null; last: string | null; left: [string, number][]; notes: string[]; skipped: { file: string; reason: string }[]; before: Before | null }

const WHAT: Record<string, string> = { underlying_daily: "daily prices", underlying_minutes: "prices by the minute", option_quotes: "option bids and offers", events: "events", corporate_actions: "splits and dividends" };
const lines = (x: any): [string, number][] => Object.entries(x ?? {}).filter(([, n]) => Number(n) > 0) as [string, number][];

export const foundInFile = (r: any): Found => ({ kind: r.kind, symbols: r.symbol && r.kind !== "events" ? [r.symbol] : [], rows: r.rows, read: r.input_rows, days: r.sessions, first: r.first, last: r.last,
  left: lines(r.left_out), notes: r.notes ?? [], skipped: [], before: r.stored_before ?? null });

export const foundInFolder = (r: any): Found => ({ kind: "", symbols: r.symbols ?? [], rows: r.rows_written, read: r.rows_in, days: r.days ?? 0, first: r.first ?? null, last: r.last ?? null,
  left: lines(r.rejected), notes: r.notes ?? [], skipped: r.skipped ?? [], before: null });

/** "20 days of daily prices of SPY, 2 Jan 2026 to 30 Jan 2026" */
export function foundTitle(f: Found): string {
  if (!f.rows || !f.first || !f.last) return "No row here can be stored";
  const of = f.symbols.length ? ` of ${listed(f.symbols)}` : "", span = dateRange(f.first, f.last);
  if (f.kind === "events" || f.kind === "corporate_actions") return `${plural(f.rows, f.kind === "events" ? "event" : "split or dividend", f.kind === "events" ? "events" : "splits and dividends")}${of}, ${span}`;
  if (f.kind === "underlying_daily") return `${plural(f.rows, "day")} of daily prices${of}, ${span}`;
  return `${plural(f.rows, "row")}${f.kind ? ` of ${WHAT[f.kind]}` : ""}${of}, ${plural(f.days, "day")}, ${span}`;
}

/** The rows that are left out and why: "11 of the 261 rows are left out: the market was closed on that day (10), no date is given (1)." */
export function leftWords(left: [string, number][], read: number): string | null {
  const n = left.reduce((a, [, k]) => a + k, 0);
  if (!n) return null;
  const why = [...left].sort((a, b) => b[1] - a[1]);
  return `${int(n)} of the ${plural(read, "row")} ${n === 1 ? "is" : "are"} left out: ${why.length === 1 ? why[0][0] : why.map(([w, k]) => `${w} (${int(k)})`).join("; ")}.`;
}

export function foundWords(f: Found): string[] {
  const out = [...f.notes], left = leftWords(f.left, f.read);
  out.push(left ? `${left} Nothing is repaired.` : f.read ? "No row is left out." : "");
  for (const s of f.skipped.slice(0, 5)) out.push(`${s.file} is not read: ${s.reason}.`);
  if (f.skipped.length > 5) out.push(`${plural(f.skipped.length - 5, "more file")} ${f.skipped.length === 6 ? "is" : "are"} not read.`);
  return out.filter(Boolean);
}

/** What storing does to what is there. */
export function storeWords(f: Found): string[] {
  if (f.kind === "events") return ["An event already stored for the same day and hour is replaced; the others stay."];
  if (f.kind === "corporate_actions") return ["A split or dividend already stored for the same day is replaced; the others stay."];
  const out = ["What you import is kept apart from what was downloaded, and nothing downloaded is changed.", ...(f.kind === "option_quotes" ? [] : ["Where a downloaded price of the same time is stored too, the downloaded one is used."])], b = f.before;
  if (b) out.push(`An earlier import stored ${plural(b.days, "day")}, ${dateRange(b.first, b.last)}. ${b.same_days ? `${b.same_days === b.days ? (b.days === 1 ? "It is" : "All of them are") : `${int(b.same_days)} of them ${b.same_days === 1 ? "is" : "are"}`} in this file too, and the file's prices take their place.` : "None of them is in this file, and they stay."}`);
  return out;
}
/** Days of an earlier import on which the market was closed. */
export const closedWords = (n: number, days: number) => `${n === days ? (n === 1 ? "It lies" : "All of them lie") : `${int(n)} of them ${n === 1 ? "lies" : "lie"}`} on ${n === 1 ? "a day" : "days"} the market was closed: day and month were probably exchanged when they were imported.`;

export function askWords(a: Ask): { question: string; ways: ["mdy" | "dmy", string][] } {
  const { mdy, dmy } = a.readings;
  return { question: `The dates can be read two ways, and nothing in the file tells which: ${a.example} is ${mdy?.example} or ${dmy?.example}.`,
    ways: [["mdy", `The month comes first: ${mdy?.example}`], ["dmy", `The day comes first: ${dmy?.example}`]] };
}

/** An error of a job without the name a program gives it. */
export const plainly = (m?: string | null) => (m?.trim() ? plainFailure(m) : "");

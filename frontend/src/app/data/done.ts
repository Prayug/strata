/* What a finished data job stored and what it left out, in sentences. Every number is the job's own (the summary it is stored with); of a kind
   of job whose summary is not read here only that it has finished is said. */
import { dateRange, int, listed, plural } from "@/pages/v12/format";
import { failureSentence } from "@/lib/failure";
import { leftWords } from "./found";

export interface DataJob { kind: string; status: string; message?: string | null; summary?: any }

const were = (n: number) => (n === 1 ? "was" : "were");

/** Every "unavailable: …" of a download's report, with what it was asked for: a download that finished may still lack a part. */
function lacking(x: any, at = ""): string[] {
  if (typeof x === "string") return x.startsWith("unavailable") ? [at] : [];
  if (!x || typeof x !== "object") return [];
  return Object.entries(x).flatMap(([k, v]) => lacking(v, Array.isArray(x) || k === "symbols" || k === "steps" ? at : at ? `${at} ${k}` : k));
}

/** The first sentence says what is stored now, the others what is not. */
export function doneWords(j: DataJob): string[] {
  const s = j.summary ?? {}, out: string[] = [];
  if (j.status === "error") return [`It did not finish.${j.message?.trim() ? ` ${failureSentence(j.message)}` : ""}`];
  if (j.status === "cancelled") return ["It was stopped. What had been stored by then is kept."];
  if (j.kind === "import") {
    const left = Number(s.rejected) || 0, days = Number(s.sessions) || 0, short = (s.sessions_without_daily_bar ?? []).length;
    out.push(s.rows ? `Stored ${plural(s.rows, "row")}${s.input_rows ? ` of ${int(s.input_rows)}` : ""}${s.symbol ? ` for ${s.symbol}` : ""}${days ? `, ${plural(days, "day")}` : ""}.` : "Nothing in the file could be stored.");
    const why = leftWords(Object.entries(s.left_out ?? {}) as [string, number][], s.input_rows);      // jobs before V14 only counted them
    if (why) out.push(why);
    else {
      if (left) out.push(`${plural(left, "row")} could not be right and ${were(left)} left out.`);
      if (s.outside_session && s.note) out.push(String(s.note));
    }
    if (short) out.push(`${plural(short, "day")} ${were(short)} not covered from open to close, so ${short === 1 ? "it has" : "they have"} no daily price.`);
  } else if (j.kind === "bulk_import") {
    const spans = Object.values(s.ranges ?? {}).filter(Array.isArray) as [string, string][];
    const span = spans.length ? `, ${dateRange(spans.map((r) => r[0]).sort()[0], spans.map((r) => r[1]).sort().at(-1))}` : "";
    if (s.dry) return [`${plural(s.rows_written ?? 0, "row")} ${were(s.rows_written ?? 0)} read. Nothing was stored.`];
    out.push(s.rows_written ? `Stored ${plural(s.rows_written, "row")}${s.symbols?.length ? ` for ${listed(s.symbols)}` : ""}${span}.` : "Nothing in these files could be stored.");
    for (const [why, n] of Object.entries(s.rejected ?? {}) as [string, number][]) if (n) out.push(`${plural(n, "row")} ${were(n)} left out: ${why}.`);
    const parts = Object.keys(s.partial_sessions ?? {}).length;
    if (parts) out.push(`${plural(parts, "day")} ${parts === 1 ? "does" : "do"} not cover the whole session and ${parts === 1 ? "is" : "are"} marked as partial.`);
    for (const f of (s.skipped ?? []).slice(0, 3)) out.push(`${f.file} was skipped: ${f.reason}.`);
    if ((s.skipped ?? []).length > 3) out.push(`${plural(s.skipped.length - 3, "more file")} ${were(s.skipped.length - 3)} skipped.`);
    for (const w of s.warnings ?? []) out.push(`${w}.`);
  } else {
    out.push("It has finished.");
    const no = lacking(s);
    if (no.length) out.push(`Not available from the source just now: ${listed(no.slice(0, 6))}${no.length > 6 ? `, and ${no.length - 6} more` : ""}.`);
    for (const e of (Array.isArray(s.errors) ? s.errors : []).slice(0, 3)) out.push(`${typeof e === "string" ? e : e.message ?? e.error ?? "One part failed"}`.replace(/([^.!?])$/, "$1."));
  }
  return out;
}

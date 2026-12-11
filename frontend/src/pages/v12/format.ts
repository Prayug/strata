/* How V12 writes numbers, money, dates and times (DESIGN.md, "Charts" and "Words").
   Money: -$2,351.90 (the sign before the dollar sign), thousands separators, two decimals for a trade, none for totals
   above $10,000. Axis ticks: $1,200 / -$350 / $12K; percentages with one decimal at most; dates as "Mar 2025".
   Dates in text: "4 Dec 2026". Market times are New York times, "09:35".
   A missing or non-finite value is written as an em dash, never as 0. */

const DASH = "—";
const ok = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export const MONTH_NAMES = MONTHS;

const sep = (x: number, d: number) => x.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });

/** Money as a total: two decimals below $10,000, none above. -$2,351.90, $12,480. */
export function money(x: number | null | undefined): string {
  if (!ok(x)) return DASH;
  const d = Math.abs(x) >= 10_000 ? 0 : 2;
  const s = sep(Math.abs(x), d);
  return `${x < 0 && s !== sep(0, d) ? "-" : ""}$${s}`;
}

/** Money of one trade (or one price): always two decimals. -$80.77, $1.16. */
export function moneyTrade(x: number | null | undefined): string {
  if (!ok(x)) return DASH;
  const s = sep(Math.abs(x), 2);
  return `${x < 0 && s !== "0.00" ? "-" : ""}$${s}`;
}

/** Money with a sign either way, for a gain or a loss shown next to its colour: +$1,200.00, -$350.00. */
export function moneySigned(x: number | null | undefined, trade = false): string {
  if (!ok(x)) return DASH;
  const s = trade ? moneyTrade(x) : money(x);
  return x > 0 && !/^\$0(\.00)?$/.test(s) ? `+${s}` : s;
}

/** A price per share or per contract share: $486.12, $0.05 (two decimals, three below a cent). */
export function price(x: number | null | undefined): string {
  if (!ok(x)) return DASH;
  return `${x < 0 ? "-" : ""}$${sep(Math.abs(x), Math.abs(x) > 0 && Math.abs(x) < 0.01 ? 3 : 2)}`;
}

/** Money on an axis: round values, $1,200 / -$350 / $12K / $1.5M. */
export function moneyAxis(x: number): string {
  if (!ok(x)) return "";
  const a = Math.abs(x);
  const sign = x < 0 ? "-" : "";
  if (a >= 1_000_000) return `${sign}$${trim(a / 1_000_000, 1)}M`;
  if (a >= 10_000) return `${sign}$${trim(a / 1000, 1)}K`;
  if (a >= 100 || Number.isInteger(a)) return `${sign}$${sep(Math.round(a), 0)}`;
  return `${sign}$${trim(a, 2)}`;
}

const trim = (x: number, d: number) => {
  const s = x.toFixed(d);
  return s.includes(".") ? s.replace(/\.?0+$/, "") : s;
};

/** A percentage given in percent (50.9 means 50.9%): one decimal by default. */
export function pct(x: number | null | undefined, d = 1): string {
  if (!ok(x)) return DASH;
  const s = Math.abs(x).toFixed(d);
  return `${x < 0 && Number(s) !== 0 ? "-" : ""}${s}%`;
}

/** A percentage with a sign either way: +2.4%, -6.9%. */
export function pctSigned(x: number | null | undefined, d = 1): string {
  if (!ok(x)) return DASH;
  const s = pct(x, d);
  return x > 0 && Number(Math.abs(x).toFixed(d)) !== 0 ? `+${s}` : s;
}

/** A difference in percentage points: "3.1 points". */
export const points = (x: number | null | undefined, d = 1) => (ok(x) ? `${Math.abs(x).toFixed(d)} point${Math.abs(x).toFixed(d) === (1).toFixed(d) ? "" : "s"}` : DASH);

/** A percentage on an axis: at most one decimal, none when it is round. 12%, 2.5%. */
export const pctAxis = (x: number) => (ok(x) ? `${trim(x, 1)}%` : "");

/** A share given as a fraction (0.509) written as a percentage. */
export const share = (x: number | null | undefined, d = 1) => (ok(x) ? pct(x * 100, d) : DASH);

/** A whole count with separators: 2,720. */
export const int = (x: number | null | undefined) => (ok(x) ? sep(Math.round(x), 0) : DASH);

/** A plain number with up to `d` decimals and separators. */
export const num = (x: number | null | undefined, d = 2) => (ok(x) ? x.toLocaleString("en-US", { maximumFractionDigits: d }) : DASH);

/** "1 trade", "706 trades". */
export const plural = (n: number, one: string, many = `${one}s`) => `${int(n)} ${n === 1 ? one : many}`;

/** The parts of a calendar date "YYYY-MM-DD" (or the date part of an ISO time), without any time-zone shift. */
function ymd(s: string): [number, number, number] | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s);
  return m ? [Number(m[1]), Number(m[2]), Number(m[3])] : null;
}

/** A calendar date in text: "4 Dec 2026". Takes "2026-12-04" (or an ISO time, whose date part is used as written). */
export function date(s: string | null | undefined): string {
  if (!s) return DASH;
  const p = ymd(s);
  return p ? `${p[2]} ${MONTHS[p[1] - 1]} ${p[0]}` : s;
}

/** A short date without the year: "4 Dec". */
export function dateShort(s: string | null | undefined): string {
  if (!s) return DASH;
  const p = ymd(s);
  return p ? `${p[2]} ${MONTHS[p[1] - 1]}` : s;
}

/** A month: "Mar 2025". Takes "2025-03" or "2025-03-14". */
export function month(s: string | null | undefined): string {
  if (!s) return DASH;
  const m = /^(\d{4})-(\d{2})/.exec(s);
  return m ? `${MONTHS[Number(m[2]) - 1]} ${m[1]}` : s;
}

/** A date range: "18 Jan 2024 to 4 Dec 2026" (one date when both are the same day). */
export function dateRange(a: string | null | undefined, b: string | null | undefined): string {
  if (!a && !b) return DASH;
  if (!a || !b || a.slice(0, 10) === b.slice(0, 10)) return date(a || b);
  return `${date(a)} to ${date(b)}`;
}

const NY = new Intl.DateTimeFormat("en-GB", { timeZone: "America/New_York", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const NY_DATE = new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit" });

/** A market time in New York from unix seconds: "09:35". */
export const timeNY = (t: number | null | undefined) => (ok(t) ? NY.format(new Date(t * 1000)) : DASH);

/** The New York calendar date of unix seconds, "2024-01-19". */
export const dateNY = (t: number) => NY_DATE.format(new Date(t * 1000));

/** The HH:MM of an ISO time as it is written (an ISO time with a New York offset gives the New York time). */
export const hhmm = (iso: string | null | undefined) => (iso && /T(\d{2}:\d{2})/.test(iso) ? /T(\d{2}:\d{2})/.exec(iso)![1] : DASH);

/** When something was made (an ISO time in UTC), in this computer's time: "7 Dec 2026, 15:32". */
export function when(iso: string | null | undefined): string {
  if (!iso) return DASH;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const hm = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  return `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}, ${hm}`;
}

/** A span of two made-at times: "7 Dec 2026, 14:02 to 15:40" (the date once when both are the same day). */
export function whenRange(a: string | null | undefined, b: string | null | undefined): string {
  if (!a || !b) return when(a || b);
  const da = new Date(a), db = new Date(b);
  if (Number.isNaN(da.getTime()) || Number.isNaN(db.getTime())) return `${a} to ${b}`;
  if (da.toDateString() === db.toDateString()) {
    if (Math.abs(db.getTime() - da.getTime()) < 60_000) return when(a);
    return `${when(a)} to ${String(db.getHours()).padStart(2, "0")}:${String(db.getMinutes()).padStart(2, "0")}`;
  }
  return `${when(a)} to ${when(b)}`;
}

/** Seconds as plain words: "4 s", "2 min 5 s", "1 h 3 min". */
export function duration(s: number | null | undefined): string {
  if (!ok(s)) return DASH;
  // round the whole first, then split it: rounding each remainder on its own wrote 119.6 s as "1 min 60 s"
  const t = Math.max(0, Math.round(s));
  if (t < 60) return `${t} s`;
  if (t < 3600) return `${Math.floor(t / 60)} min${t % 60 ? ` ${t % 60} s` : ""}`;
  const m = Math.round(t / 60);   // above an hour the seconds are dropped: round to whole minutes before splitting
  return `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}`;
}

/** A clock time from minutes after midnight: 570 -> "09:30". */
export function clock(minutes: number | null | undefined): string {
  if (!ok(minutes)) return DASH;
  const m = Math.round(minutes);
  return `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(((m % 60) + 60) % 60).padStart(2, "0")}`;
}

/** One value of a statistics measure in its unit (MeasureView.value_kind), and a shorter form for a chart axis. An
    unknown or missing kind is written as a plain number. */
export function valueFormat(kind: string | null | undefined): { full: (x: number | null | undefined) => string; axis: (x: number) => string } {
  switch (kind) {
    case "percent": return { full: (x) => (ok(x) ? `${x.toFixed(2)}%` : DASH), axis: pctAxis };
    case "price": return { full: price, axis: (x) => (ok(x) ? `$${trim(x, 2)}` : "") };
    case "points": return { full: (x) => (ok(x) ? `${num(x, 2)} points` : DASH), axis: (x) => num(x, 2) };
    case "time": return { full: clock, axis: (x) => (ok(x) ? clock(x) : "") };
    case "volume": return { full: (x) => (ok(x) ? `${int(x)} shares` : DASH), axis: (x) => int(x) };
    case "count": return { full: (x) => num(x, 2), axis: (x) => num(x, 2) };
    default: return { full: (x) => num(x, 4), axis: (x) => num(x, 2) };
  }
}

/** The kind of a library entry in a word. */
export const KIND_WORD: Record<string, string> = { study: "study", backtest: "backtest", conversation: "conversation", notebook: "notebook", run: "run" };

/** V13 round r1 (backtest page): an axis formatter for money whose ticks stay apart over the range a chart shows. moneyAxis
    writes $100,000 to $100,450 all as "$100K" or "$100.4K"; over a range under $1,000 on values of $10,000 or more the ticks
    are written in whole dollars ("$100,009"), and over a range under $5 in cents. Otherwise it is moneyAxis. */
export function moneyAxisFor(lo: number, hi: number): (x: number) => string {
  const span = Math.abs(hi - lo);
  if (!ok(span) || span >= 1000 || Math.max(Math.abs(lo), Math.abs(hi)) < 10_000) return moneyAxis;
  const d = span >= 5 ? 0 : 2;
  return (x: number) => (ok(x) ? `${x < 0 ? "-" : ""}$${sep(Math.abs(x), d)}` : "");
}

/** V13 round r2 (C-1, users r2 A1): one value of a study measure in its declared unit. Only value_kind "percent" is written
    with "%"; a percent change the plan scaled (times 100, times 10,000) comes as value_kind "number" with `unit_label` ("bp",
    "$ per $10,000"), printed after every value; without a label the bare number. A value that rounds to zero is written
    without a minus sign ("-0.00%" read as a loss, users r2 D11). Other kinds are written as valueFormat writes them. */
export function measureValue(kind: string | null | undefined, unitLabel?: string | null): (x: number | null | undefined) => string {
  const unit = typeof unitLabel === "string" && unitLabel.trim() ? unitLabel.trim() : "";
  // only a value that is zero as written loses its sign: "-0.00%" and "-0 bp", never "-0.40" (the lookahead stops at a digit or ".")
  const unsigned0 = (s: string) => (/^-0(?:\.0+)?(?=$|[^\d.])/.test(s) ? s.slice(1) : s);
  if (kind === "percent") return (x) => (ok(x) ? unsigned0(`${x.toFixed(2)}%`) : DASH);
  const two = (x: number) => x.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  if (unit) return (x) => (ok(x) ? `${unsigned0(two(x))} ${unit}` : DASH);
  const f = valueFormat(kind).full;
  return (x) => unsigned0(f(x));
}

/** V13 round r2 (C-3, users r2 B1): how out of date a stored result is, in one short line. The server's `stale.level` is
    "affected" (a named correction made since may change this result) or "older" (made with an earlier engine; no named
    correction applies). A server that does not send the level yet gets today's one line, "May be out of date". The
    server's own sentences (stale.reasons) are shown behind "What changed" by the caller; nothing is dropped. */
export type StaleLevel = "affected" | "older" | null;
export function staleLevelOf(stale: unknown): StaleLevel {
  const l = stale && typeof stale === "object" ? (stale as { level?: unknown }).level : null;
  return l === "affected" || l === "older" ? l : null;
}
export const STALE_LINE: Record<"affected" | "older" | "unknown", string> = {
  affected: "May change: a correction made since applies to it",
  older: "Made with an earlier engine; no known correction applies",
  unknown: "May be out of date",
};
export const staleLine = (stale: unknown): string => STALE_LINE[staleLevelOf(stale) ?? "unknown"];

/** V13 round r2 (users r2 A7): the SIMULATED symbols the developer sandbox generates (DEMO, DEMOX, DEMOVIX) are not market
    data; anything run on them says so (the same test as lib/store.ts `usesSandbox`). */
export const isSimulatedSymbol = (s: string | null | undefined): boolean => typeof s === "string" && /^DEMO/.test(s);

/** V13 round r2 (users r2 B9): who made an entry, in plain words, from the server's `source` (the server's own label is
    longer and names the programs: "Claude Code, through the MCP server"). "website" is said as made on this website: the
    server's source does not yet tell a button on a page from the website's assistant. */
export const MAKER_WORDS: Record<string, string> = {
  claude_code: "made by the assistant",
  website: "made on this website",
  command_line: "made from the command line",
  older_notebook: "an older notebook",
  older_run: "an older run of this application",
  not_recorded: "who made it was not recorded",
};
export const makerWords = (source: string | null | undefined): string => MAKER_WORDS[source ?? ""] ?? MAKER_WORDS.not_recorded;

/** A number to d decimals by the server's own rule (Python's format: the exact binary value, an exact tie to the even digit),
    so that a figure the page prints and the same figure in a server sentence read alike. toFixed takes a tie up: a 2025 win
    rate of 171 of 240 (71.25%) read "71.3%" in the year table and "71.2% profitable" in the server's sentence (round r2 D3).
    The ties are exact: toFixed(d + 60) writes a percentage's whole binary expansion, so 0.15 (stored a little below) is no tie. */
export function fixedLikeServer(x: number, d = 1): string {
  const a = Math.abs(x);
  const up = a.toFixed(d);
  const full = a.toFixed(Math.min(100, d + 60));
  const rest = full.slice(full.indexOf(".") + 1 + d);
  const tie = /^50*$/.test(rest);
  let s = up;
  if (tie && Number(up.slice(-1)) % 2 === 1) {
    const n = BigInt(up.replace(".", "")) - 1n;
    const digits = n.toString().padStart(d + 1, "0");
    s = d > 0 ? `${digits.slice(0, -d)}.${digits.slice(-d)}` : digits;
  }
  return `${x < 0 && Number(s) !== 0 ? "-" : ""}${s}`;
}

/** pct by the server's rounding (fixedLikeServer): "71.2%" where the server's sentence says 71.2%. */
export function pctLikeServer(x: number | null | undefined, d = 1): string {
  if (!ok(x)) return DASH;
  return `${fixedLikeServer(x, d)}%`;
}

/** Final walk (contract C-C): `stale.level` has a third value, "data": no correction applies, but sessions were stored after the
    last one of a period with no end date, so running it again would change it. Precedence (the server's): affected, data, older.
    The two functions above know only "affected" and "older" and are kept for the pages that still read them. */
export type StaleLevelOf3 = "affected" | "data" | "older" | null;
export function staleLevel3(stale: unknown): StaleLevelOf3 {
  const l = stale && typeof stale === "object" ? (stale as { level?: unknown }).level : null;
  return l === "affected" || l === "data" || l === "older" ? l : null;
}
export const STALE_LINE3: Record<"affected" | "data" | "older" | "unknown", string> = {
  ...STALE_LINE,
  data: "May change: sessions were stored after it was made",
};
export const staleLine3 = (stale: unknown): string => STALE_LINE3[staleLevel3(stale) ?? "unknown"];

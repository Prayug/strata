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
  if (s < 60) return `${Math.round(s)} s`;
  if (s < 3600) return `${Math.floor(s / 60)} min${s % 60 >= 1 ? ` ${Math.round(s % 60)} s` : ""}`;
  return `${Math.floor(s / 3600)} h${Math.round((s % 3600) / 60) ? ` ${Math.round((s % 3600) / 60)} min` : ""}`;
}

/** The kind of a library entry in a word. */
export const KIND_WORD: Record<string, string> = { study: "study", backtest: "backtest", conversation: "conversation", notebook: "notebook", run: "run" };

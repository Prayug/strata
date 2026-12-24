/* What the list of a result shows: which rows, in which order. The choices themselves live in the address (../choice). */
import type { TradeRow } from "@/pages/v12/api";

export type Dir = "up" | "down";
export interface Sort { key: string; dir: Dir }

/** "-pnl" is largest first, "pnl" smallest first. */
export const sortFrom = (raw: string | null, fallback: string): Sort => {
  const s = raw || fallback;
  return s.startsWith("-") ? { key: s.slice(1), dir: "down" } : { key: s, dir: "up" };
};
/** A choice named in the address, if it is one of those that are offered. */
export const among = (x: string | null, offered: readonly string[]) => (x !== null && offered.includes(x) ? x : null);
export const sortTo = (s: Sort) => (s.dir === "down" ? `-${s.key}` : s.key);
/** A click on a column: its own natural first order, then the other way round. */
export const flip = (now: Sort, key: string, first: Dir): Sort => (now.key === key ? { key, dir: now.dir === "down" ? "up" : "down" } : { key, dir: first });

export type TradeShow = "all" | "won" | "lost";
export interface TradeChoice { show: TradeShow; position: string | null; exit: string | null; rule: string | null; find: string; sort: Sort }

const MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"];
const WEEKDAYS = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];
interface Parts { y: string; m: number; d: number; w: string }

/** One word of what was typed against a date: null when it is no part of a date. A year may be unfinished ("20"); a day and a month are whole. */
function wordMatches(t: string, p: Parts, last: boolean): boolean | null {
  const year = (x: string) => (x.length === 2 && !last ? p.y.slice(2) === x : p.y.startsWith(x)), num = (x: string, of: number) => x === "" || (last && x === "0") || Number(x) === of;
  let g = /^(\d{4})(?:[-/](\d{0,2})(?:[-/](\d{0,2}))?)?$/.exec(t);
  if (g) return p.y === g[1] && num(g[2] ?? "", p.m) && num(g[3] ?? "", p.d);
  if ((g = /^(\d{1,2})[-/](\d{4})$/.exec(t))) return Number(g[1]) === p.m && p.y === g[2];
  if ((g = /^(\d{1,2})[-/](\d{0,2})(?:[-/](\d{0,4}))?$/.exec(t))) return Number(g[1]) === p.m && num(g[2], p.d) && (!g[3] || (g[3].length === 2 && g[3] !== "20" ? p.y.slice(2) === g[3] : p.y.startsWith(g[3])));
  if ((g = /^(\d{1,2})(st|nd|rd|th)?$/.exec(t))) return Number(g[1]) === p.d;
  if (/^\d{3}$/.test(t)) return year(t);
  if (/^[a-z]+$/.test(t)) {
    const some = [...MONTHS, ...WEEKDAYS].some((x) => x.startsWith(t) || (t === "sept" && x === "september"));
    return some ? MONTHS[p.m - 1].startsWith(t) || p.w.startsWith(t) : null;
  }
  return null;
}

/** Whether a date is what was typed: "9 Apr 2025", "April", "Mon", "4/9/2025" (the month first), "2025-04", "2025". Every word is a whole part of the
    date, so the 9th is not the 19th; the last one may still be unfinished while it is typed. */
export function dateMatches(iso: string, typed: string): boolean {
  const words = typed.trim().toLowerCase().replace(/([a-z])[-.]/g, "$1 ").replace(/-(?=[a-z])/g, " ").replace(/,/g, " ").split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const day = iso.slice(0, 10), [y, m, d] = day.split("-"), p: Parts = { y, m: Number(m), d: Number(d), w: WEEKDAYS[new Date(`${day}T00:00:00Z`).getUTCDay()] };
  return words.every((t, i) => {
    const last = i === words.length - 1;
    // "9 Apr 2" and "9 Apr 20": after a day and a month a number is the beginning of a year
    if (last && i > 1 && /^\d{1,3}$/.test(t)) return p.y.startsWith(t) || (t.length === 2 && p.y.slice(2) === t);
    return wordMatches(t, p, last) === true;
  });
}

export function chooseTrades<T extends TradeRow & { exit_reason?: string | null }>(rows: T[], c: TradeChoice): T[] {
  const kept = rows.filter((r) =>
    (c.show === "all" || (c.show === "won" ? r.pnl > 0 : r.pnl < 0)) && (!c.position || r.position === c.position)
    && (!c.exit || r.exit_kind === c.exit) && (!c.rule || r.exit_reason === c.rule) && dateMatches(r.date, c.find));
  const by = c.sort.dir === "down" ? -1 : 1;
  return kept.sort((a, b) => (c.sort.key === "pnl" ? by * ((a.pnl ?? 0) - (b.pnl ?? 0)) : by * (a.date < b.date ? -1 : a.date > b.date ? 1 : 0)) || by * (a.n - b.n));
}

export type Said = "hit" | "miss" | "unknown" | null;
export interface DayRow { date: string; said: Said; value: number | null; moves: (number | null)[] }
export interface DayChoice { show: "all" | "hit" | "miss" | "unknown"; find: string; sort: Sort }

/** `sort.key` is "date", "value", "m0" (a move, as it is) or "s0" (a move by its size, whichever way it went). A day without the
    value goes last whatever the order: it is not the smallest, it is not known. */
export function chooseDays(rows: DayRow[], c: DayChoice): DayRow[] {
  const at = (r: DayRow): number | null => {
    if (c.sort.key === "value") return r.value;
    const m = /^([ms])(\d)$/.exec(c.sort.key);
    if (!m) return null;
    const x = r.moves[+m[2]] ?? null;
    return x === null ? null : m[1] === "s" ? Math.abs(x) : x;
  };
  const by = c.sort.dir === "down" ? -1 : 1;
  const days = (a: DayRow, b: DayRow) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0);
  return rows.filter((r) => (c.show === "all" || r.said === c.show) && dateMatches(r.date, c.find)).sort((a, b) => {
    if (c.sort.key === "date") return by * days(a, b);
    const x = at(a), y = at(b);
    if (x === null || y === null) return x === y ? days(a, b) : x === null ? 1 : -1;
    return by * (x - y) || days(a, b);
  });
}

/* What the list of a result shows and which row is open, kept in the address: a filter, an order and an open trade survive
   Back, a reload and quitting, and a link to "the worst loss, on its chart" is just the address. */
import type { TradeRow } from "@/pages/v12/api";

export type Dir = "up" | "down";
export interface Sort { key: string; dir: Dir }

/** "-pnl" is largest first, "pnl" smallest first. */
export const sortFrom = (raw: string | null, fallback: string): Sort => {
  const s = raw || fallback;
  return s.startsWith("-") ? { key: s.slice(1), dir: "down" } : { key: s, dir: "up" };
};
export const sortTo = (s: Sort) => (s.dir === "down" ? `-${s.key}` : s.key);
/** A click on a column: its own natural first order, then the other way round. */
export const flip = (now: Sort, key: string, first: Dir): Sort => (now.key === key ? { key, dir: now.dir === "down" ? "up" : "down" } : { key, dir: first });

/** The address with these choices changed; a choice at its default leaves the address. */
export function patch(params: URLSearchParams, change: Record<string, string | null | undefined>): URLSearchParams {
  const next = new URLSearchParams(params);
  for (const [k, v] of Object.entries(change)) { if (v === null || v === undefined || v === "") next.delete(k); else next.set(k, v); }
  return next;
}

export type TradeShow = "all" | "won" | "lost";
export interface TradeChoice { show: TradeShow; position: string | null; exit: string | null; rule: string | null; find: string; sort: Sort }

const MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];
/** Whether a date matches what was typed: "2025-04", "9 apr", "apr 2025", "2025". */
export function dateMatches(iso: string, typed: string): boolean {
  const q = typed.trim().toLowerCase().replace(/,/g, " ").replace(/\s+/g, " ");
  if (!q) return true;
  const [y, m, d] = iso.slice(0, 10).split("-");
  const words = `${Number(d)} ${MONTHS[Number(m) - 1]} ${y}`;
  return iso.includes(q) || words.includes(q) || `${MONTHS[Number(m) - 1]} ${Number(d)} ${y}`.includes(q);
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

/* Small helpers of the comparison page (route /compare): short names for the compared results, a pair seen from either
   side, round bounds for a shared value axis, a New York market time as unix seconds, and the types of the fields the
   comparison route adds to CONTRACT C.
   Nothing here calculates a figure: the server does; these only choose, orient and lay out what it returned. */
import type { CompareView, CostGrid, Pair } from "../api";
import { timeNY } from "../format";

/** What the comparison route returns beyond CONTRACT C (all optional, so an older server still draws the page): each item's
    short name, its plan in a few words and the number of sessions it traded; the cost grid over the common sessions; and
    which strategy limits the sessions all of them traded. */
export type CmpItem = CompareView["items"][number] & {
  name?: string; what?: string; sessions?: number;
  /** where the result comes from, when the server gives it: when it was made, the engine that made it, and the id of the
      earlier result it is a run-again of (absent on an older server: the page then says nothing about origin) */
  created?: string | null; engine_version?: string | null; run_again_from?: string | null;
};
/** CONTRACT C-4: the sessions only one compared result traded, per result (id, label, how many, their net in dollars) */
export interface Uncommon { id: string; label: string; sessions: number; net: number }
export interface CommonLimit { id: string; own_sessions: number; common: number; others: number; others_count: number; text: string }
export type CmpView = Omit<CompareView, "items" | "cost_grid"> & {
  items: CmpItem[];
  cost_grid: (CostGrid & { common?: Record<string, number[][]> }) | null;
  common_limit?: CommonLimit | null;
  /** strategies whose result is the same on every common session, so that their curves lie on one another there */
  same_on_common?: SameOn[];
  /** C-4: what each result made on the sessions only it traded, and the server's one sentence about it (absent on an older server) */
  uncommon?: Uncommon[] | null;
  uncommon_words?: string | null;
};

/** The colour index of each result: the switched-on ones take the palette's colours in the order of the ids, so that the
    first eight switched on are always drawn whatever their place in the address; a switched-off result has none (-1). */
export function colourSlots(ids: string[], off: ReadonlySet<string>): Map<string, number> {
  const out = new Map<string, number>();
  let k = 0;
  for (const id of ids) out.set(id, off.has(id) ? -1 : k++);
  return out;
}

/** The switched-off results as kept in the address (?off=a,b): only ids that are compared, in the order of the ids. */
export function readOff(ids: string[], param: string | null): Set<string> {
  const named = new Set((param || "").split(",").map((s) => s.trim()).filter(Boolean));
  return new Set(ids.filter((i) => named.has(i)));
}

/** Where a compared result comes from, in a few words, from the fields the server gives: "run again of B", "original
    (run again as B)", the engine and the day it was made. "" when the server gives none of them. */
export function originWords(it: CmpItem, items: CmpItem[], names: Record<string, string>, day: (s: string) => string): string {
  const bits: string[] = [];
  const from = it.run_again_from || null;
  const again = items.filter((o) => o.id !== it.id && o.run_again_from === it.id).map((o) => names[o.id] || o.id);
  if (from) bits.push(items.some((o) => o.id === from) ? `run again of ${names[from] || from}` : "run again of an earlier result");
  else if (again.length) bits.push(`original (run again as ${again.join(", ")})`);
  if (it.engine_version) bits.push(`engine ${it.engine_version}`);
  if (it.created) bits.push(`made ${day(it.created)}`);
  return bits.join(", ");
}

/** Strategies whose result is the same on every common session: the server's sentence, and (from a newer server) the
    members' names and the number of sessions, so that a page that draws only some of them can name only those. */
export interface SameOn { ids: string[]; text: string; names?: string[]; sessions?: number }

/** The sentence of a group of identical strategies for the members that are drawn: the server's own sentence when all are,
    the same sentence naming only the drawn ones when at least two are (and the server gave their names), else null. */
export function sameOnText(s: SameOn, drawn: (id: string) => boolean): string | null {
  const at = s.ids.map((id, k) => (drawn(id) ? k : -1)).filter((k) => k >= 0);
  if (at.length === s.ids.length) return s.text;
  if (at.length < 2 || !s.names || s.names.length !== s.ids.length || typeof s.sessions !== "number") return null;
  const ns = at.map((k) => s.names![k]);
  const who = `${ns.slice(0, -1).join(", ")} and ${ns[ns.length - 1]}`;
  const n = s.sessions;
  return `${who} had the same result on every one of these ${n.toLocaleString("en-US")} session${n !== 1 ? "s" : ""}, `
    + "so their lines lie on one another.";
}

/** The parts of a label separated by commas outside brackets: "A (x, y), 3% slippage" gives ["A (x, y)", "3% slippage"]. */
function topParts(s: string): string[] {
  const out: string[] = [];
  let depth = 0, cur = "";
  for (const ch of s) {
    if (ch === "(" || ch === "[") depth++;
    if (ch === ")" || ch === "]") depth = Math.max(0, depth - 1);
    if (ch === "," && depth === 0) { out.push(cur.trim()); cur = ""; continue; }
    cur += ch;
  }
  out.push(cur.trim());
  return out.filter(Boolean);
}

/** Short names for labels that are long questions: the first part of each when those tell them apart, else each label
    without the parts all of them share, else the labels themselves; then without a closing bracketed description when the
    names stay distinct. The server gives the same names (CmpItem.name); this is the fallback. Always distinct. */
export function shortNames(labels: string[]): string[] {
  const parts = labels.map(topParts);
  const distinct = (xs: string[]) => xs.every(Boolean) && new Set(xs).size === xs.length;
  let out = labels.slice();
  const firsts = parts.map((p) => p[0] ?? "");
  if (labels.length > 1 && distinct(firsts)) out = firsts;
  else if (labels.length > 1) {
    const shared = (parts[0] ?? []).filter((x) => parts.every((p) => p.includes(x)));
    const rest = parts.map((p) => p.filter((x) => !shared.includes(x)).join(", "));
    if (distinct(rest)) out = rest;
  }
  // "Strategy A (follow the candle)" -> "Strategy A" when the names stay distinct (the plan line says what each does)
  const bare = out.map((s) => s.replace(/\s*\([^()]*\)$/, "").trim());
  if (labels.length > 1 && distinct(bare)) out = bare;
  const seen = new Map<string, number>();
  return out.map((s, i) => {
    const name = s || labels[i] || `Backtest ${i + 1}`;
    const k = (seen.get(name) ?? 0) + 1;
    seen.set(name, k);
    return k > 1 ? `${name} (${k})` : name;
  });
}

/** A pair seen from x's side: "x minus y". Null when the pair is not in the list. */
export interface Oriented {
  x: string; y: string; n: number; mean: number | null; lo: number | null; hi: number | null;
  xBetter: number; yBetter: number; ties: number; verdict: string; pValue: number | null;
  top: { date: string; x: number; y: number; difference: number }[];
}
export function orient(pairs: Pair[], x: string, y: string): Oriented | null {
  const p = pairs.find((q) => (q.a === x && q.b === y) || (q.a === y && q.b === x));
  if (!p) return null;
  const same = p.a === x;
  const s = same ? 1 : -1;
  const iv = Array.isArray(p.interval_95) && p.interval_95.length === 2 && p.interval_95.every((v) => typeof v === "number") ? p.interval_95 : null;
  return {
    x, y, n: p.n,
    mean: typeof p.mean_difference === "number" ? s * p.mean_difference : null,
    lo: iv ? (same ? iv[0] : -iv[1]) : null,
    hi: iv ? (same ? iv[1] : -iv[0]) : null,
    xBetter: same ? p.a_better : p.b_better,
    yBetter: same ? p.b_better : p.a_better,
    ties: p.ties,
    verdict: p.verdict,
    pValue: typeof p.p_value === "number" ? p.p_value : null,
    top: (p.top_sessions || []).map((t) => ({ date: t.date, x: same ? t.a : t.b, y: same ? t.b : t.a, difference: s * t.difference })),
  };
}

/** Round bounds around values (and zero) for a value axis shared by several small charts. */
export function niceBounds(values: number[]): { min: number; max: number } {
  const xs = values.filter((v) => Number.isFinite(v));
  let lo = Math.min(0, ...xs), hi = Math.max(0, ...xs);
  if (lo === hi) { lo -= 1; hi += 1; }
  const raw = (hi - lo) / 4;
  const p = 10 ** Math.floor(Math.log10(raw));
  const m = raw / p;
  const step = (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * p;
  return { min: Math.floor(lo / step) * step, max: Math.ceil(hi / step) * step };
}

/** Unix seconds of a New York market time "HH:MM" on a calendar date "YYYY-MM-DD" (null when it cannot be read). */
export function nyUnix(date: string, hhmm: string): number | null {
  const d = /^(\d{4})-(\d{2})-(\d{2})/.exec(date || "");
  const t = /^(\d{2}):(\d{2})/.exec(hhmm || "");
  if (!d || !t) return null;
  for (const offset of [5, 4]) {          // New York is five hours behind UTC in winter, four in summer
    const u = Date.UTC(+d[1], +d[2] - 1, +d[3], +t[1] + offset, +t[2]) / 1000;
    if (timeNY(u) === `${t[1]}:${t[2]}`) return u;
  }
  return null;
}

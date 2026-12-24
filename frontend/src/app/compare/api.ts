/* Several backtests side by side, as GET /api/lib/compare answers (backend/strata/plan/sidebyside.py). Letters stay with a
   strategy while others are switched off, days are left out, or other costs are looked at. */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { qs, type CostSetting, type Pair, type Scope } from "@/pages/v12/api";
import type { WhatIfView } from "../result/WhatIf";

export interface Everyone { id: string; letter: string; name: string; title: string; on: boolean; symbol: string; asset_class?: string | null; costs_setting: CostSetting; tested: Tested }
export interface Tested { start: string | null; end: string | null; sessions: number | null }
export interface Item extends Omit<Everyone, "on"> {
  net: number | null; trades: number; sessions: number; subtitle?: string; recosted: boolean; recost: { ok: boolean; why: string };
  could_not: { count: number; reasons: { words: string; count: number }[] };
  what_if: WhatIfView | null;
  stale?: { level?: string } | null;
}
export interface Every {
  days: number; total_difference: number; mean_difference: number | null; interval_95: [number, number] | null; p_value: number | null; p_adjusted?: number;
  left_out: number; a_only: number; b_only: number; both: number; neither: number; same_trades?: boolean;
  largest: { date: string; difference: number; without: number } | null; words: string | null; day_words: string | null;
}
export interface Days { dates: string[]; pnl: Record<string, (number | null)[]>; state: Record<string, string> }
export interface SideBySide {
  all: Everyone[]; items: Item[]; without: string[];
  scopes: { full: Scope; common: Scope };
  pairs: (Pair & { every: Every | null })[];
  days: Days;
  tested: Tested & { same: boolean };
  conclusion: { lead: string; second: string | null; why: string | null };
  notes: string[];
  same_on_common: { ids: string[]; names: string[]; sessions: number; text: string }[];
}

export function useSideBySide(ids: string[], o: { off?: string[]; without?: string[]; slippage?: number | null }) {
  const params = { ids: ids.join(","), off: o.off?.join(",") || undefined, without: o.without?.join(",") || undefined, slippage_percent: o.slippage ?? undefined };
  return useQuery({
    queryKey: ["v12", "side", params], queryFn: () => api.get<SideBySide>(`/api/lib/compare${qs(params)}`),
    enabled: ids.length >= 2 && ids.length <= 12, placeholderData: keepPreviousData, staleTime: 5 * 60_000, retry: false,
  });
}

/** Which of the eight colours each strategy wears: its own place in the address, so switching one off never repaints another.
    With more than eight, one that is switched on takes a colour that a switched-off one has free; -1 is none. */
export function colourOf(ids: string[], off: string[], most = 8): Map<string, number> {
  const out = new Map(ids.map((id, i) => [id, i < most && (ids.length <= most || !off.includes(id)) ? i : -1]));
  const taken = new Set([...out.values()]);
  const free = Array.from({ length: most }, (_, i) => i).filter((i) => !taken.has(i));
  for (const id of ids.slice(most)) if (!off.includes(id)) out.set(id, free.shift() ?? -1);
  return out;
}

/* ------------------------------------------------------------------------------------------------ one pair, day by day */
/** t traded, n its rule did not ask for a trade, x it asked and could not be traded, u not known which of the two. */
export type State = "t" | "n" | "x" | "u";
export interface PairDay { date: string; x: number | null; y: number | null; sx: State; sy: State; gap: number | null }
export type PairShow = "all" | "both" | "x" | "y";

/** Every day either of the two traded or wanted to. The gap counts $0 for a day a rule chose not to trade, and is not given for
    a day one of them wanted to trade and could not. */
export function pairDays(d: Days, x: string, y: string): PairDay[] {
  const px = d.pnl[x] ?? [], py = d.pnl[y] ?? [], sx = d.state[x] ?? "", sy = d.state[y] ?? "";
  const out: PairDay[] = [];
  d.dates.forEach((date, i) => {
    const a = (sx[i] ?? "u") as State, b = (sy[i] ?? "u") as State;
    if (a === "n" && b === "n") return;
    const vx = px[i] ?? null, vy = py[i] ?? null;
    const known = (s: State) => s === "t" || s === "n";
    out.push({ date, x: vx, y: vy, sx: a, sy: b, gap: known(a) && known(b) ? Math.round(((vx ?? 0) - (vy ?? 0)) * 100) / 100 : null });
  });
  return out;
}

/** What happened at one moment shares one line on the chart: "Both long 09:30", or "A long, B short 09:30" where they differ. */
export function sameMoment(acts: { t: number; who: string; what: string; clock: string }[]): { t: number; label: string }[] {
  const at = new Map<number, typeof acts>();
  for (const a of acts) at.set(a.t, [...(at.get(a.t) ?? []), a]);
  return [...at].map(([t, xs]) => {
    const alike = xs.length > 1 && xs.every((x) => x.what === xs[0].what);
    const said = alike ? `Both ${xs[0].what}` : xs.map((x) => (x.who ? `${x.who} ${x.what}` : x.what.charAt(0).toUpperCase() + x.what.slice(1))).join(", ");
    return { t, label: `${said} ${xs[0].clock}` };
  });
}

/** A pair as seen from x: the server stores each pair once. */
export function every(pairs: SideBySide["pairs"], x: string, y: string): { e: Every | null; flip: boolean; pair: SideBySide["pairs"][number] | null } {
  const p = pairs.find((q) => (q.a === x && q.b === y) || (q.a === y && q.b === x)) ?? null;
  return { e: p?.every ?? null, flip: !!p && p.a !== x, pair: p };
}

/** Money made or lost so far on each day of the list, carried over days without a trade: a line that is flat while a rule waits. */
export function running(d: Days, id: string, keep: Set<string> | null): [string, number][] {
  let sum = 0;
  const out: [string, number][] = [];
  d.dates.forEach((date, i) => { if (keep && !keep.has(date)) return; sum += d.pnl[id]?.[i] ?? 0; out.push([date, Math.round(sum * 100) / 100]); });
  return out;
}

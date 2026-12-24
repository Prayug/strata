/* Several backtests side by side, as GET /api/lib/compare answers (backend/strata/plan/sidebyside.py). Letters stay with a
   strategy while others are switched off, days are left out, or other costs are looked at. */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { qs, type CostSetting, type Pair, type Scope } from "@/pages/v12/api";
import { listed, moneyTrade } from "@/pages/v12/format";
import type { WhatIfView } from "../result/WhatIf";

export interface Everyone { id: string; letter: string; name: string; title: string; on: boolean; symbol: string; asset_class?: string | null; costs_setting: CostSetting; tested: Tested }
export interface Tested { start: string | null; end: string | null; sessions: number | null }
export interface Item extends Omit<Everyone, "on"> {
  net: number | null; trades: number; sessions: number; subtitle?: string; recosted: boolean; recost: { ok: boolean; why: string };
  /** Why it made no trade at all. */
  none: string | null;
  /** The times there was no price or no market for a trade it wanted, and the times its own limits (a position still open, an empty account) kept it out. */
  could_not: Reasons; held: Reasons;
  what_if: WhatIfView | null;
  stale?: { level?: string } | null;
}
export interface Reasons { count: number; reasons: { words: string; count: number }[] }
export interface Every {
  days: number; total_difference: number; mean_difference: number | null; interval_95: [number, number] | null; p_value: number | null; p_adjusted?: number;
  /** Days on which one of the two could not trade, and the ones a trade opened on such a day ended on. `lag`: for how many days a trade can stay open. */
  left_out: number; left_out_dates?: string[]; lag?: number; a_only: number; b_only: number; both: number; neither: number; same_trades?: boolean;
  /** Why nothing is said about chance of this gap: too few days, or a rare large loss or win that decides it has hardly come. */
  luck?: string | null;
  largest: { date: string; difference: number; without: number } | null; words: string | null; day_words: string | null;
}
export interface Days { dates: string[]; pnl: Record<string, (number | null)[]>; state: Record<string, string> }
/** The figures of one choice of days; `what_if` is its other costs and its total without the best trades, on the same days and at the same costs. */
export type SideScope = Omit<Scope, "items"> & { items: Record<string, Scope["items"][string] & { what_if?: WhatIfView | null }>; fall?: string | null };
export interface SideBySide {
  all: Everyone[]; items: Item[]; without: string[];
  scopes: { full: SideScope; common: SideScope };
  pairs: (Pair & { every: Every | null; no_every?: string | null })[];
  days: Days;
  tested: Tested & { same: boolean };
  conclusion: { lead: string; second: string | null; why: string | null };
  notes: string[];
  same_on_common: { ids: string[]; names: string[]; sessions: number; text: string }[];
}

/** Studies that count how often, on the days all of them counted (backend/strata/plan/together.py): the same address answers with this for them. */
export interface Share { k: number; n: number; percent: number | null; range: [number, number] | null }
export interface StudySide {
  id: string; letter: string; who: string; symbol: string; title: string; question?: string | null; plan?: unknown; stale?: { level?: string } | null;
  /** what was asked, then the simpler rule it is held against on the same days */
  counts: { name: string | null; own: Share; common: Share }[];
  /** days it counted and not every other one did */
  only_here: number;
}
export interface Together {
  kind: "study"; items: StudySide[]; common: { days: number; first: string | null; last: string | null };
  pair: { both: number; neither: number; only_first: number; only_second: number; p_value: number | null;
    /** one of the two is the other with a condition added: the days the condition leaves out */
    left_out: { kept_by: 0 | 1; days: number; shares: ({ name: string | null } & Share)[]; p_value: number | null } | null } | null;
  conclusion: { lead: string; second: string | null; why: string | null };
  /** newest first: the day, then 1 or 0 for each: was it right */
  rows: [string, ...(0 | 1)[]][];
}
export const isStudies = (v: SideBySide | Together | undefined): v is Together => (v as Together | undefined)?.kind === "study";
export type StudyShow = "all" | "part" | "first" | "second";
/** The days on which two of them part, or on which one alone was right. */
export const studyRows = (rows: Together["rows"], show: StudyShow) => (show === "all" ? rows : rows.filter(([, a, b]) => a !== b && (show === "part" || (show === "first" ? a === 1 : b === 1))));

export function useSideBySide(ids: string[], o: { off?: string[]; without?: string[]; slippage?: number | null }) {
  const params = { ids: ids.join(","), off: o.off?.join(",") || undefined, without: o.without?.join(",") || undefined, slippage_percent: o.slippage ?? undefined };
  return useQuery({
    queryKey: ["v12", "side", params], queryFn: () => api.get<SideBySide | Together>(`/api/lib/compare${qs(params)}`),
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

/** What each was tested on, for the line above the answer: one stretch when all share it, else every strategy's own; with more than three
    stretches the table under it lists them. `range` writes the dates, `days` the number of them. */
export function testedOn(v: Pick<SideBySide, "tested" | "items">, range: (a: string, b: string) => string, days: (n: number) => string): string[] {
  const said = (t: Tested) => (t.start && t.end ? `${range(t.start, t.end)}${t.sessions ? `, ${days(t.sessions)}` : ""}` : "");
  if (v.tested?.same !== false) return v.tested ? [said(v.tested)].filter(Boolean) : [];
  const by = new Map<string, string[]>();
  for (const i of v.items) by.set(said(i.tested), [...(by.get(said(i.tested)) ?? []), i.letter]);
  if (by.size > 3 || by.has("")) return ["tested over different periods"];
  return [...by].map(([when, who]) => `${listed(who)}: ${when}`);
}

/* ------------------------------------------------------------------------------------------------ one pair, day by day */
/** t traded, n its rule did not ask for a trade, l its own limits kept it out, x it asked and there was no price or no market, o it was not tested on
    that day, u not known which. */
export type State = "t" | "n" | "l" | "x" | "o" | "u";
export interface PairDay { date: string; x: number | null; y: number | null; sx: State; sy: State; gap: number | null }
export type PairShow = "all" | "both" | "x" | "y";

/** Every day either of the two traded or could not. The gap counts $0 for a day a rule sat out or its own limits kept it out, and is not
    given for a day one of them could not trade or one that is left out with it (`out`). */
export function pairDays(d: Days, x: string, y: string, out: string[] = []): PairDay[] {
  const px = d.pnl[x] ?? [], py = d.pnl[y] ?? [], sx = d.state[x] ?? "", sy = d.state[y] ?? "";
  const days: PairDay[] = [], idle = (s: State) => s === "n" || s === "l", quiet = (s: State) => idle(s) || s === "o", gone = new Set(out);
  d.dates.forEach((date, i) => {
    const a = (sx[i] ?? "u") as State, b = (sy[i] ?? "u") as State;
    if (quiet(a) && quiet(b)) return;
    const vx = px[i] ?? null, vy = py[i] ?? null;
    const known = (s: State) => s === "t" || idle(s);
    days.push({ date, x: vx, y: vy, sx: a, sy: b, gap: known(a) && known(b) && !gone.has(date) ? Math.round(((vx ?? 0) - (vy ?? 0)) * 100) / 100 : null });
  });
  return days;
}

/** What a strategy's day comes to at the slippage that was chosen. It stands beside the trade, which is always written as it was run; null when that is the same. */
export function atChosen(it: Pick<Item, "recosted" | "costs_setting"> | undefined, made: number | null, slippage: number | null, trades: number): string | null {
  if (slippage === null || made === null || !it?.recosted || it.costs_setting.slippage_percent === slippage) return null;
  return `That is as it was run. At ${slippage}% slippage ${trades > 1 ? `the ${trades} trades of that day` : "it"} ${made < 0 ? "lost" : "made"} ${moneyTrade(Math.abs(made))}${trades > 1 ? " together" : ""}.`;
}

/** Whether at least two traded and there is a day on which all of these did: without one there is nothing to show for "only the days all traded". */
export const shareDays = (v: SideBySide): boolean => v.items.filter((i) => i.trades > 0).length > 1 && v.scopes.common.sessions > 0;

/** The futures trades opened on a trade date: the day a comparison counts them on, also when they were held for days (`trade_date` is the exit's). */
export const openedOn = <T extends { trade_date: string; entry_trade_date?: string | null }>(trades: T[], date: string) => trades.filter((t) => (t.entry_trade_date ?? t.trade_date) === date);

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

/** What a pair's gap says about chance, in the words of its tooltip; nothing where too little is known to say anything. */
export function chanceOf(e: Every | null, limit = 0.05): { clear: boolean; words: string } {
  if (!e) return { clear: false, words: "not compared day by day" };
  if (e.same_trades) return { clear: false, words: "the same trades at different costs: the gap is certain" };
  if (e.luck) return { clear: false, words: e.luck.charAt(0).toLowerCase() + e.luck.slice(1).replace(/\.$/, "") };
  if (typeof e.p_adjusted !== "number") return { clear: false, words: "how often chance alone gives this gap cannot be said" };
  const clear = e.p_adjusted < limit;
  return { clear, words: clear ? "more than chance alone often gives" : "chance alone often gives a gap this size" };
}

/** Money made or lost so far on each day of the list, carried over days without a trade: a line that is flat while a rule waits. */
export function running(d: Days, id: string, keep: Set<string> | null): [string, number][] {
  let sum = 0;
  const out: [string, number][] = [];
  d.dates.forEach((date, i) => { if (keep && !keep.has(date)) return; sum += d.pnl[id]?.[i] ?? 0; out.push([date, Math.round(sum * 100) / 100]); });
  return out;
}

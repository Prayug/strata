/* What a futures result lists and draws, read from its stored record: the outcome of each day or trade in words, which rows a filter
   leaves, and the same trades in other cases. The arithmetic here only adds up trades the engine calculated. */
import { date as fmtDate, listed, plural } from "@/pages/v12/format";
import type { FPart, FResult, FTrade } from "../api";
import { dateMatches, type Sort } from "../../result/desk";

const ok = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);

/** "09:31" of a moment as the server writes it, "2026-12-11 09:31" or with a T. */
export const hm = (s: string | null | undefined) => (s ? s.slice(11, 16) : "");

/** "4 Nov, 5 Nov and 3 more": the dates behind a count, the first few by name. */
export function someDates(dates: string[] | undefined, say: (d: string) => string, most = 6): string {
  const d = dates ?? [], more = d.length - most;
  if (!d.length) return "";
  if (more > 1) return `${d.slice(0, most).map(say).join(", ")} and ${more} more`;
  return listed(d.map(say));
}

/* ------------------------------------------------------------------------------------------------ trades */
export const CLOSED: Record<string, string> = {
  stop: "Stop", target: "Target", flat_at: "Closed at the set time", session_end: "End of the day", max_minutes: "Time limit", roll: "Contract change", roll_flat: "Contract change", daily_loss_limit: "Daily loss limit",
  end_of_data: "End of the data", data_end_early: "The day’s bars ended early", trail: "Trailing stop", break_even: "Break-even stop",
};
/** How a trade was closed, in a word or two. `guessed`: the months of a joined history whose changes were found by the size of a price jump alone. */
export const wayOut = (reason: string | null | undefined, guessed: boolean) => (guessed && /^roll/.test(reason ?? "") ? "Possible contract change" : CLOSED[reason ?? ""] ?? cap(String(reason ?? "closed").replace(/_/g, " ")));
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const AT: Record<string, string> = { stop: "the stop", target: "a target", trail: "the trailing stop", break_even: "the break-even stop", flat_at: "the set time", session_end: "the end of the day", max_minutes: "the time limit",
  daily_loss_limit: "the daily loss limit", end_of_data: "the end of the data", data_end_early: "the last bar of the day" };
const IN_A_BAR = ["stop", "target", "trail", "break_even"];   // reached at a moment inside a bar; the others at the bar's end
const price = (x: number) => x.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

/** " on Wed 9 Sep" beside a time of a trade that is listed under another date: a trading day begins at 18:00 the evening before. Both times get
    their date as soon as one needs it. */
export function onDay(t: Pick<FTrade, "entry_ny" | "exit_ny" | "trade_date">, at: string | null): string {
  if (!at || ![t.entry_ny, t.exit_ny].some((x) => x && x.slice(0, 10) !== t.trade_date)) return "";
  const d = at.slice(0, 10);
  return ` on ${["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][new Date(`${d}T12:00:00Z`).getUTCDay()]} ${fmtDate(d).replace(/ \d{4}$/, "")}`;
}

const DIAL = new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
/** "18:30 on Sun 6 Dec" for a moment (UTC) of the evening before the trading day it is listed under, New York time; null for one of the day itself. */
export function enteredOn(time: string | null | undefined, day: string): string | null {
  if (!time) return null;
  const p = Object.fromEntries(DIAL.formatToParts(new Date(time)).map((x) => [x.type, x.value])), at = `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute}`;
  const on = onDay({ entry_ny: at, exit_ny: null, trade_date: day }, at);
  return on && `${hm(at)}${on}` || null;
}

/** The end of a trade in a sentence or two; one closed in parts names each part with its own price, because their average is no price anyone was paid. */
export function ended(t: FTrade, guessed: boolean): string {
  const parts = t.parts ?? [], at = (reason: string | null, ny: string | null) => `${IN_A_BAR.includes(reason ?? "") ? `${onDay(t, ny) ? `${onDay(t, ny)},` : ""} in the bar that ended at ${hm(ny)}` : ` at ${hm(ny)}${onDay(t, ny)}`}`;
  if (parts.length < 2) {
    const r = t.exit_reason ?? "";
    return IN_A_BAR.includes(r) ? `The ${r === "stop" || r === "target" ? r : AT[r].slice(4)} was reached${at(r, t.exit_ny)}.` : `${wayOut(r, guessed)}${at(r, t.exit_ny)}.`;
  }
  const how = (p: FPart) => `closed at ${AT[p.reason] ?? (guessed ? "a possible contract change" : "the contract change")}, ${price(p.price)},${at(p.reason, p.ny)}`;
  return parts.map((p, i) => (i < parts.length - 1 ? `${plural(p.contracts, "contract")} ${p.contracts === 1 ? "was" : "were"}` : p.contracts === 1 ? "The last was" : `The last ${p.contracts} were`) + ` ${how(p)}.`).join(" ");
}
export interface TradeChoice { show: string; exit: string | null; session: string | null; find: string; sort: Sort }

export function chooseTrades(rows: FTrade[], c: TradeChoice): FTrade[] {
  const by = c.sort.dir === "down" ? -1 : 1;
  const kept = rows.filter((t) => (c.show === "all" || (c.show === "won" ? t.pnl > 0 : c.show === "lost" ? t.pnl <= 0 : t.ambiguous)) && (!c.exit || t.exit_reason === c.exit) && (!c.session || t.session === c.session) && dateMatches(t.trade_date, c.find));
  return kept.sort((a, b) => (c.sort.key === "pnl" ? by * (a.pnl - b.pnl) : by * (a.entry_time < b.entry_time ? -1 : a.entry_time > b.entry_time ? 1 : 0)) || by * (a.id - b.id));
}

export interface Case { id: string; label: string; net: number; asked?: boolean; gap?: boolean; hint?: string }
/** The result in other cases: the unclear bars the other way round, before costs, and without its best trades. */
export function casesOf(r: FResult): Case[] {
  const f = r.figures ?? {}, net = f.net_pnl, ts = r.trades ?? [];
  if (!ok(net)) return [];
  const rows: Case[] = [{ id: "asked", label: "As it was run", net, asked: true }];
  if ((r.ambiguous?.trades ?? 0) > 0 && ok(r.bounds?.net_pnl_optimistic)) rows.push({ id: "other", label: "Unclear bars as targets", net: r.bounds!.net_pnl_optimistic!, hint: "Where one bar held both the stop and the target, the target is taken as reached first" });
  if (ok(f.before_costs)) rows.push({ id: "free", label: "Before any cost", net: f.before_costs, hint: "No commission and no slippage" });
  const best = [...ts].sort((a, b) => b.pnl - a.pnl);
  for (const k of [1, 3]) {
    if (ts.length >= 10) rows.push({ id: `best${k}`, label: k === 1 ? "Without its best trade" : "Without its best three", net: net - best.slice(0, k).reduce((s, t) => s + t.pnl, 0), gap: k === 1, hint: `Left out: ${best.slice(0, k).map((t) => t.trade_date).join(", ")}` });
  }
  return rows;
}

/* ------------------------------------------------------------------------------------------------ the rows of a study */
export interface Outcome { key: string; label: string; one: string; tone?: "hit" | "miss" }
/** How a day can come out, by the study's measure: the list's filter and the words of a row. */
export const OUTCOMES: Record<string, Outcome[]> = {
  first_passage: [
    { key: "target", label: "Target first", one: "target", tone: "hit" }, { key: "stop", label: "Stop first", one: "stop", tone: "miss" },
    { key: "both_in_one_bar", label: "Both in one bar", one: "both in one bar" }, { key: "neither", label: "Neither", one: "neither" },
  ],
  level_break: [
    { key: "continuation", label: "Went on", one: "went on", tone: "hit" }, { key: "reversal", label: "Turned back", one: "turned back", tone: "miss" }, { key: "both_in_one_bar", label: "Both in one bar", one: "both in one bar" },
    { key: "undecided_in_break_bar", label: "Inside the break's bar", one: "inside the break’s bar" }, { key: "neither", label: "Neither", one: "neither" }, { key: "unbroken", label: "Not broken", one: "not broken" },
  ],
  opening_range: [{ key: "both", label: "Both ends", one: "both ends" }, { key: "high", label: "Only the high", one: "only the high" }, { key: "low", label: "Only the low", one: "only the low" }, { key: "neither", label: "Neither", one: "neither" }],
  session_conditional: [{ key: "yes", label: "Days that qualified", one: "qualified", tone: "hit" }, { key: "no", label: "The others", one: "did not" }],
  time_to_move: [{ key: "reached", label: "Reached", one: "reached", tone: "hit" }, { key: "not", label: "Not reached", one: "not reached" }],
};
export type Raw = Record<string, any>;
export function outcomeOf(measure: string | undefined, r: Raw): string | null {
  if (measure === "first_passage") return r.outcome ?? null;
  if (measure === "level_break") return r.broken ? r.outcome ?? null : "unbroken";
  if (measure === "opening_range") return r.up_break_time && r.down_break_time ? "both" : r.up_break_time ? "high" : r.down_break_time ? "low" : "neither";
  if (measure === "session_conditional") return r.qualifies ? "yes" : "no";
  if (measure === "time_to_move") return r.reached ? "reached" : "not";
  return measure === "sessions" ? r.window ?? null : null;
}

/** Which end of a first-minutes range was passed first. Both in one bar is an answer of its own: the bars do not say which came first. */
export const passedFirst = (r: Raw): string => (r.first === "high" ? "the high" : r.first === "low" ? "the low" : r.first === "same_bar" ? "not known, both in one bar" : "neither");

/** The number a study's row is ordered by and shows last: what the measure is about. */
export const VALUE: Record<string, { key: string; label: string }> = {
  first_passage: { key: "minutes", label: "After" }, level_break: { key: "minutes", label: "After" }, opening_range: { key: "range_points", label: "Range" }, sessions: { key: "range_points", label: "Range" },
  session_conditional: { key: "then_change_points", label: "Change" }, excursion: { key: "end_points", label: "Ended" }, time_to_move: { key: "minutes", label: "After" }, time_profile: { key: "range", label: "Range" },
};

export interface StudyRow { id: string; date: string; out: string | null; value: number | null; raw: Raw }
export function studyRows(measure: string | undefined, rows: Raw[]): StudyRow[] {
  const v = VALUE[measure ?? ""]?.key;
  return rows.map((r, i) => ({ id: String(i), date: String(r.trade_date), out: outcomeOf(measure, r), value: v && ok(r[v]) ? r[v] : null, raw: r }));
}
export function chooseRows(rows: StudyRow[], c: { show: string; side: string | null; find: string; sort: Sort }): StudyRow[] {
  const by = c.sort.dir === "down" ? -1 : 1, at = (r: StudyRow) => Number(r.id);
  const days = (a: StudyRow, b: StudyRow) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0);
  return rows.filter((r) => (c.show === "all" || r.out === c.show) && (!c.side || r.raw.side === c.side) && dateMatches(r.date, c.find)).sort((a, b) => {
    if (c.sort.key === "date") return by * days(a, b) || at(a) - at(b);
    if (a.value === null || b.value === null) return a.value === b.value ? days(a, b) : a.value === null ? 1 : -1;   // not known: last, whatever the order
    return by * (a.value - b.value) || days(a, b) || at(a) - at(b);
  });
}

/** Why a trading day was not used, in words that follow its count. */
export const LEFT_OUT_WORD: Record<string, string> = {
  no_bars: "no bars on that day", window_missing: "the window had no bars", window_incomplete: "the window was cut short (an early close or a gap)",
  window_between_bars: "the window begins or ends inside a stored bar",
  windows_overlap: "the two windows overlap", holiday: "an exchange holiday", spans_roll: "it runs across a change of contract", not_enough_history: "not enough earlier bars",
  not_aligned: "the two series had no bars at the same times", no_bar: "no bar near the moment asked", market_closed: "the market is closed at that moment",
  distance_unavailable: "the distance could not be worked out yet", path_incomplete: "the stored bars stop before the end of the time measured",
  path_too_short: "the time measured ends before its first bar does",
  already_beyond_high: "the price was already beyond the high when the watch began, which is no break", already_beyond_low: "the price was already beyond the low when the watch began, which is no break",
};

/* What the server says about futures (strata/api/futures_api.py). Results are immutable: a re-run gets a new id. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";

export interface Instrument {
  root: string; name: string; exchange: string; exchange_zone: string; index: string; point_value: number; tick_size: number; tick_value: number;
  months: string; mini: string | null; commission_assumed_per_side: number; last_trade_ny: string; source: string;
  // computed from the store: the mini a plan prices this micro from when it has no intraday bars of its own stored
  priced_from?: string | null; own_bars_stored?: boolean;
}
export interface SessionDef { key: string; start: string; start_zone: string; end: string; end_zone: string; words: string }
export interface StoredSeries {
  provider: string; series_id: string; root: string; kind: string; res: string; first: string | null; last: string | null; bars: number;
  trade_dates: number; first_trade_date: string | null; last_trade_date: string | null; contract: string | null; expiration: string | null;
  synthetic: boolean; dataset: string; delayed?: string | null; license?: string | null; front_from: string | null; warnings: string[];
  usable_for: string[]; short_sessions: number | null; front_trade_dates: number | null; usable?: string;
}
export interface PlanReads { root: string; series_id: string; provider: string; res: string; priced_from: string | null; contracts: string[]; bar_minutes: number[]; trade_dates: number; first: string; last: string;
  start_needed: boolean; why: string }
export interface Overview {
  /** what a plan on each contract reads when it names no series; absent on an older server */
  plans_read?: PlanReads[];
  /** the zone a time is meant in when a question names none, where Settings says another than New York's */
  own_clock?: string | null;
  instruments: Instrument[]; sessions: SessionDef[]; series: StoredSeries[]; loaded: boolean; can: string[]; cannot: string[]; now_utc: string;
  short_history_dates: number; longest_front_trade_dates: number;
  sample: { folder: string; present: boolean; files: number; words: string; roots: string[]; how: string };
}
export interface QualityReport {
  series: string; provider: string; res: string; kind: string; bars: number; first: string | null; last: string | null; trade_dates: number;
  first_trade_date?: string; last_trade_date?: string; warnings: string[]; usable_for: string[];
  /** what was found in the bars, the ones that can make a figure wrong before the others; `warnings` are the same words alone */
  findings?: { kind: string; count: number; words: string }[];
  /** `words`: what shows that the clock was read rightly, or that the bars cannot tell; a clock read wrongly is one of the findings */
  timezone_check?: { busiest_ny_hour: number | null; ok: boolean | null; words?: string | null };
}
/** what is already stored under the name an import writes to (null: nothing): the file's bars are merged into it */
export interface ImportExisting { series_id: string; res: string; stored_bars: number; replaced_bars: number | null; added_bars: number | null; other_prices?: number;
  other_prices_examples?: { time: string; stored: number[]; file: number[] }[] }
export interface ImportMerged { stored_before: number; bars_now: number; added_bars: number; replaced_bars: number; previous_source_file?: string | null }
export interface ImportPreview { /** the file's own clock, in the server's words, when its times carry one */ clock?: string | null; token?: string; filename?: string; bars: number; first: string | null; last: string | null; quality: QualityReport; committed: boolean; dataset?: string;
  existing?: ImportExisting | null; merged?: ImportMerged | null;
  /** exactly what storing the file does, in the server's words */
  will_store?: string }

/** one part of a trade that was closed in several, with its own fill (New York time) */
export interface FPart { reason: string; price: number; contracts: number; time: string; ny: string | null }
export interface FTrade {
  /** given when the trade was closed in more than one part */ parts?: FPart[];
  id: number; trade_date: string; contract: string | null; side: string; contracts: number; entry_exchange: string | null; exit_exchange: string | null;
  entry_ny: string | null; exit_ny: string | null; entry_pacific?: string | null; exit_pacific?: string | null; entry_time: string; exit_time: string; entry_price: number | null; exit_price: number | null;
  stop_price: number | null; target_prices: number[]; points: number | null; ticks: number | null; pnl: number; gross: number | null; costs: number | null;
  commission: number | null; slippage: number | null; mfe: number | null; mae: number | null; exit_reason: string | null; entry_reason: string | null;
  ambiguous: boolean; linked_to: number | null; minutes: number | null; session: string; weekday: string; before_costs?: number | null;
  /** entered after closed trades took the account to zero or below; it could not have been placed (still in the figures) */
  after_wiped_out?: boolean;
}
/** The account of a futures backtest, worked out by the server when the record is read; absent on older servers */
export interface FAccount {
  start: number; start_is_default: boolean; start_known?: boolean; start_words: string; ended: number | null;
  drawdown_dollars: number | null; drawdown_percent: number | null; drawdown_basis: string;
  wiped_out: { date: string; equity: number; trade_id?: number; time?: string } | null; after_wiped_out: number[]; later_trades: number;
  later_net: number; wiped_words: string | null; margin_note: string;
}
export interface FGroup { group: string; trades: number; winners: number; net_pnl: number; costs: number; win_rate_percent: number | null }
export interface FResult {
  result_id: string; kind: "backtest" | "study"; status: string; symbol: string; question: string | null; created: string; headline: string | null;
  reading: string | null; parts: { part: string; text: string }[] | null; assumptions: string[] | null; conventions: string[] | null;
  series: Record<string, any> | null; period: { first?: string; last?: string } | null; notes: string[] | null; plan: Record<string, any> | null;
  check: { agree: boolean | null; method: string | null; differences_total?: number | null; trades_compared?: number | null; error?: string | null;
    trades_compared_words?: string };
  exchange_zone: string; spec: { root: string; name: string; point_value: number; tick_size: number; tick_value: number } | null;
  sample: { in_period: number | null; used: number | null; stored: number | null; short_history: boolean; short_history_dates?: number };
  quality?: { warnings: string[]; short_sessions: number; weekdays_without_bars: number } | null;
  finer?: { used: boolean; res: string | null; without?: string[]; words?: string } | null;
  /** what the plan does otherwise than it reads, on some dates or for some entries, in sentences */
  cautions?: string[];
  /** the trade dates behind each reason in `entries.skipped` */
  skipped_dates?: Record<string, string[]>;
  /** are the stored bars still those it was calculated on; the dates on which they are not */
  bars_since?: { same: boolean | null; dates: string[]; words: string[] } | null;
  /** can its entries be taken again on the other side (`useSameEntries`), and why not */
  same_entries?: { can: boolean; why: string | null } | null;
  sizing?: { contracts_min: number; contracts_max: number; multiplier: number; tick_value: number; risk_dollars_mean?: number } | null;
  unconfirmed_note?: string;
  /** each distance of the plan in dollars a contract, for the contract and its mini or micro (absent on older servers) */
  distance_dollars?: { part: string; label?: string; points: number | null; per_contract: { root: string; dollars: number }[]; words: string }[];
  /** why the average trade has no 95% range: too few days, too few of them with a trade, or all of them alike */
  no_range?: "dates" | "trades" | "alike" | null;
  /** nothing qualified and every check passed (status "empty"): the lead to print, which says so and why */
  empty?: boolean; empty_lead?: string | null; engine_version?: string | null;
  // backtest
  figures?: Record<string, any>; bounds?: { net_pnl_optimistic?: number; win_rate_percent_optimistic?: number } | null;
  ambiguous?: { bars: number; trades: number; resolved_with_finer_bars: number; finer_differ?: number } | null; entries?: { due: number; traded: number; skipped: Record<string, number> } | null;
  equity?: { trade_date: string; equity: number; realised: number; trades: number }[]; trades?: FTrade[]; optimistic_trades?: FTrade[];
  by_session?: FGroup[]; by_weekday?: FGroup[]; rolls?: FTrade[]; engine_notes?: string[] | null;
  account?: FAccount | null;
  // study
  intervals?: Record<string, [number, number] | null> | null; baseline?: Record<string, any> | null; trade_dates?: { in_period: number; used: number } | null;
  left_out?: Record<string, number>; left_out_examples?: Record<string, string[]>; difference?: Record<string, any> | null;
  rows_total?: number; rows?: Record<string, any>[]; study_notes?: string[] | null; measure?: string;
  /** how often a session went against the one before it in the trading day, on the days both are stored (absent on older servers) */
  turns?: { before: string; session: string; against: number; days: number; percent: number; range: [number, number] | null }[];
}
/** Unix seconds, open, high, low, close, volume. */
export type CandleBar = [number, number, number, number, number, number];
export interface DayBars { symbol: string; series: string; provider: string; trade_date: string; bar_minutes: number; bars: CandleBar[] }

export const useOverview = (enabled = true) => useQuery({ queryKey: ["futures", "overview"], queryFn: () => api.get<Overview>("/api/futures/overview"), retry: false, staleTime: 30_000, enabled });

export function useLoadSample() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.post<{ datasets_written: number; new: number; updated: number; roots?: string[]; files_note?: string | null }>("/api/futures/sample/load", { confirm: true }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["futures"] }),
  });
}

export const previewImport = (f: FormData) => api.form<ImportPreview>("/api/futures/import/preview", f);
export const commitImport = (token: string, replace = false) => api.post<ImportPreview>("/api/futures/import/commit", { token, replace });

export const useFuturesResult = (id: string | undefined) =>
  useQuery({ queryKey: ["futures", "result", id], queryFn: () => api.get<FResult>(`/api/futures/results/${id}`), enabled: !!id, retry: false, staleTime: 300_000 });

export interface SameEntries {
  given: boolean; why?: string; entries?: number; trade_dates?: number; lead?: string; words?: string[];
  rows?: { key: "plan" | "long" | "short" | "average"; name: string; trades: number; net_pnl: number; average_trade: number | null; total_costs: number; win_rate_percent: number | null }[];
  flips?: { seeds: [number, number]; count: number; as_good_or_better: number; lowest: number; low_5_percent: number; middle: number; high_5_percent: number; highest: number; net_pnl: number[] };
}
export const useSameEntries = (id: string, on: boolean) =>
  useQuery({ queryKey: ["futures", "same-entries", id], queryFn: () => api.get<SameEntries>(`/api/futures/results/${id}/same-entries`), enabled: on, retry: false, staleTime: Infinity });

export const useDayBars = (id: string | undefined, date: string | null) =>
  useQuery({ queryKey: ["futures", "bars", id, date], queryFn: () => api.get<DayBars>(`/api/futures/results/${id}/bars?date=${date}`),
             enabled: !!id && !!date, retry: false, staleTime: 1_800_000 });

/** "2026-09-10T13:30:00Z" -> unix seconds. */
export const unix = (iso: string | null | undefined) => (iso ? Math.round(Date.parse(iso) / 1000) : NaN);

export const SESSION_WORD: Record<string, string> = {
  asia: "Asia", london: "London", ny_morning: "New York morning", ny_afternoon: "New York afternoon", rth: "Regular hours", eth: "Full session", other: "Outside the named sessions",
};
const cityOf = (zone: string) => zone.replace(/^.*\//, "").replace(/_/g, " ");
/** A part of the day as it is told: a named session, or the two times of one's own ("10:00 America/New_York to 11:00 America/New_York" is the record's name for it). */
export function partWord(key: string): string {
  const own = /^(\d\d:\d\d) (\S+) to (\d\d:\d\d) (\S+)$/.exec(key);
  if (!own) return SESSION_WORD[key] ?? key;
  const [, from, a, to, b] = own;
  return a === b ? `${from} to ${to}${a === "America/New_York" ? "" : ` ${cityOf(a)}`}` : `${from} ${cityOf(a)} to ${to} ${cityOf(b)}`;
}
export const WEEKDAY_WORD: Record<string, string> = { mon: "Monday", tue: "Tuesday", wed: "Wednesday", thu: "Thursday", fri: "Friday", sat: "Saturday", sun: "Sunday" };

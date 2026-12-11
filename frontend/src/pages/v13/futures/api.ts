// V13: the futures pages' data (strata/api/futures_api.py). Keys start with "v13-futures"; results are immutable (a re-run gets a new id).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { CandleBar } from "@/pages/v12/charts/Candles";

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
export interface Overview {
  instruments: Instrument[]; sessions: SessionDef[]; series: StoredSeries[]; loaded: boolean; can: string[]; cannot: string[]; now_utc: string;
  short_history_dates: number; longest_front_trade_dates: number;
  sample: { folder: string; present: boolean; files: number; words: string; roots: string[]; how: string };
}
export interface QualityReport {
  series: string; provider: string; res: string; kind: string; bars: number; first: string | null; last: string | null; trade_dates: number;
  first_trade_date?: string; last_trade_date?: string; warnings: string[]; usable_for: string[]; duplicates_dropped?: number | null;
  bad_bars?: { count: number; examples: string[] }; off_tick?: { count: number; share: number }; missing_bars_inside_sessions?: number;
  short_sessions?: { date: string; last_bar_ends_ny: string }[]; weekdays_without_bars?: { date: string; label: string }[];
  timezone_check?: { busiest_ny_hour: number | null; ok: boolean | null };
}
// S2-3: what the store already holds under the dataset id the import writes to (null: nothing); an import merges into it
export interface ImportExisting { dataset: string; series_id: string; res: string; stored_bars: number; replaced_bars: number | null; added_bars: number | null;
  first: string | null; last: string | null; source_file?: string | null }
export interface ImportMerged { stored_before: number; bars_now: number; added_bars: number; replaced_bars: number; previous_source_file?: string | null }
export interface ImportPreview { token?: string; filename?: string; bars: number; first: string | null; last: string | null; quality: QualityReport; committed: boolean; dataset?: string;
  existing?: ImportExisting | null; merged?: ImportMerged | null }

export interface FTrade {
  id: number; trade_date: string; contract: string | null; side: string; contracts: number; entry_exchange: string | null; exit_exchange: string | null;
  entry_ny: string | null; exit_ny: string | null; entry_pacific?: string | null; exit_pacific?: string | null; entry_time: string; exit_time: string; entry_price: number | null; exit_price: number | null;
  stop_price: number | null; target_prices: number[]; points: number | null; ticks: number | null; pnl: number; gross: number | null; costs: number | null;
  commission: number | null; slippage: number | null; mfe: number | null; mae: number | null; exit_reason: string | null; entry_reason: string | null;
  ambiguous: boolean; linked_to: number | null; minutes: number | null; session: string; weekday: string; before_costs?: number | null;
  /** C-5: entered after closed trades took the account to zero or below; it could not have been placed (still in the figures) */
  after_wiped_out?: boolean;
}
/** C-5 (users r2 A2): the account of a futures backtest, worked out by the server when the record is read; absent on older servers */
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
  finer?: { used: boolean; res: string | null } | null;
  sizing?: { contracts_min: number; contracts_max: number; multiplier: number; tick_value: number; risk_dollars_mean?: number } | null;
  unconfirmed_note?: string;
  /** users r2 B5: each distance of the plan in dollars a contract, for the contract and its mini or micro (absent on older servers) */
  distance_dollars?: { part: string; label?: string; points: number | null; per_contract: { root: string; dollars: number }[]; words: string }[];
  /** nothing qualified and every check passed (status "empty"): the lead to print, which says so and why (w6-FIELDS) */
  empty?: boolean; empty_lead?: string | null; engine_version?: string | null;
  // backtest
  figures?: Record<string, any>; bounds?: { net_pnl_optimistic?: number; win_rate_percent_optimistic?: number } | null;
  ambiguous?: { bars: number; trades: number; resolved_with_finer_bars: number } | null; entries?: { due: number; traded: number; skipped: Record<string, number> } | null;
  equity?: { trade_date: string; equity: number; realised: number; trades: number }[]; trades?: FTrade[]; optimistic_trades?: FTrade[];
  by_session?: FGroup[]; by_weekday?: FGroup[]; rolls?: FTrade[]; engine_notes?: string[] | null;
  account?: FAccount | null;
  // study
  intervals?: Record<string, [number, number] | null> | null; baseline?: Record<string, any> | null; trade_dates?: { in_period: number; used: number } | null;
  left_out?: Record<string, number>; left_out_examples?: Record<string, string[]>; difference?: Record<string, any> | null;
  rows_total?: number; rows?: Record<string, any>[]; study_notes?: string[] | null; measure?: string;
}
export interface DayBars { symbol: string; series: string; provider: string; trade_date: string; bar_minutes: number; bars: CandleBar[] }

export const useOverview = () => useQuery({ queryKey: ["v13-futures", "overview"], queryFn: () => api.get<Overview>("/api/futures/overview"), retry: false, staleTime: 30_000 });

export function useLoadSample() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.post<{ datasets_written: number; new: number; updated: number; roots?: string[]; files_note?: string | null }>("/api/futures/sample/load", { confirm: true }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["v13-futures"] }),
  });
}

export const previewImport = (f: FormData) => api.form<ImportPreview>("/api/futures/import/preview", f);
export const commitImport = (token: string, replace = false) => api.post<ImportPreview>("/api/futures/import/commit", { token, replace });

export const useFuturesResult = (id: string | undefined) =>
  useQuery({ queryKey: ["v13-futures", "result", id], queryFn: () => api.get<FResult>(`/api/futures/results/${id}`), enabled: !!id, retry: false, staleTime: 300_000 });

export const useDayBars = (id: string | undefined, date: string | null) =>
  useQuery({ queryKey: ["v13-futures", "bars", id, date], queryFn: () => api.get<DayBars>(`/api/futures/results/${id}/bars?date=${date}`),
             enabled: !!id && !!date, retry: false, staleTime: 1_800_000 });

/** "2026-09-10T13:30:00Z" -> unix seconds. */
export const unix = (iso: string | null | undefined) => (iso ? Math.round(Date.parse(iso) / 1000) : NaN);

export const SESSION_WORD: Record<string, string> = {
  asia: "Asia", london: "London", ny_morning: "New York morning", ny_afternoon: "New York afternoon", rth: "Regular hours", eth: "Full session", other: "Outside the named sessions",
};
export const WEEKDAY_WORD: Record<string, string> = { mon: "Monday", tue: "Tuesday", wed: "Wednesday", thu: "Thursday", fri: "Friday", sat: "Saturday", sun: "Sunday" };
export const ZONE_WORD: Record<string, string> = { "America/Chicago": "Chicago", "America/New_York": "New York", "Europe/London": "London", "Asia/Tokyo": "Tokyo", UTC: "UTC" };

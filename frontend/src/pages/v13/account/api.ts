// V13 /account: the account routes (backend/strata/api/account_api.py). Every figure is the server's (strata.account).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";

export type Rules = Record<string, unknown>;

export interface RuleSet { name: string; example: boolean; rules: Rules; saved?: string }
export interface RuleSetsResponse { saved: RuleSet[]; examples: RuleSet[]; stored_in: string }

export interface Rate { passed: number; failed: number; unresolved_censored: number; pass_rate_percent: number | null; pass_rate_range_over_censored_percent: [number, number] | null }
export interface Interval { low_percent: number; high_percent: number; block_days: number; effective_blocks: number; resamples: number; seed: number; method: string }
export interface Quantiles { median: number; p10: number; p25: number; p75: number; p90: number; min: number; max: number; counts: Record<string, number> }
export interface StartRow { start: string; decided: boolean; status: "passed" | "failed" | "unresolved"; rule: string | null; trading_days: number; optimistic_status: string }
export interface DailyRow { day: string; trades_taken: number; day_result: number; closing_balance: number; threshold: number | null; stopped_by_daily_limit: boolean }
export interface ExampleAccount { label: string; start_day: string; trading_days: number; status: string; rule: string | null; decided: boolean; daily: DailyRow[]; daily_is_of: string; why_not_decided?: string[] | null }

export interface PassRate {
  status?: "no_trades";
  note?: string;
  input: { source: string; trades?: number; level_of_detail?: string; backtest_reading?: string };
  reading: string;
  what_this_is: string;
  path: { first_day: string; last_day: string; trading_days: number; trades: number; level_of_detail: string; trades_open_together: number;
          trades_spanning_days?: number; contracts_per_trade_before_size?: { min: number; median: number; max: number } | null };
  size: number;
  starts: number;
  decided_starts: number;
  // counts only (no rate over part of the starts: one once lay outside both readings' rates, users r1 verifier)
  decided: { passed: number; failed: number; unresolved_censored: number; not_decided: number; not_decided_with_the_same_ending_under_both: number; is: string };
  // the one pass rate to lead with: every start less those still running at the end of the data (named); inside its bounds by construction
  pass_rate?: { reading: "conservative" | "optimistic"; starts: number; passed: number; failed: number; still_running: number; still_running_starts: string[];
                still_running_starts_all_listed: boolean; denominator: number; pass_rate_percent: number | null; denominator_is: string;
                bounds_percent: [number, number] | null; bounds_are: string; if_still_running_all_failed_or_all_passed_percent: [number, number] | null };
  conservative: Rate | null;
  optimistic: Rate;
  figures_below_are_of: string;
  trading_days_to_pass?: Quantiles;
  trading_days_to_fail?: { median: number; p25: number; p75: number; min: number; max: number; counts: Record<string, number> };
  failed_by_rule: Record<string, number>;
  // the trading result of the day each failed attempt ended (the drawdown or the daily loss limit), in dollars (users r1 #12)
  failing_day_result?: { median: number; p25: number; p75: number; worst: number; best: number; failures: number; is: string };
  starts_where_daily_limit_stopped_trading: number;
  daily_limit_stops_total: number;
  interval_95: Interval | null;
  interval_is: string;
  censoring: string;
  not_decided?: string;
  starts_by_day: StartRow[];
  example_accounts: ExampleAccount[];
  backtest: { result_id: string; question: string | null; symbol: string | null; status: string | null };
}

export interface McTally {
  accounts: number; pass_percent: number; pass_se: number; fail_percent: number; fail_se: number; censored_percent: number;
  pass_percent_of_resolved: number | null; risk_of_ruin_percent: number; failed_by_rule: Record<string, number>;
  trading_days_to_pass: Record<string, number> | null; trading_days_to_fail: Record<string, number> | null;
}
export interface MonteCarlo {
  status: "ok" | "not_run";
  method: string;
  what_this_is: string;
  simulated_accounts: number;
  horizon_trading_days: number;
  assumptions: string[];
  dependence?: { material?: boolean | null; findings?: string[]; note?: string; daily_pnl_autocorrelation?: number[]; daily_band_95?: number };
  iid_appropriate?: boolean;
  iid_warning?: string;
  conservative?: McTally | null;
  optimistic?: McTally;
  accounts_where_the_two_readings_differ?: number;
  standard_errors?: string;
  seed: number;
}

export function useRuleSets() {
  return useQuery({ queryKey: ["v13", "account", "rule-sets"], queryFn: () => api.get<RuleSetsResponse>("/api/account/rule-sets"), retry: false });
}

export function useSaveRuleSet() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (p: { name: string; rules: Rules }) => api.put<{ name: string; reading: string }>(`/api/account/rule-sets/${encodeURIComponent(p.name)}`, { rules: p.rules }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["v13", "account", "rule-sets"] }),
  });
}

export function useDeleteRuleSet() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (name: string) => api.del<{ deleted: string }>(`/api/account/rule-sets/${encodeURIComponent(name)}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["v13", "account", "rule-sets"] }),
  });
}

export function usePassRate() {
  return useMutation({ mutationFn: (p: { result_id: string; rules: Rules; size: number }) => api.post<PassRate>("/api/account/pass-rate", p) });
}

export function useMonteCarlo() {
  return useMutation({
    mutationFn: (p: { result_id: string; rules: Rules; size: number; method: string; n_sims: number; horizon_days: number; block_days: number }) =>
      api.post<MonteCarlo>("/api/account/monte-carlo", p),
  });
}

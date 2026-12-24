/* The account routes (backend/strata/api/account_api.py). Every figure is the server's (strata.account). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "@/lib/api";
import type { Stale } from "@/pages/v12/api";

export type Rules = Record<string, unknown>;

export interface RuleSet { name: string; example: boolean; rules: Rules; saved?: string }
// unreadable: the server's sentence when the saved rule sets file exists but cannot be read (review 2 S2-1); `saved` is then empty
// because it could not be read, and saving or deleting is refused so the file is never written over
export interface RuleSetsResponse { saved: RuleSet[]; examples: RuleSet[]; stored_in: string; unreadable?: string | null }

// with no profit target (answer_kind "survival") the server gives no rate at all: both keys are then absent (users r2 A4)
export interface Rate { passed: number; failed: number; unresolved_censored: number; pass_rate_percent?: number | null; pass_rate_range_over_censored_percent?: [number, number] | null }
export interface Interval { low_percent: number; high_percent: number; block_days: number; effective_blocks: number; resamples: number; seed: number; method: string }
export interface Quantiles { median: number; p25: number; p75: number; min: number; max: number; counts: Record<string, number> }
export type CalendarDays = Omit<Quantiles, "counts">;
// decided: nothing about this start is in doubt; ends_differently: the stricter and the kinder reading end it differently (a start can be not decided although they agree)
export interface StartRow { start: string; decided: boolean; why: string[]; ends_differently: boolean; status: "passed" | "failed" | "unresolved"; rule: string | null; day?: string | null; trading_days: number; calendar_days: number; optimistic_status: string }
export interface DailyRow { day: string; trades_taken: number; day_result: number; closing_balance: number; threshold: number | null; stopped_by_daily_limit: boolean }
export interface ExampleAccount { label: string; start_day: string; trading_days: number; calendar_days: number; status: string; rule: string | null; decided: boolean; daily: DailyRow[]; daily_is_of: string; why_not_decided?: string[] | null }

export interface Survival {
  answer_kind: "survival"; reading: "conservative" | "optimistic"; starts: number; failed: number; survived_to_end_of_data: number; still_running: number;
  still_running_starts: string[]; still_running_starts_all_listed: boolean; failed_by_rule: Record<string, number>; all_failed_on: string | null;
  kinder_reading_failed: number | null; words: string;
}

export interface PassRate {
  status?: "no_trades";
  note?: string;
  input: { source: string; trades?: number; level_of_detail?: string; backtest_reading?: string };
  reading: string;
  what_this_is: string;
  // trading_days are days with a trade; weekdays_in_span is how long the history is, traded on or not
  path: { first_day: string; last_day: string; trading_days: number; weekdays_in_span: number; trades: number; level_of_detail: string; trades_open_together: number;
          trades_spanning_days?: number; contracts_per_trade_before_size?: { min: number; median: number; max: number } | null };
  size: number;
  starts: number;
  decided_starts: number;
  ends_differently: number;
  // counts only (no rate over part of the starts: one once lay outside both readings' rates, users r1 verifier)
  decided: { passed: number; failed: number; unresolved_censored: number; not_decided: number; not_decided_with_the_same_ending_under_both: number; is: string };
  // the one pass rate to lead with: every start less those still running at the end of the data (named); inside its bounds by construction
  pass_rate?: { reading: "conservative" | "optimistic"; starts: number; passed: number; failed: number; still_running: number; still_running_starts: string[];
                still_running_starts_all_listed: boolean; denominator: number; pass_rate_percent: number | null; denominator_is: string;
                bounds_percent: [number, number] | null; bounds_are: string; if_still_running_all_failed_or_all_passed_percent: [number, number] | null } | Survival;
  // users r2 A4: "survival" when the rules have no profit target (no start can pass): the page leads with `pass_rate.words` and shows no rate
  answer_kind?: "survival" | "pass_rate";
  conservative: Rate | null;
  optimistic: Rate;
  figures_below_are_of: string;
  trading_days_to_pass?: Quantiles;
  trading_days_to_fail?: Quantiles;
  calendar_days_to_pass?: CalendarDays;
  calendar_days_to_fail?: CalendarDays;
  failed_by_rule: Record<string, number>;
  /** how many of the failures by the drawdown limit no loss caused, but the account's own payout; absent when none */
  ended_by_their_own_payout?: number;
  // the trading result of the day each failed attempt ended (the drawdown or the daily loss limit), in dollars (users r1 #12)
  // users r2 A6: `words` lists the values with their starts (each start is its own account) and says when every failure fell on one day
  failing_day_result?: { median: number; p25: number; p75: number; worst: number; best: number; failures: number; is: string; words?: string;
                         values?: { result: number; starts: number; start_days: string[] }[]; all_on_one_day?: string | null };
  starts_where_daily_limit_stopped_trading: number;
  daily_limit_stops_total: number;
  interval_95: Interval | null;
  interval_is: string;
  // users r2 A6: what this page's drawdown follows, against the backtest page's largest fall from a peak (closed trades, end of day)
  drawdown_basis?: string;
  censoring: string;
  not_decided?: string; // one sentence for each reason some starts are not settled
  starts_by_day: StartRow[];
  example_accounts: ExampleAccount[];
  backtest: { result_id: string; title?: string; question: string | null; symbol: string | null; status: string | null; stale: Stale | null }; // stale: the backtest is out of date
}

export interface McTally {
  accounts: number; passed: number; failed: number; still_open: number; finished: number;
  pass_percent_of_resolved: number | null; pass_se_of_resolved: number | null; failed_by_rule: Record<string, number>;
  trading_days_to_pass: Record<string, number> | null; trading_days_to_fail: Record<string, number> | null;
}
export interface MonteCarlo {
  status: "ok" | "not_run";
  method: string;
  answer?: string; // one sentence, with what its rate is a share of
  not_decided?: string;
  what_this_is: string;
  simulated_accounts: number;
  horizon_trading_days: number;
  assumptions: string[];
  // users r2 A4: set when fewer than 30 trades are resampled; the page shows it above the figures
  few_trades?: string;
  dependence?: { material?: boolean | null; findings?: string[]; note?: string; daily_pnl_autocorrelation?: number[]; daily_band_95?: number };
  iid_appropriate?: boolean;
  iid_warning?: string;
  conservative?: McTally | null;
  optimistic?: McTally;
  seed: number;
}

export function useRuleSets() {
  return useQuery({ queryKey: ["account", "rule-sets"], queryFn: () => api.get<RuleSetsResponse>("/api/account/rule-sets"), retry: false });
}

/** What saving answers: saved, or that a rule set of this name is there already, and then nothing was saved. */
export type Saved = { name: string; taken?: undefined } | { taken: { name: string; saved: string | null } };

/** Keep a rule set. A name that is taken is not an error but a question: `taken` says which one has it, and nothing was saved. */
async function saveRuleSet(p: { name: string; rules: Rules; replace: boolean }): Promise<Saved> {
  try { return await api.put<Saved>(`/api/account/rule-sets/${encodeURIComponent(p.name)}`, { rules: p.rules, replace: p.replace }); } catch (e) {
    const why = e instanceof ApiError && e.status === 409 ? (e.detail as { kind?: string; name: string; saved?: string } | null) : null;
    if (why?.kind === "exists") return { taken: { name: why.name, saved: why.saved ?? null } };
    throw e;
  }
}

export function useSaveRuleSet() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: saveRuleSet, onSuccess: () => qc.invalidateQueries({ queryKey: ["account", "rule-sets"] }) });
}

export function useDeleteRuleSet() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (name: string) => api.del<{ deleted: string }>(`/api/account/rule-sets/${encodeURIComponent(name)}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["account", "rule-sets"] }),
  });
}

/** An answer beside the question it answers: what is worked out further below it is asked with these rules and this size, not with those of the address,
    which are ahead of it while a new question is being answered. */
export interface Answered { d: PassRate; rules: Rules; size: number }
/** The answer to the question an address names. The figures before stay on screen, dimmed, until the new ones are there. */
export function usePassRate(id: string, rules: Rules | null, size: number | null) {
  return useQuery({
    queryKey: ["account", "pass-rate", id, rules, size],
    queryFn: async (): Promise<Answered> => ({ d: await api.post<PassRate>("/api/account/pass-rate", { result_id: id, rules, size }), rules: rules!, size: size! }),
    enabled: !!id && !!rules && size !== null, retry: false, staleTime: 300_000, placeholderData: (before) => before,
  });
}
/** Which question an answer belongs to. What was worked out below it is drawn anew when this changes, so that nothing of the question before stays. */
export const questionKey = (a: Answered): string => JSON.stringify([a.d.backtest?.result_id, a.rules, a.size]);

/** One account followed day by day from one start; `trades` are the backtest's own numbers of the day's trades. */
export interface OneAccount {
  status: "passed" | "failed" | "unresolved" | "not_decided"; start_day: string; decided: boolean; why_not_decided: string[] | null;
  ended: { status: string; rule: string | null; day: string | null; trading_days: number; calendar_days: number; trades_taken: number; balance: number; threshold: number | null; closest_to_threshold: number | null; ended_by_its_own_payout?: boolean | null; daily_limit_stops: number; trades_over_position_limit: number; target_reached_but_not_counted: number };
  starting_balance: number; target_balance: number | null; /** `trades`: the backtest's trades this account took that day; `not_taken`: how many of that day it did not */
  daily: (DailyRow & { trades: number[]; not_taken: number })[]; daily_is_of: string;
}
export function useOneAccount(id: string, rules: Rules, size: number, start: string | null) {
  return useQuery({
    queryKey: ["account", "one", id, rules, size, start], queryFn: () => api.post<OneAccount>("/api/account/one", { result_id: id, rules, size, start_day: start }),
    enabled: !!start, retry: false, staleTime: 300_000,
  });
}

/** What one start came to. With no profit target it failed or survived to the end of the data. */
export interface StartResult { result: "passed" | "failed" | "survived" | "still_running"; rule: string | null; day: string | null }
/** The first thing a rule did to only one of the two accounts; `in`: before or after the change. */
export interface FirstRule { rule: string; did: "ended_the_account" | "stopped_the_day" | "refused_a_trade" | "held_back_the_target" | "took_money_out" | "was_reached" | "was_reached_but_did_not_count"; day: string; in: "before" | "after" }
export interface Switched { start: string; before: StartResult; after: StartResult; first_rule: FirstRule; certain: boolean }
export interface Comparison {
  with: { size: number; reading: string }; reading: "conservative" | "optimistic"; starts: number; compared: number; left_out: number;
  counts: Record<string, number>; first_rules: Record<string, number>; not_certain: number; answer: string; switched: Switched[];
}

export function useComparison() {
  return useMutation({
    mutationFn: async (p: { result_id: string; rules: Rules; size: number; compare_with: { rules?: Rules; size?: number } }) =>
      (await api.post<{ comparison: Comparison }>("/api/account/pass-rate", p)).comparison,
  });
}

export function useMonteCarlo() {
  return useMutation({
    mutationFn: (p: { result_id: string; rules: Rules; size: number; method: string; n_sims: number; horizon_days: number; block_days: number }) =>
      api.post<MonteCarlo>("/api/account/monte-carlo", p),
  });
}

/* Blind Replay's requests (backend/strata/api/practice_api.py). A round that is not decided yet is answered without its date and without
   anything that came after its moment; nothing here may ask for more, and nothing of a round is kept once its page is left. */
import { useRef } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";

export type Choice = "long" | "short" | "skip";
export type SessionId = "new_york" | "london" | "asia";
export type Order = "random" | "in_a_row";
/** minutes from the moment (negative: before it), open, high, low, close, volume */
export type Bar = [number, number, number, number, number, number];

export interface Settings {
  symbol: string; bar_minutes: number; session: SessionId; at: string; warmup_minutes: number; contracts: number;
  stop_points: number; target_points: number; flat_at: string; commission_per_side: number | null; slippage_ticks: number | null;
}
export interface Money { risk: number; target: number; costs: number; risk_with_costs: number; target_after_costs: number; words: string }
export interface SetRow {
  id: string; created: string; title: string; symbol: string; session: SessionId; state: "in_progress" | "finished" | "stopped"; count: number;
  decided: number; traded: number; skipped: number; no_result: number; net: number | null; coin_net: number | null; order: Order; settings: Settings;
}
export interface Options {
  available: boolean; why_not: string | null;
  symbols: { symbol: string; name: string; point_value: number; tick: number; bar_minutes: number; series_words: string; first_month: string; last_month: string }[];
  sessions: { id: SessionId; name: string; zone: string; zone_name: string; at: string; warmup_minutes: number; flat_at: string; from: string; until: string }[];
  defaults: { settings: Settings; count: number; order: Order }; unfinished: SetRow[];
}
export interface Check {
  ok: boolean; settings: Settings | null; count: number; order: Order; allow_repeats: boolean; problems: { field: string; message: string }[];
  dates: { stored: number; eligible: number; unseen: number; partly_seen: number; seen: number; waiting?: number; left_out: { reason: string; words: string; count: number }[]; runs: number | null } | null;
  money: Money | null; longest_warmup: number | null; series_words?: string;
}
/** `status`: of the owner's own result. `unknown`: every side, taken or not, whose stop is counted although nobody knows whether the target came first. */
export interface RoundFact { n: number; choice: Choice | null; date: string; net: number | null; exit_reason: string | null; repeat: boolean; status: Status; unknown: ("long" | "short")[] }
export type Status = "settled" | "order_unknown" | "no_result";
export interface PracticeSet {
  id: string; created: string; title: string; symbol: string; name: string; session: SessionId; session_name: string; zone_name: string; settings: Settings; count: number; order: Order;
  allow_repeats: boolean; state: SetRow["state"]; current: number | null; rounds: RoundFact[]; money: Money; series_words: string; drawn?: Record<string, any>;
}
export interface Side {
  side: "long" | "short"; entry: { minute: number; clock: string; price: number }; stop: number; target: number;
  exit: { minute: number; clock: string; price: number; reason: string; words: string }; decisive: { minute: number; what: string };
  points: number; gross: number; commission: number; slippage: number; net: number; ambiguous: boolean; other_order: Side | null;
}
interface RoundBase {
  n: number; of: number; symbol: string; name: string; session: SessionId; session_name: string; zone_name: string; at: string; bar_minutes: number; tick: number; point_value: number;
  contracts: number; stop_points: number; target_points: number; flat_at: string; minutes_to_flat: number; money: Money; bars: Bar[]; price: number | null;
}
export interface Deciding extends RoundBase { state: "deciding"; price: number }
export interface Decided extends RoundBase {
  state: "decided"; decision: { choice: Choice | null; thesis: string | null; confidence: number | null; at: string; price: number | null }; date: string; weekday: string; contract: string | null;
  repeat: boolean; repeat_words: string | null; status: Status; unknown: ("long" | "short")[]; words: string | null; prices_changed: string | null; trade: Side | null; long: Side | null; short: Side | null; note: { note: string; at: string } | null; already?: boolean;
}
export type Round = Deciding | Decided;

export interface Pair { n: number; date: string; choice: "long" | "short"; yours: number; other: number; long: number; short: number; average: number; difference: number }
export interface Review {
  complete: boolean; decided: number; traded: number; skipped: number; no_result: number; repeats: number;
  direction: {
    n: number; lead: string; second: string | null; limits: string | null; totals: Record<"yours" | "long" | "short" | "coin", number> | null; right: number; even: number; won: number;
    coin: { exact_mean: number; drawn: { sets: number; seed: number; mean: number; low: number; high: number; bins: [number, number, number][] }; all_sets: { of: number; at_least_yours: number; share: number } | null; share_at_least_yours: number } | null;
    pairs: Pair[]; difference: { total: number; per_trade: number; low: number; high: number; method: string } | null;
  };
  skipping: {
    offered: number; chosen: number; skipped: number; lead: string; second: string | null; limits: string | null;
    policies: { id: "coin" | "long" | "short"; every_date: number; chosen_dates: number; effect: number }[]; effects: { direction: number; selection: number; together: number };
    skipped_dates: { n: number; date: string; long: number; short: number; average: number }[];
  };
  best: number | null; worst: number | null; biggest_missed: number | null;
}
export interface AccountAnswer {
  continuous: boolean; complete: boolean; lead: string; second: string | null; limits: string | null; starting_balance: number; size: number;
  outcome?: "passed" | "failed" | "unresolved" | "not_decided"; rule?: string | null; day?: string | null; balance?: number | null; path?: { date: string; balance: number; threshold: number | null; traded: boolean }[];
  days?: { n: number; date: string; net: number; worst_open: number; would_break_daily_limit: boolean | null; would_use_up_drawdown: boolean | null; drawdown_cannot_be_told: boolean }[];
}

const B = "/api/practice";
const K = ["practice"] as const;
export const useOptions = () => useQuery({ queryKey: [...K, "options"], queryFn: () => api.get<Options>(`${B}/options?symbol=NQ`), staleTime: 0 });
export const useJournal = () => useQuery({ queryKey: [...K, "sets"], queryFn: () => api.get<{ sets: SetRow[] }>(`${B}/sets`), staleTime: 0 });
export const useSet = (id: string) => useQuery({ queryKey: [...K, "set", id], queryFn: () => api.get<PracticeSet>(`${B}/sets/${encodeURIComponent(id)}`), staleTime: 0, retry: false });
export const useRound = (id: string, n: number | null) =>
  useQuery({ queryKey: [...K, "round", id, n], queryFn: () => api.get<Round>(`${B}/sets/${encodeURIComponent(id)}/rounds/${n}`), enabled: n !== null, staleTime: Infinity, gcTime: 0, retry: false });
export const useReview = (id: string, on: boolean, decided: number) =>
  useQuery({ queryKey: [...K, "review", id, decided], queryFn: () => api.get<Review>(`${B}/sets/${encodeURIComponent(id)}/review`), enabled: on, staleTime: Infinity, retry: false });

export interface Ask { settings: Partial<Settings>; count: number; order: Order; allow_repeats: boolean }
export const useCheck = (ask: Ask | null) =>
  useQuery({ queryKey: [...K, "check", JSON.stringify(ask)], queryFn: () => api.post<Check>(`${B}/check`, ask), enabled: !!ask, staleTime: 5_000, placeholderData: (was) => was, retry: false });

export function usePracticeActions(id: string) {
  const qc = useQueryClient();
  const told = () => { for (const k of ["set", "sets", "options", "review"]) void qc.invalidateQueries({ queryKey: [...K, k] }); void qc.invalidateQueries({ queryKey: ["library"] }); };
  const decide = useMutation({
    mutationFn: (b: { n: number; choice: Choice; thesis: string; confidence: number | null; request_id: string }) => {
      const { n, ...body } = b;
      return api.post<Decided>(`${B}/sets/${encodeURIComponent(id)}/rounds/${n}/decision`, body);
    },
    onSuccess: (r) => { qc.setQueryData([...K, "round", id, r.n], r); told(); },
  });
  const note = useMutation({
    mutationFn: ({ n, note: text }: { n: number; note: string }) => api.post<Decided>(`${B}/sets/${encodeURIComponent(id)}/rounds/${n}/note`, { note: text }),
    onSuccess: (r) => { if (r?.state === "decided") qc.setQueryData([...K, "round", id, r.n], r); },
  });
  const stop = useMutation({ mutationFn: () => api.post(`${B}/sets/${encodeURIComponent(id)}/stop`), onSuccess: told });
  return { decide, note, stop };
}
/** Draws the days of a new set and opens it: one press, one set. The button reads as off only once the page has drawn itself again, so the second press of a quick
    double click is caught here, and it stays off until this page is gone. */
export function useStart() {
  const qc = useQueryClient(), nav = useNavigate(), busy = useRef(false);
  const m = useMutation({ mutationFn: (ask: Ask) => api.post<PracticeSet>(`${B}/sets`, ask), onSuccess: () => { for (const k of ["sets", "options"]) void qc.invalidateQueries({ queryKey: [...K, k] }); } });
  return {
    begin: (ask: Ask) => {
      if (busy.current) return;
      busy.current = true;
      m.mutate(ask, { onSuccess: (s) => nav(`/practice/${s.id}`), onError: () => { busy.current = false; } });
    },
    drawing: m.isPending || m.isSuccess,
    refused: m.isError ? (m.error as Error).message : null,
    forget: () => { if (!busy.current) m.reset(); },
  };
}
export const useAccountAnswer = (id: string, body: { rules: Record<string, any>; size: number } | null) =>
  useQuery({ queryKey: [...K, "account", id, JSON.stringify(body)], queryFn: () => api.post<AccountAnswer>(`${B}/sets/${encodeURIComponent(id)}/account`, body), enabled: !!body, staleTime: Infinity, placeholderData: (was) => was, retry: false });

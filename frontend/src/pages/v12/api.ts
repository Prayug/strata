/* What the V12 pages ask the server, and the shapes it answers with (CONTRACT.md sections B, C and G).
   Every hook is a TanStack Query hook over the `api` helper of lib/api.ts; every key starts with "v12" so that the
   library stream can refresh all of them at once. Nothing here calculates a figure: the server does.

   Event streams: subscribe(url, onEvent) opens an EventSource and returns a function that closes it.
   - subscribeLibrary(onEvent)            GET /api/lib/stream       {"type":"hello"} first, then {"type":"result","head"}
   - subscribeConversation(sid, onEvent)  GET /api/ask/{sid}/stream replays the running turn, then live events. A "start"
     event begins a turn again from nothing: reset that turn's text on it (a reconnect replays the deltas). */
import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, queryClient } from "@/lib/api";

/* ------------------------------------------------------------------------------------------------ B. provenance */
export type Via = "mcp" | "website" | "command_line";
export interface Origin {
  via: Via;
  session: string;
  seq: number;
  conversation: string | null;
  consulted: string[];
  uses: string[];
  batch: { id: string; index: number; of: number; label: string } | null;
}

/** A stored head (data/plan_results/<id>.head.json), as the library stream sends it. */
export interface Head {
  result_id: string;
  kind: "study" | "backtest";
  created: string;
  question: string;
  symbol: string | null;
  status: "confirmed" | "withheld";
  reading: string;
  headline: string;
  origin?: Origin | null;
  engine_version?: string | null;
}

/* ------------------------------------------------------------------------------------------------ C. the library */
/** V13 staleness contract: null (or absent, from a server before V13) when the stored record was calculated by the current
    engine on the data as it is now; otherwise who calculated it, the engine now, one plain sentence per reason, and whether
    it can be calculated again (a new record is stored beside the old one; the old one is never rewritten). */
export interface Stale { engine: string | null; current: string; reasons: string[]; can_rerun: boolean }

export type EntryKind = "study" | "backtest" | "practice" | "conversation" | "notebook" | "run";
export type Source = "claude_code" | "website" | "command_line" | "not_recorded" | "older_notebook" | "older_run";
export interface Entry {
  ref: string;                 // "result:<id>" | "practice:<id>" | "conversation:<sid>" | "notebook:<sid>" | "run:<run id>"
  kind: EntryKind;
  title: string;
  headline: string;
  /** one short line of what came out ("-$14,255 after costs on 474 trades, 2 Jan 2025 to 4 Dec 2026"); absent on an older server */
  figure?: string;
  symbol: string | null;
  /** V14: "future" on a futures result */
  asset_class?: string | null;
  /** V14: a study that counts how often something happened: it can be held against another one day by day */
  counts_days?: boolean;
  /** empty: both calculations agree that nothing qualified */
  status: "confirmed" | "empty" | "withheld" | null;
  created: string;
  source: Source;
  source_label: string;
  /** V14: the page a result was made from: "page", "check" (Check the numbers), "follow" (an idea followed forward) */
  made_by?: string | null;
  href: string;
  group: string;
  seq: number | null;
  uses: string[];
  consulted: string[];
  stale?: Stale | null;
  /** V13: what differs from the closest sibling result, written by the server ("QQQ instead of SPY", "stop 50%"); "" or absent
      when nothing tells them apart or the server is older */
  subtitle?: string;
  /** V14: the same plan calculated again since, on other data or by corrected code */
  newer?: Newer | null;
}
export interface Newer { id: string; href: string; created: string; status: string; text: string }
export interface Group {
  id: string;
  label: string;
  /** short: "7 Dec 2026, 12:37 to 13:05" for a group made by time, else the first question (about 90 characters) */
  title?: string;
  /** one quiet line: how the group was made and where it came from */
  note?: string;
  started: string;
  ended: string;
  count: number;
  source: Source | string;
  how: "session" | "conversation" | "time";
}
/** `total` what the filters leave, `found` what the search found before them; `offers` the values each filter can take, the most frequent first;
    `earlier_looks` how many results that looks at followed ideas calculated are left out, all but each idea's latest. */
export interface EntriesResponse { entries: Entry[]; total: number; found?: number; offers?: { symbols: string[]; makers: string[]; states: string[] }; groups: Group[]; earlier_looks?: number }
export interface GroupResponse { group: Group; entries: Entry[] }

/** What an investigation shows of one result (GET /api/lib/groups/{gid}/cards, /api/lib/results/{id}/card). */
export interface Card {
  id: string;
  kind: "study" | "backtest";
  /** V14: its name, written from the plan that was run */
  title?: string;
  question: string;
  created: string;
  symbol: string | null;
  status: "confirmed" | "withheld";
  /** lead: a backtest's answer sentence (a study's only when it has no figure and no short sentences) */
  answer: { lead: string; short: string[]; figure: { value: string; caption: string } | null };
  /** a backtest's one supporting line ("247 of 706 trades (35.0%) made money.") */
  line: string | null;
  /** the run of several backtests at once this result belongs to, with the name it was given there ("A 1%"); results of
      one batch share their question, so the label is what tells them apart */
  batch?: { id: string; index: number | null; of: number | null; label: string | null } | null;
  /** a checked backtest that made trades, as one row of a table: the figures its answer sentence is made of, already rounded
      as the sentence rounds them, and its cost setting in words ("with no costs", "at $0.65 a contract and 1% slippage") */
  row?: { trades: number; before_costs: number; costs: number; after_costs: number; made_money_percent: number; costs_words?: string } | null;
  picture:
    | { type: "equity"; caption: string; points: [string, number][] }
    | { type: "bars"; caption: string; items: { label: string; value: number; note: string }[];
        orientation?: "horizontal" | "vertical"; reference?: { value: number; label: string } | null }
    // value_kind: the measure's unit (as MeasureView.value_kind); older servers do not send it and the edges are plain numbers
    | { type: "histogram"; caption: string; edges: number[]; counts: number[]; value_kind?: string | null }
    | null;
  /** a withheld result: why, and nothing else */
  why: string | null;
  /** V13: what differs from the closest sibling result (server's words); "" or absent when nothing to say */
  subtitle?: string;
}
/** The backtests of an investigation worth comparing: same symbol and period, different rules, one cost setting. */
export interface CompareOffer {
  ids: string[]; count: number; of: number; symbol: string | null; start: string | null; end: string | null;
  costs: CostSetting; no_costs: boolean; what: string; note: string;
}
export interface GroupCardsResponse extends GroupResponse { cards: Record<string, Card>; offer: CompareOffer | null }

/** The id part of an entry's ref ("result:48f1880a8146" gives "48f1880a8146"). */
export const refId = (ref: string) => ref.slice(ref.indexOf(":") + 1);

export interface Finding {
  id: string;                  // "costs" | "one_trade" | "few_trades" | "years" | "sample" | "drift" | "baseline" | "chance" | "exits" | "not_an_edge" | ...
  tone: "caution" | "plain" | "reassuring";
  title: string;
  text: string;
  numbers: Record<string, any>;
}
export interface Insight { findings: Finding[]; concentration: Record<string, any> | null; by_year: any[]; sample: Record<string, any>; groups?: StudyGroup[] }
/** One group (or band) of a study, side by side (insight.study_groups). */
export interface StudyGroup {
  label: string; definition: string | null; type: string | null; k: number | null; n: number | null; percent: number | null;
  interval_95: [number, number] | null; value: string | null; small: boolean;
  /** Days of the period on which it could not be told whether they belong to it: a price the condition needs is not stored. */
  unjudged?: number;
}
/** A study's short answer (insight.answer): the figure, one to three short sentences, the exact wording counted. */
export interface StudyAnswer { figure?: { value: string; caption: string } | null; short?: string[]; counted?: string | null }

export interface FrequencyFigure {
  type: "frequency"; k: number; n: number; percent: number; outcome_unknown?: number;
  /** days that meet the conditions and have nothing to count, and how many of them only because the outcome is still to come */
  no_outcome?: number; not_yet?: number;
  baseline?: { k: number; n: number; percent: number } | null;
  interval_95?: [number, number] | null;
  against_other_sessions?: { other_k: number; other_n: number; other_percent: number; difference_points: number; p_value: number } | null;
  [key: string]: any;
}
export type MeasureFigure = FrequencyFigure | ({ type: string } & Record<string, any>);

export interface Histogram { edges: number[]; counts: number[] }

export interface MeasureView {
  index: number;
  label: string;
  type: string;
  status: string;
  headline: string;
  figure: MeasureFigure;
  by_year: { year: number; k: number; n: number; percent: number }[] | null;
  by_weekday: { weekday: string; k: number; n: number; percent: number }[] | null;
  values: { n: number; histogram: Histogram } | null;
  /** statistics only: what sort of number each session's value is ("percent", "price", "points", "time", ...) */
  value_kind?: string | null;
}
export interface StudyView {
  sessions: Record<string, any>;
  /** on how many exchange days between its first and its last day no price is stored */
  not_stored?: number;
  /** where the study needs prices by the minute and these begin later than its period: from when, and how many days it could count since */
  by_minute?: { since: string; days: number; selected: number; unjudged: number } | null;
  conditions: { text: string; true: number; false: number; unknown: number; cumulative_true?: number }[];
  selected: number;
  not_evaluable: number;
  measures: MeasureView[];
  insight?: Insight;
}

export type ExitKind = "on_time" | "older_trade" | "delayed" | "settlement" | "unavailable";
export interface BacktestView {
  figures: Record<string, any>;
  period: { asked?: any; tested?: { start: string; end: string; sessions: number }; note?: string } & Record<string, any>;
  prices: { used?: string; why?: string } & Record<string, any>;
  entries: Record<string, any>;
  account: { start: number; end: number };
  costs: { before_costs: number; slippage: number; commissions: number; net: number; profitable_before_costs: boolean; profitable_after_costs: boolean };
  equity: [string, number][];
  drawdown: [string, number][];
  histogram: Histogram;
  monthly: { month: string; pnl: number; trades: number; wins: number }[];
  yearly: { year: number; pnl: number; trades: number; wins: number; win_rate_percent: number }[];
  positions: { label: string; trades: number; net_pnl: number; win_rate_percent: number }[];
  exit_kinds: { kind: ExitKind | string; label: string; count: number }[];
  /** engine 7.1.0 and later: recorded prices the trades needed and did not find; what early closes changed; positions with no exit price */
  coverage?: ContractDays | null;
  early_closes?: Record<string, any> | null;
  unresolved?: Record<string, any>[];
  /** V14: notes of the calculation that change what the figures mean, shown beside them */
  beside?: string[];
  insight: Insight;
  recost: { ok: boolean; why: string };
  /** the largest fall's dates, worked out by the server when the record is read (users r2 A6); null when it gives none */
  drawdown_dates?: { peak_date: string | null; trough_date: string; recovered_date: string | null } | null;
  /** engine 7.2.3 (w6-FIELDS): on what prices targets and stops were checked, and the server's sentence saying it (null for an older
      record: say nothing then) */
  trigger_basis?: "recorded" | "mixed" | null;
  trigger_basis_words?: string | null;
  /** the engine's count of price exits carried out later than their condition was met; `recorded` false = not known (older record) */
  late_price_exits?: LatePriceExits | null;
  /** the average slippage charged per option share on the fills */
  slippage_per_share?: { dollars: number; cents: number; dollars_a_contract: number; basis: "engine" | "legs" } | null;
}
export interface LatePriceExits {
  recorded: boolean; price_exits: number; count: number; stops: number; median_wait_minutes: number | null;
  longest_wait_minutes: number | null; loss_beyond_stop_dollars: number | null;
  example?: { trade: number; entry_date: string; reason: string; waited_for: string[] } | null;
}
/** A price exit carried out later than the minute its condition was met on the legs' last known prices (engine 7.2.3) */
export interface LateExit {
  reason: string; rule: string; reached_time: string; carried_out_time: string; minutes_later: number; waited_for: string[];
  beyond_level_dollars: number | null; words: string;
}
/** Contract-and-session pairs a backtest's trades were held through: how many it needed and how many were never downloaded. */
export interface ContractDays { pairs_needed: number; pairs_missing: number; trades_affected: number; truncated: boolean }

export interface ResultView {
  id: string;
  kind: "study" | "backtest";
  question: string;
  created: string;
  symbol: string | null;
  status: "confirmed" | "withheld";
  headline: string;
  reading: string;
  parts: { path: string; role: string; text: string }[];
  assumptions: string[];
  conventions: string[];
  notes: string[];
  origin: Origin | null;
  engine_version: string | null;
  source: Source;
  source_label: string;
  plan: Record<string, any>;
  check: { agree: boolean; method: string; line: string; failed: { name: string; detail: string }[] };
  answer: { lead: string; points: string[] } & StudyAnswer;
  neighbours: {
    group: Group | null; previous: Entry | null; next: Entry | null; uses: Entry[]; used_by: Entry[];
    run_again_from?: Entry | null; run_again_as?: Entry[];  // a result run again after its missing prices were fetched, and its original
  };
  study: StudyView | null;
  backtest: BacktestView | null;
  unconfirmed: Record<string, any> | null;
  /** a withheld backtest: the same count as BacktestView.coverage */
  coverage?: ContractDays | null;
  stale?: Stale | null;
  /** V13: each later identical request answered from this stored record (which is unchanged), oldest first */
  asked_again?: AskedAgain[];
  /** V13: what differs from the closest sibling result, written by the server; "" or absent when there is nothing to say */
  subtitle?: string;
  /** a backtest that made no trade although every check passed: there is no statistic to show, only what was skipped and why */
  empty?: boolean;
  /** V14: the result's name, written from the plan that was run (the question is what was typed) */
  title?: string;
  /** V14: what happened, against what, and how far to trust it, each one sentence; null when the figures hold no such sentence */
  conclusion?: Conclusion | null;
  /** other results of the same batch, and the address that compares them */
  batch?: { size: number; stored: number; compare: string | null } | null;
  /** V14: the same plan calculated again since, on other data or by corrected code */
  newer?: Newer | null;
  /** V14: ideas frozen from this answer ("source"), and those whose days since it holds ("days") */
  followed?: { of: "source" | "days"; id: string; idea: string; active: boolean; state: string; lead: string; frozen: string; first_session: string }[];
  /** V14: what was changed from the result it was made from, in words */
  changes?: string[];
}
export interface Conclusion {
  lead: string; second: string | null; why: string | null; asked: string | null; benchmark: string | null; gap_points: number | null;
  paired?: { only_first: number; only_second: number; p_value: number } | null;
}

export interface AskedAgain { created: string; question: string; source: string; source_label: string; conversation: string | null }

export interface TradeRow {
  n: number;
  date: string;
  position: string;
  what: string;
  entry_time: string;
  exit_time: string;
  entry_price: number;
  exit_price: number;
  contracts: number;
  pnl: number;
  before_costs: number;
  costs: number;
  exit_kind: ExitKind | string;
  exit_label: string;
  /** the server's words for how the trade was closed (rule and timing), e.g. "stop, reached 13:43, carried out 11 minutes later:
      the 575 put had not traded"; absent from an older server */
  exit_words?: string;
  exit_late?: LateExit | null;
  flags: string[];
  win: boolean;
}
export interface TradesResponse { rows: TradeRow[]; total: number }

/** One stored one-minute bar: [unix seconds, open, high, low, close, volume]. */
export type Bar = [number, number, number, number, number, number];
export interface PricePoint { t: number; recorded: number; filled: number }
export interface TradeView {
  row: TradeRow;
  legs: (Record<string, any> & { label: string })[];
  why: { entered: string[]; exited: string[] };
  /** `note` is the server's one sentence on how the trade was closed; `rule` the sentence naming the plan's rule that closed it */
  exit: { kind: string; label: string; requested_time: string | null; filled_time: string | null; delay_seconds: number;
    price_age_seconds: number | null; sessions_late?: number | null; age_recorded?: boolean; rule?: string | null; note: string;
    late_price_exit?: LateExit | null };
  costs: { before_costs: number; slippage: number; commissions: number; net: number };
  underlying: { symbol: string; date: string; bars: Bar[]; marks: { t: number; label: string; price: number }[] };
  contracts: { label: string; bars: Bar[]; entry: PricePoint; exit: PricePoint | null; note: string }[];
}

export type Outcome = "hit" | "miss" | "unknown";
export interface SessionsResponse { rows: { date: string; outcome: Outcome; value: number | null }[]; total: number }
export interface BarsResponse { symbol: string; date: string; bars: Bar[]; previous_close: number | null }

export interface CostSetting { commission_per_contract: number; slippage_percent: number; slippage_dollars: number }
export interface ScopeItem {
  trades: number; net: number; before_costs: number; costs: number; win_rate_percent: number; average: number; median: number;
  best: number; worst: number; max_drawdown_dollars: number; equity: [string, number][]; monthly: { month: string; pnl: number }[]; histogram: Histogram;
}
export interface Scope { sessions: number; first: string; last: string; what: string; items: Record<string, ScopeItem> }
export interface Pair {
  // interval, t and p are null when overlapping trades leave too few independent sessions (statistics review S2; `withheld` says why)
  a: string; b: string; n: number; mean_difference: number; interval_95: [number, number] | null; t: number | null; p_value: number | null;
  a_better: number; b_better: number; ties: number; sign_p_value: number | null; lag?: number; method?: "t" | "hansen_hodrick"; withheld?: string;
  verdict: string;
  top_sessions: { date: string; a: number; b: number; difference: number }[];
}
/* ------------------------------------------------------------------------------------------------ G. Claude Code */
export interface AskStatus {
  engine: string;
  claude_code: { found: boolean; version: string | null; signed_in: boolean | null; ready: boolean; problem: string | null; what_to_do: string | null };
  chosen: boolean;
  /** V12.1: Strata can open Claude Code's own sign-in on this computer (POST /api/ask/sign-in) */
  sign_in_here?: boolean;
  /** V14: who reads a typed question while Claude Code is not the chosen assistant (null when it is chosen) */
  otherwise?: { kind: "built_in" | "local" | "provider"; name: string; paid: boolean; problem?: string } | null;
}
export interface Step {
  id: string; tool: string; label: string; status: "running" | "done" | "failed"; seconds: number | null; result_id: string | null;
  done?: number | null; total?: number | null;   // a step that runs several tests: how many of them have finished (QA1 section 6)
}
/** The program's last rate-limit report of a turn (QA1 section 6): one quiet line on the page, never a meter. */
export interface Usage {
  windows: { name: string; percent: number | null; resets: string | null }[];
  status: "allowed" | "allowed_warning" | "rejected" | string;
  extra_usage: boolean;
}
export interface Turn {
  n: number;
  question: string;
  status: "running" | "done" | "stopped" | "failed";
  text: string;
  steps: Step[];
  results: string[];
  error: { kind: string; message: string; what_to_do: string } | null;
  figures_check: FiguresCheck | null;
  seconds: number | null;
  started: string;
  model: string | null;
  usage?: Usage | null;
  /** V14: by which rule the figures were checked; absent on a turn stored before V14 */
  figures_rule?: number;
  /** V14: the earlier results the answer read, or states a figure of */
  rests_on?: string[];
  /** V14: for each result, every part in which its plan differs from the result of its kind before it (`from`), and what else is not alike */
  changes?: { id: string; from: string; changes: string[]; also?: string[] }[];
  /** V14: the names the assistant gave the backtests it ran together ("5% slippage"), by their result */
  labels?: Record<string, string>;
}
/** What was found of the figures an answer states (ai/figures.py): `sign`, `withheld` name some of `not_found`; `not_checked` was not decided. */
/** A figure and what the results hold instead: of a limit ("more than 50%") the number itself, of a figure said of the wrong one of two opposites its side. */
export interface Instead { figure: string; held: string }
export interface FiguresCheck {
  checked: number; not_found: string[]; sign?: string[]; side?: Instead[]; opposite?: Instead[]; withheld?: string[]; not_checked?: string[]; in?: { id: string; figures: string[] }[]; chart?: string;
}
export interface Conversation { id: string; title: string; created: string; running: boolean; turns: Turn[] }

export type LibraryEvent = { type: "hello"; count: number } | { type: "result"; head: Head };
export type ConversationEvent =
  | { type: "start"; turn: number; model?: string | null }
  | { type: "text"; delta: string }
  | { type: "step"; step: Step }
  | { type: "result"; result_id: string; head: Head }
  | { type: "error"; error: { kind: string; message: string; what_to_do: string } }
  | { type: "progress"; step: string; done: number; total: number; label?: string | null }
  | ({ type: "usage" } & Usage)
  | { type: "done"; turn: Turn };

/* ------------------------------------------------------------------------------------------------ hooks */
export const qs = (o: Record<string, string | number | null | undefined>) => {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(o)) if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : "";
};

/** `recent`: without what the page "Check the numbers" calculated: a short list of the last answers is for what was asked. */
export interface EntriesQuery { q?: string; kind?: EntryKind | ""; limit?: number; offset?: number; symbol?: string; by?: string; state?: string; recent?: boolean;
  /** only what can be compared with a question of how often ("days"), a test of options or shares, or a test of futures */
  beside?: "days" | "options" | "futures" }
/** The research library, newest first. Keeps the previous answer on screen while a new search loads. */
export function useEntries(p: EntriesQuery = {}) {
  const params = { q: p.q?.trim() || "", kind: p.kind || "", limit: p.limit ?? 200, offset: p.offset ?? 0, symbol: p.symbol || "", by: p.by || "", state: p.state || "", recent: p.recent ? "true" : "", beside: p.beside || "" };
  return useQuery({
    queryKey: ["v12", "entries", params],
    queryFn: () => api.get<EntriesResponse>(`/api/lib/entries${qs(params)}`),
    placeholderData: keepPreviousData,
    staleTime: 30_000,
    retry: false,
  });
}

export function useGroup(gid: string | undefined) {
  return useQuery({ queryKey: ["v12", "group", gid], queryFn: () => api.get<GroupResponse>(`/api/lib/groups/${gid}`), enabled: !!gid, retry: false });
}

/** The cards of every result of a group, and the comparison to offer, in one request. Its key starts with
    ["v12", "group"], so the library stream refreshes it with the group. Keeps the cards on screen while it refreshes. */
export function useGroupCards(gid: string | undefined) {
  return useQuery({
    queryKey: ["v12", "group", gid, "cards"],
    queryFn: () => api.get<GroupCardsResponse>(`/api/lib/groups/${gid}/cards`),
    enabled: !!gid,
    placeholderData: keepPreviousData,
    retry: false,
  });
}

/** One result's card (for a card shown on its own; an investigation gets every card at once with useGroupCards). */
export function useCard(id: string | undefined, enabled = true) {
  return useQuery({ queryKey: ["v12", "card", id], queryFn: () => api.get<Card>(`/api/lib/results/${id}/card`), enabled: !!id && enabled, retry: false });
}

/** Which of these results to offer to compare (the server chooses: library.offer_for), or null. */
export function useOffer(ids: string[], enabled = true) {
  return useQuery({
    queryKey: ["v12", "offer", ids.join(",")], queryFn: () => api.get<{ offer: CompareOffer | null }>(`/api/lib/offer?ids=${ids.join(",")}`),
    enabled: enabled && ids.length > 1, staleTime: 60_000, retry: false,
  });
}

export function useResult(id: string | undefined) {
  return useQuery({ queryKey: ["v12", "result", id], queryFn: () => api.get<ResultView>(`/api/lib/results/${id}`), enabled: !!id, staleTime: 5 * 60_000, retry: false });
}

/** Every trade of a backtest (compact rows). Off for a withheld result: pass enabled=false. */
export function useTrades(id: string | undefined, enabled = true) {
  return useQuery({ queryKey: ["v12", "trades", id], queryFn: () => api.get<TradesResponse>(`/api/lib/results/${id}/trades`), enabled: !!id && enabled, staleTime: 5 * 60_000, retry: false });
}

export function useTrade(id: string | undefined, n: number | null | undefined) {
  return useQuery({
    queryKey: ["v12", "trade", id, n],
    queryFn: () => api.get<TradeView>(`/api/lib/results/${id}/trades/${n}`),
    enabled: !!id && n !== null && n !== undefined,
    staleTime: 10 * 60_000,
    retry: false,
  });
}

export interface SessionsQuery { measure?: number; outcome?: "all" | Outcome; offset?: number; limit?: number }
export function useSessions(id: string | undefined, p: SessionsQuery = {}) {
  const params = { measure: p.measure ?? 0, outcome: p.outcome ?? "all", offset: p.offset ?? 0, limit: p.limit ?? 500 };
  return useQuery({
    queryKey: ["v12", "sessions", id, params],
    queryFn: () => api.get<SessionsResponse>(`/api/lib/results/${id}/sessions${qs(params)}`),
    enabled: !!id,
    placeholderData: keepPreviousData,
    staleTime: 5 * 60_000,
    retry: false,
  });
}

export function useBars(symbol: string | null | undefined, date: string | null | undefined) {
  return useQuery({
    queryKey: ["v12", "bars", symbol, date],
    queryFn: () => api.get<BarsResponse>(`/api/lib/bars${qs({ symbol, date })}`),
    enabled: !!symbol && !!date,
    staleTime: 30 * 60_000,
    retry: false,
  });
}

const ASK_STATUS_KEY = ["v12", "ask-status"];

/** Who answers questions typed on the home page. A failure means "as before": the page says nothing about it.
    V12.1: while Claude Code is found but not ready (not signed in, say), the status is read again, fresh, whenever the
    window gets the focus back, so that the page corrects itself after the owner has signed in elsewhere.
    V14: who answers can be changed in another window too, with the application and a browser side by side, so it is read
    again on every return to this one. (The library's own option sees only a window that was hidden.) */
export function useAskStatus() {
  const q = useQuery({ queryKey: ASK_STATUS_KEY, queryFn: askStatus, staleTime: 60_000, retry: false });
  const waiting = !!q.data?.claude_code?.found && !q.data.claude_code.ready;
  useEffect(() => {
    const again = () => { waiting ? checkClaudeAgain().catch(() => {}) : void queryClient.refetchQueries({ queryKey: ASK_STATUS_KEY }, { cancelRefetch: false }); };
    window.addEventListener("focus", again);
    return () => window.removeEventListener("focus", again);
  }, [waiting]);
  return q;
}
export const askStatus = () => api.get<AskStatus>("/api/ask/status");

let rereading: Promise<AskStatus> | null = null;
/** Reads the status again with fresh=1 (the server forgets its remembered sign-in answer first) into the same cache as
    useAskStatus. Several pages asking at once share one request. */
export function checkClaudeAgain(): Promise<AskStatus> {
  if (!rereading) {
    rereading = api.get<AskStatus>("/api/ask/status?fresh=1")
      .then((s) => { queryClient.setQueryData(ASK_STATUS_KEY, s); return s; })
      .finally(() => { rereading = null; });
  }
  return rereading;
}

/** Opens Claude Code's own sign-in in a window of its own on this computer; the server says what happened in one sentence. */
export function useSignInClaude() {
  return useMutation({ mutationFn: () => api.post<{ opened: boolean; message: string }>("/api/ask/sign-in") });
}

/** One conversation answered by Claude Code. `poll` asks again every 3 s while a turn runs (a fallback to the stream). */
export function useConversation(sid: string | undefined, poll = false) {
  return useQuery({
    queryKey: ["v12", "conversation", sid],
    queryFn: () => api.get<Conversation>(`/api/ask/${sid}`),
    enabled: !!sid,
    retry: false,
    refetchInterval: (q) => (poll && q.state.data?.running ? 3000 : false),
  });
}

/** Starts a turn (a new conversation when `conversation` is null); returns at once. `request`: the question's own name; sent again with it
    after a lost reply, it is the same turn and is not asked twice. A question that was refused may have been refused because another reader was
    chosen meanwhile, in another window: who answers is read again. */
export const askClaudeCode = (text: string, conversation: string | null = null, request?: string) =>
  api.post<{ conversation: string; turn: number }>("/api/ask", { text, conversation, request }).catch((e) => { void askAgainWhoAnswers(); throw e; });

export const stopConversation = (sid: string) => api.post<{ stopped: boolean }>(`/api/ask/${sid}/stop`);

/** Who answers was changed: what was known about it is forgotten, so that no question is sent by the old answer meanwhile. */
export const askAgainWhoAnswers = () => queryClient.resetQueries({ queryKey: ["v12", "ask-status"] });

/** Saves the setting ai.engine = "claude_code" through the settings route, as pages/Settings.tsx saves a setting. */
export function useChooseClaudeCode() {
  return useMutation({
    mutationFn: () => api.put<any>("/api/settings", { settings: { "ai.engine": "claude_code" } }),
    onSuccess: (d) => {
      if (d && typeof d === "object" && "settings" in d) queryClient.setQueryData(["settings"], d);
      void askAgainWhoAnswers();
    },
  });
}

/* ------------------------------------------------------------------------------------------------ streams */
export interface SubscribeOptions {
  /** open again after the server closed or refused the stream, waiting 2 s, then 4, 8, ... up to 60 s (default true) */
  reconnect?: boolean;
  /** close for good when this returns true for an event (e.g. a "done" event) */
  closeOn?: (e: any) => boolean;
  onError?: () => void;
}

/** Opens an event stream; every `data:` line is parsed as JSON and handed to onEvent. Returns the function that closes it. */
export function subscribe<E = any>(url: string, onEvent: (e: E) => void, opts: SubscribeOptions = {}): () => void {
  let es: EventSource | null = null;
  let closed = false;
  let wait = 2000;
  let timer: ReturnType<typeof setTimeout> | null = null;
  const open = () => {
    if (closed) return;
    es = new EventSource(url);
    es.onopen = () => { wait = 2000; };
    es.onmessage = (m) => {
      let e: any;
      try { e = JSON.parse(m.data); } catch { return; }
      onEvent(e);
      if (opts.closeOn?.(e)) stop();
    };
    es.onerror = () => {
      opts.onError?.();
      // a dropped connection is retried by the browser itself; a refused one (404, 500) is CLOSED and retried here, slowly
      if (es && es.readyState === EventSource.CLOSED && !closed && opts.reconnect !== false) {
        timer = setTimeout(open, wait);
        wait = Math.min(wait * 2, 60_000);
      }
    };
  };
  const stop = () => {
    closed = true;
    if (timer) clearTimeout(timer);
    es?.close();
  };
  open();
  return stop;
}

export const subscribeLibrary = (onEvent: (e: LibraryEvent) => void, opts?: SubscribeOptions) => subscribe<LibraryEvent>("/api/lib/stream", onEvent, opts);
export const subscribeConversation = (sid: string, onEvent: (e: ConversationEvent) => void, opts?: SubscribeOptions) =>
  subscribe<ConversationEvent>(`/api/ask/${sid}/stream`, onEvent, { reconnect: false, ...opts });

/* One library stream for the whole window, however many parts of it listen: a browser keeps six connections to one address open, and a stream
   holds one for as long as it lasts. */
const listeners = new Set<(ref: string) => void>();
let closeLibrary: (() => void) | null = null;

function openLibrary(): () => void {
  const again = (...keys: unknown[][]) => keys.forEach((k) => void queryClient.invalidateQueries({ queryKey: ["v12", ...k] }));
  // the server ends the stream after 45 s and the browser connects again a second later; a result saved in that second
  // is not sent as an event, but the new connection's "hello" counts it: a count that changed refreshes the lists
  let count: number | null = null;
  return subscribeLibrary((e) => {
    if (e.type === "hello") {
      if (count !== null && e.count !== count) again(["entries"], ["group"]);
      count = e.count;
      return;
    }
    if (e.type !== "result" || !e.head?.result_id) return;
    const ref = `result:${e.head.result_id}`;
    // new only when no list on screen holds it yet (a head that changed is refreshed, not marked)
    const known = queryClient.getQueriesData<EntriesResponse>({ queryKey: ["v12", "entries"] }).some(([, d]) => d?.entries?.some((x) => x.ref === ref));
    again(["entries"], ["group"], ["result", e.head.result_id], ["card", e.head.result_id]);
    if (known) return;
    if (count !== null) count += 1;
    listeners.forEach((on) => on(ref));
  });
}

/** Keeps the library pages up to date: on every new or changed result, refreshes the v12 queries, and returns the refs
    ("result:<id>") that appeared while the page was open, each for `forMs` (to mark the new line "new" for a moment). */
export function useLibraryLive(forMs = 8000): Set<string> {
  const [fresh, setFresh] = useState<Set<string>>(() => new Set());
  useEffect(() => {
    const timers: ReturnType<typeof setTimeout>[] = [];
    const on = (ref: string) => {
      setFresh((s) => new Set(s).add(ref));
      timers.push(setTimeout(() => setFresh((s) => { const n = new Set(s); n.delete(ref); return n; }), forMs));
    };
    listeners.add(on);
    closeLibrary ??= openLibrary();
    return () => {
      timers.forEach(clearTimeout);
      listeners.delete(on);
      if (!listeners.size) { closeLibrary?.(); closeLibrary = null; }
    };
  }, [forMs]);
  return fresh;
}

/** V13 (study page): one group's own figure for one measure of a study with groups, and the comparison between the groups,
    as the server sends them on a MeasureView (plan/insight.study_measures `groups` and `difference`). Absent on a study
    without groups, and on a server that does not send them yet: the page then says the measure's figure is over every
    session, the groups together. */
export interface MeasureGroupFigure { label: string; figure: Record<string, any> }
export type MeasureViewGrouped = MeasureView & { groups?: MeasureGroupFigure[] | null; difference?: Record<string, any> | null };

/** V13 round r1 (backtest page): how many trades each rule closed, as the server counts them (the backtest view's
    `exit_reasons`: `reason` is the engine's exit_reason of the trade rows, `label` its words). Absent from a server that does
    not send it: the page then shows no count and no filter per rule (it never counts them itself). */
export interface ExitReasonCount { reason: string; label: string; count: number }
export type BacktestViewWithReasons = BacktestView & { exit_reasons?: ExitReasonCount[] | null };

/** V13 fix round w5 (triage rank 8): the stored figures of a study with groups, from GET /api/plan/results/{id} (the same
    record the assistant's get_result reads): each group's own figure of the plan's measure and of each further measure
    (`figures.groups[i].measure`, with its 95% range and how it was worked out) and the stored comparison between two groups
    (`figures.difference`). The result view does not carry them yet; the page reads them here instead of showing a pooled
    range alone. `enabled` false: no request. */
export interface StoredGroupFigures {
  figures?: { measure?: Record<string, any>; groups?: { label: string; measure?: Record<string, any> }[] | null; difference?: Record<string, any> | null } | null;
  more?: { figures?: { measure?: Record<string, any>; groups?: { label: string; measure?: Record<string, any> }[] | null; difference?: Record<string, any> | null } | null }[] | null;
}
export function useStoredGroupFigures(id: string | undefined, enabled: boolean) {
  return useQuery({
    queryKey: ["v12", "stored-group-figures", id],
    queryFn: () => api.get<StoredGroupFigures>(`/api/plan/results/${id}`),
    enabled: !!id && enabled,
    staleTime: 5 * 60_000,
    retry: false,
  });
}

/** V13 round r2 (C-1): the unit a study measure's values are in when it is not a percent (`unit_label`: "bp", "$ per $10,000",
    "points"), with value_kind "number". Older servers send neither; the page then prints what it printed before. */
export type MeasureUnit = { unit_label?: string | null };
export const unitLabelOf = (m: unknown): string | null => {
  const u = (m as MeasureUnit | null | undefined)?.unit_label;
  return typeof u === "string" && u.trim() ? u.trim() : null;
};

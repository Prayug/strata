/* The account's rules as they are typed, and the rules object they stand for. Only the fields strata.account.rules knows; the server
   checks them and refuses in its own words. */
import type { Rules } from "./api";

/** The form's state: text as typed, turned into the rules JSON by `toRules`. */
export interface Form {
  starting_balance: string; profit_target: string;
  dd_kind: "" | "static" | "trailing_end_of_day" | "trailing_intraday"; dd_amount: string; dd_stops: string;
  dll_amount: string; dll_on: "stop_for_day" | "fail";
  pos_contracts: string; pos_over: "reject_trade" | "fail";
  consistency: string; min_days: string; max_days: string; max_calendar: string;
  commission: string; eval_fee: string; eval_billing: "one_time" | "monthly"; reset: string; activation: string;
  payout_split: string; payout_threshold: string; payout_between: string; payout_buffer: string;
  source: string; checked_on: string;
}

/** The kinds of drawdown: the rule's name for it, a short name, and what it does. */
export const DRAWDOWNS: [Exclude<Form["dd_kind"], "">, string, string][] = [
  ["static", "Static", "a fixed floor below the starting balance"],
  ["trailing_end_of_day", "Trailing, end of day", "follows the highest closing balance"],
  ["trailing_intraday", "Trailing, intraday", "follows the highest equity, open profit included"],
];

// The size the page runs: the box read as a number above zero, or null and nothing is run (review 2 S2-2: "1,5" once ran size 1 by
// a fallback, answered a question nobody asked, and put "1,5" in the address, which then refused to run). The server checks the upper bound.
export function readSize(text: string): number | null {
  const t = text.trim();
  if (t === "") return null;
  const k = Number(t);
  return Number.isFinite(k) && k > 0 ? k : null;
}

export const EMPTY: Form = {
  starting_balance: "", profit_target: "", dd_kind: "", dd_amount: "", dd_stops: "", dll_amount: "", dll_on: "stop_for_day", pos_contracts: "", pos_over: "reject_trade",
  consistency: "", min_days: "", max_days: "", max_calendar: "", commission: "", eval_fee: "", eval_billing: "one_time", reset: "", activation: "",
  payout_split: "", payout_threshold: "", payout_between: "", payout_buffer: "", source: "", checked_on: "",
};

// A number as typed, with or without its dollar sign and with its thousands set apart (50,000) or not. Anything else is sent as typed, so that the
// server refuses it in its own words: a comma in any other place is no part of a number here ("0,70" once became $70 a contract).
const n = (s: string): number | string => {
  const t = s.trim().replace(/^([+-]?)\$\s*|\s*\$$/g, "$1").replace(/^[+-]?[1-9]\d{0,2}(?:[,\s]\d{3})+(?=\.\d*$|$)/, (whole) => whole.replace(/[,\s]/g, ""));
  return t !== "" && Number.isFinite(Number(t)) ? Number(t) : s.trim();
};
const has = (s: string) => s.trim() !== "";

export function toRules(f: Form): Rules {
  const r: Rules = { starting_balance: has(f.starting_balance) ? n(f.starting_balance) : null };
  if (has(f.profit_target)) r.profit_target = n(f.profit_target);
  if (f.dd_kind) r.drawdown = { kind: f.dd_kind, amount: has(f.dd_amount) ? n(f.dd_amount) : null, ...(has(f.dd_stops) && f.dd_kind !== "static" ? { stops_rising_at: n(f.dd_stops) } : {}) };
  if (has(f.dll_amount)) r.daily_loss_limit = { amount: n(f.dll_amount), on_breach: f.dll_on };
  if (has(f.pos_contracts)) r.position_limit = { contracts: n(f.pos_contracts), over_limit: f.pos_over };
  if (has(f.consistency)) r.consistency = { max_day_percent: n(f.consistency) };
  if (has(f.min_days)) r.min_trading_days = n(f.min_days);
  if (has(f.max_days)) r.max_trading_days = n(f.max_days);
  if (has(f.max_calendar)) r.max_calendar_days = n(f.max_calendar);
  const fees: Rules = {};
  if (has(f.commission)) fees.commission_per_contract = n(f.commission);
  if (has(f.eval_fee)) fees.evaluation = { amount: n(f.eval_fee), billing: f.eval_billing };
  if (has(f.reset)) fees.reset = n(f.reset);
  if (has(f.activation)) fees.activation = n(f.activation);
  if (Object.keys(fees).length) r.fees = fees;
  // any of its boxes makes a payout rule: without the share the server says that it is needed, and nothing is left out without a word
  if ([f.payout_split, f.payout_threshold, f.payout_between, f.payout_buffer].some(has)) {
    r.payout = { ...(has(f.payout_split) ? { profit_split_percent: n(f.payout_split) } : {}), ...(has(f.payout_threshold) ? { threshold: n(f.payout_threshold) } : {}),
                 ...(has(f.payout_between) ? { min_trading_days_between: n(f.payout_between) } : {}), ...(has(f.payout_buffer) ? { buffer: n(f.payout_buffer) } : {}) };
  }
  if (has(f.source)) r.source = f.source.trim();
  if (has(f.checked_on)) r.checked_on = f.checked_on;
  return r;
}

const s = (v: unknown) => (v === undefined || v === null ? "" : String(v));

export function fromRules(r: Rules): Form {
  const g = (o: unknown, k: string) => (o && typeof o === "object" ? (o as Record<string, unknown>)[k] : undefined);
  const dd = r.drawdown, dll = r.daily_loss_limit, pos = r.position_limit, fees = r.fees, ev = g(fees, "evaluation"), p = r.payout;
  return {
    ...EMPTY,
    starting_balance: s(r.starting_balance), profit_target: s(r.profit_target),
    dd_kind: (s(g(dd, "kind")) as Form["dd_kind"]) || "", dd_amount: s(g(dd, "amount")), dd_stops: s(g(dd, "stops_rising_at")),
    dll_amount: s(g(dll, "amount")), dll_on: (s(g(dll, "on_breach")) as Form["dll_on"]) || "stop_for_day",
    pos_contracts: s(g(pos, "contracts")), pos_over: (s(g(pos, "over_limit")) as Form["pos_over"]) || "reject_trade",
    consistency: s(g(r.consistency, "max_day_percent")), min_days: r.min_trading_days ? s(r.min_trading_days) : "", max_days: s(r.max_trading_days), max_calendar: s(r.max_calendar_days),
    commission: g(fees, "commission_per_contract") ? s(g(fees, "commission_per_contract")) : "", eval_fee: s(g(ev, "amount")),
    eval_billing: (s(g(ev, "billing")) as Form["eval_billing"]) || "one_time", reset: g(fees, "reset") ? s(g(fees, "reset")) : "",
    activation: g(fees, "activation") ? s(g(fees, "activation")) : "",
    payout_split: s(g(p, "profit_split_percent")), payout_threshold: g(p, "threshold") ? s(g(p, "threshold")) : "",
    payout_between: g(p, "min_trading_days_between") ? s(g(p, "min_trading_days_between")) : "", payout_buffer: g(p, "buffer") ? s(g(p, "buffer")) : "",
    source: s(r.source), checked_on: s(r.checked_on),
  };
}

/** The source of rules that started from an example and were then changed. */
export const editedSource = (example: string) => `started from the example “${example}”, then changed`;

/** Whether any rule of the form differs from another form (the source and the date it was checked are not rules). */
export function differsFrom(a: Form, b: Form): boolean {
  return (Object.keys(b) as (keyof Form)[]).some((k) => k !== "source" && k !== "checked_on" && String(a[k] ?? "").trim() !== String(b[k] ?? "").trim());
}

/** What a form asks, as text to compare; where the rules were read and when they were checked change no figure. */
export const askedOf = (r: Rules): string => JSON.stringify({ ...toRules(fromRules(r)), source: undefined, checked_on: undefined });

/** The question an address names: ?rules=<the rules object, JSON>&size=<k>. A link whose rules or size cannot be read runs nothing and says so. */
export function questionOf(rulesText: string | null, sizeText: string | null): { rules: Rules | null; size: number | null; problem: string | null } {
  const size = sizeText === null || sizeText.trim() === "" ? 1 : readSize(sizeText);
  if (rulesText === null) return { rules: null, size, problem: null };
  try {
    const r: unknown = JSON.parse(rulesText);
    if (r && typeof r === "object" && !Array.isArray(r)) return { rules: r as Rules, size, problem: size === null ? SIZE_PROBLEM : null };
  } catch { /* the same message as a non-object below */ }
  return { rules: null, size, problem: "The link's rules could not be read, so nothing was run. Write the rules below, or ask for the link again." };
}
export const SIZE_PROBLEM = "The size is not a number above zero, so nothing was run. Write it as a plain number with a point for decimals, for example 1.5.";

// true when the form cannot hold some value of the link's rules: a key missing from what the form gives back, or a different value
export function dropped(a: unknown, b: unknown): boolean {
  if (a === null || a === undefined) return false;
  if (typeof a !== "object") return typeof a === "number" || typeof b === "number" ? Number(a) !== Number(b) : a !== b;
  if (Array.isArray(a)) return !Array.isArray(b) || a.length !== b.length || a.some((x, i) => dropped(x, b[i]));
  if (!b || typeof b !== "object") return true;
  return Object.entries(a as Record<string, unknown>).some(([k, v]) => dropped(v, (b as Record<string, unknown>)[k]));
}

// users r2 D5: "Some of them have no box in this form" did not say which. The link's fields the form would drop, by name
// ("drawdown: stops rising at"); a field inside an object is named under the object's own name
export function droppedNames(a: unknown, b: unknown, at = ""): string[] {
  if (a === null || a === undefined || typeof a !== "object" || Array.isArray(a)) return dropped(a, b) ? [at] : [];
  if (!b || typeof b !== "object") return [at];
  return Object.entries(a as Record<string, unknown>).flatMap(([k, v]) => droppedNames(v, (b as Record<string, unknown>)[k], at ? `${at}: ${k}` : k));
}
export const fieldWords = (names: string[]) => names.filter(Boolean).map((n) => n.replace(/_/g, " ")).join("; ");

/** The rules last worked with, so that the next backtest, or a practice set, starts from them. */
const LAST = "strata.account.rules";
export const lastRules = () => { try { const r: unknown = JSON.parse(localStorage.getItem(LAST) ?? "null"); return r && typeof r === "object" ? (r as Record<string, unknown>) : null; } catch { return null; } };
export const keepLast = (rules: unknown) => { try { localStorage.setItem(LAST, JSON.stringify(rules)); } catch { /* the first example is offered instead */ } };

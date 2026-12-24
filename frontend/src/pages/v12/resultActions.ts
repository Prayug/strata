/* What the result page's two actions send to the engine, and the small plan edits behind "Change and run again".
   - POST /api/plan/check {plan}            -> what the plan would calculate (its reading) or, verbatim, why it cannot be
   - POST /api/plan/run   {plan, question}  -> the stored result (a study's or a backtest's brief: result_id, status, headline)
   - askClaudeCode (pages/v12/api.ts)       -> a follow-up in the result's own conversation, or a new one that names it
   The plan routes answer a refusal with {"error": {kind, message, problems}} and an HTTP status that says what kind it is;
   lib/api.ts would keep only the status text of such a body, so these two calls read the body themselves.
   Nothing here calculates a figure: every number the page shows comes from the engine's answer. */
import type { ResultView } from "./api";
import { date } from "./format";

export type Plan = Record<string, any>;
export interface Problem { path: string; message: string }

export type CheckAnswer =
  | { valid: true; kind: string; reading: string; parts: { path: string; role: string; text: string }[] }
  | { valid: false; message: string; problems: Problem[]; hint?: string };

/** `reused` (contract C-E): the engine found an identical current record (same plan, data, engine and code) and returned it
    instead of calculating and storing a copy; false or absent from a server before it */
export interface RunAnswer { result_id: string; status: "confirmed" | "withheld" | string; headline: string | null; reused?: boolean }

/** A refusal or a failure of a plan route, in the words the engine used. */
export class PlanRefusal extends Error {
  status: number;
  kind: string;
  problems: Problem[];
  constructor(status: number, kind: string, message: string, problems: Problem[] = []) {
    super(message);
    this.status = status;
    this.kind = kind;
    this.problems = problems;
  }
}

const UNREACHABLE = "Strata's engine could not be reached, so nothing was sent. In the Mac application: Strata menu, Restart Strata; then try again.";

const problemsOf = (x: any): Problem[] =>
  Array.isArray(x) ? x.map((p) => ({ path: String(p?.path ?? "(the plan)"), message: String(p?.message ?? p) })) : [];

/** A plan route's answer; a refusal is thrown with its kind and its list of problems. */
export async function post(path: string, body: unknown): Promise<any> {
  let res: Response;
  try {
    res = await fetch(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
  } catch {
    throw new PlanRefusal(0, "unreachable", UNREACHABLE);
  }
  const text = await res.text();
  let data: any = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  const err = data && typeof data === "object" ? data.error : null;
  if (err && typeof err === "object") {
    throw new PlanRefusal(res.status, String(err.kind ?? "error"), String(err.message ?? "The engine refused the plan."), problemsOf(err.problems));
  }
  if (!res.ok) {
    let msg: any = data && typeof data === "object" && data.detail ? data.detail : typeof data === "string" && data ? data : res.statusText;
    if (Array.isArray(msg)) msg = msg.map((e: any) => `${(e.loc || []).slice(1).join(".")}: ${e.msg}`).join("; ");
    throw new PlanRefusal(res.status, "http", String(msg || `The engine answered ${res.status}.`).slice(0, 800));
  }
  return data;
}

/** What the plan would calculate, or why it cannot be calculated as written (nothing is run). */
export async function checkPlan(plan: Plan): Promise<CheckAnswer> {
  const d = await post("/api/plan/check", { plan });
  if (d?.valid === true) return { valid: true, kind: String(d.kind ?? ""), reading: String(d.reading ?? ""), parts: Array.isArray(d.parts) ? d.parts : [] };
  return { valid: false, message: String(d?.message ?? "The plan cannot be calculated as written."), problems: problemsOf(d?.problems), hint: d?.hint };
}

/** Run exactly this plan; the engine stores the result under an id of its own (the same plan on the same data: the same id). */
export async function runPlan(plan: Plan, question: string, runAgainFrom?: string): Promise<RunAnswer> {
  // run_again_from: the result this one was changed from, so that each one's page links to the other (an older server ignores it)
  const d = await post("/api/plan/run", runAgainFrom ? { plan, question, run_again_from: runAgainFrom } : { plan, question });
  if (!d || typeof d.result_id !== "string" || !d.result_id) {
    throw new PlanRefusal(200, "no_result", "The engine answered without a result id, so there is no result to open.");
  }
  return { result_id: d.result_id, status: String(d.status ?? ""), headline: d.headline ?? null, reused: d.reused === true };
}

/* ------------------------------------------------------------------------------------------------ the plan's own fields */

export const isFutures = (v: Pick<ResultView, "plan"> & { asset_class?: string | null }) =>
  v.asset_class === "future" || /^futures_/.test(String(v.plan?.kind ?? ""));

/** The symbols a plan of this kind can name (the stored ones; a symbol the plan already names is always kept). */
export function symbolsFor(futures: boolean, current: string | null | undefined): string[] {
  const base = futures ? ["NQ", "MNQ", "ES", "MES", "RTY", "M2K", "YM", "MYM"] : ["SPY", "QQQ", "IWM"];
  const c = (current ?? "").trim().toUpperCase();
  return c && !base.includes(c) ? [c, ...base] : base;
}

export interface Period { start: string; end: string }   // "" = as far as the stored history goes

export function periodOf(plan: Plan): Period {
  const p = plan?.period && typeof plan.period === "object" ? plan.period : {};
  return { start: typeof p.start === "string" ? p.start : "", end: typeof p.end === "string" ? p.end : "" };
}

/** The groups of a study that carry their own period: the plan's period is then not the only one, so only the JSON may change it. */
export const groupsWithOwnPeriod = (plan: Plan): number =>
  Array.isArray(plan?.groups) ? plan.groups.filter((g: any) => g && typeof g === "object" && g.period && (g.period.start || g.period.end)).length : 0;

/** "the whole stored history", "1 Jan 2020 to 31 Dec 2024", "from 1 Jan 2020 on", "up to 31 Dec 2024". */
export function periodWords(p: Period): string {
  if (!p.start && !p.end) return "the whole stored history";
  if (p.start && p.end) return `${date(p.start)} to ${date(p.end)}`;
  return p.start ? `from ${date(p.start)} on` : `up to ${date(p.end)}`;
}

/** An assumption that only said how a missing period was filled in; it is false once a period is written. */
const PERIOD_ASSUMPTION = /^\s*no period (was )?given\b/i;

export function withSymbol(plan: Plan, symbol: string): Plan {
  // a futures plan's series was chosen for its root (NQZ2026, NQ.c); another symbol needs the tools to choose again (r1 #206)
  const s = (plan as Record<string, any>).series;
  if (s && typeof s === "object" && s.id && String(plan.symbol ?? "") !== symbol) {
    const { id: _id, provider: _provider, ...rest } = s;
    return { ...plan, symbol, series: Object.keys(rest).length ? rest : undefined } as Plan;
  }
  return { ...plan, symbol };
}

/* ------------------------------------------------------------------------------------------------ the plan's own numbers
   "Change and run again" shows each number of the plan it understands (times of day, the target and the stop, the strike
   rule and a spread's width, quantities, slippage, commission, the account's size, a study's thresholds) with its present
   value, changed in place. The plan sent is the stored plan with only those values changed; every other part of it is kept
   as it was and listed as such. Nothing here works out a figure: these are the plan's own inputs. */

export type PathKey = (string | number)[];
export interface PlanField {
  path: PathKey;
  key: string;                       // the path as one string, for React and for comparing
  label: string;                     // what the number is, in words
  kind: "number" | "clock";
  value: number | string;
  section: string;                   // "When", "Exits", "Legs", "Costs and size", "Conditions"
}

const WORDS: Record<string, string> = {
  profit_target: "profit target", stop_loss: "stop", stop: "stop", targets: "target", trail: "trailing stop", break_even: "break-even",
  underlying_up: "close when the underlying has risen (%)", underlying_down: "close when the underlying has fallen (%)",
  after_minutes: "close this many minutes after the entry", sessions_later: "sessions after the entry day", max_minutes: "longest holding time (minutes)",
  percent: "percent", multiple: "multiple of the entry price", dollars: "dollars", points: "points", ticks: "ticks", strikes: "listed strikes",
  delta: "delta", fraction: "share of the contracts", offset_ticks: "offset (ticks)", strike: "strike",
  commission_per_contract: "commission per contract ($)", commission_per_side: "commission per contract a side ($)",
  slippage_percent: "slippage (% of each price)", slippage_dollars: "slippage ($ a share)", slippage_ticks: "slippage (ticks)",
  capital: "account size ($)", daily_loss_limit: "daily loss limit ($)", max_contracts: "largest position (contracts)",
  max_open: "positions open at once", quantity: "quantity", value: "value", contracts: "contracts", risk_percent: "risk (% of the account)",
  days: "days to expiration", weeks_ahead: "weeks ahead", low: "lower bound", high: "upper bound", shares: "shares",
};
const STRIKE_RULE: Record<string, string> = {
  atm: "at the money", percent_otm: "percent out of the money", delta: "by delta", fixed: "a fixed strike", premium: "by its price",
  from_leg: "from another leg (the spread's width)",
};
/** The numeric leaves read as numbers to change, under these parts of a plan (a study's or a backtest's). */
const NUMERIC_UNDER = /^(exits|costs|account|size|max_open|shares|legs|positions|entry\.max_open)/;
const CONDITION_PARTS = /^(entry\.where|where|groups|positions\[\d+\]\.when|measure|more_measures|split_by|entry\.trigger)/;
const THRESHOLD_KEYS = new Set(["value", "percent", "points", "low", "high"]);
const isClock = (x: unknown) => typeof x === "string" && /^([01]\d|2[0-3]):[0-5]\d$/.test(x);

export function getAt(obj: any, path: PathKey): any {
  return path.reduce((o, k) => (o == null ? undefined : o[k as any]), obj);
}

/** A copy of `obj` with the value at `path` replaced (every object and list on the way copied, nothing else touched). */
export function setAt<T>(obj: T, path: PathKey, value: unknown): T {
  if (!path.length) return value as T;
  const [k, ...rest] = path;
  const here: any = Array.isArray(obj) ? [...(obj as any)] : { ...(obj as any) };
  here[k as any] = setAt(here[k as any], rest, value);
  return here;
}

const words = (k: string) => WORDS[k] ?? k.replace(/_/g, " ");

function labelOf(plan: Plan, path: PathKey): { label: string; section: string } {
  const head = String(path[0]);
  const last = String(path[path.length - 1]);
  const parent = getAt(plan, path.slice(0, -1)) ?? {};
  if (head === "entry" && path[1] === "at") {
    const n = Array.isArray(plan.entry?.at) && plan.entry.at.length > 1 ? ` ${Number(path[2]) + 1}` : "";
    const zone = parent.zone && parent.zone !== "America/New_York" ? ` (${String(parent.zone).split("/").pop()!.replace(/_/g, " ")} time)` : " (New York time)";
    return last === "clock" ? { label: `Entry time${n}${zone}`, section: "When" } : { label: `Entry${n}: minutes after the ${parent.anchor ?? "open"}`, section: "When" };
  }
  if (head === "exits" && path[1] === "time") {
    const zone = parent.zone && parent.zone !== "America/New_York" ? ` (${String(parent.zone).split("/").pop()!.replace(/_/g, " ")} time)` : " (New York time)";
    return last === "clock" ? { label: `Exit time${zone}`, section: "When" } : { label: `Exit: minutes after the ${parent.anchor ?? "open"}`, section: "When" };
  }
  if (head === "exits") {
    const parts = path.slice(1).map((k, i, a) => (typeof k === "number" ? (a.length > 1 ? `${k + 1}` : "") : words(String(k)))).filter(Boolean);
    const lbl = parts.join(", ");
    return { label: lbl.charAt(0).toUpperCase() + lbl.slice(1), section: "Exits" };
  }
  const legAt = path.indexOf("legs");
  if (legAt >= 0) {
    const leg = getAt(plan, path.slice(0, legAt + 2)) ?? {};
    const pos = head === "positions" ? getAt(plan, path.slice(0, 2)) : null;
    const who = `${pos?.label ? `${String(pos.label).charAt(0).toUpperCase()}${String(pos.label).slice(1)}, leg` : "Leg"} ${leg.id ?? Number(path[legAt + 1]) + 1}${leg.side && leg.right ? ` (${leg.side} ${leg.right})` : ""}`;
    if (path.includes("strike")) {
      const rule = STRIKE_RULE[String(leg.strike?.type)] ?? String(leg.strike?.type ?? "");
      const from = leg.strike?.type === "from_leg" && leg.strike?.leg ? ` ${leg.strike.leg}` : "";
      return { label: `${who}: strike ${rule}${from}, ${words(last)}`, section: "Legs" };
    }
    return { label: `${who}: ${words(last)}`, section: "Legs" };
  }
  if (head === "costs" || head === "account" || head === "size") {
    const lbl = head === "size" && last === "value" ? `size (${String(plan.size?.type ?? "contracts").replace(/_/g, " ")})` : words(last);
    return { label: lbl.charAt(0).toUpperCase() + lbl.slice(1), section: "Costs and size" };
  }
  if (head === "entry" && last === "max_open") return { label: "Positions open at once", section: "Costs and size" };
  if (head === "shares") return { label: "Shares of the underlying in one unit", section: "Legs" };
  if (head === "positions" && path.length === 3 && last === "shares") {
    return { label: `${getAt(plan, path.slice(0, 2))?.label ?? `position ${Number(path[1]) + 1}`}: shares of the underlying`, section: "Legs" };
  }
  // a threshold inside a condition: which condition, which side of its comparison, and what the number is
  const scope = head === "entry" ? "Entry condition" : head === "where" ? "Condition" : head === "groups"
    ? `Group “${getAt(plan, path.slice(0, 2))?.label ?? Number(path[1]) + 1}”` : head === "positions"
    ? `${getAt(plan, path.slice(0, 2))?.label ?? `Position ${Number(path[1]) + 1}`}, condition` : head === "more_measures"
    ? `Measure ${Number(path[1]) + 2}` : head === "measure" ? "Measure" : head === "split_by" ? "Split" : words(head);
  const SIDE: Record<string, string> = { left: "left side", right: "right side", from: "from", to: "to", low: "", high: "", level: "level", base: "base" };
  const mid = path.slice(["groups", "positions", "more_measures"].includes(head) ? 2 : 1, -1).filter((k) => typeof k === "number" || k in SIDE).map((k) => (typeof k === "number" ? `${k + 1}` : SIDE[String(k)])).filter(Boolean);
  const what = last === "clock" ? "time of day" : last === "minutes" ? `minutes after the ${parent.anchor ?? "open"}` : words(last);
  let opNode: any = null;
  for (let i = path.length - 1; i > 0 && !opNode; i--) { const n = getAt(plan, path.slice(0, i)); if (n && typeof n.op === "string") opNode = n; }
  const op = opNode ? ` (compared with ${opNode.op})` : "";
  return { label: `${scope}${mid.length ? ` ${mid.join(", ")}` : ""}: ${what}${op}`, section: "Conditions" };
}

/** Each number of the plan that the page can change in place, and the parts of the plan it does not change (said in words). */
export const SECTION_ORDER = ["When", "Exits", "Legs", "Costs and size", "Conditions"];

export function planFields(plan: Plan | null | undefined): { fields: PlanField[]; kept: string[] } {
  const fields: PlanField[] = [];
  const left: PathKey[] = [];
  if (!plan || typeof plan !== "object") return { fields, kept: [] };
  const walk = (x: any, path: PathKey) => {
    const flat = path.map((k) => (typeof k === "number" ? `[${k}]` : `.${k}`)).join("").replace(/^\./, "");
    const top = String(path[0] ?? "");
    // the symbol and the period have controls of their own; kind and assumptions are not inputs to change here
    if (["symbol", "period", "assumptions", "kind"].includes(top)) return;
    if (Array.isArray(x)) { x.forEach((v, i) => walk(v, [...path, i])); return; }  // an empty list holds nothing to keep
    if (x && typeof x === "object") { Object.keys(x).forEach((k) => walk(x[k], [...path, k])); return; }
    const last = String(path[path.length - 1]);
    const parent = getAt(plan, path.slice(0, -1)) ?? {};
    let kind: PlanField["kind"] | null = null;
    if (last === "clock" && isClock(x)) kind = "clock";
    else if (typeof x === "number" && last === "minutes") kind = parent.anchor && (top === "entry" || top === "exits" || CONDITION_PARTS.test(flat)) ? "number" : null;
    else if (typeof x === "number" && NUMERIC_UNDER.test(flat) && last !== "day") kind = "number";
    else if (typeof x === "number" && CONDITION_PARTS.test(flat) && THRESHOLD_KEYS.has(last)) kind = "number";
    if (kind) {
      const { label, section } = labelOf(plan, path);
      fields.push({ path, key: flat, label, kind, value: x, section });
    } else left.push(path);
  };
  walk(plan, []);
  // what is kept as it was, by the part of the plan it belongs to; a word that only describes a number shown above (its type,
  // its zone, its comparison) is part of that number's line, not a part of its own
  const describes = new Set(["type", "zone", "op", "anchor", "id", "side", "right", "unit", "leg", "label", "minutes"]);
  const shownNodes = new Set(fields.map((f) => JSON.stringify(f.path.slice(0, -1))));
  const groups = new Map<string, number>();
  for (const p of left) {
    if (describes.has(String(p[p.length - 1])) && shownNodes.has(JSON.stringify(p.slice(0, -1)))) continue;
    const name = p.slice(0, 2).map((k) => (typeof k === "number" ? `${k + 1}` : words(String(k)))).join(", ");
    groups.set(name, (groups.get(name) ?? 0) + 1);
  }
  return { fields, kept: [...groups.entries()].map(([k, n]) => (n > 1 ? `${k} (${n} values)` : k)) };
}

const show = (x: unknown) => (x === undefined ? "(none)" : typeof x === "string" ? x : JSON.stringify(x));

/** The plan with this period. When a period is written where there was none, the assumption "no period given: ..." no longer
    holds and is taken out; `dropped` says which assumption was taken out so the page can say so. */
export function withPeriod(plan: Plan, p: Period): { plan: Plan; dropped: string[] } {
  const period: Record<string, string> = {};
  if (p.start) period.start = p.start;
  if (p.end) period.end = p.end;
  const next: Plan = { ...plan, period };
  const dropped: string[] = [];
  if ((p.start || p.end) && Array.isArray(plan.assumptions)) {
    next.assumptions = plan.assumptions.filter((a: any) => {
      const out = typeof a === "string" && PERIOD_ASSUMPTION.test(a);
      if (out) dropped.push(a);
      return !out;
    });
  }
  return { plan: next, dropped };
}

const canon = (x: any): string => JSON.stringify(x, (_k, v) => (v && typeof v === "object" && !Array.isArray(v) ? Object.fromEntries(Object.keys(v).sort().map((k) => [k, v[k]])) : v));

/** What differs between the stored plan and the new one, in words ("symbol: SPY → QQQ", "period: ... → ..."), and whether
    anything else was edited by hand. */
export function changesBetween(before: Plan, after: Plan): string[] {
  const out: string[] = [];
  const s0 = String(before?.symbol ?? ""), s1 = String(after?.symbol ?? "");
  if (s0 !== s1) out.push(`symbol: ${s0 || "(none)"} → ${s1 || "(none)"}`);
  const p0 = periodOf(before), p1 = periodOf(after);
  if (p0.start !== p1.start || p0.end !== p1.end) out.push(`period: ${periodWords(p0)} → ${periodWords(p1)}`);
  // each number of the stored plan shown as a field: said by its name, with the value before and after
  const fields = planFields(before).fields;
  for (const f of fields) {
    const now = getAt(after, f.path);
    if (canon(now) !== canon(f.value)) out.push(`${f.label.charAt(0).toLowerCase()}${f.label.slice(1)}: ${show(f.value)} → ${show(now)}`);
  }
  const rest = (p: Plan) => {
    let q: Plan = p ?? {};
    for (const f of fields) if (getAt(q, f.path) !== undefined) q = setAt(q, f.path, null);  // compared above, by name
    const { symbol: _s, period: _p, series: _f, assumptions, ...r } = q;
    return { ...r, assumptions: (assumptions ?? []).filter((a: any) => !(typeof a === "string" && PERIOD_ASSUMPTION.test(a))) };
  };
  if (canon(before?.series) !== canon(after?.series)) {
    out.push(s0 !== s1 && after?.series?.id === undefined ? "futures series: chosen again for the new symbol" : "futures series edited by hand");
  }
  if (canon(rest(before)) !== canon(rest(after))) out.push("other parts of the plan edited by hand");
  return out;
}

/** The question stored with the new result: the old one, and what was changed. */
export function changedQuestion(old: string, changes: string[]): string {
  const q = (old || "").trim() || "(no question was recorded)";
  return changes.length ? `${q} (changed: ${changes.join("; ")})` : q;
}

/* ------------------------------------------------------------------------------------------------ a follow-up question */

/** The text sent to Claude Code. Inside the result's own conversation the result is named by its id; a new conversation is
    also told the question it answered. A withheld result is said to be unconfirmed, so that no figure of it is taken as an answer. */
export function followUpText(v: Pick<ResultView, "id" | "question" | "status">, text: string, inConversation: boolean): string {
  const t = text.trim();
  const withheld = v.status !== "confirmed" ? " (withheld: its two calculations did not confirm it, so it has no figures)" : "";
  if (inConversation) return `About result ${v.id}${withheld}: ${t}`;
  return `About result ${v.id} ("${(v.question || "").trim() || "no question was recorded"}")${withheld}: ${t}`;
}

/** The note about the Claude plan is shown until the first follow-up has been sent from a result page on this computer. */
const NOTED = "strata.v13.askAbout.noted";
export const planNoteSeen = (): boolean => {
  try {
    return localStorage.getItem(NOTED) === "1";
  } catch {
    return false;
  }
};
export const markPlanNoteSeen = () => {
  try {
    localStorage.setItem(NOTED, "1");
  } catch {
    /* private mode: the note is shown again next time */
  }
};

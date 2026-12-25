/* The one place a plan is read as fields and changed: "Change and run again" on every kind of result, and what is said about the
   difference between two results. A plan is the engine's own input, so a changed value is written back where it was found and
   every other part of the plan is sent as it was. Nothing here works out a result.

   To give a new plan field a name, a unit and a place, add a line to RULES. A number without a line is still offered, under its
   own key, in the second group. */
import { date } from "@/pages/v12/format";
import type { Plan } from "./send";

export type PathKey = (string | number)[];
export type Section = "When" | "Trade" | "Exits" | "Size and costs" | "Conditions" | "Study";
export interface PlanField {
  /** every place this value is written (a time of day read by several conditions is one field) */
  paths: PathKey[];
  key: string;
  label: string;
  section: Section;
  kind: "number" | "clock" | "choice";
  value: number | string | null;
  /** written before and after the number: "$" and "a contract" */
  before?: string; after?: string;
  options?: [string, string][];
  /** a rule the plan may do without: emptied, `drop` is taken out of the plan */
  drop?: PathKey;
  /** the rule as it is written where the plan has none yet; the value then goes to its place */
  rule?: unknown;
  /** the clock's zone, when the value is a time of day */
  zone?: string;
  /** the two halves of a threshold's label: what is compared, and how */
  ofWhat?: string; op?: string;
  /** shown first; the others are one click away */
  main: boolean;
}

/* ------------------------------------------------------------------------------------------------ reading and writing a place */
export const getAt = (obj: any, path: PathKey): any => path.reduce((o, k) => (o == null ? undefined : o[k as any]), obj);

/** A copy with the value at `path` replaced: every object and list on the way is copied, nothing else is touched. */
export function setAt<T>(obj: T, path: PathKey, value: unknown): T {
  if (!path.length) return value as T;
  const [k, ...rest] = path;
  const here: any = Array.isArray(obj) ? [...(obj as any)] : obj == null && typeof k === "number" ? [] : { ...(obj as any) };
  here[k as any] = setAt(here[k as any], rest, value);
  return here;
}

export function dropAt<T>(obj: T, path: PathKey): T {
  const [k, ...rest] = path;
  if (obj == null || k === undefined) return obj;
  const here: any = Array.isArray(obj) ? [...(obj as any)] : { ...(obj as any) };
  if (!rest.length) { if (Array.isArray(here)) here.splice(k as number, 1); else delete here[k as any]; } else here[k as any] = dropAt(here[k as any], rest);
  return here;
}

/** The plan with this field changed; null takes an optional rule out. */
export function withField(plan: Plan, f: PlanField, value: number | string | null): Plan {
  if (value === null || (value === "" && f.drop) || (value === 0 && f.rule)) return f.drop ? dropAt(plan, f.drop) : plan;
  return f.paths.reduce((p, path) => setAt(p, path, value), f.rule && getAt(plan, f.drop!) === undefined ? setAt(plan, f.drop!, f.rule) : plan);
}

/* ------------------------------------------------------------------------------------------------ what each number is */
const PRICE_RULE: Record<string, [string, string]> = { percent: ["", "%"], multiple: ["", "× the entry price"], dollars: ["$", ""] };
const OP: Record<string, string> = { ">=": "at least", "<=": "at most", ">": "more than", "<": "less than", "==": "exactly", "!=": "not" };
const isClock = (x: unknown): x is string => typeof x === "string" && /^([01]\d|2[0-3]):[0-5]\d$/.test(x);

/** "the previous close", "the open", "09:35" */
function pointWords(p: any): string {
  if (!p || typeof p !== "object") return "a price";
  const d = p.day ?? 0, day = d === 0 ? "" : d === -1 ? "previous " : d < 0 ? `${-d} days earlier ` : d === 1 ? "next " : `${d} days later `;
  if (["open", "close", "high", "low"].includes(p.type)) return `${day}${p.type}`;
  if (p.type === "price") return `${day}${p.at?.clock ?? p.at?.anchor ?? "price"}`;
  return String(p.type ?? "a value").replace(/_/g, " ");
}
/** What a comparison's left side measures: "Move, previous close to open". */
function leftWords(x: any): string {
  if (x?.type === "change") return `Move, ${pointWords(x.from)} to ${pointWords(x.to)}`;
  if (x?.type === "math" && x.op === "abs" && x.of?.[0]?.type === "change") return `Size of the move, ${pointWords(x.of[0].from)} to ${pointWords(x.of[0].to)}`;
  if (["open", "close", "high", "low", "price"].includes(x?.type)) { const w = pointWords(x); return w.charAt(0).toUpperCase() + w.slice(1); }
  const t = String(x?.type ?? "Value").replace(/_/g, " ");
  return t.charAt(0).toUpperCase() + t.slice(1);
}
const unitOfLeft = (x: any): string => { const c = x?.type === "math" ? x.of?.[0] : x; return c?.type === "change" && (c.unit ?? "percent") === "percent" ? "%" : ""; };

/* The smallest move a day needs to count: "only when it moved at least 0.25% from the open to 09:35". A plan that compares a price of the day with
   its open (the opening candle) may have this condition or do without it. */
const isOpen = (x: any) => x?.type === "open" && !x.day, isAt = (x: any) => x?.type === "price" && !x.day && !!x.at?.clock;
function candleOf(x: any): any {
  if (!x || typeof x !== "object") return null;
  if (x.type === "compare" && ((isAt(x.left) && isOpen(x.right)) || (isOpen(x.left) && isAt(x.right)))) return isAt(x.left) ? x.left : x.right;
  for (const v of Object.values(x)) { const c = candleOf(v); if (c) return c; }
  return null;
}
interface Smallest { at: PathKey; value: number | null; to: any }
function smallest(plan: Plan): Smallest | null {
  const where: PathKey | null = plan?.kind === "study" ? ["where"] : plan?.kind === "backtest" ? ["entry", "where"] : null, to = where && candleOf(plan);
  if (!to) return null;
  const list: any[] = getAt(plan, where!) ?? [], i = list.findIndex((x) => typeof x?.right?.value === "number" && x.left?.of?.[0]
    && canon(setAt(x, ["left", "of", 0, "unit"], x.left.of[0].unit ?? "percent")) === canon(setAt(setAt(moveRule(to), ["left", "of", 0, "unit"], "percent"), ["right", "value"], x.right.value)));
  return { at: [...where!, i < 0 ? list.length : i], value: i < 0 ? null : list[i].right.value, to };
}
const moveRule = (to: unknown) => ({ type: "compare", left: { type: "math", op: "abs", of: [{ type: "change", from: { type: "open", day: 0 }, to }] }, op: ">=", right: { type: "number", value: 0 } });
const moveField = (s: Smallest): PlanField => ({ paths: [[...s.at, "right", "value"]], key: "smallest", label: `Smallest move from the open to ${s.to.at.clock}`, section: "Conditions", kind: "number", value: s.value, after: "%", drop: s.at, rule: moveRule(s.to), main: true });

type Spec = Partial<PlanField> & { label: string; section: Section };
/** null: this value is not offered. undefined: another rule says what it is. */
type Rule = [RegExp, (plan: Plan, path: PathKey, value: any) => Spec | null | undefined];
const ZONE = (z: unknown) => String(z || "America/New_York").split("/").pop()!.replace(/_/g, " ");
const many = (n: number, list: any) => (Array.isArray(list) && list.length > 1 ? ` ${n + 1}` : "");

/** 3% of an option at $0.20 is less than a cent, and options trade in whole cents: the least a fill may be worse. A plan does without it. */
const LEAST = { label: "Least slippage", section: "Size and costs", main: true, before: "$", after: "a share", rule: 0.01 } as const;

const RULES: Rule[] = [
  /* the entry and the exit in time */
  [/^entry\.at\[(\d+)\]\.clock$/, (p, path) => ({ label: `Enter at${many(Number(path[2]), p.entry.at)}`, section: "When", main: true, zone: getAt(p, path.slice(0, -1))?.zone })],
  [/^entry\.at\[(\d+)\]\.minutes$/, (p, path) => { const at = getAt(p, path.slice(0, -1)); return at?.anchor ? { label: `Enter${many(Number(path[2]), p.entry.at)}`, section: "When", main: true, after: `min after the ${at.anchor}` } : null; }],
  [/^exits\.time\.clock$/, (p) => ({ label: "Close at", section: "When", main: true, zone: p.exits.time.zone })],
  [/^exits\.time\.minutes$/, (p) => (p.exits.time.anchor ? { label: "Close", section: "When", main: true, after: `min after the ${p.exits.time.anchor}` } : null)],
  [/^exits\.after_minutes$/, () => ({ label: "Close after", section: "When", main: true, after: "min" })],
  [/^exits\.sessions_later$/, (_p, _path, x) => ({ label: "Trading days held", section: "When", main: x > 0 })],
  /* target and stop */
  [/^exits\.(profit_target|stop_loss)\.(percent|multiple|dollars)$/, (_p, path) => {
    const [before, after] = PRICE_RULE[String(path[2])], target = path[1] === "profit_target";
    return { label: target ? "Take profit at" : "Stop at", section: "Exits", main: true, before, after: path[2] === "multiple" ? after : `${after} ${target ? "gain" : "loss"}`.trim(), drop: path.slice(0, 2) };
  }],
  [/^exits\.underlying_(up|down)$/, (p, path) => ({ label: `Close if ${p.symbol ?? "it"} ${path[1] === "underlying_up" ? "rises" : "falls"}`, section: "Exits", main: true, after: "%", drop: path })],
  /* futures: distances in points */
  [/^exits\.stop$/, () => ({ label: "Stop", section: "Exits", main: true, after: "points" })],
  [/^exits\.targets\[(\d+)\]\.distance$/, (p, path) => ({ label: `Target${many(Number(path[2]), p.exits.targets)}`, section: "Exits", main: true, after: "points" })],
  [/^exits\.targets\[(\d+)\]\.(contracts|fraction|share)$/, (_p, path) => ({ label: `Target ${Number(path[2]) + 1}, ${String(path[3])}`, section: "Exits" })],
  [/^exits\.flat_at(\.clock)?$/, () => ({ label: "Flat by", section: "When", main: true })],
  [/^entry\.at(\.clock)?$/, () => ({ label: "Enter at", section: "When", main: true })],
  [/^direction$/, (p) => ({ label: "Side", section: "Trade", main: true, kind: "choice", options: /^on_(move|break)$/.test(p.entry?.type ?? "")
    ? [["follow", "with the move"], ["fade", "against the move"], ["long", "long"], ["short", "short"], ["random", "random (a coin flip)"]] : [["long", "long"], ["short", "short"], ["random", "random (a coin flip)"], ["alternate", "alternate"]] })],
  [/^seed$/, (p) => ({ label: "Seed of the coin flip", section: "Trade", main: p.direction === "random" || p.measure?.side === "random" })],
  [/^size\.contracts$/, () => ({ label: "Contracts", section: "Size and costs", main: true })],
  [/^costs\.commission_per_side$/, () => ({ label: "Commission", section: "Size and costs", main: true, before: "$", after: "a side" })],
  [/^costs\.slippage_ticks$/, () => ({ label: "Slippage", section: "Size and costs", main: true, after: "ticks a side" })],
  [/^bar_minutes$/, () => ({ label: "Bar size", section: "Study", main: true, after: "min" })],
  [/^measure\.(target|stop)$/, (_p, path) => ({ label: path[1] === "target" ? "Reaches" : "Before it goes the other way", section: "Study", main: true, after: "points" })],
  [/^measure\.side$/, () => ({ label: "Side", section: "Study", main: true, kind: "choice", options: [["long", "long"], ["short", "short"], ["both", "both, apart"], ["random", "random (a coin flip)"]] })],
  [/^measure\.entries\.at(\.clock)?$/, () => ({ label: "Starting at", section: "When", main: true })],
  [/^measure\.horizon\.until(\.clock)?$/, () => ({ label: "Followed until", section: "When", main: true })],
  [/^measure\.horizon\.minutes$/, () => ({ label: "Followed for", section: "When", main: true, after: "min" })],
  /* size, account, costs */
  [/^size\.value$/, (p) => {
    const t = String(p.size?.type ?? "contracts");
    return t === "contracts" ? { label: "Contracts a trade", section: "Size and costs", main: true }
      : { label: /^risk/.test(t) ? "Risk a trade" : "Spend a trade", section: "Size and costs", main: true, ...(/percent/.test(t) ? { after: "% of the account" } : { before: "$" }) };
  }],
  [/^account\.capital$/, () => ({ label: "Account", section: "Size and costs", main: true, before: "$" })],
  [/^costs\.commission_per_contract$/, () => ({ label: "Commission", section: "Size and costs", main: true, before: "$", after: "a contract" })],
  [/^costs\.slippage_percent$/, () => ({ label: "Slippage", section: "Size and costs", main: true, after: "% of each price" })],
  [/^costs\.slippage_dollars$/, (_p, _path, x) => ({ label: "Slippage, fixed", section: "Size and costs", main: x > 0, before: "$", after: "a share" })],
  [/^costs\.slippage_at_least$/, (_p, path) => ({ ...LEAST, drop: path })],
  [/^entry\.max_open$/, () => ({ label: "Open at the same time", section: "Size and costs" })],
  /* option legs */
  [/^(positions\[\d+\]\.)?legs\[\d+\]\.(right|side|quantity|strike\..+|expiration\..+)$/, (p, path, x) => {
    const at = path.indexOf("legs"), leg = getAt(p, path.slice(0, at + 2)) ?? {}, legs: any[] = getAt(p, path.slice(0, at + 1)) ?? [], pos = at > 0 ? getAt(p, path.slice(0, 2)) : null;
    const one = legs.length === 1, only = one && !pos, part = path.slice(at + 2).join(".");
    const who = [pos?.label, one ? "" : `${leg.side === "sell" ? "sold" : "bought"} ${leg.right}`].filter(Boolean).join(", ");
    const say = (label: string, more: Partial<PlanField> = {}): Spec => ({ label: who ? `${who}: ${label.toLowerCase()}` : label, section: "Trade", ...more });
    if (part === "side") return say("Buy or sell", { kind: "choice", options: [["buy", "buy"], ["sell", "sell"]], main: only });
    if (part === "right") return say("Call or put", { kind: "choice", options: [["call", "call"], ["put", "put"]], main: only });
    if (part === "quantity") return say("Contracts in one unit", { main: only && x !== 1 });
    if (part === "expiration.days") return say("Days to expiration", { main: only });
    if (part === "expiration.weeks_ahead") return say("Weeks further out");
    const t = String(leg.strike?.type ?? "");
    const K: Record<string, Spec> = {
      percent_otm: say("Strike, out of the money", { after: "%", main: one }), delta: say("Strike, delta", { main: one }), fixed: say("Strike", { before: "$", main: one }), premium: say("Strike, by price", { before: "$", main: one }),
      from_leg: say("Width from the other leg", { after: part.endsWith("strikes") ? "strikes" : "points", main: x !== 0 }), atm: say("Strike, away from the money", { after: part.endsWith("strikes") ? "strikes" : "points", main: x !== 0 && one }),
    };
    return K[t] ?? say(`Strike, ${part.replace("strike.", "")}`);
  }],
  [/^(positions\[\d+\]\.)?shares$/, (p, path, x) => ({ label: path.length > 1 ? `${getAt(p, path.slice(0, 2))?.label ?? "Position"}: shares` : "Shares", section: "Trade", main: x !== 0 })],
];

/* A futures distance as it is stored: { points | ticks | percent | atr, atr_bars }; the bars mean something only beside "atr". */
const DISTANCE: Record<string, string> = { points: "points", ticks: "ticks", percent: "%", atr: "× the average range" };
const distance = (p: Plan, path: PathKey, label: string, section: Section): Spec | null => {
  const k = String(path[path.length - 1]);
  if (k === "atr_bars") return getAt(p, path.slice(0, -1))?.atr == null ? null : { label: `${label}: bars in the average range`, section };
  return { label, section, main: true, after: DISTANCE[k] };
};
const FUTURES: Rule[] = [
  [/^exits\.stop\.(points|ticks|percent|atr|atr_bars)$/, (p, path) => distance(p, path, "Stop", "Exits")],
  [/^exits\.targets\[(\d+)\]\.distance\.(points|ticks|percent|atr|atr_bars)$/, (p, path) => distance(p, path, `Target${many(Number(path[2]), p.exits.targets)}`, "Exits")],
  [/^measure\.(target|stop|continuation|reversal)\.(points|ticks|percent|atr|atr_bars)$/, (p, path) => distance(p, path,
    { target: "Reaches", stop: "Before it goes the other way", continuation: "Goes on by", reversal: "Turns back by" }[String(path[1])] ?? "Distance", "Study")],
  [/^entry\.move\.(points|ticks|percent|atr|atr_bars)$/, (p, path) => distance(p, path, "After a move of", "When")],
  [/^entry\.within_minutes$/, () => ({ label: "Within", section: "When", main: true, after: "min" })],
  [/^(entry|measure\.entries)\.minutes$/, () => ({ label: "Enter every", section: "When", main: true, after: "min" })],
  [/^measure\.moves\[(\d+)\]$/, (p, path) => ({ label: `Move${many(Number(path[2]), p.measure.moves)}`, section: "Study", main: true, after: "points" })],
  [/^measure\.move\.(points|percent|sigma)$/, (p, path, x) => { const up = p.measure.move.op === ">=", op = (x >= 0) === up ? (up ? "rises at least" : "falls at least") : up ? "falls at most" : "rises at most"; return { label: `First stretch ${op}`, ofWhat: "First stretch", op, section: "Study", main: true, after: path[2] === "percent" ? "%" : path[2] === "sigma" ? "× its usual move" : "points" }; }],
  [/^measure\.minutes$/, () => ({ label: "Opening range of the first", section: "Study", main: true, after: "min" })],
  [/^measure\.bucket_minutes$/, () => ({ label: "Each part of the day", section: "Study", main: true, after: "min" })],
  [/^exits\.max_minutes$/, () => ({ label: "Close after", section: "When", main: true, after: "min" })],
  [/^measure\.watch\.(start|end)(\.clock)?$/, (_p, path) => ({ label: path[2] === "start" ? "Watched from" : "Watched until", section: "When", main: true })],
  [/^measure\.of\.(start|end)(\.clock)?$/, (_p, path) => ({ label: path[2] === "start" ? "The range from" : "The range until", section: "When", main: true })],
  [/^measure\.(given|then)\.(start|end)(\.clock)?$/, (_p, path) => ({ label: `${path[1] === "given" ? "First stretch" : "Second stretch"} ${path[2] === "start" ? "from" : "until"}`, section: "When", main: true })],
  [/^measure\.side$/, (p) => (p.measure?.type !== "level_break" ? undefined : { label: "Broken at", section: "Study", main: true, kind: "choice", options: [["either", "either end"], ["high", "its high"], ["low", "its low"]] })],
  [/^seed$/, (p) => (p.direction === "random" || p.measure?.side === "random" ? { label: "Seed of the coin flip", section: "Trade", main: true } : null)],
  [/^exits\.targets\[(\d+)\]\.fraction$/, (p, path) => (p.exits.targets.length < 2 ? null : { label: `Target ${Number(path[2]) + 1}: share of the contracts`, section: "Exits" })],
  [/^(account|size)\.equity$/, () => ({ label: "Account", section: "Size and costs", main: true, before: "$" })],
  [/^(account|entry|size)\.max_open_trades$/, () => ({ label: "Open at the same time", section: "Size and costs" })],
  [/^costs\.slippage_ticks_target$/, () => ({ label: "Slippage on a target", section: "Size and costs", after: "ticks" })],
  [/^measure\.(start|until)(\.clock)?$/, (_p, path) => ({ label: path[1] === "start" ? "Starting at" : "Followed until", section: "When", main: true })],
];

/** The parts of a plan that hold conditions and measures: their thresholds and times of day are fields. */
const CONDITION = /^(entry\.where|entry\.trigger|where|groups|positions\[\d+\]\.when|measure|more_measures|split_by)/;
const THRESHOLD = new Set(["value", "percent", "points", "low", "high"]);
const NUMBERS = /^(exits|costs|account|size|entry|legs|positions|adds)/;
const SKIP = new Set(["symbol", "period", "assumptions", "kind", "series"]);
const SECTIONS: Section[] = ["When", "Trade", "Study", "Conditions", "Exits", "Size and costs"];

export function planFields(plan: Plan | null | undefined): PlanField[] {
  if (!plan || typeof plan !== "object") return [];
  const out: PlanField[] = [], clocks = new Map<string, PlanField>(), rules = isFutures({ plan }) ? [...FUTURES, ...RULES] : RULES;
  const walk = (x: any, path: PathKey) => {
    if (SKIP.has(String(path[0] ?? ""))) return;
    if (x && typeof x === "object") { (Array.isArray(x) ? x.map((_, i) => i) : Object.keys(x)).forEach((k) => walk(x[k as any], [...path, k])); return; }
    const last = String(path[path.length - 1]);
    const flat = path.map((k) => (typeof k === "number" ? `[${k}]` : `.${k}`)).join("").replace(/^\./, "");
    const kind = isClock(x) ? "clock" as const : "number" as const;
    for (const [re, make] of rules) {
      if (!re.test(flat)) continue;
      const s = make(plan, path, x);
      if (s === undefined) continue;   // not this rule's case after all: a later one names it
      if (!s || (s.kind !== "choice" && !isClock(x) && typeof x !== "number")) return;
      out.push({ paths: [path], key: flat, kind, value: x, main: false, ...(kind === "clock" && last === "clock" ? { zone: getAt(plan, path.slice(0, -1))?.zone } : {}), ...s });
      return;
    }
    if (CONDITION.test(flat)) {
      const parent = getAt(plan, path.slice(0, -1)) ?? {};
      if (kind === "clock") {
        const id = `${x} ${parent.zone ?? ""}`, had = clocks.get(id);
        if (had) { had.paths.push(path); return; }
        const f: PlanField = { paths: [path], key: flat, label: "Price read at", section: "Conditions", kind, value: x, main: true, zone: parent.zone };
        clocks.set(id, f); out.push(f);
      } else if (typeof x === "number" && last === "minutes" && parent.anchor) {
        out.push({ paths: [path], key: flat, label: "Price read", section: "Conditions", kind, value: x, main: true, after: `min after the ${parent.anchor}` });
      } else if (typeof x === "number" && THRESHOLD.has(last)) {
        const cmp = path[path.length - 2] === "right" ? getAt(plan, path.slice(0, -2)) : null;
        const op = cmp?.op ? OP[cmp.op] ?? cmp.op : undefined, ofWhat = op && `${leftWords(cmp.left)},`;
        out.push({ paths: [path], key: flat, section: "Conditions", kind, value: x, main: true, label: op ? `${ofWhat} ${op}` : last.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()), after: cmp ? unitOfLeft(cmp.left) || undefined : last === "percent" ? "%" : undefined, ...(op ? { ofWhat, op } : {}) });
      }
      return;
    }
    if (typeof x === "number" && NUMBERS.test(flat) && last !== "day" && last !== "minutes") {
      const words = path.slice(1).map((k) => (typeof k === "number" ? String(k + 1) : k.replace(/_/g, " "))).join(", ");
      out.push({ paths: [path], key: flat, label: words.charAt(0).toUpperCase() + words.slice(1), section: path[0] === "exits" ? "Exits" : "Size and costs", kind, value: x, main: false });
    }
  };
  walk(plan, []);
  // the two rules a trader adds most: offered empty when the plan has none
  if (plan.kind === "backtest" && plan.exits && (plan.legs?.length || plan.positions?.some((b: any) => b.legs?.length))) {
    for (const [k, label, w] of [["profit_target", "Take profit at", "gain"], ["stop_loss", "Stop at", "loss"]] as const) {
      if (!plan.exits[k]) out.push({ paths: [["exits", k, "percent"]], key: `exits.${k}.percent`, label, section: "Exits", kind: "number", value: null, after: `% ${w}`, drop: ["exits", k], main: true });
    }
    const least = ["costs", "slippage_at_least"];
    if (plan.costs && !plan.costs.slippage_at_least) out.push({ ...LEAST, paths: [least], key: least.join("."), kind: "number", value: null, drop: least, main: plan.costs.slippage_percent > 0 });
  }
  // the smallest move that counts, for a question about the opening candle: a field also while the plan has none
  const least = smallest(plan);
  if (least) { const i = out.findIndex((f) => canon(f.paths[0]) === canon([...least.at, "right", "value"])); if (i < 0) out.push(moveField(least)); else out[i] = moveField(least); }
  // whether the bar that breaks a level counts is left unsaid while it does, so that such a plan keeps the id it always had
  if (isFutures({ plan }) && plan.measure?.type === "level_break") {
    const x = plan.measure.start ?? null;
    out.push({ paths: [["measure", "start"]], key: "measure.start", label: "Counting from", section: "Study", main: true, kind: "choice", value: x, drop: ["measure", "start"],
      options: [[x === "break_bar" ? x : "", "the bar that breaks it"], ["after_break_bar", "the bar after it"]] });
  }
  return out.sort((a, b) => SECTIONS.indexOf(a.section) - SECTIONS.indexOf(b.section));
}

const flatOf = (path: PathKey) => path.map((k) => (typeof k === "number" ? `[${k}]` : `.${k}`)).join("").replace(/^\./, "");
const BOXES: Record<string, string> = { symbol: "Symbol", "period.start": "From", "period.end": "To" };

/** What a refused plan says, with the boxes it is about: "Contracts a trade: write a number above 0." A reason that names what is wrong itself
    stands as it is; one that only says what to write is given the name of its box. */
export function refusals(fields: PlanField[], problems: { path: string; message: string }[]): { lines: string[]; about: Set<string> } {
  const about = new Set<string>(), lines: string[] = [];
  for (const p of problems) {
    const at = p.path.replace(/\.(\d+)(?=\.|$)/g, "[$1]");
    const near = (f: PlanField) => f.paths.some((x) => { const flat = flatOf(x); return flat === at || flat.startsWith(`${at}.`) || flat.startsWith(`${at}[`) || at.startsWith(`${flat}.`); });
    const found = at ? fields.filter(near) : [], f = /[.[]/.test(at) || found.length === 1 ? found[0] : undefined;
    if (f) about.add(f.key); else if (BOXES[at]) about.add(at);
    const name = f?.label ?? BOXES[at], line = name && /^(Write|Choose) /.test(p.message) ? `${name}: ${p.message[0].toLowerCase()}${p.message.slice(1)}` : p.message;
    if (!lines.includes(line)) lines.push(line);
  }
  return { lines, about };
}

/** A field's present value in a plan; null when its rule is not there. */
export const valueOf = (plan: Plan, f: PlanField): number | string | null => getAt(plan, f.paths[0]) ?? null;

/* ------------------------------------------------------------------------------------------------ the symbol and the dates */
export interface Period { start: string; end: string }   // "" = as far as the stored history goes

export const isFutures = (v: { plan?: any; asset_class?: string | null }) => v.asset_class === "future" || /^futures_/.test(String(v.plan?.kind ?? ""));

/** The symbols offered; for futures the ones this Mac has prices for, when that is known. */
export function symbolsFor(futures: boolean, current: string | null | undefined, stored?: string[]): string[] {
  const base = !futures ? ["SPY", "QQQ", "IWM"] : stored?.length ? stored : ["NQ", "MNQ", "ES", "MES", "RTY", "M2K", "YM", "MYM"];
  const c = (current ?? "").trim().toUpperCase();
  return c && !base.includes(c) ? [c, ...base] : base;
}

export function periodOf(plan: Plan): Period {
  const p = plan?.period && typeof plan.period === "object" ? plan.period : {};
  return { start: typeof p.start === "string" ? p.start : "", end: typeof p.end === "string" ? p.end : "" };
}

/** Groups of a study with a period of their own: the plan's period is then not the only one. */
export const groupsWithOwnPeriod = (plan: Plan): number =>
  Array.isArray(plan?.groups) ? plan.groups.filter((g: any) => g?.period && (g.period.start || g.period.end)).length : 0;

export function periodWords(p: Period): string {
  if (!p.start && !p.end) return "every stored day";
  if (p.start && p.end) return `${date(p.start)} to ${date(p.end)}`;
  return p.start ? `from ${date(p.start)} on` : `up to ${date(p.end)}`;
}

/** An assumption that only said how a missing period was filled in: false once a period is written. */
const PERIOD_ASSUMPTION = /^\s*no period (was )?given\b/i;

export function withPeriod(plan: Plan, p: Period): Plan {
  const next: Plan = { ...plan, period: { ...(p.start ? { start: p.start } : {}), ...(p.end ? { end: p.end } : {}) } };
  if ((p.start || p.end) && Array.isArray(plan.assumptions)) next.assumptions = plan.assumptions.filter((a: any) => !(typeof a === "string" && PERIOD_ASSUMPTION.test(a)));
  return next;
}

/** Another symbol. A futures plan's stored series was chosen for its own symbol, so it is chosen again. */
export function withSymbol(plan: Plan, symbol: string): Plan {
  const s = plan.series;
  if (s && typeof s === "object" && s.id && String(plan.symbol ?? "") !== symbol) {
    const { id: _id, provider: _provider, ...rest } = s;
    return { ...plan, symbol, series: Object.keys(rest).length ? rest : undefined };
  }
  return { ...plan, symbol };
}

/* ------------------------------------------------------------------------------------------------ what changed */
const canon = (x: any): string => JSON.stringify(x, (_k, v) => (v && typeof v === "object" && !Array.isArray(v) ? Object.fromEntries(Object.keys(v).sort().map((k) => [k, v[k]])) : v));

/** The field and its number as they are told: minutes after a moment that are fewer than none are minutes before it. */
const told = (f: PlanField, x: number | string): [PlanField, number | string] =>
  typeof x === "number" && x < 0 && f.after?.startsWith("min after the ") ? [{ ...f, after: f.after.replace(" after ", " before ") }, -x] : [f, x];
/** A field's value as it is said: "$0.70 a contract", "3% of each price", "none", "06:35 Los Angeles". */
export function sayValue(f: PlanField, x: number | string | null | undefined): string {
  if (f.kind === "choice" && f.drop) x ??= "";
  if (x === null || x === undefined) return "none";
  if (f.kind === "choice") return f.options?.find(([v]) => v === x)?.[1] ?? String(x);
  if (f.kind === "clock") return `${x}${f.zone && f.zone !== "America/New_York" ? ` ${ZONE(f.zone)}` : ""}`;
  const [g, n] = told(f, x);
  return `${bare(g, n)}${g.after ? `${g.after.startsWith("%") ? g.after.slice(1) : ` ${g.after}`}` : ""}`;
}
/** The number with only its sign of kind: "$0.70", "3%". Money has two decimals, and more when two would not be the number. */
const bare = (f: PlanField, x: number | string): string =>
  `${f.before ?? ""}${typeof x !== "number" ? x : f.before === "$" && Math.abs(x) < 1000 && Number(x.toFixed(2)) === Number(x.toFixed(6)) ? x.toFixed(2) : x.toLocaleString("en-US", { maximumFractionDigits: 6 })}${f.after?.startsWith("%") ? "%" : ""}`;
/** "commission $0.70 → $1.00 a contract": one value before, called `f` in its plan, and after, called `g`. What means the same in both is said
    once; a zone, a moment or a comparison that changed is said on both sides ("close at 15:30 New York → 12:30 Los Angeles"). */
function sayChange(f: PlanField, a: number | string | null, g: PlanField, b: number | string | null): string {
  let name = f.label, was = sayValue(f, a), now = sayValue(g, b);
  if (f.kind === "clock" && ZONE(f.zone) !== ZONE(g.zone)) [was, now] = [`${a} ${ZONE(f.zone)}`, `${b} ${ZONE(g.zone)}`];
  else if (f.op !== g.op) [name, was, now] = [f.ofWhat ?? name, `${f.op} ${was}`, `${g.op} ${now}`];
  else if (f.kind === "number" && g.kind === "number" && a !== null && b !== null) {
    const [f1, x] = told(f, a), [g1] = told(g, b);
    if ((f1.before ?? "") === (g1.before ?? "") && (f1.after ?? "") === (g1.after ?? "")) was = bare(f1, x);
  }
  return `${name.charAt(0).toLowerCase() + name.slice(1)} ${was} → ${now}`;
}

/** The places next to a value that say what it means: the zone of a time of day, the moment minutes are counted from, how a threshold is
    compared. Changed with it or without it, they are told with the value. */
function beside(f: PlanField, path: PathKey): PathKey[] {
  if (f.kind === "clock") return path[path.length - 1] === "clock" ? [[...path.slice(0, -1), "zone"]] : [];
  if (f.after?.startsWith("min after the ")) return [[...path.slice(0, -1), "anchor"]];
  return f.op ? [[...path.slice(0, f.ofWhat === "First stretch" ? -1 : -2), "op"]] : [];
}
/** What a number is a number of: what a threshold is compared with (a time of day in that name is a field of its own), and its unit. Minutes
    are minutes whatever they are counted from: that is said. */
const named = (f: PlanField): string => `${(f.ofWhat ?? "").replace(/\d\d:\d\d/g, "")}|${f.after?.startsWith("min after the ") ? "min" : f.after ?? ""}`;

/** Where it stands which kind of value a field is (contracts or dollars, a fixed strike or a distance, which study): another kind is not a new value. */
const kindOf = (f: PlanField): PathKey | null => {
  const path = f.paths[0], i = path.lastIndexOf("strike");
  return f.key === "size.value" ? ["size", "type"] : i >= 0 ? [...path.slice(0, i + 1), "type"] : f.drop?.[0] === "measure" ? ["measure", "type"] : null;
};

/** What differs between two plans, in words, worked out from the plans themselves: it is also the proof that nothing else does. The engine
    says the same of the same two plans (plan/followup.py); backend/tests/plan_changes.json holds the pairs both are tested with. */
export function changesBetween(before: Plan, after: Plan): string[] {
  const out: string[] = [];
  const s0 = String(before?.symbol ?? ""), s1 = String(after?.symbol ?? "");
  if (s0 !== s1) out.push(`symbol ${s0 || "none"} → ${s1 || "none"}`);
  const p0 = periodOf(before), p1 = periodOf(after);
  if (p0.start !== p1.start || p0.end !== p1.end) out.push(`dates ${periodWords(p0)} → ${periodWords(p1)}`);
  const m0 = smallest(before), m1 = smallest(after);
  if (m0 && m1) {      // wherever in the list of conditions it stands
    if (m0.value !== m1.value) out.push(sayChange(moveField(m0), m0.value, moveField(m1), m1.value));
    before = dropAt(before, m0.at); after = dropAt(after, m1.at);
  }
  const its = planFields(after), fields: PlanField[] = [];      // the fields that were compared by themselves
  for (const f of planFields(before)) {
    if (f.key === "smallest") continue;      // said above, or part of what is left
    const kind = kindOf(f);
    if (kind && getAt(before, kind) !== getAt(after, kind)) continue;      // a value of another kind now: found in what is left
    if (f.drop) {     // a plan may do without it. A target or stop is one number, in percent, as a multiple or in dollars: said by the kind it has in each plan
      const own = its.filter((x) => canon(x.drop) === canon(f.drop)), g = own.find((x) => x.value !== null) ?? own[0];
      fields.push(f);
      if (canon([f.key, f.value]) !== canon([g?.key ?? f.key, g?.value ?? null]) && !(f.kind === "choice" && sayValue(f, f.value) === (g ? sayValue(g, g.value) : "none")))
        out.push(sayChange(f, f.value, g ?? f, g?.value ?? null));
      continue;
    }
    const now = f.paths.map((path) => getAt(after, path)), g = its.find((x) => x.paths.some((path) => canon(path) === canon(f.paths[0]))) ?? f;
    if (now[0] == null || now.some((x) => canon(x) !== canon(now[0]))) continue;      // not there any more, or changed in one of several places: the same
    const next = f.paths.map((path) => beside(f, path)), mean = (p: Plan, path: PathKey) => (path[path.length - 1] === "zone" ? ZONE(getAt(p, path)) : getAt(p, path));
    if (new Set(next.map((paths) => canon(paths.map((path) => getAt(after, path))))).size > 1 || named(f) !== named(g)) continue;      // one time of day in two zones now, or another thing compared: the same
    fields.push({ ...f, paths: [...f.paths, ...next.flat()] });
    if (canon(now[0]) !== canon(f.value) || next.flat().some((path) => canon(mean(before, path)) !== canon(mean(after, path)))) out.push(sayChange(f, f.value, g, now[0]));
  }
  // whatever is not one of the fields: compared with every field set aside
  const rest = (p: Plan) => {
    let q: Plan = p ?? {};
    for (const f of fields) { if (f.drop) q = dropAt(q, f.drop); else for (const path of f.paths) if (getAt(q, path) !== undefined) q = setAt(q, path, null); }
    const { symbol: _s, period: _p, series: _f, assumptions: _a, ...r } = q;    // what was assumed is a note in words: nothing is calculated from it
    return r;
  };
  if (canon(before?.series) !== canon(after?.series) && s0 === s1) out.push("the futures series");
  if (canon(rest(before)) !== canon(rest(after))) out.push("other parts of the plan's text");
  return out;
}

/** The words a person typed, without the notes an earlier version of Strata added to them ("(changed: slippage 0 → 1)"). */
export const typedQuestion = (q: string | null | undefined): string => (q || "").replace(/(\s*\(changed: [^()]*(\([^()]*\)[^()]*)*\))+\s*$/g, "").trim();

/** What is sent to Claude Code about a result: named by its id, a new conversation is also told the question it answered, and a
    withheld result is said to be so, so that no figure of it is taken as an answer. */
export function followUpText(v: { id: string; question: string; status: string }, text: string, inConversation: boolean): string {
  const withheld = v.status !== "confirmed" ? " (withheld: its two calculations did not confirm it, so it has no figures)" : "";
  return inConversation ? `About result ${v.id}${withheld}: ${text.trim()}`
    : `About result ${v.id} ("${typedQuestion(v.question) || "no question was recorded"}")${withheld}: ${text.trim()}`;
}

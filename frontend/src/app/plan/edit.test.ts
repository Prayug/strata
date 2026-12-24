import assert from "node:assert/strict";
import { test } from "node:test";
import PAIRS from "../../../../backend/tests/plan_changes.json";
import { changesBetween, dropAt, followUpText, getAt, periodOf, periodWords, planFields, refusals, sayValue, setAt, symbolsFor, typedQuestion, withField, withPeriod, withSymbol, type PathKey, type PlanField } from "./edit";

const NY = "America/New_York", LA = "America/Los_Angeles";
const at935 = { type: "price", at: { clock: "09:35", zone: NY, minutes: 0 }, day: 0 }, open = { type: "open", day: 0 };
const leg = (id: string, right: string) => ({ id, side: "buy", right, quantity: 1, strike: { type: "atm", points: 0, strikes: 0 }, expiration: { days: 0, weeks_ahead: 0 } });
/** A call after a green candle, a put after a red one. */
const OPTIONS: any = {
  kind: "backtest", symbol: "SPY", period: {}, legs: [], shares: 0,
  positions: [{ label: "Call after a green candle", legs: [leg("c", "call")], shares: 0, when: [{ type: "compare", left: at935, op: ">", right: open }] }, { label: "Put after a red candle", legs: [leg("p", "put")], shares: 0, when: [{ type: "compare", left: at935, op: "<", right: open }] }],
  entry: { at: [{ clock: "06:35", zone: LA, minutes: 0 }], where: [], max_open: 1 },
  exits: { time: { clock: "12:30", zone: LA, minutes: 0 }, sessions_later: 0, on_expiration_day: false, hold_to_expiration: false },
  size: { type: "contracts", value: 1, basis: "max_loss" }, account: { capital: 100000, reinvest: true }, costs: { commission_per_contract: 0.7, slippage_percent: 3, slippage_dollars: 0 }, prices: "auto", assumptions: [],
};
const STUDY: any = {
  kind: "study", symbol: "SPY", period: { start: "2016-01-04", end: "2026-12-04" },
  where: [{ type: "compare", left: { type: "math", op: "abs", of: [{ type: "change", from: open, to: at935, unit: "percent" }] }, op: ">=", right: { type: "number", value: 0.25 } }],
  measure: { type: "frequency", outcome: { type: "compare", left: { type: "close", day: 0 }, op: ">", right: at935 } }, more_measures: [], groups: [{ label: "Always guess up", where: [] }], assumptions: [],
};
const d = (points: number) => ({ points, atr_bars: 14, atr_of: "bar" });
const FUTURES: any = {
  kind: "futures_backtest", symbol: "NQ", series: { id: "NQZ2026", provider: "cnbc", adjust: "none" }, bar_minutes: 1, period: {}, entry: { type: "at_time", at: { clock: "09:30", zone: NY } }, direction: "long", seed: 0,
  exits: { stop: d(20), targets: [{ distance: d(40), fraction: 1 }], flat_at: { clock: "16:00", zone: NY }, overnight: false }, size: { contracts: 1 }, account: { equity: 50000, max_open_trades: 1 }, costs: { slippage_ticks: 1, slippage_ticks_target: 0 }, assumptions: [],
};
const BREAK: any = { kind: "futures_study", symbol: "NQ", bar_minutes: 1, period: {}, measure: { type: "level_break", of: { start: { clock: "09:30", zone: NY }, end: { clock: "10:00", zone: NY } }, side: "either",
  watch: { start: { clock: "10:00", zone: NY }, end: { clock: "16:00", zone: NY } }, continuation: d(20), reversal_to: "opposite_extreme" } };
const field = (plan: any, key: string): PlanField => { const f = planFields(plan).find((x) => x.key === key); assert.ok(f, `no field ${key} among ${planFields(plan).map((x) => x.key).join(", ")}`); return f; };
/** Every place where two plans differ. */
function places(a: any, b: any, at: PathKey = []): string[] {
  if (a && b && typeof a === "object" && typeof b === "object") return [...new Set([...Object.keys(a), ...Object.keys(b)])].flatMap((k) => places(a[k], b[k], [...at, k]));
  return JSON.stringify(a) === JSON.stringify(b) ? [] : [at.join(".")];
}

test("every field of a plan, changed, changes its own places and nothing else, and is told as one change", () => {
  for (const plan of [OPTIONS, STUDY, FUTURES, BREAK, { ...BREAK, measure: { ...BREAK.measure, start: "after_break_bar" } }]) {
    const before = JSON.stringify(plan);
    for (const f of planFields(plan)) {
      const value = f.kind === "clock" ? "10:17" : f.kind === "choice" ? f.options!.find(([v]) => v !== (f.value ?? ""))![0] : (Number(f.value) || 0) + 7, next = withField(plan, f, value);
      assert.deepEqual(places(plan, next).sort(), (f.value === null ? [f.drop!] : f.paths).map((p) => p.join(".")).sort(), f.key);
      assert.equal(changesBetween(plan, next).length, 1, `${f.key}: ${changesBetween(plan, next).join(" | ")}`);
      const back = f.value === null ? withField(next, f, null) : withField(next, f, f.value);
      assert.equal(JSON.stringify(back), before, f.key);
    }
    assert.equal(JSON.stringify(plan), before);           // the plan given is never written into
    assert.deepEqual(changesBetween(plan, plan), []);
  }
});

test("a change is said in the trader's words and units", () => {
  const costs = withField(OPTIONS, field(OPTIONS, "costs.commission_per_contract"), 1);
  assert.deepEqual(changesBetween(OPTIONS, costs), ["commission $0.70 → $1.00 a contract"]);
  assert.deepEqual(changesBetween(OPTIONS, withField(OPTIONS, field(OPTIONS, "costs.slippage_percent"), 1)), ["slippage 3% → 1% of each price"]);
  assert.deepEqual(changesBetween(FUTURES, withField(FUTURES, field(FUTURES, "exits.targets[0].distance.points"), 30)), ["target 40 → 30 points"]);
  assert.deepEqual(changesBetween(FUTURES, withSymbol(FUTURES, "ES")), ["symbol NQ → ES"]);
  assert.deepEqual(changesBetween(STUDY, withPeriod(STUDY, { start: "2020-01-02", end: "" })), ["dates 4 Jan 2016 to 4 Dec 2026 → from 2 Jan 2020 on"]);
  assert.equal(sayValue(field(OPTIONS, "entry.at[0].clock"), "06:35"), "06:35 Los Angeles");
  assert.deepEqual(changesBetween(BREAK, withField(BREAK, field(BREAK, "measure.start"), "after_break_bar")), ["counting from the bar that breaks it → the bar after it"]);
});

test("what is no field is not hidden: a changed part of the text is named", () => {
  assert.deepEqual(changesBetween(OPTIONS, setAt(OPTIONS, ["positions", 0, "when", 0, "op"], ">=")), ["other parts of the plan's text"]);
  assert.deepEqual(changesBetween(FUTURES, setAt(FUTURES, ["series", "id"], "NQH2027")), ["the futures series"]);
});

test("one time of day read by several conditions is one field, and is written to all of them", () => {
  const f = field(OPTIONS, "positions[0].when[0].left.at.clock"), next = withField(OPTIONS, f, "09:45");
  assert.equal(f.paths.length, 2);
  assert.equal(getAt(next, ["positions", 1, "when", 0, "left", "at", "clock"]), "09:45");
  assert.equal(getAt(next, ["entry", "at", 0, "clock"]), "06:35");      // the entry is another time and stays
});

test("a stop can be added and taken out again", () => {
  const f = field(OPTIONS, "exits.stop_loss.percent"), with50 = withField(OPTIONS, f, 50);
  assert.equal(f.value, null);
  assert.deepEqual(with50.exits.stop_loss, { percent: 50 });
  assert.deepEqual(changesBetween(OPTIONS, with50), ["stop at none → 50% loss"]);
  assert.equal(withField(with50, field(with50, "exits.stop_loss.percent"), null).exits.stop_loss, undefined);
});

test("a question about the opening candle can be asked of days that moved enough, and of every day again", () => {
  const where = (plan: any) => (plan.kind === "study" ? plan.where : plan.entry.where);
  for (const plan of [{ ...STUDY, where: [{ type: "compare", left: at935, op: "!=", right: open }] }, { ...OPTIONS, entry: { ...OPTIONS.entry, where: [{ type: "compare", left: at935, op: ">", right: open }] } }]) {
    const f = field(plan, "smallest");
    assert.deepEqual([f.label, f.value, f.after, f.main], ["Smallest move from the open to 09:35", null, "%", true]);
    const more = withField(plan, f, 0.25);
    // the condition as the ready question writes it, beside the ones there were; the plan it came from is as it was
    assert.deepEqual(where(more), [...where(plan), { type: "compare", left: { type: "math", op: "abs", of: [{ type: "change", from: open, to: at935 }] }, op: ">=", right: { type: "number", value: 0.25 } }]);
    assert.equal(where(plan).length, 1);
    assert.deepEqual(changesBetween(plan, more), ["smallest move from the open to 09:35 none → 0.25%"]);
    const now = field(more, "smallest");
    assert.equal(now.value, 0.25);
    for (const none of [null, 0, ""]) assert.deepEqual(where(withField(more, now, none)), where(plan));
    assert.deepEqual(changesBetween(more, withField(more, now, 0.5)), ["smallest move from the open to 09:35 0.25% → 0.5%"]);
  }
  // a plan that never looks at the opening candle is not offered it
  assert.ok(!planFields({ kind: "study", symbol: "SPY", where: [], measure: { type: "frequency", outcome: { type: "compare", left: { type: "close" }, op: ">", right: { type: "open" } } } }).some((x) => x.key === "smallest"));
});

test("nothing is said to be the same that is not: a rule of another kind, one of two times of day, half a cent", () => {
  const stop = (rule: any) => setAt(OPTIONS, ["exits", "stop_loss"], rule);
  assert.deepEqual(changesBetween(OPTIONS, stop({ multiple: 2 })), ["stop at none → 2 × the entry price"]);
  assert.deepEqual(changesBetween(stop({ percent: 100 }), stop({ multiple: 3 })), ["stop at 100% loss → 3 × the entry price"]);
  assert.deepEqual(changesBetween(stop({ dollars: 50 }), stop({ dollars: 75 })), ["stop at $50.00 → $75.00 loss"]);
  assert.deepEqual(changesBetween(stop({ multiple: 3 }), OPTIONS), ["stop at 3 × the entry price → none"]);
  assert.deepEqual(changesBetween(OPTIONS, setAt(OPTIONS, ["positions", 1, "when", 0, "left", "at", "clock"], "09:45")), ["other parts of the plan's text"]);
  assert.deepEqual(changesBetween(OPTIONS, setAt(OPTIONS, ["costs", "commission_per_contract"], 0.705)), ["commission $0.70 → $0.705 a contract"]);
  assert.deepEqual(changesBetween(OPTIONS, setAt(OPTIONS, ["size"], { type: "risk_percent", value: 2, basis: "max_loss" })), ["other parts of the plan's text"]);
  assert.deepEqual(changesBetween(OPTIONS, setAt(OPTIONS, ["assumptions"], ["No symbol was named: SPY."])), []);
  const from = (start: string) => setAt(BREAK, ["measure", "start"], start);
  assert.deepEqual([changesBetween(BREAK, from("break_bar")), changesBetween(from("break_bar"), BREAK)], [[], []]);
  assert.deepEqual(changesBetween(from("after_break_bar"), BREAK), ["counting from the bar after it → the bar that breaks it"]);
  assert.deepEqual(changesBetween(from("after_break_bar"), setAt(BREAK, ["measure"], { type: "opening_range", start: { clock: "09:30", zone: NY }, minutes: 30 })), ["other parts of the plan's text"]);
});

test("the page says of two plans what the engine says of them", () => {
  for (const { name, plan, set, says, page } of PAIRS.pairs as any[]) {
    const before = (PAIRS.plans as any)[plan];
    const after = set.reduce((p: any, [path, value]: [PathKey, any]) => (value === null ? dropAt(p, path) : setAt(p, path, value)), before);
    assert.deepEqual(changesBetween(before, after), page ?? says, name);
  }
});

test("a futures series is chosen again for another symbol, and kept for the same one", () => {
  assert.deepEqual(withSymbol(FUTURES, "ES").series, { adjust: "none" });
  assert.deepEqual(withSymbol(FUTURES, "NQ").series, FUTURES.series);
  assert.deepEqual(symbolsFor(true, "NQ", ["ES"]), ["NQ", "ES"]);
  assert.deepEqual(symbolsFor(false, "spy"), ["SPY", "QQQ", "IWM"]);
});

test("a period is said as it is", () => {
  assert.equal(periodWords(periodOf(OPTIONS)), "every stored day");
  assert.equal(periodWords({ start: "", end: "2025-01-02" }), "up to 2 Jan 2025");
  assert.deepEqual(withPeriod({ ...STUDY, assumptions: ["No period given: every stored day.", "Flat candles are left out."] }, { start: "2020-01-02", end: "" }).assumptions, ["Flat candles are left out."]);
});

test("places are written and dropped on copies", () => {
  const a = { x: [{ y: 1 }, { y: 2 }] };
  assert.deepEqual(setAt(a, ["x", 1, "y"], 9), { x: [{ y: 1 }, { y: 9 }] });
  assert.deepEqual(dropAt(a, ["x", 0]), { x: [{ y: 2 }] });
  assert.deepEqual(a, { x: [{ y: 1 }, { y: 2 }] });
});

test("the question typed is kept apart from the notes added to it, and a withheld result is said to be one", () => {
  assert.equal(typedQuestion("Buy a call on a green candle (changed: slippage 0 → 1 (percent)) (changed: size 1 → 2)"), "Buy a call on a green candle");
  assert.equal(typedQuestion("Moves over 1% (either way)"), "Moves over 1% (either way)");
  assert.equal(followUpText({ id: "abc", question: "Q", status: "confirmed" }, " why? ", true), "About result abc: why?");
  assert.match(followUpText({ id: "abc", question: "", status: "withheld" }, "why?", false), /^About result abc \("no question was recorded"\) \(withheld:/);
});

test("a refusal names the box it is about, as the form calls it", () => {
  const plan = { kind: "backtest", symbol: "SPY", legs: [{ side: "buy", right: "call" }], entry: { at: [{ clock: "09:30", zone: "America/New_York" }], where: [{ type: "compare", left: { type: "price", at: { clock: "09:35", zone: "America/New_York" } }, op: ">", right: { type: "open" } }] },
    exits: { time: { clock: "15:30", zone: "America/New_York" }, stop_loss: { percent: 50 } }, size: { type: "contracts", value: 1 }, costs: { commission_per_contract: 0.7, slippage_percent: 3 } };
  const f = planFields(plan), say = (path: string, message: string) => { const r = refusals(f, [{ path, message }]); return [r.lines[0], f.find((x) => r.about.has(x.key))?.label ?? [...r.about][0]]; };
  assert.deepEqual(say("size.value", "Write a number above 0."), ["Contracts a trade: write a number above 0.", "Contracts a trade"]);
  assert.deepEqual(say("size", "A number of contracts is a whole number, at most 1000."), ["A number of contracts is a whole number, at most 1000.", "Contracts a trade"]);
  assert.deepEqual(say("exits.stop_loss.percent", "Write a number above 0."), ["Stop at: write a number above 0.", "Stop at"]);
  assert.deepEqual(say("entry.at[0]", "At 09:30 no option has traded yet."), ["At 09:30 no option has traded yet.", "Enter at"]);
  assert.deepEqual(say("entry.where[0].left", "The price at 09:35 is not known yet."), ["The price at 09:35 is not known yet.", "Price read at"]);
  assert.deepEqual(say("period.start", "Choose a day."), ["From: choose a day.", "period.start"]);
  assert.deepEqual(say("exits", "Say how it ends."), ["Say how it ends.", undefined]);     // several boxes: none is singled out
  assert.equal(refusals(f, [{ path: "a", message: "Same." }, { path: "b", message: "Same." }]).lines.length, 1);
  const fut = planFields({ kind: "futures_backtest", symbol: "NQ", exits: { stop: { points: 20 }, targets: [{ distance: { points: 40 } }] }, size: { contracts: 1 } });
  assert.deepEqual(refusals(fut, [{ path: "exits.targets.0.distance.points", message: "Write a number above 0." }]).lines, ["Target: write a number above 0."]);
});

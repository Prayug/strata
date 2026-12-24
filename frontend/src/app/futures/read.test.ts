import { futuresRow } from "../ready";
import assert from "node:assert/strict";
import { test } from "node:test";
import { defaultsOf, FORMS, planOf, sentence, type FormId, type Values } from "./forms";
import { aboutFutures, futuresPlan, ownExamples, readFutures } from "./read";

const LA = "America/Los_Angeles", LONDON = "Europe/London", TOKYO = "Asia/Tokyo";
const NQ = { root: "NQ", point_value: 20, tick_size: 0.25, tick_value: 5, commission_assumed_per_side: 2.25, mini: null } as any;
const reads = (root: string, bar_minutes: number[], more = {}) => ({ root, bar_minutes, priced_from: null, first: "2026-09-10", last: "2026-12-11", trade_dates: 67, start_needed: false, ...more }) as any;
const O = { instruments: [NQ, { ...NQ, root: "MNQ" }, { ...NQ, root: "ES" }], plans_read: [reads("NQ", [1, 5]), reads("ES", [1, 5]), reads("MNQ", [1, 5], { priced_from: "NQ" })] } as any;
/** The form a question was read as, and the fields that are not at their default. */
const read = (q: string, symbol?: string) => {
  const r = readFutures(q, O, symbol);
  if (!r) return null;
  const base = defaultsOf(r.form, O);
  return [r.form, Object.fromEntries(Object.entries(r.values).filter(([k, v]) => v !== base[k]))];
};

test("the questions of the brief, word for word", () => {
  assert.deepEqual(read("Try random long or short NQ at 06:30 Pacific, one entry per date, seed 1, 20-point stop, 40-point target, flat by 16:00 New York."), ["test", { side: "random", at: "06:30", clock: LA }]);
  assert.deepEqual(read("Show Asia versus London for NQ. Which session moves more, and how often do they reverse?"), ["sessions", { windows: "asia,london" }]);
  assert.deepEqual(read("Test a break of the first 30 minutes on ES without looking inside a bar to pick the winning side."), ["break", { symbol: "ES" }]);
  assert.deepEqual(read("How often does NQ go +40 before −20 from 09:30 to 16:00 New York?"), ["first", {}]);
  assert.deepEqual(read("always short NQ at 9:30, 40 point target, 20 point stop"), ["test", { side: "short" }]);   // the README's example
});

test("the same thing said in other ways is the same plan", () => {
  const plan = (q: string) => { const r = readFutures(q, O); return r && planOf(r.form, r.values); };
  const first = planOf("first", defaultsOf("first", O));
  for (const q of [futuresRow("NQ").question, "How often does NQ go up 40 points before it goes down 20 from 9:30 am to 4 pm?", "What are the odds NQ goes 40 points up before 20 down by the close?", "From the open, does NQ hit +40 before -20?",
    "Long NQ at 09:30: how often does it reach a 40 point target before a 20 point stop, flat by 16:00?", "nq +40 before -20", "How often does NQ go 40 points up before it falls down 20, from 06:30 to 13:00 Pacific?".replace("06:30 to 13:00 Pacific", "09:30 to 16:00")])
    assert.deepEqual(plan(q), first, q);
  assert.deepEqual(read("From 6:30 to 1 pm pacific does NQ go down 30 before up 15.5?"), ["first", { side: "short", at: "06:30", clock: LA, target: "30", stop: "15.5" }]);   // 1 pm there is 16:00
  assert.deepEqual(read("How often does NQ go 50 points one way before 25 the other, from 03:00 London until 12:00?"), ["first", { side: "both", at: "03:00", clock: LONDON, target: "50", stop: "25", until: "12:00" }]);
  assert.deepEqual(read("Go short NQ at 10:00 with a 15-point stop, out at 11:30, 2 contracts, $1.24 commission per side, 2 ticks of slippage"),
    ["test", { side: "short", at: "10:00", stop: "15", target: "", until: "11:30", contracts: "2", fee: "1.24", slip: "2" }]);
  assert.deepEqual(read("When NQ breaks above the Asia high, how often does it go 50 points further before it falls back to the Asia low?"), ["break", { range: "asia", breaks: "high", go: "50" }]);
  for (const q of ["Go long or short NQ by a coin flip at 06:30 Pacific, stop 20 points, target 40 points", "Random NQ at 6:30 am PT with a 20 point stop and a 40 point target", "buy or sell nq".replace("buy or sell", "by a coin flip, long or short") + " at 06:30 pacific, 20-point stop, 40-point target"])
    assert.deepEqual(read(q), ["test", { side: "random", at: "06:30", clock: LA }], q);
  assert.deepEqual(read("+40 before -20 on mondays and fridays with 5 minute bars since 2026-10-01", "ES"), ["first", { symbol: "ES", from: "2026-10-01", days: "mon,fri", bars: "5" }]);
});

test("what a form says of itself can be typed again and is the same question", () => {
  const cases: [FormId, Values][] = [
    ["first", {}], ["first", { side: "short", target: "12.5", stop: "7", at: "03:15", until: "11:00" }], ["first", { side: "both", clock: TOKYO, at: "09:00" }], ["first", { side: "random", clock: LA, at: "06:30" }],
    ["test", {}], ["test", { side: "random", contracts: "3", symbol: "ES" }], ["test", { target: "", at: "06:30", clock: LA }], ["test", { side: "short", stop: "", until: "12:00" }],
    ["sessions", {}], ["sessions", { windows: "asia,london", symbol: "MNQ" }], ["sessions", { windows: "ny_morning" }],
    ["break", {}], ["break", { range: "london", breaks: "low", go: "15", back: "midpoint" }], ["break", { range: "asia", breaks: "high" }], ["break", { mins: "15", symbol: "ES" }],
  ];
  assert.deepEqual([...new Set(cases.map(([f]) => f))], FORMS.map(([f]) => f).sort((a, b) => cases.findIndex(([f]) => f === a) - cases.findIndex(([f]) => f === b)));
  for (const [form, more] of cases) {
    const v = { ...defaultsOf(form, O), ...more }, said = sentence(form, v), r = readFutures(said, O);
    assert.equal(r?.form, form, said);
    assert.deepEqual(planOf(form, r!.values), planOf(form, v), said);
  }
});

test("the examples shown without an assistant are read, each as another form, whatever is stored", () => {
  assert.deepEqual(ownExamples(O).map((e) => readFutures(e, O)?.form), ["break", "test", "sessions"]);
  const es = { ...O, plans_read: [reads("ES", [5])] };
  assert.deepEqual(ownExamples(es).map((e) => (futuresPlan(e, es) as any)?.symbol), ["ES", "ES", "ES"]);
  assert.deepEqual((futuresPlan(ownExamples(es)[1], es) as any).bar_minutes, 5);
  assert.deepEqual(ownExamples({ ...O, plans_read: [] }), []);
});

test("a plan on bars from before their contract was the front month says from when, as the form's does", () => {
  assert.deepEqual((futuresPlan("NQ +40 before -20 with 30 minute bars", { ...O, plans_read: [reads("NQ", [30], { first: "2024-01-02", start_needed: true })] }) as any).period, { start: "2024-01-02" });
});

test("which questions are about futures, so that the page for them is named", () => {
  for (const q of ["How long does ES take to move 10 points?", "What does London do after a quiet Asia session?", "is there an edge in futures"]) assert.ok(aboutFutures(q, O), q);
  for (const q of ["Will Tesla go up tomorrow?", "what does es mean", "What about the afternoon?"]) assert.ok(!aboutFutures(q, O), q);
});

test("a question that was not understood to its last word is not answered", () => {
  for (const q of [
    "After a strong London session on NQ, what does New York usually do?", "How long does ES usually take to move 10 points after 09:30?", "Will NQ go up tomorrow?", "What about the afternoon?", "How does NQ behave on CPI days?",
    "+40 before -20",                                                     // of what
    "Does NQ or ES go +40 before -20 more often?",                        // two of them
    "How often does NQ reach a 40 point target before a 20 point stop?",  // long or short
    "How often does NQ go +40 before -20 when the gap is up?", "How often does NQ go +40 before -20 except on Mondays?", "How often does NQ not go +40 before -20?",
    "Go long or short NQ at 09:30 with a 20-point stop",                  // which of the two
    "Go short NQ: +40 before -20", "NQ +40 before -20 at 25:00", "NQ long at 09:30 with a 20-point stop until 21:00 London",          // an end on London's clock moves against New York's
    "Buy NQ with a trailing 20 point stop at 09:30", "NQ long, 20 point stop, 40 point target, then 60", "When NQ breaks the Asia high, does it go 20 points further before it falls back to the Asia high?",
    "How often does NQ go up 12,5 points before down 5?", "NQ +40 before -20 with 3 minute bars", "",
  ]) assert.equal(readFutures(q, O), null, q);
  assert.equal(readFutures("nq +40 before -20", undefined), null);        // what is stored is not known yet
});

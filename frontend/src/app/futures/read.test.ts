import { futuresRow } from "../ready";
import assert from "node:assert/strict";
import { test } from "node:test";
import { defaultsOf, FORMS, planOf, sentence, type FormId, type Values } from "./forms";
import { aboutFutures, ASK_LIKE, futuresPlan, ownExamples, readFutures } from "./read";

const NEW_YORK = "America/New_York", LA = "America/Los_Angeles", LONDON = "Europe/London", TOKYO = "Asia/Tokyo";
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
  assert.deepEqual(read("How often does NQ go 50 points one way before 25 the other, from 03:00 London until 12:00 New York?"), ["first", { side: "both", at: "03:00", clock: LONDON, target: "50", stop: "25", until: "12:00" }]);
  assert.deepEqual(read("Go short NQ at 10:00 with a 15-point stop, out at 11:30, 2 contracts, $1.24 commission per side, 2 ticks of slippage"),
    ["test", { side: "short", at: "10:00", stop: "15", target: "", until: "11:30", contracts: "2", fee: "1.24", slip: "2" }]);
  assert.deepEqual(read("When NQ breaks above the Asia high, how often does it go 50 points further before it falls back to the Asia low?"), ["break", { range: "asia", breaks: "high", go: "50" }]);
  for (const q of ["Go long or short NQ by a coin flip at 06:30 Pacific, stop 20 points, target 40 points", "Random NQ at 6:30 am PT with a 20 point stop and a 40 point target", "buy or sell nq".replace("buy or sell", "by a coin flip, long or short") + " at 06:30 pacific, 20-point stop, 40-point target"])
    assert.deepEqual(read(q), ["test", { side: "random", at: "06:30", clock: LA }], q);
  assert.deepEqual(read("+40 before -20 on mondays and fridays with 5 minute bars since 2026-10-01", "ES"), ["first", { symbol: "ES", from: "2026-10-01", days: "mon,fri", bars: "5" }]);
});

test("a stop and a target are told apart whichever is named first, and wherever their numbers stand", () => {
  const long = planOf("test", defaultsOf("test", O));                      // long at 09:30, a 20-point stop and a 40-point target, flat by 16:00
  for (const levels of ["stop 20, target 40", "target 40, stop 20", "target 40 stop 20", "40 target 20 stop", "20 stop, target 40", "40 target, stop 20", "a target of 40 and a stop of 20", "target: 40, stop: 20", "tp 40 sl 20",
    "take profit at 40 points, stop loss at 20 points", "40pt target 20pt stop", "profit target 40, protective stop 20", "40 pt target / 20 pt stop", "a 40-point target and a 20-point stop", "stop 20, 1 contract, target 40"]) {
    const r = readFutures(`Long NQ at 09:30, ${levels}`, O);
    assert.deepEqual(r && planOf(r.form, r.values), long, levels);
  }
  assert.deepEqual(read("Short ES at 10:00, target 12.5 pts, stop 8 pts"), ["test", { symbol: "ES", side: "short", at: "10:00", target: "12.5", stop: "8" }]);
  for (const levels of ["stop 20 target", "a stop at 24,950 and a target at 25,050", "40 point target, stop at 11:00", "stop $20, target $40", "stop 20 ticks, target 40 ticks", "20 point stop, 40 point target, 60 point target", "no stop, 40 point target"])
    assert.equal(readFutures(`Long NQ at 09:30, ${levels}`, O), null, levels);
});

test("weekdays: a range is every day in it, and one of them is not all of them", () => {
  const days = (q: string) => read(`How often does NQ go +40 before -20 ${q}?`);
  for (const q of ["Monday to Friday", "mon-fri", "from Monday through Friday", "on weekdays", "every weekday"]) assert.deepEqual(days(q), ["first", {}], q);
  assert.deepEqual(days("from Tuesday to Thursday"), ["first", { days: "tue,wed,thu" }]);
  assert.deepEqual(days("between Monday and Thursday"), ["first", { days: "mon,tue,wed,thu" }]);
  assert.deepEqual(days("on Wed to Fri"), ["first", { days: "wed,thu,fri" }]);
  assert.deepEqual(days("on Mondays and Wednesdays"), ["first", { days: "mon,wed" }]);
  for (const q of ["every other Monday", "on the first Friday", "every third Friday", "from Friday to Monday", "every other day", "on days other than Mondays", "except on Fridays", "on Friday 2026-10-16"]) {
    assert.equal(days(q), null, q);
    assert.equal(read(`Which session moves NQ more, Asia or London, ${q}?`), null, q);
  }
});

test("a city beside one of two times is that of both; a time that is read in two ways is not read", () => {
  const la = { at: "06:30", clock: LA };
  for (const q of ["at 06:30 Pacific, flat by 13:00", "at 06:30, flat by 13:00 Pacific", "at 6:30 am PT, flat by 1 pm", "at 6:30 a.m., flat by 1 p.m. PT", "from 6:30 PT to 1:00"]) assert.deepEqual(read(`Long NQ ${q}, stop 20, target 40`), ["test", la], q);
  assert.deepEqual(read("Long NQ at 9:30, stop 20, target 40, flat by 4:00"), ["test", {}]);
  assert.deepEqual(read("How often does NQ go +40 before -20 in the first hour?"), ["first", { until: "10:30" }]);
  for (const q of ["at 2:00, flat by 3:30", "at 06:30 PT, flat by 16:00", "from 03:00 London until 12:00", "at 09:30, flat by 21:00 London"]) assert.equal(read(`Short NQ ${q}, stop 20, target 40`), null, q);
});

test("chance picks the side, never the time", () => {
  for (const q of ["Go long NQ at a random time", "Go long NQ at random times", "Go short NQ at a random time each day", "Random entry on NQ", "Go long NQ at random at 09:30"]) assert.equal(read(`${q} with a 20-point stop and a 40-point target`), null, q);
});

test("a breakout is read with the end and the minutes it names, or not at all", () => {
  const of = (q: string) => read(`When NQ breaks ${q}, how often does it go 20 points further?`);
  assert.deepEqual(of("above the Asia high"), ["break", { range: "asia", breaks: "high" }]);
  assert.deepEqual(of("below the low of the first 15 minutes"), ["break", { mins: "15", breaks: "low" }]);
  assert.deepEqual(of("the opening range of the first 5-minute candle"), ["break", { mins: "5" }]);
  assert.deepEqual(of("the high of the first hour"), ["break", { mins: "60", breaks: "high" }]);
  for (const q of ["below the Asia high", "above the Asia low", "above the low of the first 30 minutes", "both ends of the Asia range", "both sides of the first 30 minutes", "the first 15 minutes or the first 30 minutes", "the high in the first 30 minutes"]) assert.equal(of(q), null, q);
});

test("the sessions form answers how far they move and how often one turns against an earlier one, nothing else", () => {
  const two = ["sessions", { windows: "asia,london" }];
  for (const q of ["Does NQ move more in London than in Asia?", "Tell us which session moves NQ more, Asia or London", "How often does London reverse Asia on NQ?", "Asia versus London on NQ: how often does one reverse the other?"]) assert.deepEqual(read(q), two, q);
  for (const q of ["Which moves NQ more, the New York morning or afternoon?", "How far does NQ move in the US session?", "how far does nq move in the us session?"]) assert.deepEqual(read(q), ["sessions", { windows: "ny_morning,ny_afternoon" }], q);
  for (const q of ["How often does NQ trade in the Asia range in London?", "How often does NQ go up in London?", "How often does Asia reverse London on NQ?", "Which session has the most volume on NQ, Asia or London?"]) assert.equal(read(q), null, q);
});

test("a commission is read when it is said to be one way or both", () => {
  const fee = (q: string) => read(`Go long NQ at 09:30 with a 20-point stop and a 40-point target, ${q}`);
  for (const q of ["commission $2 per side", "$2 per contract per side", "$4 round trip", "$2 each way"]) assert.deepEqual(fee(q), ["test", { fee: "2" }], q);
  for (const q of ["$4.50 per contract", "$4.50 commission", "to make $500 per contract"]) assert.equal(fee(q), null, q);
  assert.deepEqual(fee("no slippage"), ["test", { slip: "0" }]);
  assert.deepEqual(read("Buy NQ at the open and sell at 11:30 with a 20-point stop"), ["test", { target: "", until: "11:30" }]);
  assert.deepEqual(read("What if I went short NQ at 10:00 with a 20-point stop and a 40-point target?"), ["test", { side: "short", at: "10:00" }]);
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
  for (const q of ["Where does NQ1! open?", "NQs after CPI", "NQZ2026 or ESZ26", "How long does ES take to move 10 points?", "What does London do after a quiet Asia session?", "is there an edge in futures"]) assert.ok(aboutFutures(q, O), q);
  for (const q of ["ESG funds", "ES&S", "Will Tesla go up tomorrow?", "what does es mean", "What about the afternoon?"]) assert.ok(!aboutFutures(q, O), q);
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

test("a time without a city is meant on the clock that Settings says", () => {
  const at = (q: string, own_clock?: string) => { const v = readFutures(q, { ...O, own_clock })?.values; return v && { at: v.at, clock: v.clock, until: v.until }; };
  const long = "long NQ at 6:30 with a 20 point stop and a 40 point target";
  assert.equal(at(long)!.clock, NEW_YORK);
  assert.deepEqual([at(long, LA)!.at, at(long, LA)!.clock], ["06:30", LA]);
  assert.deepEqual(at(long.replace("6:30", "6:30 Pacific"), LA), at(long, LA));
  assert.deepEqual([at(long.replace("6:30", "9:30 New York"), LA)!.at, at(long.replace("6:30", "9:30 New York"), LA)!.clock], ["09:30", NEW_YORK]);
  assert.deepEqual([at(long.replace("6:30", "8:30"), "America/Chicago")!.at, at(long.replace("6:30", "8:30"), "America/Chicago")!.clock], ["09:30", NEW_YORK]);
  // both ends are the asker's; a city beside one of them is that of both; "the close" is New York's whoever says it
  assert.deepEqual(at("NQ +40 before -20 from 6:30 to 13:00", LA), { at: "06:30", clock: LA, until: "16:00" });
  assert.deepEqual(at("NQ +40 before -20 from 9:30 to 16:00 New York", LA), { at: "09:30", clock: NEW_YORK, until: "16:00" });
  assert.deepEqual(at("NQ +40 before -20 from 6:30 to the close", LA), { at: "06:30", clock: LA, until: "16:00" });
  assert.equal(at("NQ +40 before -20 from 9:30 to 16:00", LA), undefined);      // four in the afternoon on the Pacific coast is after the close
  // an end without am or pm is on that clock too, whichever it is: "flat by 3:00" was three in New York for somebody in Chicago (fifth reading)
  const by = (from: string, to: string, own: string) => at(`long NQ at ${from} with a 20 point stop and a 40 point target, flat by ${to}`, own);
  for (const [from, to, own] of [["8:30", "3:00", "America/Chicago"], ["8:30", "3 pm", "America/Chicago"], ["8:30", "15:00", "America/Chicago"], ["7:30", "2:00", "America/Denver"], ["7:30", "2 pm", "America/Denver"]])
    assert.deepEqual(by(from, to, own), { at: "09:30", clock: NEW_YORK, until: "16:00" }, `${from} to ${to} in ${own}`);
  for (const to of ["1:00", "1 pm", "13:00"]) assert.deepEqual(by("6:30", to, LA), { at: "06:30", clock: LA, until: "16:00" }, to);
  assert.deepEqual(by("9:30 New York", "3:00", "America/Chicago"), { at: "09:30", clock: NEW_YORK, until: "15:00" });      // the city beside one is that of both
  const broken = (to: string, own?: string) => readFutures(`When NQ breaks above the first 30 minutes, how often does it go 20 points further, until ${to}?`, { ...O, own_clock: own })?.values.until;
  assert.deepEqual([broken("15:00"), broken("14:00", "America/Chicago"), broken("12:00", LA), broken("15:00 New York", LA)], ["15:00", "15:00", "15:00", "15:00"]);
});

test("the question the empty box suggests is one the reader without an assistant understands", () => {
  assert.equal(readFutures(ASK_LIKE, O)?.form, "test");
});

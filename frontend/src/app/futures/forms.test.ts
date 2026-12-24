import assert from "node:assert/strict";
import { test } from "node:test";
import { add, asiaOf, barSizes, besideDays, defaultsOf, dollarsOf, elsewhere, eveningsOf, FORMS, inAddress, instant, inSteps, keysOf, otherClock, planOf, sentence, spanOf, symbolsOf, type FormId, unread, valuesOf } from "./forms";

const NY = "America/New_York", LA = "America/Los_Angeles", LONDON = "Europe/London", TOKYO = "Asia/Tokyo";
const NQ = { root: "NQ", point_value: 20, tick_size: 0.25, tick_value: 5, commission_assumed_per_side: 2.25, mini: null } as any, MNQ = { ...NQ, root: "MNQ", point_value: 2, tick_value: 0.5, mini: "NQ" } as any;
const reads = (root: string, bar_minutes: number[], more = {}) => ({ root, bar_minutes, priced_from: null, first: "2026-09-10", last: "2026-12-11", trade_dates: 67, start_needed: false, ...more }) as any;
const O = { instruments: [NQ, MNQ, { ...NQ, root: "ES" }], plans_read: [reads("MNQ", [1, 5], { priced_from: "NQ" }), reads("NQ", [1, 5, 15]), reads("NQ", [30], { first: "2024-01-02", trade_dates: 700, start_needed: true })] } as any;
const values = (form: FormId, q = "") => valuesOf(form, new URLSearchParams(q), O);

test("a micro is offered where its big contract has bars, and says which", () => assert.deepEqual(symbolsOf(O), [{ root: "NQ", from: null }, { root: "MNQ", from: "NQ" }]));

test("bar sizes and dates are the ones a plan would read, each size from its own series", () => {
  assert.deepEqual(barSizes(O, "NQ"), [1, 5, 15, 30]);
  assert.deepEqual(spanOf(O, "NQ", "5"), { first: "2026-09-10", last: "2026-12-11", dates: 67, named: false });
  assert.deepEqual(spanOf(O, "NQ", "30"), { first: "2024-01-02", last: "2026-12-11", dates: 700, named: true });
  assert.equal(spanOf(O, "ES"), null);      // stored day by day only: nothing to ask by the minute
});

test("a form, its address and back: a changed field is written, a default one is not", () => {
  for (const [form] of FORMS) {
    const base = defaultsOf(form, O);
    for (const k of keysOf(form)) {
      assert.equal(inAddress(form, O, k, base[k]), null);
      const v = `${base[k]}1`;
      assert.equal(values(form, new URLSearchParams({ [k]: inAddress(form, O, k, v)! }).toString())[k], v);
    }
  }
  assert.equal(inAddress("test", O, "stop", ""), "none");   // a stop emptied on purpose is not the default stop
  assert.equal(values("test", "stop=none").stop, "");
});

test("the fields make the plan they say", () => {
  assert.deepEqual(planOf("first", values("first")), { kind: "futures_study", symbol: "NQ", bar_minutes: 1, measure: { type: "first_passage", entries: { type: "at_time", at: "09:30" }, target: 40, stop: 20, side: "long", horizon: { until: "16:00" } } });
  assert.deepEqual(planOf("test", values("test", `side=random&seed=7&at=6:30&clock=${LA}&fee=0&slip=0&from=2026-10-01`)), {
    kind: "futures_backtest", symbol: "NQ", bar_minutes: 1, period: { start: "2026-10-01" }, entry: { type: "at_time", at: { clock: "06:30", zone: LA } }, direction: "random", seed: 7,
    exits: { stop: 20, targets: [{ distance: 40 }], flat_at: "16:00" }, size: { contracts: 1 }, costs: { commission_per_side: 0, slippage_ticks: 0 } });
  assert.equal(planOf("break", values("break", "mins=45")).measure.watch.start, "10:15");
  assert.equal("start" in planOf("break", values("break")).measure, false);        // the default is left unsaid, so the plan keeps the id it always had
  assert.equal(planOf("break", values("break", "begin=after_break_bar")).measure.start, "after_break_bar");
  assert.equal(sentence("first", values("first")), "From 09:30, does NQ go 40 points up before 20 down, by 16:00?");
  assert.equal(sentence("test", values("test", "stop=none&contracts=2")), "What would 2 NQ contracts have made, long at 09:30 every day with a 40-point target, flat by 16:00?");
});

test("what cannot be read is said beside its field", () => {
  assert.deepEqual(unread("test", values("test")), {});
  assert.deepEqual(Object.keys(unread("test", values("test", "at=25:00&stop=0&contracts=1.5&slip=-1&fee=x"))).sort(), ["at", "contracts", "fee", "slip", "stop"]);
  assert.deepEqual(unread("test", values("test", "stop=none")), {});
  assert.ok(unread("first", values("first", "stop=none")).stop);         // a race needs both ends
  assert.ok(unread("sessions", { ...values("sessions"), windows: "" }).windows);
});

test("a stop and a target in dollars, for one NQ contract: +40 and -20 points", () => {
  // 40 points are $800 and 20 are $400; two commissions of $2.25; the stop fills one tick, $5, worse
  assert.deepEqual(dollarsOf("test", values("test"), NQ), { target: 800, stop: 400, won: 795.5, lost: 409.5, even: (100 * 409.5) / (795.5 + 409.5), fee: 4.5, slip: 5, assumed: true });
  assert.equal(dollarsOf("test", values("test", "contracts=3&fee=1"), MNQ)!.lost, 120 + 6 + 1.5);   // 20 points of $2 on 3 contracts, $1 each way on each, one tick of $0.50 on each
  assert.equal(dollarsOf("sessions", values("sessions"), NQ), null);
});

test("clock times of two cities on days when only one of them has changed its clocks", () => {
  assert.equal(elsewhere("2026-12-01", "09:30", NY, LONDON), "14:30");
  assert.equal(elsewhere("2026-10-27", "09:30", NY, LONDON), "13:30");    // London has gone back on 25 October, New York goes on 1 November
  assert.equal(elsewhere("2026-07-01", "09:30", NY, LA), "06:30");
  assert.equal(elsewhere("2026-12-01", "15:00", TOKYO, NY), "01:00");
  assert.equal(instant("2026-03-06", "09:30", NY), Date.UTC(2026, 2, 6, 14, 30));
  assert.equal(instant("2026-03-09", "09:30", NY), Date.UTC(2026, 2, 9, 13, 30));
  assert.equal(add("23:45", 30), "00:15");
  assert.equal(otherClock("09:30", NY, "2026-09-10", "2026-12-11"), "6:30 Pacific");
  assert.equal(otherClock("08:00", LONDON, "2026-10-19", "2026-11-06"), "3:00 New York; 4:00 on 5 days");
});

test("a comma marks thousands only: a decimal comma is asked for again, never taken ten times as large", () => {
  assert.deepEqual(unread("test", values("test", "stop=12,5")), { stop: "Write 12.5" });
  assert.deepEqual(unread("test", values("test", "stop=1,250.5&target=2,000")), {});
  assert.equal(planOf("test", values("test", "stop=1,250.5")).exits.stop, 1250.5);
  assert.deepEqual(Object.keys(unread("break", values("break", "go=2,5&back=distance&backby=1,25,0"))).sort(), ["backby", "go"]);
  assert.ok(unread("test", values("test", "fee=2,25")).fee.includes("2.25"));
});

test("the first minutes of a day session are at most the whole of it", () => {
  assert.deepEqual(unread("break", values("break", "mins=390")), {});
  for (const m of ["391", "1470", "0", "7.5"]) assert.ok(unread("break", values("break", `mins=${m}`)).mins, m);
});

test("the question names the weekdays chosen, in every form", () => {
  const ask = (form: FormId, q: string) => sentence(form, values(form, q));
  assert.equal(ask("test", "days=mon"), "What would 1 NQ contract have made, long at 09:30 on Mondays with a 20-point stop and a 40-point target, flat by 16:00?");
  assert.equal(ask("first", "days=tue,thu"), "From 09:30 on Tuesdays and Thursdays, does NQ go 40 points up before 20 down, by 16:00?");
  assert.equal(ask("first", "days=tue&side=both"), "From 09:30 on Tuesdays, how often does NQ go 40 points one way before 20 the other, by 16:00, long and short each by itself?");
  assert.equal(ask("break", "days=mon,tue,wed"), "On Mondays, Tuesdays and Wednesdays, when NQ breaks either end of the first 30 minutes from 09:30, does it go 20 points further before it is back at the other end?");
  assert.equal(ask("sessions", "days=fri"), "On Fridays, which session moves NQ more: Asia, London, New York morning or New York afternoon?");
  assert.equal(ask("sessions", "days=fri&windows=asia"), "On Fridays, how far does NQ move in the Asia session?");
});

test("an entry in the evening belongs to the next trading day, and is called by the evening it is made on", () => {
  // Monday's trading day begins on Sunday at 18:00 New York: "Mon" with an entry at 18:30 buys on Sunday evenings
  const at = (time: string, zone: string, days: string) => eveningsOf(values("test", new URLSearchParams({ at: time, clock: zone, days }).toString()));
  assert.equal(at("18:30", NY, "mon"), "on Sunday evenings (Monday’s trading day)");
  assert.equal(at("23:59", NY, "tue,fri"), "on Monday and Thursday evenings (Tuesday’s and Friday’s trading days)");
  assert.equal(at("15:30", LA, "mon"), "on Sunday afternoons (Monday’s trading day)");       // 18:30 in New York
  assert.equal(at("23:30", LONDON, "mon"), "on Sunday evenings (Monday’s trading day)");     // 18:30 in New York
  assert.equal(at("17:59", NY, "mon"), null);
  assert.equal(at("00:30", NY, "mon"), null);                                                 // Monday itself
  assert.equal(at("08:30", TOKYO, "mon"), null);                                              // Sunday evening in New York, but Monday on the clock chosen
  // on Tokyo's clock the end of a trading day is the next morning
  assert.equal(at("05:00", TOKYO, "mon"), "on Tuesday mornings (Monday’s trading day)");     // Monday 15:00 or 16:00 in New York
  assert.equal(at("06:30", TOKYO, "wed,fri"), "on Thursday and Saturday mornings (Wednesday’s and Friday’s trading days)");
  assert.equal(at("07:00", TOKYO, "mon"), null);                                              // Sunday 18:00 in New York in summer, Monday in Tokyo
  assert.equal(at("22:00", LONDON, "mon"), null);
  assert.equal(sentence("test", values("test", "at=18:30&days=mon")), "What would 1 NQ contract have made, long at 18:30 on Sunday evenings (Monday’s trading day) with a 20-point stop and a 40-point target, flat by 16:00?");
  assert.equal(sentence("test", values("test", "at=18:30")), "What would 1 NQ contract have made, long at 18:30 every day with a 20-point stop and a 40-point target, flat by 16:00?");
});

test("beside the weekdays stands what they are in New York, where the clock chosen shows another day", () => {
  const beside = (time: string, zone: string, days: string) => besideDays("test", values("test", new URLSearchParams({ at: time, clock: zone, days }).toString()));
  assert.equal(beside("18:30", NY, "mon"), "Sunday evenings (Monday’s trading day)");
  assert.equal(beside("18:30", NY, ""), "Mon means Sunday evenings (Monday’s trading day)");
  assert.equal(beside("09:00", TOKYO, "mon"), "Sunday evenings in New York (Monday’s trading day)");              // 19:00 there in winter, 20:00 in summer
  assert.equal(beside("00:30", LONDON, "tue,fri"), "Monday and Thursday evenings in New York (Tuesday’s and Friday’s trading days)");   // 19:30 there
  assert.equal(beside("09:00", TOKYO, ""), "Mon means Sunday evenings in New York (Monday’s trading day)");
  for (const [time, zone] of [["09:30", NY], ["08:00", LONDON], ["05:00", LONDON], ["14:00", TOKYO], ["06:30", LA], ["00:00", NY]]) assert.equal(beside(time, zone, "mon"), null, `${time} ${zone}`);
  assert.equal(besideDays("sessions", values("sessions", "windows=asia&days=mon")), "Monday’s Asia session begins on Sunday evening in New York");
  assert.equal(besideDays("first", values("first", "at=18:30&days=mon")), "Sunday evenings (Monday’s trading day)");
  assert.equal(besideDays("break", values("break", "days=mon")), null);
});

test("the Asia session of a weekday is said to begin on the evening before", () => {
  // 09:00 in Tokyo is 19:00 in New York in winter and 20:00 in summer, of the day before
  assert.equal(asiaOf("sessions", values("sessions", "windows=asia,london&days=mon")), "Monday’s Asia session begins on Sunday evening in New York");
  assert.equal(asiaOf("break", values("break", "range=asia&days=tue,fri")), "Tuesday’s and Friday’s Asia sessions begin on Monday and Thursday evenings in New York");
  assert.equal(asiaOf("break", values("break", "range=london&days=mon")), null);
  assert.equal(asiaOf("sessions", values("sessions", "windows=asia")), null);   // every day is asked
  assert.equal(asiaOf("test", values("test", "days=mon")), null);
});

test("distances are those the contract can have, and a target that pays nothing cannot break even", () => {
  assert.deepEqual([20.3, 40.1, 0.1, 20, 40.125].map((x) => inSteps(x, 0.25)), [20.25, 40, 0.25, 20, 40.25]);   // the engine's rule: the nearest step, half up, one step at least
  assert.equal(inSteps(0.35, 0.1), 0.4);
  const d = dollarsOf("test", values("test", "stop=20.3&target=40.1"), NQ)!;     // 20.25 points are $405 and 40 are $800; $4.50 of commissions, $5 of slippage on the stop
  assert.deepEqual([d.won, d.lost], [795.5, 414.5]);
  const m = dollarsOf("test", values("test", "stop=20&target=0.5&fee=0.6"), MNQ)!;   // half a point of $2 is $1.00, two commissions are $1.20
  assert.ok(Math.abs(m.won! + 0.2) < 1e-9);
  assert.equal(m.even, null);
});

test("clock differences are counted over the whole period, not its first two years", () => {
  // London is one hour nearer from the second Sunday of March to the last of March, and from the last Sunday of October to the first of November
  assert.equal(otherClock("08:00", LONDON, "2022-01-03", "2026-12-11"), "3:00 New York; 4:00 on 90 days");
});

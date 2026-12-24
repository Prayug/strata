import assert from "node:assert/strict";
import { test } from "node:test";
import { add, defaultsOf, dollarsOf, elsewhere, FORMS, inAddress, instant, keysOf, otherClock, planOf, sentence, symbolsOf, unread, valuesOf, type FormId } from "./forms";

const NY = "America/New_York", LA = "America/Los_Angeles", LONDON = "Europe/London", TOKYO = "Asia/Tokyo";
const NQ = { root: "NQ", point_value: 20, tick_size: 0.25, tick_value: 5, commission_assumed_per_side: 2.25, mini: null } as any, MNQ = { ...NQ, root: "MNQ", point_value: 2, tick_value: 0.5, mini: "NQ" } as any;
const series = (root: string, res: string, kind = "contract", provider = "cnbc") => ({ root, res, kind, provider, first_trade_date: "2026-09-10", last_trade_date: "2026-12-11", trade_dates: 67 }) as any;
const O = { instruments: [NQ, MNQ, { ...NQ, root: "ES" }], series: [series("NQ", "1m"), series("NQ", "5m"), series("ES", "1d")] } as any;
const values = (form: FormId, q = "") => valuesOf(form, new URLSearchParams(q), O);

test("a micro is offered where its big contract has bars, and says which", () => assert.deepEqual(symbolsOf(O), [{ root: "NQ", from: null }, { root: "MNQ", from: "NQ" }]));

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

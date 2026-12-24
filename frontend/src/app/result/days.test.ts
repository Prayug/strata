import assert from "node:assert/strict";
import { test } from "node:test";
import { daysRun, heldOf, openDays } from "./days";

const SPY = { daily: ["2023-01-03", "2026-12-04", 985], minutes: ["2023-01-03", "2026-12-04", 985], options: ["2025-01-02", "2026-12-04", 483] } as const;

test("an open date shows the day of the result while that is still the first or the last stored one", () => {
  assert.deepEqual(openDays({ start: "2025-01-02", end: "2026-12-04" }, SPY), { start: "2025-01-02", end: "2026-12-04" });
  assert.deepEqual(openDays({ start: "2023-01-03", end: "2026-12-04" }, SPY), { start: "2023-01-03", end: "2026-12-04" });
});

test("prices added since: the day the result ended on is not called the last stored day", () => {
  const ran = { start: "2025-01-02", end: "2026-12-04" };
  assert.deepEqual(openDays(ran, { ...SPY, options: ["2025-01-02", "2026-12-23", 496] }), { start: "2025-01-02", end: "" });
  assert.deepEqual(openDays(ran, { ...SPY, daily: ["2023-01-03", "2026-12-23", 998] }), { start: "2025-01-02", end: "" });
  assert.deepEqual(openDays(ran, { ...SPY, options: ["2024-01-02", "2026-12-04", 735] }), { start: "", end: "2026-12-04" });
  assert.deepEqual(openDays(ran, undefined), { start: "", end: "" });
  assert.deepEqual(openDays({ start: "", end: "" }, SPY), { start: "", end: "" });
});

test("a futures result: the days of the series it was calculated on", () => {
  const v = { period: { first: "2026-09-10", last: "2026-12-11" }, series: { id: "NQZ2026", provider: "cnbc", res: "1m" } };
  const s = { series_id: "NQZ2026", provider: "cnbc", res: "1m", front_from: "2026-09-10", first_trade_date: "2026-08-03", last_trade_date: "2026-12-11", trade_dates: 90 };
  assert.deepEqual(daysRun(v), { start: "2026-09-10", end: "2026-12-11" });
  assert.deepEqual(openDays(daysRun(v), heldOf(v.series, [{ ...s, res: "5m", last_trade_date: "2026-12-04" }, s])), { start: "2026-09-10", end: "2026-12-11" });
  assert.deepEqual(openDays(daysRun(v), heldOf(v.series, [{ ...s, last_trade_date: "2026-12-18" }])), { start: "2026-09-10", end: "" });
  assert.equal(heldOf(v.series, []), undefined);
  assert.equal(heldOf(null, undefined), undefined);
  assert.deepEqual(daysRun({ backtest: { period: { tested: { start: "2025-01-02", end: "2026-12-04" } } } }), { start: "2025-01-02", end: "2026-12-04" });
  assert.deepEqual(daysRun({ study: { sessions: { first: "2023-01-04", last: "2026-12-04" } } }), { start: "2023-01-04", end: "2026-12-04" });
});

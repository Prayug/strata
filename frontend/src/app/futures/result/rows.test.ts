import assert from "node:assert/strict";
import { test } from "node:test";
import { casesOf, chooseRows, chooseTrades, outcomeOf, studyRows } from "./rows";
import { sortFrom } from "../../result/desk";

const trade = (id: number, pnl: number, more = {}) => ({ id, pnl, trade_date: `2026-10-${String(id).padStart(2, "0")}`, entry_time: `2026-10-${String(id).padStart(2, "0")}T13:30:00Z`, exit_reason: pnl > 0 ? "target" : "stop", session: "ny_morning", ambiguous: false, ...more }) as any;
const T = [trade(1, 795.5), trade(2, -409.5), trade(5, -409.5, { ambiguous: true }), ...[6, 7, 8, 9, 12, 13, 14].map((i) => trade(i, i === 7 ? 795.5 : -409.5))];

test("without its best trades: the rest is added up again from the trades", () => {
  const net = T.reduce((s, t) => s + t.pnl, 0), cases = casesOf({ figures: { net_pnl: net, before_costs: net + 90 }, trades: T, ambiguous: { trades: 1 }, bounds: { net_pnl_optimistic: net + 1205 } } as any);
  assert.equal(net, 2 * 795.5 - 8 * 409.5);
  assert.deepEqual(cases.map((c) => [c.id, c.net]), [["asked", net], ["other", net + 1205], ["free", net + 90], ["best1", net - 795.5], ["best3", net - 2 * 795.5 + 409.5]]);
  assert.deepEqual(casesOf({ figures: { net_pnl: null }, trades: T } as any), []);
});

test("the list: lost, unclear, by way out, by size", () => {
  const c = { show: "all", exit: null, session: null, find: "", sort: sortFrom("date", "date") };
  assert.equal(chooseTrades(T, { ...c, show: "lost" }).length, 8);
  assert.deepEqual(chooseTrades(T, { ...c, show: "unclear" }).map((t) => t.id), [5]);
  assert.deepEqual(chooseTrades(T, { ...c, exit: "target" }).map((t) => t.id), [1, 7]);
  assert.deepEqual(chooseTrades(T, { ...c, sort: sortFrom("-pnl", "date") }).slice(0, 2).map((t) => t.pnl), [795.5, 795.5]);
});

test("a day's outcome in the words of its measure", () => {
  assert.equal(outcomeOf("first_passage", { outcome: "both_in_one_bar" }), "both_in_one_bar");
  assert.equal(outcomeOf("level_break", { broken: null }), "unbroken");
  assert.equal(outcomeOf("opening_range", { up_break_time: "10:01", down_break_time: null }), "high");
  const rows = studyRows("first_passage", [{ trade_date: "2026-10-01", outcome: "target", minutes: 5 }, { trade_date: "2026-10-02", outcome: "neither", minutes: null }, { trade_date: "2026-10-05", outcome: "stop", minutes: 2 }]);
  assert.deepEqual(chooseRows(rows, { show: "all", side: null, find: "", sort: sortFrom("value", "date") }).map((r) => r.date.slice(-2)), ["05", "01", "02"]);   // not known comes last
});

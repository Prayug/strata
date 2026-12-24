import assert from "node:assert/strict";
import { test } from "node:test";
import { chooseDays, chooseTrades, dateMatches, flip, sortFrom, sortTo, type DayRow } from "./desk";

const trade = (n: number, date: string, pnl: number, more = {}) => ({ n, date, pnl, position: null, exit_kind: "time", exit_reason: null, ...more }) as any;
const T = [trade(1, "2025-04-09", -310), trade(2, "2025-04-10", 45, { exit_kind: "target" }), trade(3, "2025-04-11", 0), trade(4, "2025-05-09", -20)];
const all = { show: "all", position: null, exit: null, rule: null, find: "", sort: { key: "date", dir: "up" } } as const;
const ns = (rows: { n: number }[]) => rows.map((r) => r.n);

test("a trade that made nothing is neither won nor lost", () => {
  assert.deepEqual(ns(chooseTrades(T, { ...all, show: "won" })), [2]);
  assert.deepEqual(ns(chooseTrades(T, { ...all, show: "lost" })), [1, 4]);
});

test("filters add up, and the worst trade comes first when asked", () => {
  assert.deepEqual(ns(chooseTrades(T, { ...all, sort: sortFrom("pnl", "date") })), [1, 4, 3, 2]);
  assert.deepEqual(ns(chooseTrades(T, { ...all, show: "lost", find: "apr 2025" })), [1]);
  assert.deepEqual(ns(chooseTrades(T, { ...all, exit: "target" })), [2]);
});

test("a date is found as it is typed", () => {
  for (const q of ["2025-04", "9 apr", "apr 2025", "Apr 9, 2025", "2025", " 9  APR 2025 "]) assert.ok(dateMatches("2025-04-09", q), q);
  for (const q of ["10 apr", "2024", "may"]) assert.ok(!dateMatches("2025-04-09", q), q);
});

test("an order survives the address, and a second click turns it round", () => {
  for (const s of ["-pnl", "pnl", "date"]) assert.equal(sortTo(sortFrom(s, "date")), s);
  assert.deepEqual(flip({ key: "date", dir: "up" }, "pnl", "down"), { key: "pnl", dir: "down" });
  assert.deepEqual(flip({ key: "pnl", dir: "down" }, "pnl", "down"), { key: "pnl", dir: "up" });
});

test("a day without the value comes last in both orders: it is not the smallest, it is not known", () => {
  const D: DayRow[] = [{ date: "2025-01-02", said: "hit", value: 1, moves: [-3] }, { date: "2025-01-03", said: "miss", value: null, moves: [null] }, { date: "2025-01-06", said: "unknown", value: -2, moves: [2] }];
  const order = (sort: string, show: "all" | "hit" | "miss" | "unknown" = "all") => chooseDays(D, { show, find: "", sort: sortFrom(sort, "date") }).map((r) => r.date.slice(-2));
  assert.deepEqual(order("value"), ["06", "02", "03"]);
  assert.deepEqual(order("-value"), ["02", "06", "03"]);
  assert.deepEqual(order("-s0"), ["02", "06", "03"]);     // by size: 3 before 2, whichever way they went
  assert.deepEqual(order("-m0"), ["06", "02", "03"]);
  assert.deepEqual(order("date", "miss"), ["03"]);
});

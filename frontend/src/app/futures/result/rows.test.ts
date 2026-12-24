import assert from "node:assert/strict";
import { test } from "node:test";
import { casesOf, chooseRows, chooseTrades, ended, enteredOn, onDay, outcomeOf, passedFirst, studyRows, wayOut } from "./rows";
import { sortFrom } from "../../result/desk";
import { partWord } from "../api";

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

test("which end of a first-minutes range was passed first: both in one bar is not neither", () => {
  assert.deepEqual([{ first: "high" }, { first: "low" }, { first: null }, {}].map(passedFirst), ["the high", "the low", "neither", "neither"]);
  assert.equal(passedFirst({ first: "same_bar", up_break_time: "2026-10-26T14:00:00Z", down_break_time: "2026-10-26T14:00:00Z" }), "not known, both in one bar");
});

test("a trade's times name their own date where that is not the heading's", () => {
  const t = (entry_ny: string, exit_ny: string, trade_date: string) => ({ entry_ny, exit_ny, trade_date }) as any;
  const day = t("2026-09-10 09:30", "2026-09-10 16:00", "2026-09-10"), night = t("2026-09-09 18:30", "2026-09-10 00:16", "2026-09-10"), held = t("2026-09-10 09:30", "2026-09-11 10:00", "2026-09-11");
  assert.deepEqual([onDay(day, day.entry_ny), onDay(day, day.exit_ny)], ["", ""]);
  assert.deepEqual([onDay(night, night.entry_ny), onDay(night, night.exit_ny)], [" on Wed 9 Sep", " on Thu 10 Sep"]);   // opened the evening before the day it is listed under
  assert.deepEqual([onDay(held, held.entry_ny), onDay(held, held.exit_ny)], [" on Thu 10 Sep", " on Fri 11 Sep"]);
});

test("an entry of a study made on the evening before its trading day names that evening", () => {
  assert.equal(enteredOn("2026-12-06T23:30:00Z", "2026-12-07"), "18:30 on Sun 6 Dec");   // 18:30 in New York, on a Mac set to Pacific time
  assert.equal(enteredOn("2026-07-06T22:05:00Z", "2026-07-07"), "18:05 on Mon 6 Jul");   // summer time
  assert.equal(enteredOn("2026-12-07T14:30:00Z", "2026-12-07"), null);
  assert.equal(enteredOn("2026-12-07T05:10:00Z", "2026-12-07"), null);                    // ten past midnight, the day itself
  assert.equal(enteredOn(null, "2026-12-07"), null);
});

test("a trade closed in parts says each part, never an average as a price", () => {
  const part = (reason: string, price: number, ny: string, contracts = 1) => ({ reason, price, contracts, ny, time: "" });
  const t = { trade_date: "2026-09-10", entry_ny: "2026-09-10 09:30", exit_ny: "2026-09-10 09:43", parts: [part("target", 25216.75, "2026-09-10 09:34"), part("stop", 25267, "2026-09-10 09:43")] } as any;
  assert.equal(ended(t, false), "1 contract was closed at a target, 25,216.75, in the bar that ended at 09:34. The last was closed at the stop, 25,267.00, in the bar that ended at 09:43.");
  const three = { ...t, parts: [part("target", 25216.75, "2026-09-10 09:34", 2), part("flat_at", 25200, "2026-09-10 16:00", 3)] };
  assert.equal(ended(three, false), "2 contracts were closed at a target, 25,216.75, in the bar that ended at 09:34. The last 3 were closed at the set time, 25,200.00, at 16:00.");
  assert.equal(ended({ ...t, parts: [], exit_reason: "stop" }, false), "The stop was reached in the bar that ended at 09:43.");
  assert.equal(ended({ ...t, parts: undefined, exit_reason: "flat_at", exit_ny: "2026-09-10 16:00" }, false), "Closed at the set time at 16:00.");
});

test("a contract change that was only found by the size of a gap is called possible", () => {
  assert.equal(wayOut("roll_flat", false), "Contract change");
  assert.equal(wayOut("roll_flat", true), "Possible contract change");
  assert.equal(wayOut("stop", true), "Stop");
});

test("a part of the day is told by its name, or by its two times and their city", () => {
  assert.deepEqual(["asia", "ny_morning", "10:00 America/New_York to 11:00 America/New_York", "15:00 Asia/Tokyo to 16:00 Asia/Tokyo", "08:00 Europe/London to 09:30 America/New_York", "all"].map(partWord),
    ["Asia", "New York morning", "10:00 to 11:00", "15:00 to 16:00 Tokyo", "08:00 London to 09:30 New York", "all"]);
});

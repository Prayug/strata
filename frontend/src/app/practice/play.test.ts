import assert from "node:assert/strict";
import { test } from "node:test";
import type { Bar, Decided, Side } from "./api";
import { after, apart, clockAt, endOf, keyOf, openWorth, outcomeAt, plannedLines, upTo, windowOf } from "./play";

const bar = (m: number): Bar => [m, 100 + m, 101 + m, 99 + m, 100 + m, 5];
const DAY = [-3, -2, -1, 0, 1, 3, 4, 5, 6].map(bar);       // the minute 2 had no trade
const long = (minute: number): Side => ({ side: "long", entry: { minute: 0, price: 100 }, decisive: { minute, what: "target" } }) as unknown as Side;

test("only the bars up to the step are ever handed to the chart", () => {
  assert.equal(after(DAY), 6);
  assert.deepEqual(upTo(DAY, 0).map((b) => b[0]), [-3, -2, -1]);
  assert.deepEqual(upTo(DAY, 3).map((b) => b[0]), [-3, -2, -1, 0, 1, 3]);
  assert.deepEqual(upTo(DAY, 99).length, DAY.length);
  assert.deepEqual(upTo(DAY, -5).map((b) => b[0]), [-3, -2, -1]);
});

test("the end of a trade is counted in bars that are there, not in minutes", () => {
  assert.equal(endOf(DAY, long(0)), 1);
  assert.equal(endOf(DAY, long(3)), 3);                      // 0, 1 and 3: minute 2 has no bar
  assert.equal(endOf(DAY, null), null);
  assert.equal(outcomeAt({ bars: DAY, trade: null, minutes_to_flat: 5 } as unknown as Decided), 4);   // a skipped day is told at its flat time: 0, 1, 3, 4
});

test("an open trade is worth its distance from the fill, before costs", () => {
  assert.deepEqual(openWorth(long(9), 102.5, 20, 2), { points: 2.5, dollars: 100 });
  assert.deepEqual(openWorth({ ...long(9), side: "short" } as Side, 102.5, 20, 1), { points: -2.5, dollars: -50 });
});

test("the session's clock runs past midnight, forward and back", () => {
  assert.equal(clockAt("09:35", -90), "08:05");
  assert.equal(clockAt("23:50", 15), "00:05");
  assert.equal(clockAt("00:05", -10), "23:55");
});

test("the lines of a side: known before the fill, so only about", () => {
  assert.deepEqual(plannedLines("short", 25766.25, 20, 40).map((l) => [l.price, l.tone]), [[25726.25, "gain"], [25786.25, "loss"]]);
  assert.deepEqual(plannedLines("skip", 100, 20, 40), []);
  assert.deepEqual(plannedLines(null, 100, 20, 40), []);
});

test("the room on the right does not depend on what is still to come", () => {
  assert.deepEqual(windowOf(90, 0), windowOf(90, 0));
  const { from, to } = windowOf(90, 0);
  assert.equal(from, -0.5);
  assert.ok(to > 90 + 13);
});

test("names of lines that lie close do not cover each other", () => {
  const t = (y: number) => ({ y, under: false });
  assert.deepEqual(apart([t(100), t(140), t(60)]), [{ y: 60, under: false }, { y: 100, under: false }, { y: 140, under: true }]);
  assert.deepEqual(apart([t(100), t(105), t(110)]), [{ y: 100, under: false }, { y: 110, under: true }]);   // the one between has no room
  assert.deepEqual(apart([t(7)]), [t(7)]);
});

test("keys: nothing while text is written, with a command key, or for a key held down", () => {
  const press = (key: string, o: object = {}) => keyOf({ key, repeat: false, metaKey: false, ctrlKey: false, altKey: false, target: null, ...o });
  const on = (tagName: string, checked?: string) => ({ target: { tagName, isContentEditable: false, getAttribute: () => checked ?? null } as unknown as EventTarget });
  assert.deepEqual(["l", "S", "x", "Enter", " ", "ArrowRight", "j", "n", "q"].map((k) => press(k)), ["long", "short", "skip", "commit", "play", "one", "jump", "next", null]);
  for (const tag of ["INPUT", "TEXTAREA", "SELECT"]) assert.equal(press("l", on(tag)), null);
  for (const m of ["metaKey", "ctrlKey", "altKey"]) assert.equal(press("s", { [m]: true }), null);
  assert.equal(press("Enter", { repeat: true }), null);     // one long press commits one round, not the next one too
  assert.equal(press("ArrowRight", { repeat: true }), "one");
  assert.equal(press("Enter", on("BUTTON", "false")), null); // Enter on the other side chooses it
  assert.equal(press("Enter", on("BUTTON", "true")), "commit");
  assert.equal(press(" ", on("BUTTON", "true")), null);
  assert.equal(press("l", on("BUTTON")), "long");
});

import assert from "node:assert/strict";
import { test } from "node:test";
import { axisLabel, grid, join, placeLabels, placeOf, slots, type Bar } from "./day";

const at = (h: number, m: number, day = 9) => Date.UTC(2026, 9, day, h, m) / 1000;
const bar = (t: number, o: number, h: number, l: number, c: number, v = 1): Bar => [t, o, h, l, c, v];

test("five one-minute bars make one candle: first open, highest high, lowest low, last close, summed volume", () => {
  const five = [bar(at(9, 30), 10, 12, 9, 11), bar(at(9, 31), 11, 15, 11, 14, 2), bar(at(9, 32), 14, 14, 7, 8, 3), bar(at(9, 34), 8, 9, 8, 9, 4), bar(at(9, 35), 20, 21, 19, 20, 5)];
  assert.deepEqual(join(five, 5), [[at(9, 30), 10, 15, 7, 9, 10], [at(9, 35), 20, 21, 19, 20, 5]]);
  assert.deepEqual(join([five[4], five[0]], 5).map((b) => b[0]), [at(9, 30), at(9, 35)]);   // whatever order they come in
  assert.equal(five[0][2], 12);                                                              // the bars given are not changed
});

test("a minute without a trade keeps an empty place, and a night is not drawn", () => {
  const a = [bar(at(9, 30), 1, 1, 1, 1), bar(at(9, 33), 1, 1, 1, 1), bar(at(9, 30, 10), 1, 1, 1, 1)], t = grid([a], 1);
  assert.deepEqual(t, [at(9, 30), at(9, 31), at(9, 32), at(9, 33), at(9, 30, 10)]);
  assert.deepEqual(slots(a, t).map((s) => s.bar !== null), [true, false, false, true, true]);
});

test("two series share one grid", () => assert.deepEqual(grid([[bar(at(9, 30), 1, 1, 1, 1)], [bar(at(9, 32), 1, 1, 1, 1)]], 1), [at(9, 30), at(9, 31), at(9, 32)]));

test("a moment stands at the step it falls into", () => {
  const t = [at(9, 30), at(9, 35), at(9, 40)];
  assert.equal(placeOf(t, at(9, 34)), 0);
  assert.equal(placeOf(t, at(9, 35)), 1);
  assert.equal(placeOf(t, at(9, 0)), 0);
  assert.equal(placeOf(t, at(16, 0)), 2);
});

test("labels never cover each other and stay inside the plot", () => {
  const got = placeLabels([{ x: 10, text: "Entry" }, { x: 30, text: "Exit at the target" }, { x: 395, text: "Close" }], 400);
  const spans = got.map((p) => { const w = p.text.length * 6.4 + 10; return { row: p.row, from: p.side === "right" ? p.x : p.x - w, to: p.side === "right" ? p.x + w : p.x }; });
  for (const s of spans) assert.ok(s.from >= 0 && s.to <= 400);
  for (let i = 0; i < spans.length; i++) for (let j = 0; j < i; j++) assert.ok(spans[i].row !== spans[j].row || spans[i].to <= spans[j].from || spans[i].from >= spans[j].to);
});

test("under the chart: the clock, and a date where another day begins", () => {
  assert.equal(axisLabel(at(9, 30), at(9, 30), true, false), "");
  assert.equal(axisLabel(at(10, 5), at(9, 30), false, false), "10:05");
  assert.equal(axisLabel(at(9, 30, 10), at(9, 30), true, false), "10 Oct");
  assert.equal(axisLabel(at(15, 50), at(9, 30), false, false, at(15, 50)), "", "it would be cut by the right edge");
  assert.equal(axisLabel(at(15, 45), at(9, 30), false, false, at(15, 50)), "15:45");
});

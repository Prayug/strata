import assert from "node:assert/strict";
import { test } from "node:test";
import { scaleFor } from "./Odds";

test("a scale holds every value, is at least ten points wide, and never leaves 0 to 100", () => {
  for (const v of [[50.9, 54], [49.8], [0, 1.2], [98.9, 100], [12, 88], [33.3, 41, 29.5]]) {
    const { from, to, ticks } = scaleFor(v);
    assert.ok(from <= Math.min(...v) && to >= Math.max(...v), `${v}: ${from} to ${to}`);
    assert.ok(to - from >= 10 - 1e-9 || from === 0 || to === 100);
    assert.ok(from >= 0 && to <= 100);
    assert.ok(ticks.length >= 2 && ticks.length <= 6 && ticks[0] === from && Math.abs(ticks[ticks.length - 1] - to) < 1e-9);
  }
});

test("half is on the scale when the values are near it, so that a small difference is seen for what it is", () => {
  const near = scaleFor([57, 68]), far = scaleFor([82, 85]);
  assert.ok(near.from <= 50 && near.to >= 68);
  assert.ok(far.from > 50);
});

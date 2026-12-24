import assert from "node:assert/strict";
import { test } from "node:test";
import { apart } from "./apart";

const RULE = "SPY: Same-day ATM call after a green 5-minute candle, put after a red one, ";

test("names that begin alike show where they differ", () => {
  assert.deepEqual(apart([`${RULE}09:35 to 15:08`, `${RULE}09:35 to 15:07`, "NQ: Buy at 09:30, +40 points / −20 points, flat by 16:00"]),
    ["SPY: Same-day ATM call after … 09:35 to 15:08", "SPY: Same-day ATM call after … 09:35 to 15:07", "NQ: Buy at 09:30, +40 points / −20 points, flat by 16:00"]);
  // one that goes on where the other ends, and two that differ in what follows
  assert.deepEqual(apart([`${RULE}09:35 to 15:30`, `${RULE}09:35 to 15:30, commission $0.83`, `${RULE}09:35 to 15:30, commission $0.81`]),
    ["SPY: Same-day ATM call after … 09:35 to 15:30", "SPY: Same-day ATM call … commission $0.83", "SPY: Same-day ATM call … commission $0.81"]);
});

test("a name that is short, alone, or the very same as another is left as it is", () => {
  for (const names of [["SPY: next day up", "SPY: next day down"], [`${RULE}09:35 to 15:08`], [`${RULE}09:35 to 15:08`, `${RULE}09:35 to 15:08`]]) assert.deepEqual(apart(names), names);
});

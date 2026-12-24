import test from "node:test";
import assert from "node:assert/strict";
import { runs, shownFile } from "./shown";

test("rows that follow each other are written as a run, in order and once", () => {
  assert.equal(runs([9, 3, 5, 4, 4]), "3-5,9");
  assert.equal(runs([1, 2]), "1-2");
  assert.equal(runs([7]), "7");
  assert.equal(runs([]), "");
});

test("a file of the rows shown is offered only when they are some of all", () => {
  assert.equal(shownFile("ab12", "trades", [3, 4, 9], 474), "/api/lib/results/ab12/trades.csv?only=3-4,9");
  assert.equal(shownFile("ab12", "sessions", ["2025-04-09", "2025-04-10"], 978, { group: "Green candle, close higher" }),
    "/api/lib/results/ab12/sessions.csv?group=Green%20candle%2C%20close%20higher&only=2025-04-09,2025-04-10");
  assert.equal(shownFile("ab12", "trades", [1, 2, 3], 3), null);
  assert.equal(shownFile("ab12", "trades", [], 3), null);
  assert.equal(shownFile("ab12", "sessions", Array.from({ length: 5001 }, (_, i) => i + 1), 9000), null);
});

import assert from "node:assert/strict";
import { test } from "node:test";
import { AGE, levelOf, LEVELS, staleBecause, staleLine, staleNotice } from "./stale";

test("every level the server sends has words of its own in each place", () => {
  for (const words of [staleLine, staleNotice, staleBecause]) {
    const said = LEVELS.map((level) => words({ level, reasons: [] }));
    assert.equal(new Set(said).size, LEVELS.length);
    assert.ok(!said.includes(words({ reasons: [] })), "a known level never reads like an unknown one");
  }
  for (const level of LEVELS) assert.ok(AGE[level]);
});

test("a result with nothing against it has no level, and an answer without one is not called current", () => {
  assert.equal(levelOf(null), null);
  assert.equal(levelOf(undefined), null);
  assert.equal(levelOf({ level: "data" }), "data");
  assert.equal(levelOf({ reasons: ["something"] }), "unknown");
  assert.equal(levelOf({ level: "bars" }), "unknown");
});

test("only a correction and other prices are said to change a figure", () => {
  const change = LEVELS.filter((level) => /^May change/.test(staleLine({ level })));
  assert.deepEqual(change, ["affected", "data"]);
});

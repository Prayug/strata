import assert from "node:assert/strict";
import { test } from "node:test";
import { against, AGE, levelOf, LEVELS, staleBecause, staleLine, staleNotice, undecided } from "./stale";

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

const ENGINE = "It was calculated by engine 7.2.4; the current engine is 7.3.0.";

test("a correction that may not reach the result is not said to apply to it", () => {
  const may = { level: "affected", reasons: [ENGINE, "May be affected: near the price every whole dollar now counts as listed."] };
  const is = { level: "affected", reasons: [ENGINE, "Its likely range came from a rule that was too narrow"] };
  const both = { level: "affected", reasons: [...may.reasons, is.reasons[1]] };
  assert.deepEqual([may, is, both, { level: "affected", reasons: [ENGINE] }, { level: "older", reasons: may.reasons }].map(undecided), [true, false, false, false, false]);
  for (const words of [staleLine, staleNotice, staleBecause]) {
    assert.match(words(may), /may apply to it/);
    assert.doesNotMatch(words(both), /may apply/);
  }
});

test("the reasons are given without the line about versions, each as a sentence", () => {
  assert.deepEqual(against({ level: "affected", reasons: [ENGINE, "May be affected: near the price", " ", 7, "Two days were added."] }), ["Near the price.", "Two days were added."]);
  assert.deepEqual(against(null), []);
  assert.deepEqual(against({ level: "older", reasons: [ENGINE] }), []);
});

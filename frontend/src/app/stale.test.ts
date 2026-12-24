import assert from "node:assert/strict";
import { test } from "node:test";
import { against, AGE, bySource, levelOf, LEVELS, staleBecause, staleLine, staleNotice, undecided, untold } from "./stale";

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

test("of an answer that did not keep which prices it used, nothing says that its figures stand", () => {
  const older = { level: "older", untold: true, reasons: ["It was calculated by engine 7.2.4; the current engine is 7.3.0", "Strata 13 did not keep which prices it used, so whether they were corrected since cannot be told."] };
  assert.ok(untold(older) && !untold({ level: "older" }) && !untold(null));
  assert.equal(staleNotice(older), "It was made with an earlier version of the calculation.");
  assert.deepEqual(against(older), ["Strata 13 did not keep which prices it used, so whether they were corrected since cannot be told."]);
  assert.equal(staleNotice({ ...older, level: "report" }), "It was made with an earlier version of the calculation, and a new run says more about some of its trades.");
  for (const level of ["older", "report"]) {
    for (const said of [staleNotice({ ...older, level }), staleLine({ ...older, level }), staleBecause({ ...older, level })]) assert.doesNotMatch(said, /stands?\b|no known mistake/i);
    assert.match(staleLine({ ...older, level }), /^May change/);
  }
});

test("what is set otherwise for an instrument is not called a change of the stored prices", () => {
  const set = "The ES contract is set otherwise now than when this was calculated: a point is worth $25.00, not $50.00.", prices = "4 sessions were stored after its last one.";
  for (const words of [staleLine, staleNotice, staleBecause]) {
    assert.match(words({ level: "data", reasons: [set] }), /what is set for its instrument has changed since/i);
    for (const reasons of [[prices], [set, prices], []]) assert.match(words({ level: "data", reasons }), /stored prices have grown or changed since/);
  }
});

test("a result that is out of date only by another's days is told apart: run again it would say the same", () => {
  const days = "Its days come from result 0123456789ab, which is out of date. Run that one again, then ask this question on the days of the new result: this one, run again, would keep the old days.";
  assert.equal(bySource({ level: "affected", reasons: [days] }), true);
  assert.equal(staleNotice({ level: "data", reasons: [days] }), "The result its days come from is out of date.");
  for (const reasons of [[], [ENGINE], [days, "4 sessions were stored after its last one."]]) assert.equal(bySource({ level: "data", reasons }), false);
});

test("the reasons are given without the line about versions, each as a sentence", () => {
  assert.deepEqual(against({ level: "affected", reasons: [ENGINE, "May be affected: near the price", " ", 7, "Two days were added."] }), ["Near the price.", "Two days were added."]);
  assert.deepEqual(against(null), []);
  assert.deepEqual(against({ level: "older", reasons: [ENGINE] }), []);
});

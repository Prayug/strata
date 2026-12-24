import assert from "node:assert/strict";
import { test } from "node:test";
import { dayTyped, noNumber, readNumber, typedNumber, wholeNumber } from "./typed";

test("a number is read with or without its dollar sign and its thousands", () => {
  for (const [t, v] of [["50,000", 50000], ["$1,250.50", 1250.5], ["1 000", 1000], ["-$3", -3], [" 0.70 ", 0.7], [".5", 0.5], ["1,234,567.8", 1234567.8], ["12", 12], ["3.", 3]] as [string, number][]) assert.equal(typedNumber(t), v, t);
});

test("a decimal comma is refused with a sentence and never read as ten times the number", () => {
  for (const t of ["0,70", "1,5", "0,700", "12,34", "1,2345", "1,50,000", "", "abc", "1e3", "0x10", "Infinity", "1.100,50"]) assert.equal(typedNumber(t), null, t);
  assert.equal(noNumber("0,70"), "0,70 has a comma where a point belongs. Write 0.70.");
  assert.equal(noNumber("abc"), "abc is not a number.");
  assert.deepEqual(readNumber("1,5"), { ok: false, why: "1,5 has a comma where a point belongs. Write 1.5." });
});

test("bounds are said in words", () => {
  assert.deepEqual(wholeNumber("2.5"), { ok: false, why: "it must be a whole number, not 2.5." });
  assert.deepEqual(wholeNumber("0", 1), { ok: false, why: "it must be at least 1." });
  assert.deepEqual(readNumber("0", { above: 0 }), { ok: false, why: "it must be above 0." });
  assert.deepEqual(readNumber("2,000", { max: 1000 }), { ok: false, why: "it can be at most 1,000." });
  assert.deepEqual(readNumber("1,000"), { ok: true, value: 1000 });
});

test("a date that is being typed is no day until its year is written out", () => {
  // what a date field holds while "01012025" is typed: nothing (half written), then the years 2, 20, 202 and 2025
  assert.deepEqual([["", true], ["0002-01-01", false], ["0020-01-01", false], ["0202-01-01", false], ["2025-01-01", false]].map(([t, half]) => dayTyped(t as string, half as boolean)), [false, false, false, false, true]);
  assert.equal(dayTyped("", false), true);      // emptied: that is an answer
  assert.deepEqual(["3272-03-22", "12025-01-03", "1899-12-31", "1993-01-29"].map((t) => dayTyped(t, false)), [false, false, false, true]);      // digits that went on into the year
});

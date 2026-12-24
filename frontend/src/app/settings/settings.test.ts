import assert from "node:assert/strict";
import { test } from "node:test";
import { readNumber } from "@/lib/typed";
import { spentWords } from "./Models";

test("a limit is whole cents as typed, or it is not read at all", () => {
  assert.deepEqual(readNumber("$4.50", { min: 0, cents: true }), { ok: true, value: 4.5 });
  assert.deepEqual(readNumber("1.15", { min: 0, cents: true }), { ok: true, value: 1.15 });
  for (const bad of ["", "4,50", "1e3", "4.505", "-1", "five"]) assert.equal(readNumber(bad, { min: 0, cents: true }).ok, false, bad);
});

test("what was spent is said with its limit, and an amount that cannot be read is no zero", () => {
  assert.match(spentWords({ usd: 1.2, days: 30, limit: 5 }).text, /^About \$1\.20 of \$5\.00 used in the last 30 days/);
  assert.match(spentWords({ usd: 4.999, days: 30, limit: 5 }).text, /^Just under \$5\.00 of \$5\.00/);
  assert.deepEqual([spentWords({ usd: 5, days: 30, limit: 5 }).warn, spentWords({ usd: null, days: 30, limit: 5 }).warn, spentWords({ usd: null, days: 30, limit: 0 }).warn], [true, true, false]);
  assert.match(spentWords({ usd: null, days: 30, limit: 5 }).text, /could not be read, so hosted models are not called/);
});

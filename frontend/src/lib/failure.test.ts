import assert from "node:assert/strict";
import { test } from "node:test";
import { plainFailure } from "./failure";

test("a failed run says why, without the places in the code", () => {
  assert.equal(plainFailure('DataUnavailable: No historical option quotes are stored for SPY. Only trade prints are stored (import/SPY/options/trade/1m/v1); they are not substituted.\nTraceback (most recent call last):\n  File "/x/jobs.py", line 56, in _worker\n    summary = execute()\n'),
    "No historical option quotes are stored for SPY. Only trade prints are stored; they are not substituted.");
  assert.equal(plainFailure("ValueError: the file has no rows"), "the file has no rows");
  assert.equal(plainFailure("strata.data.rows.TwoReadings: which way round?"), "which way round?");
  assert.equal(plainFailure("The disk is full."), "The disk is full.");
  assert.equal(plainFailure("Prices: none"), "Prices: none");
  for (const none of ["", null, "Traceback (most recent call last):\n  File"]) assert.equal(plainFailure(none), "It stopped for a reason that was not recorded in words.");
});

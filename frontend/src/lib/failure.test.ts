import assert from "node:assert/strict";
import { test } from "node:test";
import { failureSentence, plainFailure } from "./failure";

test("a failed run says why, without the places in the code", () => {
  assert.equal(plainFailure('DataUnavailable: No historical option quotes are stored for SPY. Only trade prints are stored (import/SPY/options/trade/1m/v1); they are not substituted.\nTraceback (most recent call last):\n  File "/x/jobs.py", line 56, in _worker\n    summary = execute()\n'),
    "No historical option quotes are stored for SPY. Only trade prints are stored; they are not substituted.");
  assert.equal(plainFailure("ValueError: the file has no rows"), "the file has no rows");
  assert.equal(plainFailure("strata.data.rows.TwoReadings: which way round?"), "which way round?");
  assert.equal(plainFailure("_NoSymbol: prices.csv does not say whose prices it holds: write the symbol"), "prices.csv does not say whose prices it holds: write the symbol");
  for (const name of ["OSError", "KeyError", "UnsafeArchive", "TimeoutError", "DataUnavailable", "Exception"]) assert.equal(plainFailure(`${name}: it stopped`), "it stopped", name);
  assert.equal(plainFailure("SPY: no prices are stored"), "SPY: no prices are stored");
  assert.equal(plainFailure("The disk is full."), "The disk is full.");
  assert.equal(plainFailure("Prices: none"), "Prices: none");
  for (const none of ["", null, "Traceback (most recent call last):\n  File"]) assert.equal(plainFailure(none), "It stopped for a reason that was not recorded in words.");
});

test("after a full stop the reason is a sentence of its own", () => {
  assert.equal(failureSentence("ValueError: the file has no rows"), "The file has no rows.");
  assert.equal(failureSentence("interrupted: server restarted while the job was running"), "Strata was restarted while it was being calculated.");
  assert.equal(failureSentence("Unreachable: data.example.com could not be reached, tried 4 times (timed out)"), "Data.example.com could not be reached, tried 4 times (timed out).");
  assert.equal(failureSentence("DataUnavailable: No option prices of SPY are stored. Import a file first."), "No option prices of SPY are stored. Import a file first.");
  assert.equal(failureSentence(null), "It stopped for a reason that was not recorded in words.");
});

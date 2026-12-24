import assert from "node:assert/strict";
import { test } from "node:test";
import { doneWords } from "./done";

test("a finished import says what is stored and every row that is not", () => {
  assert.deepEqual(doneWords({ kind: "import", status: "done", summary: { symbol: "SPY", input_rows: 1000, rows: 960, rejected: 30, outside_session: 10, sessions: 3, sessions_without_daily_bar: ["2024-01-04"],
    note: "10 rows were outside the regular session (before 09:30, at or after the close, or on a day the market was closed) and left out." } }), [
    "Stored 960 rows of 1,000 for SPY, 3 days.", "30 rows could not be right and were left out.",
    "10 rows were outside the regular session (before 09:30, at or after the close, or on a day the market was closed) and left out.", "1 day was not covered from open to close, so it has no daily price."]);
  assert.deepEqual(doneWords({ kind: "import", status: "done", summary: { symbol: "SPY", input_rows: 5, rows: 0, rejected: 5 } }), ["Nothing in the file could be stored.", "5 rows could not be right and were left out."]);
});

test("a file read by reason says each reason, and a reading that stored nothing says so", () => {
  assert.deepEqual(doneWords({ kind: "import", status: "done", summary: { symbol: "SPY", input_rows: 1000, rows: 960, rejected: 30, outside_session: 10, sessions: 3, left_out: { "a price is zero or below": 30, "it is outside the regular session (before 09:30, or at or after the close)": 10 }, note: "10 rows were …" } }), [
    "Stored 960 rows of 1,000 for SPY, 3 days.", "40 of the 1,000 rows are left out: a price is zero or below (30); it is outside the regular session (before 09:30, or at or after the close) (10)."]);
  assert.deepEqual(doneWords({ kind: "bulk_import", status: "done", summary: { dry: true, rows_written: 5 } }), ["5 rows were read. Nothing was stored."]);
  assert.deepEqual(doneWords({ kind: "import", status: "error", message: "ValueError: the file is empty" }), ["It did not finish. The file is empty."]);
});

test("an archive names its symbols, its dates, what was left out and why, and the files that were skipped", () => {
  assert.deepEqual(doneWords({ kind: "bulk_import", status: "done", summary: { rows_in: 10, rows_written: 8, symbols: ["SPY", "QQQ"], rejected: { "duplicate bars": 1, "bars with high below low or a non-positive close": 0 },
    ranges: { "SPY daily bars": ["2024-01-02", "2024-01-31"], "QQQ daily bars": ["2023-12-01", "2024-01-05"], "IWM daily bars": null }, skipped: [{ file: "notes.csv", reason: "layout not recognised" }], partial_sessions: { "2024-01-05": {} } } }), [
    "Stored 8 rows for SPY and QQQ, 1 Dec 2023 to 31 Jan 2024.", "1 row was left out: duplicate bars.", "1 day does not cover the whole session and is marked as partial.", "notes.csv was skipped: layout not recognised."]);
});

test("a download that lacks a part says so, and a failed or stopped job never says it has finished", () => {
  assert.deepEqual(doneWords({ kind: "quickstart", status: "done", summary: { steps: [{ source: "cboe", symbols: { VIX: { daily_bars: 9000 } } }, { source: "yahoo", symbols: { SPY: { "60m": 5000, "5m": "unavailable: HTTP 429" }, QQQ: { "60m": 5000 } } }] } }),
    ["It has finished.", "Not available from the source just now: SPY 5m."]);
  assert.deepEqual(doneWords({ kind: "quickstart", status: "done", summary: null }), ["It has finished."]);
  assert.deepEqual(doneWords({ kind: "import", status: "error", message: "missing required columns ['bid']" }), ["It did not finish. Missing required columns ['bid']."]);
  assert.deepEqual(doneWords({ kind: "bulk_import", status: "cancelled" }), ["It was stopped. What had been stored by then is kept."]);
});

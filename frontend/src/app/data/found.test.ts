import assert from "node:assert/strict";
import { test } from "node:test";
import { askWords, closedWords, foundInFile, foundInFolder, foundTitle, foundWords, plainly, storeWords } from "./found";

const daily = { kind: "underlying_daily", symbol: "SPY", input_rows: 261, rows: 250, sessions: 250, first: "2025-01-02", last: "2025-12-31", left_out: { "the market was closed on that day": 10, "no date is given": 1 }, notes: [], stored_before: null };

test("a file that was read says its first and last day, its rows, and the rows left out by reason", () => {
  const f = foundInFile(daily);
  assert.equal(foundTitle(f), "250 days of daily prices of SPY, 2 Jan 2025 to 31 Dec 2025");
  assert.deepEqual(foundWords(f), ["11 of the 261 rows are left out: the market was closed on that day (10); no date is given (1). Nothing is repaired."]);
  assert.deepEqual(foundWords(foundInFile({ ...daily, rows: 260, left_out: { "no date is given": 1 } })), ["1 of the 261 rows is left out: no date is given. Nothing is repaired."]);
  assert.deepEqual(foundWords(foundInFile({ ...daily, left_out: {} })), ["No row is left out."]);
  assert.equal(foundTitle(foundInFile({ ...daily, rows: 0, first: null, last: null })), "No row here can be stored");
  assert.equal(foundTitle(foundInFile({ ...daily, kind: "events", symbol: "SPY", rows: 1, first: "2026-01-28", last: "2026-01-28" })), "1 event, 28 Jan 2026");
});

test("what storing does to an earlier import is said", () => {
  const f = foundInFile({ ...daily, stored_before: { days: 7, same_days: 5, first: "2026-01-05", last: "2026-12-01", closed: 4 } });
  assert.equal(storeWords(f)[2], "An earlier import stored 7 days, 5 Jan 2026 to 1 Dec 2026. 5 of them are in this file too, and the file's prices take their place.");
  assert.equal(closedWords(4, 7), "4 of them lie on days the market was closed: day and month were probably exchanged when they were imported.");
  assert.equal(storeWords(foundInFile(daily)).length, 2);
});

test("a folder says the same, and which files it does not read", () => {
  const f = foundInFolder({ symbols: ["SPY"], rows_in: 2732, rows_written: 2730, days: 7, first: "2026-01-05", last: "2026-01-21", rejected: { "a price is zero or below": 2 }, notes: ["Its dates were read month first."], skipped: [{ file: "empty.csv", reason: "the file is empty" }] });
  assert.equal(foundTitle(f), "2,730 rows of SPY, 7 days, 5 Jan 2026 to 21 Jan 2026");
  assert.deepEqual(foundWords(f), ["Its dates were read month first.", "2 of the 2,732 rows are left out: a price is zero or below. Nothing is repaired.", "empty.csv is not read: the file is empty."]);
});

test("dates with two readings are asked about, with both readings", () => {
  const a = askWords({ example: "01/05/2026", readings: { mdy: { example: "5 January 2026", first: "2026-01-05", last: "2026-01-05" }, dmy: { example: "1 May 2026", first: "2026-05-01", last: "2026-05-01" } } });
  assert.equal(a.question, "The dates can be read two ways, and nothing in the file tells which: 01/05/2026 is 5 January 2026 or 1 May 2026.");
  assert.deepEqual(a.ways[1], ["dmy", "The day comes first: 1 May 2026"]);
  assert.equal(plainly("ValueError: no row could be stored"), "no row could be stored");
});

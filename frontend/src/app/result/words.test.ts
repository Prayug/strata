import assert from "node:assert/strict";
import { test } from "node:test";
import type { ResultView } from "@/pages/v12/api";
import { basis, restsOn } from "./words";

const study = (x: Record<string, unknown>) => ({ kind: "study", plan: {}, study: { sessions: { in_period: 8521, first: "1993-01-29", last: "2026-12-04", with_minute_bars: 2747 }, conditions: [], selected: 8521, not_evaluable: 0, measures: [], ...x } }) as unknown as ResultView;
const CANDLE = { conditions: [{ text: "the price at 09:35 differs from the open", true: 2739, false: 8, unknown: 5774 }], selected: 2739, not_evaluable: 5774 };
const SINCE = { since: "2016-01-04", days: 2747, selected: 2739, unjudged: 0 };

test("a study that needs prices by the minute is headed with the days it could count, not with every day that has a daily price", () => {
  assert.deepEqual(basis(study({ ...CANDLE, by_minute: SINCE })), ["4 Jan 2016 to 4 Dec 2026, 2,747 trading days with prices by the minute"]);
  assert.ok(restsOn(study({ ...CANDLE, not_stored: 1 }), null, false).includes("No price is stored for 1 exchange day in between; the day before it is followed by the next one stored."));
  assert.ok(restsOn(study({ ...CANDLE, not_stored: 5 }), null, false).includes("No price is stored for 5 exchange days in between; the day before one is followed by the next one stored."));
  assert.deepEqual(restsOn(study({ ...CANDLE, by_minute: SINCE }), { no_outcome: 0, not_yet: 0 }, true), [
    "Counts 2,739 of the 2,747 trading days with prices by the minute: those on which the price at 09:35 differs from the open.",
    "Prices by the minute are stored since 4 Jan 2016, so no day before that is counted.",
  ]);
});

test("groups are said to be filled from every day only where each could be judged on every day", () => {
  const groups = [{ label: "above 10:00 price", unjudged: 355 }, { label: "every day", unjudged: 0 }];
  assert.deepEqual(restsOn(study({ insight: { groups } }), null, true), ["Every one of the 8,521 trading days in the period was put in the groups it belongs to, but “above 10:00 price” could not be judged on 355 of them, for want of a price."]);
  assert.deepEqual(restsOn(study({ insight: { groups: groups.slice(1) } }), null, true), ["Every one of the 8,521 trading days in the period was put in the groups it belongs to."]);
});

test("a study on daily prices keeps its whole period", () => {
  assert.deepEqual(basis(study({})), ["29 Jan 1993 to 4 Dec 2026, 8,521 trading days"]);
  assert.deepEqual(restsOn(study({}), { no_outcome: 1, not_yet: 1 }, false), ["Counts every one of the 8,521 trading days in the period.", "On 1 day the outcome is not known yet."]);
});

test("a day without an outcome for good is told apart from one whose outcome is still to come", () => {
  const v = study({ by_minute: { ...SINCE, selected: 2747 } });
  assert.deepEqual(restsOn(v, { no_outcome: 24, not_yet: 1 }, false), [
    "Counts every one of the 2,747 trading days with prices by the minute.", "Prices by the minute are stored since 4 Jan 2016, so no day before that is counted.",
    "23 days have no outcome: a price it needs is missing, as after an early close.", "On 1 day the outcome is not known yet.",
  ]);
  assert.equal(restsOn(v, { no_outcome: 1 }, false).at(-1), "1 day has no outcome: a price it needs is missing, as after an early close.");
});

import assert from "node:assert/strict";
import { test } from "node:test";
import { knownLead, olderLead, type Known, type Older, type OlderRow } from "./api";

const row = (over: Partial<OlderRow>): OlderRow => ({ id: "a", href: "/r/a", title: "t", question: "", created: "2026-12-01T00:00:00+00:00", kind: "study", status: "confirmed", said: "", state: "open", level: "affected", ...over });
const older = (over: Partial<Older>): Older => ({ rows: [], saved: 0, can_change: 0, open: 0, seconds: 0, ...over });
const known = (over: Partial<Known>, n = 17): Known => ({ recorded: "2026-12-11", rows: Array.from({ length: n }, () => ({}) as never), same: 0, differs: 0, withheld: 0, open: 0, lacking: 0, ...over });

test("where the saved answers stand is said in counts that add up", () => {
  assert.equal(olderLead(older({})), "Nothing is saved yet, so there is nothing to check.");
  assert.equal(olderLead(older({ saved: 12 })), "All 12 saved answers are up to date: calculated by this version, on the prices stored now.");
  assert.equal(olderLead(older({ saved: 1 })), "The one saved answer is up to date: calculated by this version, on the prices stored now.");
  assert.equal(olderLead(older({ saved: 24, open: 23, can_change: 18 })),
    "18 of your 24 saved answers can change: a correction applies to them, or the stored prices have grown or changed since. Another 5 were made by an earlier version. No known mistake reaches them, and their prices are the ones stored now.");
  assert.equal(olderLead(older({ saved: 3, open: 1, can_change: 0 })), "1 of your 3 saved answers was made by an earlier version. No known mistake reaches it, and its prices are the ones stored now.");
});

test("an answer that did not keep its prices is not called safe, and one whose figures stand is not said to be free of every correction", () => {
  assert.equal(olderLead(older({ saved: 33, open: 29, can_change: 27, untold: 3, report: 1 })),
    "24 of your 33 saved answers can change: a correction applies to them, or the stored prices have grown or changed since. Another 3 may change: the version that made them did not keep which prices it used, so whether they were corrected since cannot be told. "
    + "Another 1 keeps its figures, and a new run says more about them. Another 1 was made by an earlier version. No known mistake reaches it, and its prices are the ones stored now.");
  assert.equal(olderLead(older({ saved: 4, open: 1, can_change: 1, untold: 1 })),
    "1 of your 4 saved answers may change: the version that made it did not keep which prices it used, so whether they were corrected since cannot be told.");
  assert.equal(olderLead(older({ saved: 4, open: 2, report: 2 })), "2 of your 4 saved answers keep their figures, and a new run says more about them.");
});

test("an answer out of date only by another's days is not promised a new one, and is not called up to date", () => {
  assert.equal(olderLead(older({ saved: 3, kept: 1 })), "1 is out of date and would say the same if run again as it stands: what helps is beside it.");
  assert.equal(olderLead(older({ saved: 9, open: 1, can_change: 1, kept: 2 })),
    "1 of your 9 saved answers can change: a correction applies to it, or the stored prices have grown or changed since. 2 more are out of date and would say the same if run again as they stand: what helps is beside them.");
});

test("after a check the differing ones are said first, and an answer that could not be compared is not called the same", () => {
  const done = (differs: boolean | null) => row({ state: "done", differs, now: row({}), words: "" });
  assert.equal(olderLead(older({ saved: 20, rows: [done(true), done(false), done(false)] })), "3 earlier answers were calculated again: 1 came out differently, 2 the same. Nothing else is out of date.");
  assert.equal(olderLead(older({ saved: 20, rows: [done(false)] })), "1 earlier answer was calculated again: none came out differently. Nothing else is out of date.");
  assert.equal(olderLead(older({ saved: 20, rows: [done(true), done(null)], open: 2, can_change: 2 })),
    "2 earlier answers were calculated again: 1 came out differently, 1 shows no figures to compare. 2 more of your 20 saved answers can change: a correction applies to them, or the stored prices have grown or changed since.");
});

test("an answer whose days are the same and whose likely range is another is not called the same", () => {
  const done = (differs: boolean | null, apart: string[] = []) => row({ state: "done", differs, apart, now: row({}), words: "w" });
  assert.equal(olderLead(older({ saved: 23, rows: [done(true, ["conclusion", "ranges"]), done(true, ["days"]), done(true, ["ranges"]), done(true, ["ranges"]), done(false)] })),
    "5 earlier answers were calculated again: 2 came out differently, 2 only with another likely range, 1 the same. Nothing else is out of date.");
  assert.equal(olderLead(older({ saved: 2, rows: [done(true, ["ranges"])] })), "1 earlier answer was calculated again: 1 only with another likely range. Nothing else is out of date.");
  assert.equal(olderLead(older({ saved: 2, rows: [done(null), done(null)] })), "2 earlier answers were calculated again: 2 show no figures to compare. Nothing else is out of date.");
  assert.equal(olderLead(older({ saved: 2, rows: [row({ state: "done", differs: null, words: null, now: row({}) })] })), "1 earlier answer was calculated again. Nothing else is out of date.", "not compared yet");
});

test("the questions with a known answer: what was asked, what can be, and what cannot", () => {
  assert.equal(knownLead(known({ lacking: 17 })), "None of the 17 can be asked here: the prices they were worked out from are not stored on this Mac.");
  assert.equal(knownLead(known({ open: 14, lacking: 3 })), "14 can be asked on the prices stored here. 3 need prices that are not stored here.");
  assert.equal(knownLead(known({ same: 17 })), "All 17 came out as they should.");
  assert.equal(knownLead(known({ same: 15, differs: 1, withheld: 1 })), "15 of 17 came out as they should; 2 did not.");
  assert.equal(knownLead(known({ same: 1, open: 15, lacking: 1 })), "The one asked so far came out as it should. 15 more can be asked on the prices stored here. 1 needs prices that are not stored here.");
});

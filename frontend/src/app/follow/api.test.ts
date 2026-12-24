import assert from "node:assert/strict";
import test from "node:test";
import { ahead, chanceWords, type Day, type Judge, type Offer } from "./api";

const days: Judge = { of: "days", after: 60, than: "other", above: null };
const day = (right: boolean, against: boolean | null = null): Day => ({ date: "2026-10-19", judged: true, right, against });

test("days ahead of the other rule: only the days on which one of the two was right move it", () => {
  assert.deepEqual(ahead([day(true, true), day(true, false), day(false, true), day(false, true), day(false, false)], days), [0, 1, 0, -1, -1]);
});

test("ahead of a level: above zero at the end is more than the level", () => {
  const level: Judge = { ...days, than: "level", above: 50 };
  assert.deepEqual(ahead([day(true), day(false), day(true)], level), [0.5, 0, 0.5]);
});

test("trades: dollars beyond what each has to make", () => {
  const t: Judge = { of: "trades", after: 40, than: "level", above: 5 };
  assert.deepEqual(ahead([{ date: "d", judged: true, pnl: 25 }, { date: "d", judged: true, pnl: -10 }], t), [20, 5]);
});

test("what so many days can show is said in words, with the warning where it is little", () => {
  const o = { can: true, judge: days, past: { of: "days", n: 978 }, chance: { as_before: 0.43, by_luck: 0.46 } } as unknown as Extract<Offer, { can: true }>;
  assert.equal(chanceWords(o), "If the days to come are like the 978 before, it holds up 43 times in 100. If neither rule is better, luck alone does that 46 times in 100. So 60 days can hardly tell the two apart.");
  const strong = { ...o, judge: { ...days, than: "level", above: 50 }, chance: { as_before: 0.998, by_luck: 0.01 } } as typeof o;
  assert.equal(chanceWords(strong), "If the days to come are like the 978 before, it holds up nearly always. If there is nothing in it, luck alone does that once in 100.");
});

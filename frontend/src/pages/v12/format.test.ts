import assert from "node:assert/strict";
import { test } from "node:test";
import { money as oldMoney } from "../../lib/format";
import { clock, date, dateRange, duration, fixedLikeServer, int, measureValue, money, moneyAxis, moneyAxisFor, moneySigned, moneyTrade, moneyWhole, num, pct, pctSigned, plural, points, price, timeNY, when, whenShort, moneyEach } from "./format";

test("money: the sign before the dollar, two decimals below 10,000, none above, never a negative zero", () => {
  assert.equal(money(-2351.9), "-$2,351.90");
  assert.equal(money(12480.4), "$12,480");
  assert.equal(money(-0.004), "$0.00");
  // 48.5 added up from its trades: one page once called the same loss $49 and $48
  assert.equal(moneyWhole(-48.50000000000001), "-$48");
  assert.equal(moneyWhole(-48.49999999999999), "-$48");
  assert.equal(moneyWhole(-48.51), "-$49");
  assert.equal(moneyTrade(-13974.925), "-$13,974.92");     // a tie goes to the even digit, as the server writes it
  assert.equal(moneySigned(310), "+$310.00");
  assert.equal(moneySigned(-42.5), "-$42.50");
  assert.equal(moneySigned(0), "$0.00");
  assert.equal(price(0.005), "$0.005");
});

test("what a point is worth keeps its cents only when there are any: MYM is $0.50 a point, never $1", () => {
  assert.deepEqual([20, 0.5, 1.25, 1000].map(moneyEach), ["$20", "$0.50", "$1.25", "$1,000"]);
});

test("what is not known is a dash and never 0", () => {
  for (const f of [money, moneyTrade, moneySigned, pct, pctSigned, points, int, num, duration, clock, price]) {
    assert.equal(f(null), "—");
    assert.equal(f(NaN), "—");
    assert.equal(f(undefined), "—");
  }
});

test("percentages, points and counts", () => {
  assert.equal(pct(50.919), "50.9%");
  assert.equal(pctSigned(0.04), "0.0%");
  assert.equal(pctSigned(-3.125), "-3.1%");
  assert.equal(points(-3.1), "3.1 points");
  assert.equal(points(1), "1.0 point");
  assert.equal(int(2720), "2,720");
  assert.equal(plural(1, "trade"), "1 trade");
  assert.equal(plural(706, "trade"), "706 trades");
});

test("a rounding tie reads as in the server's sentence: 171 of 240 is 71.2%, and 0.15 is no tie", () => {
  assert.equal(fixedLikeServer(71.25), "71.2");
  assert.equal(fixedLikeServer(71.35), "71.3");            // stored as 71.3499…
  assert.equal(fixedLikeServer(0.15), "0.1");
  assert.equal(fixedLikeServer(-0.04), "0.0");
  assert.equal(fixedLikeServer(2.5, 0), "2");
});

test("axis ticks stay apart on a narrow range", () => {
  assert.equal(moneyAxis(12000), "$12K");
  assert.equal(moneyAxis(-350), "-$350");
  assert.equal(moneyAxisFor(100000, 100450)(100009), "$100,009");
  assert.equal(moneyAxisFor(0, 12000)(12000), "$12K");
});

test("a unit is written after the number, and a zero has no minus sign", () => {
  assert.equal(measureValue("percent")(-0.001), "0.00%");
  assert.equal(measureValue("number", "bp")(-12.4), "-12.40 bp");
  assert.equal(measureValue("points")(20.25), "20.25 points");
});

test("dates are the calendar's own, whatever this computer's zone is", () => {
  assert.equal(date("2026-12-04"), "4 Dec 2026");
  assert.equal(date("2026-12-04T23:59:59Z"), "4 Dec 2026");
  assert.equal(dateRange("2016-01-04", "2026-12-04"), "4 Jan 2016 to 4 Dec 2026");
  assert.equal(dateRange("2026-12-04", "2026-12-04"), "4 Dec 2026");
});

test("a market time is New York's, on both sides of a clock change", () => {
  assert.equal(timeNY(Date.UTC(2026, 2, 6, 14, 30) / 1000), "09:30");   // winter: five hours behind
  assert.equal(timeNY(Date.UTC(2026, 2, 9, 13, 30) / 1000), "09:30");   // from 8 March: four
});

test("when something was made is this computer's time", () => {
  assert.equal(when("2026-12-07T23:32:00Z"), "7 Dec 2026, 15:32");
  const now = new Date("2026-12-24T09:00:00Z");
  assert.equal(whenShort("2026-12-24T08:05:00Z", now), "00:05");
  assert.equal(whenShort("2026-12-24T07:59:00Z", now), "yesterday 23:59");
  assert.equal(whenShort("2026-12-07T23:32:00Z", now), "7 Dec, 15:32");
  assert.equal(whenShort("2025-12-07T23:32:00Z", now), "7 Dec 2025");
});

test("a time span is rounded before it is split", () => {
  assert.equal(duration(4.2), "4 s");
  assert.equal(duration(119.6), "2 min");
  assert.equal(duration(125), "2 min 5 s");
  assert.equal(duration(3780), "1 h 3 min");
  assert.equal(clock(570), "09:30");
});

test("the older tools write an amount as the newer pages and the server do", () => {
  assert.equal(oldMoney(48.5), "$48");
  assert.equal(oldMoney(48.50000000001), "$48");
  assert.equal(oldMoney(-906.5), "-$906");
  assert.equal(oldMoney(-0.004, 2), "$0.00");                // an amount that rounds to nothing has no sign
  assert.equal(oldMoney(1234.125, 2, true), "+$1,234.12");
  assert.equal(oldMoney(0, 0, true), "$0");
  assert.equal(oldMoney(null), "—");
  for (const x of [13975.28, -13975.28, 0.5, 1.5, 2.5, -22273.499]) assert.equal(oldMoney(x), moneyWhole(x));
});

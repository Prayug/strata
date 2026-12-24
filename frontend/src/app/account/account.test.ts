import assert from "node:assert/strict";
import { test } from "node:test";
import { runs } from "./Answer";
import { askedOf, differsFrom, dropped, droppedNames, EMPTY, fromRules, questionOf, readSize, toRules } from "./form";
import { moreWords } from "./RulesForm";
import { chooseStarts } from "./Starts";
import { counts, exact, firstRuleWords, lead, limit, often, overlapText, payoutWords, share, twoRates } from "./words";
import { sortFrom } from "../result/desk";

const FULL = {
  starting_balance: 50000, profit_target: 3000, drawdown: { kind: "trailing_end_of_day", amount: 2000, stops_rising_at: 100 }, daily_loss_limit: { amount: 1000, on_breach: "fail" }, position_limit: { contracts: 5, over_limit: "reject_trade" },
  consistency: { max_day_percent: 50 }, min_trading_days: 5, max_trading_days: 30, max_calendar_days: 60, fees: { commission_per_contract: 0.5, evaluation: { amount: 150, billing: "monthly" }, reset: 80, activation: 130 },
  payout: { profit_split_percent: 90, threshold: 500, min_trading_days_between: 8, buffer: 100 }, source: "typed by hand", checked_on: "2026-12-11",
};
const rate = (passed: number, failed: number, open = 0) => ({ passed, failed, unresolved_censored: open });
const said = (stricter: any, kinder = stricter) => ({ starts: stricter.passed + stricter.failed + stricter.unresolved_censored, conservative: stricter, optimistic: kinder, answer_kind: "pass_rate" }) as any;

test("rules, the form and back: nothing is lost, and an empty box is no rule", () => {
  assert.deepEqual(toRules(fromRules(FULL)), FULL);
  assert.deepEqual(toRules({ ...EMPTY, starting_balance: "50,000" }), { starting_balance: 50000 });
  assert.deepEqual(droppedNames(FULL, toRules(fromRules(FULL))), []);
  assert.deepEqual(droppedNames({ ...FULL, drawdown: { ...FULL.drawdown, kind_of_new_rule: 1 } }, FULL), ["drawdown: kind_of_new_rule"]);
  assert.ok(dropped({ a: 1 }, {}));
  assert.equal(askedOf({ ...FULL, source: "elsewhere" }), askedOf(FULL));   // where a rule was read changes no figure
  assert.ok(differsFrom(fromRules(FULL), fromRules({ ...FULL, profit_target: 3001 })));
  assert.ok(!differsFrom(fromRules(FULL), fromRules({ ...FULL, source: "x" })));
});

test("what cannot be read is sent as it was typed, or not run at all", () => {
  assert.equal(toRules({ ...EMPTY, starting_balance: "fifty" }).starting_balance, "fifty");
  // a comma is taken away only between thousands: 0,70 is not 70, 33,3 is not 333 and 2.000,50 is not 2.0005
  const sent = (typed: string) => toRules({ ...EMPTY, starting_balance: typed }).starting_balance;
  for (const [typed, number] of [["50,000", 50000], ["$50,000", 50000], ["$ 1,250,000.50", 1250000.5], ["50 000", 50000], ["500 $", 500], ["-2,500", -2500], ["-$250", -250], ["0.70", 0.7], [" 70 ", 70], [".5", 0.5]] as const) assert.equal(sent(typed), number, typed);
  for (const typed of ["0,70", "33,3", "2.000,50", "1,50,000", "0,700", "1,5000", "1 5", "50,000,0", "1e400"]) assert.equal(sent(typed), typed);
  assert.deepEqual(toRules({ ...EMPTY, commission: "0,70", consistency: "33,3" }), { starting_balance: null, consistency: { max_day_percent: "33,3" }, fees: { commission_per_contract: "0,70" } });
  for (const bad of ["1,5", "", "0", "-1", "x"]) assert.equal(readSize(bad), null, bad);
  assert.equal(readSize(" 1.5 "), 1.5);
  assert.equal(questionOf("{", "1").rules, null);
  assert.match(questionOf(JSON.stringify(FULL), "1,5").problem!, /size/i);
  assert.equal(questionOf(JSON.stringify(FULL), null).size, 1);
});

test("a payout rule is sent when any of its boxes is filled, so that the share that is missing is asked for", () => {
  assert.deepEqual(toRules({ ...EMPTY, payout_threshold: "500", payout_between: "8", payout_buffer: "100" }).payout, { threshold: 500, min_trading_days_between: 8, buffer: 100 });
  assert.equal(toRules(EMPTY).payout, undefined);
  assert.equal(moreWords({ ...EMPTY, payout_buffer: "100" }), "payouts");
});

test("145 of the 715 that finished passed: 20.28%, with two still open", () => {
  const d = said(rate(145, 570, 2));
  assert.equal(exact(145, 715), "20.28%");
  assert.equal(share(145, 715), "20.3%");
  assert.equal(lead(d), "This account passed about 1 time in 5.");
  assert.equal(counts(d), "Of 717 start dates, 145 passed, 570 failed and 2 were still open when the data ended: 145 of the 715 that finished is 20.28%.");
});

test("never 0% when some passed and never 100% when not all did", () => {
  assert.equal(share(1, 5000), "under 0.1%");
  assert.equal(share(4999, 5000), "over 99.9%");
  assert.equal(limit(0.01), "under 0.1%");
  assert.equal(limit(99.96), "over 99.9%");
  assert.equal(often(1, 5000), "less than 1 time in 100");
  assert.equal(often(0, 9), "never");
  assert.equal(often(9, 9), "every time");
  assert.equal(often(1, 4), "1 time in 4");
  assert.equal(often(67, 455), "about 1 time in 7");
});

test("two readings of what happened inside the trades give two rates, and one when they agree", () => {
  assert.deepEqual(twoRates(said(rate(10, 90), rate(25, 75))), ["10.0%", "25.0%"]);
  assert.equal(lead(said(rate(10, 90), rate(25, 75))), "This account passed between 10.0% and 25.0% of the time.");
  assert.equal(twoRates(said(rate(10, 90))), null);
  assert.equal(lead(said(rate(0, 0, 4))), "No account finished: every one was still open when the data ended.");
  assert.equal(lead(said(rate(145, 570, 2), rate(147, 568, 2))), "Of the accounts that finished, between 20.3% and 20.6% passed; 2 more were still open when the data ended.");
});

test("how often is said of the accounts that finished when those still open could change it", () => {
  assert.equal(lead(said(rate(57, 0))), "This account passed every time.");
  assert.equal(lead(said(rate(1, 0, 204))), "The one account that finished passed; 204 more were still open when the data ended.");
  assert.equal(lead(said(rate(29, 0, 171))), "All 29 accounts that finished passed; 171 more were still open when the data ended.");
  assert.equal(lead(said(rate(0, 12, 67))), "None of the 12 accounts that finished passed; 67 more were still open when the data ended.");
  assert.equal(lead(said(rate(0, 1, 1))), "The one account that finished failed; 1 more was still open when the data ended.");
  assert.equal(lead(said(rate(9, 51, 140))), "Of the accounts that finished, about 1 in 7 passed; 140 more were still open when the data ended.");
  assert.equal(lead(said(rate(30, 30, 140))), "Of the accounts that finished, half passed; 140 more were still open when the data ended.");
  assert.equal(lead(said(rate(1, 400, 140))), "Of the accounts that finished, less than 1 in 100 passed; 140 more were still open when the data ended.");
  assert.equal(lead(said(rate(0, 40))), "This account never passed.");
});

test("overlapping starts tell as much as those that finished do", () => {
  const d = { ...said(rate(1, 0, 204)), interval_95: { effective_blocks: 1 } };
  assert.match(overlapText(d), /these 205 starts are not 205 separate tries: they tell about as much as 1 would\.$/);
});

test("without a target nobody passes: it survives or it does not", () => {
  const d = { starts: 474, conservative: null, optimistic: rate(0, 0), answer_kind: "survival", pass_rate: { starts: 474, failed: 389, survived_to_end_of_data: 85 } } as any;
  assert.equal(lead(d), "This account survived to the end of the data about 1 time in 6.");
  assert.match(counts(d), /^Of 474 start dates, 389 failed and 85 survived to the end of the data\. The rules have no profit target/);
});

test("the list of starts, and neighbouring ones drawn as one bar", () => {
  const row = (start: string, status: string, days: number, decided = true, rule: string | null = null) => ({ start, status, trading_days: days, decided, rule }) as any;
  const R = [row("2025-01-02", "failed", 9, true, "drawdown"), row("2025-01-03", "failed", 4, true, "daily_loss_limit"), row("2025-01-06", "passed", 12), row("2025-01-07", "unresolved", 3, false)];
  const starts = (c: object) => chooseStarts(R, { show: "all", by: null, find: "", sort: sortFrom("start", "start"), ...c } as any).map((r) => r.start.slice(-2));
  assert.deepEqual(starts({ show: "failed" }), ["02", "03"]);
  assert.deepEqual(starts({ show: "open" }), ["07"]);
  assert.deepEqual(starts({ by: "drawdown" }), ["02"]);
  assert.deepEqual(starts({ sort: sortFrom("days", "start") }), ["07", "03", "02", "06"]);
  assert.deepEqual(runs(R, (r) => r.status === "failed"), [[0, 2]]);
  assert.deepEqual(runs(R, (r) => r.trading_days > 8), [[0, 1], [2, 1]]);
});

test("the closed part of the rules names what is set in it", () => {
  assert.equal(moreWords(EMPTY), "");
  assert.equal(moreWords(fromRules(FULL)), "the drawdown level stops rising $100 above the start, at least 5 trading days, at most 30 trading days, at most 60 calendar days, at most 5 contracts open, no day over 50% of the profit, $0.5 more commission a contract, fees, payouts");
});

test("what a rule did first is said of the rule, a target reached and a payout too", () => {
  const f = { rule: "profit_target", did: "was_reached", day: "2025-05-29", in: "after" } as const;
  assert.equal(firstRuleWords(f), "The profit target was reached on 29 May 2025, with the change");
  assert.equal(firstRuleWords({ ...f, did: "was_reached_but_did_not_count" }), "The profit target was reached on 29 May 2025, with the change, but did not count yet");
  assert.equal(firstRuleWords({ ...f, rule: "payout", did: "took_money_out", in: "before" }), "A payout took money out on 29 May 2025, without the change");
  assert.match(payoutWords(1), /^This account was ended by its own payout: the money taken out left the balance at or below the drawdown limit, which a payout does not lower\./);
  assert.match(payoutWords(12), /^12 of these accounts were ended by their own payout: /);
});

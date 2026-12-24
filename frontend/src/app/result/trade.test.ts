import assert from "node:assert/strict";
import { test } from "node:test";
import { closedHow, closedSentence, countOf, netPrice, optPrice, rowExitWords, tradedWords, tradeSentence, type Row } from "./trade";

const row = (x: Partial<Row> & Record<string, unknown>): Row => ({ n: 1, date: "2024-02-01", position: "only", entry_time: "09:35", exit_time: "15:30", entry_price: 1.16, exit_price: 2.68, pnl: 150, exit_kind: "on_time", legs: [{ side: "buy", contracts: 1, strike: 484, right: "C", kind: "option" }], ...x }) as unknown as Row;

test("the net price of several legs is a credit or a debit; one leg is a price", () => {
  assert.equal(netPrice(1.16, 1, "entry"), optPrice(1.16));
  assert.match(netPrice(-0.06, 2, "entry"), /^credit \$0\.06$/);     // money received when it was opened
  assert.match(netPrice(-0.1, 2, "exit"), /^debit \$0\.10$/);        // signed as it was opened: paying to buy it back
  assert.match(netPrice(0.1, 2, "exit"), /^credit \$0\.10$/);
});

test("an exit is named by its rule and by how it was carried out", () => {
  assert.match(rowExitWords(row({ exit_reason: "stop_loss" })), /^Stop, on time/);
  assert.equal(rowExitWords(row({ exit_words: "stop, reached 13:43, carried out 11 minutes later" })), "Stop, reached 13:43, carried out 11 minutes later");
  assert.doesNotMatch(rowExitWords(row({ exit_reason: "stop_loss", exit_label: "at the planned time" })), /planned time/);
});

test("what was traded names every leg, with how many and which way", () => {
  assert.equal(tradedWords(row({ what: "484 call" })), "484 call");
  assert.equal(tradedWords(row({ what: "590 call + sold 595 call", legs: null })), "1 x 590 call bought, 1 x 595 call sold");
  const legs = [{ side: "buy", contracts: 1, strike: 590, right: "C", kind: "option" }, { side: "sell", contracts: -1, strike: 595, right: "C", kind: "option" }];
  // a leg is stored with every contract of the trade: twice the spread is two contracts of each leg
  const twice = legs.map((l) => ({ ...l, contracts: 2 * l.contracts }));
  assert.equal(tradedWords(row({ legs: twice, units: 2, what: "2 x 590 call + sold 2 x 595 call" })), "2 x 590 call bought, 2 x 595 call sold");
  assert.equal(tradedWords(row({ legs: null, units: 2, what: "2 x 590 call + sold 2 x 595 call" })), "2 x 590 call bought, 2 x 595 call sold");
  assert.equal(tradedWords(row({ legs: [{ side: "buy", contracts: 100, kind: "stock" }, legs[1]] })), "100 shares bought, 1 x 595 call sold");
});

test("what a trade says it held and paid adds up to what it made", () => {
  // three spreads: bought 3 at 2.00 and sold 3 at 0.80, closed at 2.50 and 0.90: 3 x (50 - 10) = 120, less 12 contract sides at 0.70
  const leg = (side: string, strike: number, a: number, b: number) => ({ side, contracts: 3, units: 3, strike, right: "C", kind: "option", expiration: "2024-02-01", entry_price: a, exit_price: b });
  const legs = [leg("buy", 590, 2, 2.5), leg("sell", 595, 0.8, 0.9)];
  const v = { underlying: { symbol: "SPY" }, row: row({ units: 3, contracts: 6, legs, pnl: 111.6, costs: 8.4 } as any), legs, costs: { net: 111.6 } } as any;
  assert.deepEqual(legs.map((l) => countOf(v, l as any)), [3, 3]);
  assert.equal(tradeSentence(v), "Bought 3 SPY 590 calls expiring the same day at $2.00, sold at $2.50; sold 3 SPY 595 calls expiring the same day at $0.80, bought back at $0.90: made $111.60 after $8.40 of costs.");
});

test("an exit that was not priced from a recorded trade does not say it was", () => {
  const v = (price_source: string, exit: object = {}) => ({ underlying: { symbol: "SPY" }, row: row({}), legs: [{ side: "buy", contracts: 1, strike: 590, right: "C", kind: "option", price_source, exit_print_age_seconds: 0 }], exit: { kind: "on_time", filled_time: "16:00", requested_time: "16:00", ...exit } }) as any;
  assert.equal(closedSentence(v("trade_print")), "Closed at 16:00, on time (at the minute its exit rule chose), from a trade recorded in that minute.");
  assert.equal(closedSentence(v("quote")), "Closed at 16:00, on time (at the minute its exit rule chose), at that day's end-of-day quote.");
  assert.equal(closedSentence(v("model")), "Closed at 16:00, on time (at the minute its exit rule chose), at a modeled price: nobody is known to have traded there.");
  assert.equal(closedSentence(v("quote", { kind: "delayed", sessions_late: 1, filled_time: "16:00 on 2 Feb 2024" })), "Closed at 16:00 on 2 Feb 2024, the next session, later than planned, at that day's end-of-day quote.");
  assert.match(closedSentence(v("quote", { kind: "settlement" })), /^Settled at expiration/);
});

test("how the trades of a kind were closed reads as one sentence", () => {
  assert.equal(`Show the 13 trades ${closedHow("settled", "settled at expiration")}`, "Show the 13 trades settled at expiration");
  assert.equal(`Show the 2 trades ${closedHow("next_session", "on the next session")}`, "Show the 2 trades closed on the next session");
  assert.equal(`Show the trade ${closedHow("unavailable", "no exit price")}`, "Show the trade with no exit price");
});

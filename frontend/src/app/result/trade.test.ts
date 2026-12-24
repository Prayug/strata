import assert from "node:assert/strict";
import { test } from "node:test";
import { netPrice, optPrice, rowExitWords, tradedWords, type Row } from "./trade";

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
  assert.equal(tradedWords(row({ legs, units: 2 })), "2 x 590 call bought, 2 x 595 call sold");
  assert.equal(tradedWords(row({ legs: [{ side: "buy", contracts: 100, kind: "stock" }, legs[1]] })), "100 shares bought, 1 x 595 call sold");
});

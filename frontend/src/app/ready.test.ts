import assert from "node:assert/strict";
import { test } from "node:test";
import { accountRow, futuresRow, opens } from "./ready";

const tested = [{ ref: "result:f1eb25e03e24", title: "SPY: Same-day ATM call after a green 5-minute candle, put after a red one, 09:35 to 15:30" }, { ref: "result:62b8041ed3fa", title: "NQ: Buy at 09:30, +40 points / −20 points, flat by 16:00" }];

test("a ready row typed word for word opens the page it promises", () => {
  assert.equal(opens(accountRow(tested[0].title), tested, "NQ"), "/account?backtest=f1eb25e03e24");
  assert.equal(opens(accountRow(tested[1].title).replace("“", '"').replace("”", '"').toLowerCase(), tested, "NQ"), "/account?backtest=62b8041ed3fa");
  const f = futuresRow("NQ");
  assert.equal(opens(`${f.question} ${f.more}`, tested, "NQ"), "/futures");
  assert.equal(opens(futuresRow().question, tested), "/futures");
});

test("anything else is a question to be read, not a page to be opened", () => {
  assert.equal(opens(futuresRow("NQ").question, tested, "NQ"), null);      // read as the form's own question, and answered
  assert.equal(opens("Would buying calls have passed a prop-firm evaluation?", tested, "NQ"), null);
  assert.equal(opens("How often does SPY close up?", tested, "NQ"), null);
});

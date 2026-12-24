import assert from "node:assert/strict";
import { test } from "node:test";
import { answered } from "./Investigation";
import { axisValue, bp, bpRange, fig, foundBy, pval, ruleWords, specTime, usd } from "./words";

test("figures carry their own unit, and a p-value is never 0", () => {
  assert.equal(bp(-3.14), "−3.1 bp");
  assert.equal(bpRange([-9.2, 25]), "−9.2 to +25.0 bp");
  assert.equal(usd(30.419), "+$30.42");
  assert.equal(fig(-7.1, "usd"), "−$7.10");
  assert.equal(fig(null, "bp"), "—");
  assert.equal(pval(0.0002), "below 0.001");
  assert.equal(pval(0.5), "0.50");
});

test("an idea is found by the beginnings of its words", () => {
  const r = { id: "f1", title: "Noise band breakout", family: "noise", team: null, symbol: "QQQ" };
  assert.ok(foundBy("qqq noise band", r));
  assert.ok(foundBy("break qqq", r));
  assert.ok(!foundBy("spy noise", r));
  assert.ok(!foundBy("and", r));                              // "band" holds it, and does not begin with it
  assert.ok(foundBy("", r));
});

test("a rule is said from its stored definition", () => {
  assert.equal(specTime(30), "10:00");
  assert.equal(axisValue("exit.at", "eod"), "the close");
  const s = ruleWords({ kind: "intraday", symbol: "SPY", direction: "long", entry: { type: "time", at: 30 }, exit: { at: "eod", stop: { kind: "pct", value: 0.5 } }, filters: [{ feature: "gap_bp", min: 25 }] });
  assert.equal(s, "Buy SPY at 10:00, only when the opening gap (bp) at least 25; out at the close, a stop at 0.5% of the fill. One trade a session at most.");
});

test("how the ideas of an investigation ended adds up", () => {
  assert.equal(answered([]), "None of its ideas has been judged yet.");
  assert.equal(answered([{ verdict: null }]), "None of its ideas has been judged yet.");
  const f = (verdict: string | null) => ({ verdict }) as any;
  assert.equal(answered([f("failed")]), "The one idea it tried did not hold up.");
  assert.equal(answered([f("failed"), f("failed")]), "Both ideas it tried did not hold up.");
  assert.equal(answered([f("failed"), f("failed"), f("lead"), f(null)]), "It tried 3 ideas: 1 is worth another look and nothing more; 2 did not hold up.");
});

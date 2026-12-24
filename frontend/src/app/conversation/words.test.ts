import assert from "node:assert/strict";
import { test } from "node:test";
import { checkWords, conclusionOf, modelName, stepSaid, stepState, usageLine } from "./words";

const plain = (s: string | null) => s?.replace(/\u202f/g, " ") ?? null;    // the clock of newer browsers has a narrow space before AM and PM

test("the first sentence of an answer is its conclusion when it is a short one", () => {
  const cases: [string, string | null, string?][] = [
    ["SPY closed above its open on 54% of days. The sample is 2,000 sessions.", "SPY closed above its open on 54% of days.", "The sample is 2,000 sessions."],
    ["It lost $2.50 a trade.", "It lost $2.50 a trade.", ""],
    ["At 10 a.m. SPY was up 0.4%. Then it fell.", "At 10 a.m. SPY was up 0.4%.", "Then it fell."],
    ["The call vs. the put: no difference. -$4 is not a loss worth naming.", "The call vs. the put: no difference.", "-$4 is not a loss worth naming."],
    ["**It lost money.** Costs were most of it.", "**It lost money.**", "Costs were most of it."],
    ["It **lost $5. Then it** won. The rest.", "It **lost $5. Then it** won.", "The rest."],                    // never cut inside a bold
    ["It won.\n- 12 trades\n- 3 lost", "It won.", "- 12 trades\n- 3 lost"],
    ["- 12 trades\n- 3 lost", null], ["### Result\n\nIt won.", null], ["| a | b |\n|---|---|", null], ["", null],
    [`${"A sentence that goes on and on ".repeat(6)}ends here. Then more.`, null],                               // too long to stand large
    ["No mark at the end", null],
  ];
  for (const [text, lead, rest] of cases) assert.deepEqual(conclusionOf(text), lead === null ? null : { lead, rest: rest! }, text);
});

test("what the check of the figures found is said as it is: found, another sign, nowhere, withheld, not looked at", () => {
  const fc = { checked: 3, not_found: [], withheld: [] };
  assert.deepEqual(checkWords(null, 3), { ok: null, warn: [], open: null });
  assert.deepEqual(checkWords(fc, 3), { ok: "All 3 figures in this answer were found in the calculated results.", warn: [], open: null });
  assert.equal(checkWords({ ...fc, checked: 1 }, 3).ok, "The one figure in this answer was found in a calculated result.");
  assert.deepEqual(checkWords({ ...fc, checked: 0 }, 3), { ok: null, warn: [], open: null });
  const bad = checkWords({ checked: 5, not_found: ["$12", "$7,747"], sign: ["$7,747"], withheld: ["9%"], not_checked: ["3 of 4 months"], in: [{ id: "a".repeat(12), figures: ["54%"] }] }, 3);
  assert.deepEqual(bad.warn.map((w) => w.id), ["sign", "missing", "withheld"]);
  assert.match(bad.warn[0].text, /^\$7,747: the results hold this figure with the opposite sign/);
  assert.match(bad.warn[1].text, /^\$12: in no calculated result/);                                            // the one with another sign is not named twice
  assert.equal(bad.ok, "The other figures were found in the calculated results.");
  assert.equal(bad.open, "Not checked: “3 of 4 months”.");
  for (const rule of [undefined, 2]) assert.match(checkWords(fc, rule).open!, /checked by an earlier rule/);
  assert.equal(checkWords(fc, 3).open, null);
  assert.equal(checkWords({ ...fc, not_checked: ["more than half"] }, 3).ok, "3 figures in this answer were found in the calculated results.");     // not "all": one was not checked
  assert.equal(checkWords({ ...fc, checked: 1, not_checked: ["more than half"] }, 3).ok, "One figure in this answer was found in a calculated result.");
  assert.equal(checkWords({ ...fc, chart: "the chart shows a steady climb" }, 3).warn[0].text, "Claude is given numbers and has seen no chart, but it writes: “the chart shows a steady climb”");
});

test("a figure said the wrong way round is named with what the results hold", () => {
  const c = checkWords({ checked: 4, not_found: ["more than 50%", "346", "24%", "$5"], side: [{ figure: "more than 50%", held: "48.6%" }], opposite: [{ figure: "346", held: "lost" }, { figure: "24%", held: "call" }], in: [] }, 3);
  assert.deepEqual(c.warn.map((w) => [w.id, w.text]), [
    ["side", "“more than 50%” does not fit: the results hold 48.6%."],
    ["opposite", "346: the results hold this for what lost, not for what won. 24%: the results hold this for the calls, not for the puts."],
    ["missing", "$5: in no calculated result. Claude worked it out, or wrote it down without a calculation."],                                       // neither of the others is named again
  ]);
  assert.equal(c.ok, null);
  assert.equal(checkWords({ checked: 1, not_found: ["48.6%"], opposite: [{ figure: "48.6%", held: "up" }] }, 3).warn[0].text, "48.6%: the results hold this for higher, not for lower.");
  assert.equal(checkWords({ checked: 2, not_found: ["34", "87"], opposite: [{ figure: "34", held: "low" }, { figure: "87", held: "broke" }] }, 3).warn[0].text,
    "34: the results hold this for the low, not for the high. 87: the results hold this for what broke out, not for what stayed inside.");
});

test("the plan's allowance is said for now under a new answer, and as it was under an old one", () => {
  const u = { windows: [{ name: "five_hour", percent: 42.4, resets: new Date(new Date().setHours(18, 0, 0, 0)).toISOString() }], status: "allowed", extra_usage: false };
  assert.equal(plain(usageLine(u, new Date().toISOString())), "42% of this plan's five-hour allowance used; resets 6:00 PM.");
  const old = { windows: [{ name: "seven_day", percent: 90, resets: "2026-10-09T01:00:00Z" }], status: "allowed", extra_usage: true };
  assert.equal(plain(usageLine(old, "2026-10-05T17:30:00Z")), "When this was answered (5 Oct, 10:30 AM): 90% of this plan's seven-day allowance was used (it was to reset 8 Oct, 6:00 PM); usage beyond the plan was being used.");
  assert.equal(usageLine(null), null);
  assert.equal(usageLine({ windows: [], status: "allowed", extra_usage: false }), null);
  assert.equal(usageLine({ windows: [], status: "rejected", extra_usage: false }), "The plan's usage limit has been reached.");
});

test("a model and a step are named in words", () => {
  assert.deepEqual(["claude-opus-5-6", "claude-haiku-4-5-20251001", "claude-sonnet-5", "opus", "gpt-4.1-mini"].map(modelName), ["Opus 5.6", "Haiku 4.5", "Sonnet 5", "Opus", "gpt-4.1-mini"]);
  const s = { id: "1", tool: "run_backtests", label: "Running 15 backtests", status: "running" as const, seconds: null, result_id: null, done: 3, total: 15 };
  assert.equal(stepSaid(s), "3 of 15 backtests finished");
  assert.equal(stepState(s), "3 of 15 backtests finished");
  assert.equal(stepState({ ...s, done: undefined, total: undefined }), "running");
  assert.equal(stepState({ ...s, status: "failed", done: undefined, total: undefined }), "failed");
});

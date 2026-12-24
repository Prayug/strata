import assert from "node:assert/strict";
import { test } from "node:test";
import { refId } from "@/pages/v12/api";
import { moneyWhole } from "@/pages/v12/format";
import { opened } from "../run";
import { offered } from "./Picker";
import { atChosen, chanceOf, colourOf, every, openedOn, pairDays, running, sameMoment, shareDays, testedOn, type Days, type SideBySide, studyRows, type StudyShow, type Together } from "./api";

const D: Days = { dates: ["2025-04-07", "2025-04-08", "2025-04-09", "2025-04-10"], pnl: { a: [100.1, null, -50, null], e: [40, null, null, null] }, state: { a: "tntx", e: "tnnn" } };

test("a day a rule sat out counts as $0, a day it could not trade has no difference", () => {
  assert.deepEqual(pairDays(D, "a", "e"), [
    { date: "2025-04-07", x: 100.1, y: 40, sx: "t", sy: "t", gap: 60.1 }, { date: "2025-04-09", x: -50, y: null, sx: "t", sy: "n", gap: -50 }, { date: "2025-04-10", x: null, y: null, sx: "x", sy: "n", gap: null }]);
  assert.deepEqual(pairDays(D, "e", "a").map((r) => r.gap), [-60.1, 50, null]);     // seen from the other side
});

test("a day a strategy's own limits kept it out counts as $0, a day left out for both has no difference", () => {
  const held: Days = { dates: D.dates, pnl: { a: [10, null, null, null], e: [null, 5, 7, null] }, state: { a: "tlln", e: "ltxl" } };
  assert.deepEqual(pairDays(held, "a", "e").map((r) => [r.date, r.sx, r.sy, r.gap]), [["2025-04-07", "t", "l", 10], ["2025-04-08", "l", "t", -5], ["2025-04-09", "l", "x", null]]);   // on the fourth neither had anything open to compare
  assert.deepEqual(pairDays(held, "a", "e", ["2025-04-08"]).map((r) => r.gap), [10, null, null]);
});

test("only the days all of them traded can be asked for when there is one", () => {
  const v = (trades: number[], sessions: number) => ({ items: trades.map((n) => ({ trades: n })), scopes: { common: { sessions } } }) as unknown as SideBySide;
  assert.deepEqual([v([3, 4], 2), v([3, 4], 0), v([3, 0], 2), v([3, 4, 0], 2)].map(shareDays), [true, false, false, true]);
});

test("a day whose state was not stored is not taken for a day without a trade", () => assert.equal(pairDays({ ...D, state: { a: "tntx" } }, "a", "e")[0].gap, null));

test("money so far, flat while a rule waits, over all days or only the ones kept", () => {
  assert.deepEqual(running(D, "a", null).map((r) => r[1]), [100.1, 100.1, 50.1, 50.1]);
  assert.deepEqual(running(D, "a", new Set(["2025-04-09"])), [["2025-04-09", -50]]);
});

test("a trade is written as it was run, so what its day comes to at the chosen slippage is said beside it", () => {
  const it = { recosted: true, costs_setting: { slippage_percent: 3 } } as any;
  assert.equal(atChosen(it, 3956.4, 10, 1), "That is as it was run. At 10% slippage it made $3,956.40.");
  assert.equal(atChosen(it, -161.1, 10, 1), "That is as it was run. At 10% slippage it lost $161.10.");
  assert.equal(atChosen(it, 12.5, 0, 3), "That is as it was run. At 0% slippage the 3 trades of that day made $12.50 together.");
  assert.equal(atChosen(it, 4281.83, 3, 1), null);                          // the slippage it was run with
  assert.equal(atChosen(it, 4281.83, null, 1), null);                       // costs as run
  assert.equal(atChosen({ ...it, recosted: false }, 4281.83, 10, 1), null); // shown at its own costs, which the page says above
});

test("the backtests on the page can all be ticked off, also one without a trade and one older than the list reaches", () => {
  const e = (id: string, status: string | null, asset_class: string | null = null) => ({ ref: `result:${id}`, title: `title ${id}`, status, asset_class }) as any;
  const here = [{ id: "a", letter: "A", title: "one" }, { id: "b", letter: "B", title: "two" }, { id: "c", letter: "C", title: "three" }];
  const got = offered(here, [], [e("n", "confirmed"), e("b", null), e("a", "confirmed"), e("w", "withheld"), e("f", "confirmed", "future")], ["a", "b", "c"], false);
  assert.deepEqual(got.map((r) => [refId(r.e.ref), r.e.title, r.why]), [["a", "title a", "A on this page"], ["b", "title b", "B on this page"], ["c", "three", "C on this page"], ["n", "title n", ""]]);
  // on the page of one result: itself is not offered, the nearest ones come first
  assert.deepEqual(offered([], [{ e: e("b", "confirmed"), why: "near" }], [e("a", "confirmed"), e("b", "confirmed"), e("n", "confirmed")], ["a"]).map((r) => [refId(r.e.ref), r.why]), [["b", "near"], ["n", ""]]);
});

test("beside a question of how often, only questions that count days are offered", () => {
  const e = (id: string, counts_days: boolean, status = "confirmed") => ({ ref: `result:${id}`, title: id, status, counts_days }) as any;
  assert.deepEqual(offered([], [], [e("a", true), e("mean", false), e("b", true), e("w", true, "withheld")], ["a"], undefined, true).map((r) => refId(r.e.ref)), ["b"]);
});

test("the days on which two questions part", () => {
  const rows: Together["rows"] = [["2024-01-05", 1, 1], ["2024-01-04", 1, 0], ["2024-01-03", 0, 1], ["2024-01-02", 0, 0]];
  const days = (show: StudyShow) => studyRows(rows, show).map((r) => r[0].slice(8));
  assert.deepEqual([days("all"), days("part"), days("first"), days("second")], [["05", "04", "03", "02"], ["04", "03"], ["04"], ["03"]]);
});

test("a gap says something about chance only where the server says it can be told", () => {
  const e = (more: object) => ({ days: 60, mean_difference: 4, p_value: null, interval_95: null, ...more }) as any;
  assert.deepEqual(chanceOf(e({ p_adjusted: 0.01 })), { clear: true, words: "more than chance alone often gives" });
  assert.deepEqual(chanceOf(e({ p_adjusted: 0.4 })), { clear: false, words: "chance alone often gives a gap this size" });
  assert.deepEqual(chanceOf(e({ luck: "That is too few days to tell the gap from luck." })), { clear: false, words: "that is too few days to tell the gap from luck" });
  assert.deepEqual(chanceOf(e({ same_trades: true })), { clear: false, words: "the same trades at different costs: the gap is certain" });
  assert.equal(chanceOf(e({ lag: 3 })).words, "how often chance alone gives this gap cannot be said");
  assert.equal(chanceOf(null).clear, false);
});

test("switching a strategy off never repaints another", () => {
  const ids = ["a", "b", "c", "d", "e"];
  assert.deepEqual([...colourOf(ids, [])], [...colourOf(ids, ["b"])]);
  const twelve = Array.from({ length: 12 }, (_, i) => `s${i}`), off = twelve.slice(8), all = colourOf(twelve, off);
  assert.deepEqual(twelve.map((id) => all.get(id)), [0, 1, 2, 3, 4, 5, 6, 7, -1, -1, -1, -1]);
  const swapped = colourOf(twelve, ["s2", "s8", "s9", "s10"]);
  assert.equal(swapped.get("s11"), 2);                        // it takes the colour that is free
  assert.equal(swapped.get("s3"), 3);
});

test("a pair is stored once and read from both sides", () => {
  const pairs = [{ a: "a", b: "e", every: { days: 3 } }] as any;
  assert.equal(every(pairs, "a", "e").flip, false);
  assert.equal(every(pairs, "e", "a").flip, true);
  assert.equal(every(pairs, "e", "x").e, null);
});

test("a futures trade held for days is found on the day it was opened", () => {
  const held = { id: 1, trade_date: "2026-09-16", entry_trade_date: "2026-09-14" }, same = { id: 2, trade_date: "2026-09-16", entry_trade_date: "2026-09-16" }, old = { id: 3, trade_date: "2026-09-14" };
  assert.deepEqual(openedOn([held, same, old], "2026-09-14").map((t) => t.id), [1, 3]);
  assert.deepEqual(openedOn([held, same, old], "2026-09-16").map((t) => t.id), [2]);
});

test("two trades at one minute share a line that says what each did", () => {
  const act = (who: string, what: string, t = 1, clock = "09:30") => ({ t, who, what, clock });
  assert.deepEqual(sameMoment([act("A", "long"), act("A", "stop", 2, "09:31"), act("B", "short"), act("B", "stop", 2, "09:31")]), [{ t: 1, label: "A long, B short 09:30" }, { t: 2, label: "Both stop 09:31" }]);
  assert.deepEqual(sameMoment([act("", "long"), act("", "target", 3, "09:40")]), [{ t: 1, label: "Long 09:30" }, { t: 3, label: "Target 09:40" }]);
});

test("several runs open their comparison without the one whose check failed; one without a trade is compared", () => {
  const row = (label: string, result_id: string | null, status: string | null, more = {}) => ({ label, result_id, status, headline: "", error: null, ...more });
  const five = [row("Follow", "a", "confirmed"), row("Calls", "b", "confirmed"), row("Big", "c", "empty"), row("Puts", "d", "withheld"), row("Broken", null, null, { error: { message: "no such symbol" } })];
  const all = opened(five);
  assert.equal(all.href, "/compare?ids=a,b,c");
  assert.deepEqual(all.problems, ["Broken: no such symbol", "Puts has no figures: a check of its result failed. The others are compared without it."]);
  assert.equal(opened([five[0], five[3]]).href, "/r/a");
  assert.equal(opened([five[3], { ...five[3], result_id: "e", headline: "Withheld: recorded prices its trades were held through were never downloaded, so it has no figure." }]).href, "/r/d");
  assert.throws(() => opened([five[4]]), /no such symbol/);
});

test("whole dollars are rounded as the server's sentences round them", () => {   // what strata/plan/words.py money(x, False) gives for the same amounts
  assert.equal([10948.5, 906.5, 10949.5, 48.50000000001, -10948.5, 0.5, 1.5, 2.5, 1000.5, 999.5].map((x) => moneyWhole(x)).join(" "), "$10,948 $906 $10,950 $48 -$10,948 $0 $2 $2 $1,000 $1,000");
});

test("a day a strategy was not tested on is neither a trade nor a choice", () => {
  const d: Days = { dates: D.dates, pnl: { a: [10, 20, null, null], e: [null, 5, null, 7] }, state: { a: "ttnn", e: "otot" } };
  assert.deepEqual(pairDays(d, "a", "e").map((r) => [r.date, r.sx, r.sy, r.gap]), [["2025-04-07", "t", "o", null], ["2025-04-08", "t", "t", 15], ["2025-04-10", "n", "t", -7]]);
});

test("strategies tested on different stretches each say their own", () => {
  const i = (letter: string, start: string | null, end: string | null, sessions: number | null) => ({ letter, tested: { start, end, sessions } }) as never;
  const range = (a: string, b: string) => `${a} to ${b}`, days = (n: number) => `${n} trading days`;
  const at = (same: boolean, ...items: never[]) => testedOn({ tested: { start: "2026-06-01", end: "2026-12-04", sessions: 131, same }, items }, range, days);
  assert.deepEqual(at(true, i("A", "x", "y", 1)), ["2026-06-01 to 2026-12-04, 131 trading days"]);
  const long = ["2025-01-02", "2026-12-04", 483] as const, short = ["2026-06-01", "2026-12-04", 131] as const;
  assert.deepEqual(at(false, i("A", ...short), i("B", ...long), i("C", ...short)), ["A and C: 2026-06-01 to 2026-12-04, 131 trading days", "B: 2025-01-02 to 2026-12-04, 483 trading days"]);
  assert.deepEqual(at(false, i("A", ...short), i("B", ...long), i("C", "a", "b", 1), i("D", "c", "d", 2)), ["tested over different periods"]);
  assert.deepEqual(at(false, i("A", ...short), i("B", null, null, null)), ["tested over different periods"]);
});

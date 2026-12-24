import assert from "node:assert/strict";
import { test } from "node:test";
import { colourOf, every, pairDays, running, sameMoment, type Days } from "./api";

const D: Days = { dates: ["2025-04-07", "2025-04-08", "2025-04-09", "2025-04-10"], pnl: { a: [100.1, null, -50, null], e: [40, null, null, null] }, state: { a: "tntx", e: "tnnn" } };

test("a day a rule sat out counts as $0, a day it could not trade has no difference", () => {
  assert.deepEqual(pairDays(D, "a", "e"), [
    { date: "2025-04-07", x: 100.1, y: 40, sx: "t", sy: "t", gap: 60.1 }, { date: "2025-04-09", x: -50, y: null, sx: "t", sy: "n", gap: -50 }, { date: "2025-04-10", x: null, y: null, sx: "x", sy: "n", gap: null }]);
  assert.deepEqual(pairDays(D, "e", "a").map((r) => r.gap), [-60.1, 50, null]);     // seen from the other side
});

test("a day whose state was not stored is not taken for a day without a trade", () => assert.equal(pairDays({ ...D, state: { a: "tntx" } }, "a", "e")[0].gap, null));

test("money so far, flat while a rule waits, over all days or only the ones kept", () => {
  assert.deepEqual(running(D, "a", null).map((r) => r[1]), [100.1, 100.1, 50.1, 50.1]);
  assert.deepEqual(running(D, "a", new Set(["2025-04-09"])), [["2025-04-09", -50]]);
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

test("two trades at one minute share a line that says what each did", () => {
  const act = (who: string, what: string, t = 1, clock = "09:30") => ({ t, who, what, clock });
  assert.deepEqual(sameMoment([act("A", "long"), act("A", "stop", 2, "09:31"), act("B", "short"), act("B", "stop", 2, "09:31")]), [{ t: 1, label: "A long, B short 09:30" }, { t: 2, label: "Both stop 09:31" }]);
  assert.deepEqual(sameMoment([act("", "long"), act("", "target", 3, "09:40")]), [{ t: 1, label: "Long 09:30" }, { t: 3, label: "Target 09:40" }]);
});

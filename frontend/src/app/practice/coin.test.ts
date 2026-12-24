import assert from "node:assert/strict";
import { test } from "node:test";
import { markers } from "./CoinChart";

const x = (v: number) => 230 + v / 10, text = (v: number) => "$" + v;

test("markers of one value share one name", () => {
  assert.deepEqual(markers(-1638, -1638, -1638, x, text).map((m) => m.label), ["You, long and short $-1638"]);
  assert.deepEqual(markers(1977, 772, 772, x, text).map((m) => [m.label, m.own]), [["You $1977", true], ["Long and short $772", false]]);
});

test("no name covers another one, and none leaves the picture", () => {
  for (const [a, b, c] of [[0, 100, 200], [1977, 1900, 1850], [-2200, -2100, 2200], [500, 500, 520]]) {
    const all = markers(a, b, c, x, text);
    for (const m of all) {
      const half = (m.label.length * 6) / 2;
      assert.ok(m.mid - half >= 0 && m.mid + half <= 460, m.label);
      for (const o of all) if (m !== o && m.y === o.y) assert.ok(Math.abs(m.mid - o.mid) >= half + (o.label.length * 6) / 2, m.label + " / " + o.label);
    }
  }
});

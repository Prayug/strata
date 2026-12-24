import assert from "node:assert/strict";
import { test } from "node:test";
import { binned, markers, type Mark } from "./CoinChart";

const x = (v: number) => 230 + v / 10, text = (v: number) => "$" + v;
const three = (you: number, long: number, short: number): Mark[] => [["You", you], ["long", long], ["short", short]];

test("markers of one value share one name", () => {
  assert.deepEqual(markers(three(-1638, -1638, -1638), x, text).map((m) => m.label), ["You, long and short $-1638"]);
  assert.deepEqual(markers(three(1977, 772, 772), x, text).map((m) => [m.label, m.own]), [["You $1977", true], ["Long and short $772", false]]);
});

test("no name covers another one, and none leaves the picture", () => {
  for (const [a, b, c] of [[0, 100, 200], [1977, 1900, 1850], [-2200, -2100, 2200], [500, 500, 520]]) {
    const all = markers(three(a, b, c), x, text);
    for (const m of all) {
      const half = (m.label.length * 6) / 2;
      assert.ok(m.mid - half >= 0 && m.mid + half <= 460, m.label);
      for (const o of all) if (m !== o && m.y === o.y) assert.ok(Math.abs(m.mid - o.mid) >= half + (o.label.length * 6) / 2, m.label + " / " + o.label);
    }
  }
});

test("every coin flip falls in one bin, and the bins have one round width", () => {
  const values = [-21411.5, -17796.5, -11771.5, -11771.5, -9361.5, -6951.5, -4541.5];
  const bins = binned(values);
  assert.equal(bins.reduce((n, b) => n + b[2], 0), values.length);
  assert.ok(bins[0][0] <= Math.min(...values) && bins[bins.length - 1][1] > Math.max(...values) && bins.length <= 26);
  const width = bins[0][1] - bins[0][0];
  assert.equal(width, 1000);
  for (const [a, b, n] of bins) assert.equal(n, values.filter((v) => v >= a && v < b).length, a + " to " + b);
  for (let i = 1; i < bins.length; i++) assert.equal(bins[i][0], bins[i - 1][1]);
});

test("one result alone is one bin, and no result none", () => {
  assert.deepEqual(binned([-50, -50]), [[-50, -50, 2]]);
  assert.deepEqual(binned([]), []);
  assert.equal(binned([0, 100]).reduce((n, b) => n + b[2], 0), 2);
});

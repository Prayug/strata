import assert from "node:assert/strict";
import { test } from "node:test";
import { placeOf, placeToRestore } from "./place";

function box(held: Record<string, string> = {}): Storage {
  const m = new Map(Object.entries(held));
  return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v), removeItem: (k: string) => void m.delete(k), clear: () => m.clear(), key: () => null, get length() { return m.size; } };
}
const NOW = Date.UTC(2026, 11, 24, 8), DAY = 86_400_000;
const last = (path: unknown, age = 1) => box({ "strata.last-place": JSON.stringify({ path, at: NOW - age * DAY }) });

test("Strata opens where it was left, once, and only from its first page", () => {
  const session = box();
  assert.equal(placeToRestore("/", NOW, last("/r/abc?trade=12&show=lost"), session), "/r/abc?trade=12&show=lost");
  assert.equal(placeToRestore("/", NOW, last("/r/abc"), session), null);          // the first page was asked for by hand
  assert.equal(placeToRestore("/library", NOW, last("/r/abc"), box()), null);     // a link was opened
});

test("an old, a foreign or an unreadable last place is not opened", () => {
  for (const s of [last("/r/abc", 31), last("//elsewhere.example/x"), last("https://elsewhere.example"), last(7), last("/"), box(), box({ "strata.last-place": "{" })]) assert.equal(placeToRestore("/", NOW, s, box()), null);
});

test("a filter is the same page, another finding is another one", () => {
  assert.equal(placeOf({ pathname: "/r/abc", search: "?show=lost&trade=3" }), "/r/abc");
  assert.equal(placeOf({ pathname: "/discover", search: "?q=gap&finding=f1" }), "/discover?finding=f1");
});

import assert from "node:assert/strict";
import { test } from "node:test";
import { patch } from "./choice";

const text = (q: string, c: Record<string, string | null | undefined>) => patch(new URLSearchParams(q), c).toString();

test("a choice is written, changed, and leaves the address when it is back at its default", () => {
  assert.equal(text("", { show: "lost" }), "show=lost");
  assert.equal(text("show=lost&trade=12", { show: "won" }), "show=won&trade=12");
  assert.equal(text("show=lost&trade=12", { show: null }), "trade=12");
  assert.equal(text("show=lost&trade=12", { show: "", trade: undefined }), "");
});

test("the other choices and the address it was given stay as they were", () => {
  const before = new URLSearchParams("a=1&b=2");
  assert.equal(patch(before, { b: "3" }).toString(), "a=1&b=3");
  assert.equal(before.toString(), "a=1&b=2");
});

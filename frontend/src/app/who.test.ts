import assert from "node:assert/strict";
import { test } from "node:test";
import { routeOf, whoFrom } from "./who";

const status = (x: unknown) => x as Parameters<typeof whoFrom>[0];

test("while it is not known who answers, a question is held and sent to nobody", () => {
  assert.equal(whoFrom(undefined, null).state, "checking");
  assert.equal(whoFrom(undefined, "The engine did not say.").state, "unknown");
  assert.equal(routeOf(whoFrom(undefined, null)), "hold");
  assert.equal(routeOf(whoFrom(undefined, "The engine did not say.")), "hold");
});

test("Claude Code that is chosen but not ready is never replaced by another answerer", () => {
  const w = whoFrom(status({ chosen: true, claude_code: { found: true, ready: false, signed_in: false, problem: "Claude Code is signed out.", what_to_do: "Sign in." }, otherwise: { kind: "provider", name: "Some paid model" } }), null);
  assert.deepEqual(w, { state: "blocked", why: "Claude Code is signed out.", next: "Sign in.", signIn: true });
  assert.equal(routeOf(w), "hold");
});

test("a question typed before the answer was known goes on only to the assistant that was chosen", () => {
  const claude = whoFrom(status({ chosen: true, claude_code: { found: true, ready: true, version: "2.1.358 (Claude Code)" } }), null);
  assert.deepEqual(claude, { state: "claude", name: "Claude Code 2.1.358" });
  assert.equal(routeOf(claude, true), "claude");
  const other = whoFrom(status({ chosen: false, claude_code: { found: true }, otherwise: { kind: "built_in", name: "Strata's own reader" } }), null);
  assert.equal(routeOf(other, false), "other");
  assert.equal(routeOf(other, true), "hold");
});

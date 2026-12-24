import assert from "node:assert/strict";
import { test } from "node:test";
import { why } from "./why";

test("a refused run says its reasons, not that there are some", () => {
  assert.equal(why({ message: "This cannot be calculated as it is.", problems: [{ message: "Option prices of SPY are stored from 2 Jan 2025 to 4 Dec 2026." }] }), "Option prices of SPY are stored from 2 Jan 2025 to 4 Dec 2026.");
  assert.equal(why({ message: "m", problems: [{ message: "One." }, { message: "One." }, { message: "Two." }] }), "One. Two.");
  assert.equal(why(new Error("Strata does not answer.")), "Strata does not answer.");
});

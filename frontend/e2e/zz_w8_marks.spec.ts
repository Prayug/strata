/* W8 (browser-test engineer): specs for four behaviours the last fix passes made, each named after the round-r2 finding it answers.
   - C-1 (users r2 A1): a study whose measure is not a percent (value_kind "number", unit_label "bp") shows its values in that unit and
     no "%" on any value; the only "%" left are shares of sessions and the name of the 95% range.
   - C-3 (users r2 B1): an older result's card shows ONE stale line, chosen by the server's `stale.level`, and the server's reasons
     behind "What changed"; never the general "May be out of date" beside it.
   - C-5 (users r2 A2), a futures account that went through zero, is tested on a real one in zz_v14_futures.spec.ts.
   - (A4, survival without a profit target: zz_v13_account.spec.ts "an account with no profit target is answered as survival..."
     already covers it against the real server; not repeated here.)
   The study and futures views are SYNTHETIC fixtures served with page.route (made-up numbers, symbols XYZ / ES), so they test what
   the page does with what the server sends, not the server's arithmetic (backend tests cover that: test_v13_fix7_futures2_account.py,
   test_v13_fix8_frontend_views.py). The card test uses a real seeded result and changes only its `stale` field. */
import { expect, test, type Page } from "@playwright/test";
import { seeded } from "./seeded";

/* ------------------------------------------------------------------------------------------- C-1: a measure in bp */
function bpView(id: string) {
  const METHOD = "whole 3-week blocks taken as the independent draws, 300 of them, with a cluster-robust standard error (synthetic)";
  const figure = { type: "statistics", n: 992, mean: -0.4, median: 0.17, std: 21.5, min: -135.23, max: 192.49,
    percentiles: { 10: -22.5, 25: -9.25, 75: 9.75, 90: 23.5 }, share_positive: 0.501, share_negative: 0.489, share_zero: 0.01, no_value: 0,
    mean_interval_95: [-1.75, 0.95], interval_method: METHOD };
  return {
    id, kind: "study", question: "SYNTHETIC: what is XYZ's average overnight move, in basis points?", symbol: "XYZ", status: "confirmed",
    created: "2026-12-11T00:00:00Z", engine_version: "7.2.3", headline: "synthetic", reading: "synthetic", parts: [], assumptions: [], conventions: [],
    notes: [], check: null, answer: { short: ["XYZ: an average of -0.40 bp over 992 sessions."] }, plan: { symbol: "XYZ" }, stale: null, neighbours: [],
    unconfirmed: null, backtest: null,
    study: {
      sessions: { in_period: 992 }, conditions: [], selected: 992, not_evaluable: 0,
      measures: [{ index: 0, label: "the average of the overnight move in basis points", type: "statistics", status: "confirmed",
        headline: "XYZ: an average of -0.40 bp (992 sessions).", figure, by_year: null, by_weekday: null, values: null,
        value_kind: "number", unit_label: "bp" }],
      insight: { findings: [], groups: [] },
    },
  };
}

async function serveStudy(page: Page, id: string, view: unknown) {
  await page.route(new RegExp(`/api/lib/results/${id}(/.*)?(\\?.*)?$`), async (route) => {
    const url = new URL(route.request().url());
    const rest = url.pathname.slice(`/api/lib/results/${id}`.length);
    if (!rest) return route.fulfill({ json: view });
    if (rest === "/sessions") return route.fulfill({ json: { total: 1, rows: [{ date: "2020-03-12", outcome: "hit", value: -90.86 }] } });
    return route.fulfill({ status: 404, json: { detail: "synthetic fixture: not served" } });
  });
}

test("a study whose measure is in basis points shows its values in bp and no % on any value (C-1, users r2 A1)", async ({ page }) => {
  await serveStudy(page, "synthetic-bp", bpView("synthetic-bp"));
  await page.goto("/r/synthetic-bp");
  const figs = page.getByTestId("statistics-figures");
  for (const t of ["-0.40 bp", "-1.75 bp to 0.95 bp", "Standard deviation", "21.50 bp", "-135.23 bp", "192.49 bp"]) await expect(figs).toContainText(t);
  for (const t of ["-0.40%", "21.50%", "-135.23%", "192.49%"]) await expect(page.getByTestId("result")).not.toContainText(t);
  // every "%" still on the page is a share of sessions (50.1%, 48.9%, 1.0%) or the name of the 95% range: none is a value
  const text = await page.getByTestId("result").innerText();
  const percents = [...new Set(text.match(/[-+]?\d[\d.,]*\s?%/g) ?? [])];
  for (const p of percents) expect(["95%", "50.1%", "48.9%", "1.0%"], `"${p}" on a study measured in bp`).toContain(p.replace(/\s/g, ""));
});

/* ---------------------------------------------------------------------- C-3: an older result's card, one stale line */
let rid = "";
test.beforeAll(async ({ request }) => { test.setTimeout(300_000); rid = (await seeded(request)).study; });

const SID = "e2e0w8card01";
async function conversationWithOneCard(page: Page, id: string, stale: unknown) {
  const iso = new Date().toISOString();
  const turn = { n: 1, question: "Stand-in question (w8)", status: "done", text: "Stand-in answer.", steps: [], results: [id], error: null,
    figures_check: null, seconds: 3, started: iso, model: "opus", usage: null };
  await page.route(/\/api\/ask(\/|$|\?)/, async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === `/api/ask/${SID}`) return route.fulfill({ json: { id: SID, title: turn.question, created: iso, running: false, turns: [turn] } });
    if (url.pathname === "/api/ask/status") {
      return route.fulfill({ json: { engine: "claude_code", chosen: true,
        claude_code: { found: true, version: "0.0.0", signed_in: true, ready: true, problem: null, what_to_do: null } } });
    }
    return route.fulfill({ status: 404, json: { detail: "not in this stand-in" } });
  });
  // V14: a result stands in a conversation as one line with its conclusion, read from the result itself, not from its card
  await page.route(`**/api/lib/results/${id}`, async (route) => {
    const res = await route.fetch();
    await route.fulfill({ response: res, json: { ...(await res.json()), stale } });
  });
}

test("an older result's card shows one stale line by the server's level, and its reasons behind What changed (C-3, users r2 B1)", async ({ page }) => {
  const reasons = ["(synthetic) It was calculated by engine 7.1.0; the current engine is 7.2.3."];
  await conversationWithOneCard(page, rid, { engine: "7.1.0", current: "7.2.3", level: "older", reasons, can_rerun: true });
  await page.goto(`/c/${SID}`);
  const card = page.getByTestId("turn-result");
  await expect(card).toHaveCount(1);
  const line = card.getByTestId("card-stale");
  await expect(line).toHaveCount(1);
  await expect(line).toHaveAttribute("data-level", "older");
  await expect(line).toContainText("Made with an earlier version; no known mistake applies");
  await expect(card).not.toContainText("May be out of date");
  await expect(card).not.toContainText("May change: a correction made since applies");
  await expect(line).toHaveAttribute("title", /engine 7\.1\.0/);  // V14: the reasons in full stand on the result's own page
});

test("a card whose result a later correction affects says that one line instead (C-3)", async ({ page }) => {
  await conversationWithOneCard(page, rid, { engine: "7.1.0", current: "7.2.3", level: "affected",
    reasons: ["(synthetic) The engine now prices a late exit differently."], can_rerun: true });
  await page.goto(`/c/${SID}`);
  const line = page.getByTestId("turn-result").getByTestId("card-stale");
  await expect(line).toHaveCount(1);
  await expect(line).toHaveAttribute("data-level", "affected");
  await expect(line).toContainText("May change: a correction made since applies to it");
  await expect(page.getByTestId("turn-result")).not.toContainText("Made with an earlier version");
  await expect(page.getByTestId("turn-result")).not.toContainText("May be out of date");
});

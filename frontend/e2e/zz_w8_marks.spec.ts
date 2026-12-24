/* W8 (browser-test engineer): specs for four behaviours the last fix passes made, each named after the round-r2 finding it answers.
   - C-1 (users r2 A1): a study whose measure is not a percent (value_kind "number", unit_label "bp") shows its values in that unit and
     no "%" on any value; the only "%" left are shares of sessions and the name of the 95% range.
   - C-3 (users r2 B1): an older result's card shows ONE stale line, chosen by the server's `stale.level`, and the server's reasons
     behind "What changed"; never the general "May be out of date" beside it.
   - C-5 (users r2 A2): a futures result whose account went through zero says so in its headline (the server puts its wiped_words
     first: futures/web.py), and the account section says it again where the account is drawn.
   - (A4, survival without a profit target: zz_v13_account.spec.ts "an account with no profit target is answered as survival..."
     already covers it against the real server; not repeated here.)
   The study and futures views are SYNTHETIC fixtures served with page.route (made-up numbers, symbols XYZ / ES), so they test what
   the page does with what the server sends, not the server's arithmetic (backend tests cover that: test_v13_fix7_futures2_account.py,
   test_v13_fix8_frontend_views.py). The card test uses a real seeded result and changes only its `stale` field. */
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const DIR = process.env.E2E_DATA_DIR!;
const backend = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../backend");
const venv = path.join(backend, ".venv/bin/python");
const python = process.env.STRATA_PYTHON || (fs.existsSync(venv) ? venv : "python");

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
async function savedResult(request: APIRequestContext): Promise<string | null> {
  const r = await request.get("/api/lib/entries?q=XYZ&limit=50");
  if (!r.ok()) return null;
  const e = ((await r.json()).entries as any[]).find((x) => x.ref.startsWith("result:"));
  return e ? e.ref.slice(7) : null;
}

let rid: string | null = null;
test.beforeAll(async ({ request }) => {
  test.setTimeout(300_000);
  rid = await savedResult(request);
  if (!rid) {
    // run alone (without zz_v12 before it): store the seeded V12 results first
    execFileSync(python, ["-m", "tests.e2e_seed", "--v12", DIR], { cwd: backend, stdio: "pipe", timeout: 280_000 });
    rid = await savedResult(request);
  }
});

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
  expect(rid, "the seed holds a saved result").toBeTruthy();
  const reasons = ["(synthetic) It was calculated by engine 7.1.0; the current engine is 7.2.3."];
  await conversationWithOneCard(page, rid!, { engine: "7.1.0", current: "7.2.3", level: "older", reasons, can_rerun: true });
  await page.goto(`/c/${SID}`);
  const card = page.getByTestId("turn-result");
  await expect(card).toHaveCount(1);
  const line = card.getByTestId("card-stale");
  await expect(line).toHaveCount(1);
  await expect(line).toHaveAttribute("data-level", "older");
  await expect(line).toContainText("Made with an earlier engine; no known correction applies");
  await expect(card).not.toContainText("May be out of date");
  await expect(card).not.toContainText("May change: a correction made since applies");
  await expect(line).toHaveAttribute("title", /engine 7\.1\.0/);  // V14: the reasons in full stand on the result's own page
});

test("a card whose result a later correction affects says that one line instead (C-3)", async ({ page }) => {
  expect(rid).toBeTruthy();
  await conversationWithOneCard(page, rid!, { engine: "7.1.0", current: "7.2.3", level: "affected",
    reasons: ["(synthetic) The engine now prices a late exit differently."], can_rerun: true });
  await page.goto(`/c/${SID}`);
  const line = page.getByTestId("turn-result").getByTestId("card-stale");
  await expect(line).toHaveCount(1);
  await expect(line).toHaveAttribute("data-level", "affected");
  await expect(line).toContainText("May change: a correction made since applies to it");
  await expect(page.getByTestId("turn-result")).not.toContainText("Made with an earlier engine");
  await expect(page.getByTestId("turn-result")).not.toContainText("May be out of date");
});

/* ---------------------------------------------------------------- C-5: a futures account that went through zero */
const WIPED = "The account was wiped out on 4 Dec 2026: closed trades took it from $50,000 to -$1,147.00 (trade 3); later trades could not have "
  + "been placed, and as this was the last trade of the test, none is in the figures.";

function futuresResult(id: string) {
  // SYNTHETIC futures backtest (symbol ES, three made-up trades); the headline is composed as futures/web.py composes it (wiped_words first)
  const trades = [
    { id: 1, pnl: -20000, trade_date: "2026-12-02" }, { id: 2, pnl: -21000, trade_date: "2026-12-03" }, { id: 3, pnl: -10147, trade_date: "2026-12-04" },
  ].map((t, i) => ({ ...t, contract: "ESZ2026", side: "long", contracts: 10, entry_exchange: null, exit_exchange: null, entry_ny: "09:35", exit_ny: "15:55",
    entry_time: `${t.trade_date}T14:35:00Z`, exit_time: `${t.trade_date}T20:55:00Z`, entry_price: 6000 + i, exit_price: 5960 + i, stop_price: null, target_prices: [],
    points: -40, ticks: -160, gross: t.pnl, costs: 0, commission: 0, slippage: 0, mfe: null, mae: null, exit_reason: "session_end", entry_reason: null,
    ambiguous: false, linked_to: null, minutes: 380, session: "regular", weekday: "Wed", after_wiped_out: false }));
  return {
    result_id: id, kind: "backtest", status: "confirmed", symbol: "ES", question: "SYNTHETIC: ES long at the open, ten contracts", created: "2026-12-11T00:00:00Z",
    headline: `${WIPED} Over 3 trades this lost $51,147.00 after costs.`, reading: "synthetic", parts: [], assumptions: [], conventions: [], series: null,
    period: { first: "2026-12-02", last: "2026-12-04" }, notes: [], plan: { kind: "backtest", symbol: "ES" },
    check: { agree: true, method: "synthetic", trades_compared: 3 }, exchange_zone: "America/Chicago",
    spec: { root: "ES", name: "E-mini S&P 500", point_value: 50, tick_size: 0.25, tick_value: 12.5 },
    sample: { in_period: 3, used: 3, stored: 3, short_history: true, short_history_dates: 3 },
    figures: { trades: 3, net_pnl: -51147, gross_pnl: -51147, before_costs: -51147, total_costs: 0, commission: 0, slippage: 0, win_rate_percent: 0,
      average_trade: -17049, average_winner: null, average_loser: -17049, max_drawdown_dollars: 51147 },
    equity: [{ trade_date: "2026-12-02", equity: 30000 }, { trade_date: "2026-12-03", equity: 9000 }, { trade_date: "2026-12-04", equity: -1147 }],
    trades, by_session: [], by_weekday: [], engine_version: "7.2.3",
    account: { start: 50000, start_is_default: true, start_known: true, start_words: "$50,000, Strata's default (synthetic)", ended: -1147,
      drawdown_dollars: 51147, drawdown_percent: 102.3, drawdown_basis: "the largest fall from a peak of the account on closed trades, as a percentage of the starting account",
      wiped_out: { date: "2026-12-04", equity: -1147, trade_id: 3, time: "2026-12-04T20:55:00Z" }, after_wiped_out: [], later_trades: 0, later_net: 0,
      wiped_words: WIPED, margin_note: "Margin is not modelled (synthetic)." },
  };
}

test("a futures result whose account went through zero says so in its headline and where the account is drawn (C-5, users r2 A2)", async ({ page }) => {
  const id = "synthetic-fut-wiped";
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.route(new RegExp(`/api/lib/results/${id}(\\?.*)?$`), (route) => route.fulfill({ json: {
    id, kind: "backtest", asset_class: "future", question: "SYNTHETIC: ES long at the open, ten contracts", symbol: "ES", status: "confirmed",
    created: "2026-12-11T00:00:00Z", engine_version: "7.2.3", plan: { kind: "backtest", symbol: "ES" }, stale: null, neighbours: [] } }));
  await page.route(new RegExp(`/api/futures/results/${id}(\\?.*)?$`), (route) => route.fulfill({ json: futuresResult(id) }));
  await page.goto(`/r/${id}`);
  const lead = page.getByTestId("futures-result-lead");
  await expect(lead).toContainText("The account was wiped out on 4 Dec 2026");
  await expect(lead).toContainText("Over 3 trades this lost");
  await expect(page.getByTestId("futures-wiped-out")).toContainText("closed trades took it from $50,000 to -$1,147.00");
  await expect(page.getByTestId("futures-account-basis")).toContainText("102.3% of the starting account");
  expect(errors, "no page error").toEqual([]);
});

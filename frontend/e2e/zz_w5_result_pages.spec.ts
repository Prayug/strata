/* V13 round r1, second pass: the options backtest page.
   - How many trades each rule closed (profit target, stop, planned exit time ...) is the server's count (`exit_reasons` on the
     backtest view); the page shows it and filters the trade list by the rule each row names (`exit_reason`). It never counts
     the rows itself: without `exit_reasons` there is no count and no filter per rule.
   - A withheld result never shows its unconfirmed values, not even as raw JSON (triage rank 10). The patch to Result.tsx it
     waited for is applied (w6-frontend), so it runs.
   The view and the rows are the seeded SYNTHETIC XYZ backtest of tests.e2e_seed --v12; the reasons, their counts and the
   withheld record are added here by stand-in routes. Nothing here is real data. */
import { expect, test } from "@playwright/test";
import { moneyAxis, moneyAxisFor } from "../src/pages/v12/format";
import { open } from "./open";
import { seeded } from "./seeded";

let backtest = "";
test.beforeAll(async ({ request }) => {
  test.setTimeout(300_000);
  backtest = (await seeded(request)).call;
});

// the stand-in reason of row i: every third row a stop, the rest the profit target (synthetic, for this test only)
const reasonOf = (i: number) => (i % 3 === 0 ? "stop_loss" : "profit_target");

async function withReasons(page: import("@playwright/test").Page, sendCounts: boolean) {
  // what the server counts over every trade of the result; the stand-in counts the same stand-in reasons, before the page opens
  const rows = (await (await page.request.get(`/api/lib/results/${backtest}/trades`)).json()).rows as any[];
  const stops = rows.filter((_, i) => reasonOf(i) === "stop_loss").length;
  const counts = [{ reason: "profit_target", label: "profit target", count: rows.length - stops }, { reason: "stop_loss", label: "stop", count: stops }];
  await page.route(`**/api/lib/results/${backtest}/trades`, async (route) => {
    const res = await route.fetch();
    const body = await res.json();
    // engine 7.2.3 (w6-backend): a row carries the server's own words for its exit (`exit_words`), which the table shows in place
    // of its own wording of `exit_reason`, so the stand-in reason is put in those words as well
    body.rows = body.rows.map((r: any, i: number) => ({ ...r, exit_reason: reasonOf(i), exit_words: reasonOf(i) === "stop_loss" ? "stop, on time" : "profit target, on time" }));
    await route.fulfill({ response: res, json: body });
  });
  await page.route(`**/api/lib/results/${backtest}`, async (route) => {
    const res = await route.fetch();
    const view = await res.json();
    if (sendCounts) view.backtest = { ...view.backtest, exit_reasons: counts };
    await route.fulfill({ response: res, json: view });
  });
  return counts;
}

test("the count of trades per rule is the server's, and each rule filters the trade list", async ({ page }) => {
  const [target, stop] = await withReasons(page, true);
  await page.goto(`/r/${backtest}?view=table`);
  await open(page, "bt-exits-fold");
  const table = page.getByTestId("trades-list"), filter = page.getByTestId("trades-reason-filter");
  await expect(table).toBeVisible();
  expect(stop.count, "the seed has at least one stand-in stop").toBeGreaterThan(0);
  const exits = page.getByTestId("exits-reasons");
  await expect(exits).toContainText(`By the rule that closed them: ${target.count} profit target · ${stop.count} stop`);
  const total = target.count + stop.count;

  // the list's own filter, the count beside each rule
  await expect(filter.locator("option")).toHaveText(["Closed by any rule", `profit target (${target.count})`, `stop (${stop.count})`]);
  await filter.selectOption("stop_loss");
  await expect(page.getByTestId("trades-count")).toContainText(`${stop.count} of ${total} shown`);
  await expect(table.getByTestId("trade-row")).toHaveCount(stop.count);
  for (const row of await table.getByTestId("trade-row").all()) await expect(row).toContainText("Stop, ");
  await filter.selectOption("");
  await expect(table.getByTestId("trade-row")).toHaveCount(total);

  // "How were the trades closed?" sets the same filter
  await exits.getByTestId("exits-reason-profit_target").click();
  await expect(filter).toHaveValue("profit_target");
  await expect(page.getByTestId("trades-count")).toContainText(`${target.count} of ${total} shown`);
});

test("without the server's count per rule the page shows none and counts nothing itself", async ({ page }) => {
  await withReasons(page, false);
  await page.goto(`/r/${backtest}?view=table`);
  await open(page, "bt-exits-fold");
  // the rows name their rule ...
  await expect(page.getByTestId("trade-row").filter({ hasText: "Stop, " }).first()).toBeVisible();
  // ... but no count or filter per rule is made up from them
  await expect(page.getByTestId("trades-reason-filter")).toHaveCount(0);
  await expect(page.getByTestId("exits-reasons")).toHaveCount(0);
});

// Round r1 #263: a settled leg's value (against the official close) beside the chart's last one-minute price read as a
// contradiction; the drawer says why they can differ, and only when a leg was settled.
test("a trade with a leg settled at expiration says the settlement uses the official close", async ({ page }) => {
  let settle = true;
  await page.route(new RegExp(`/api/lib/results/${backtest}/trades/\\d+$`), async (route) => {
    const res = await route.fetch();
    const v = await res.json();
    if (settle) v.legs = (v.legs ?? []).map((l: any, i: number) => (i === 0 ? { ...l, exit_basis: "expiration_value" } : l));
    else v.legs = (v.legs ?? []).map((l: any) => ({ ...l, exit_basis: null, exit_reason: "time_exit" }));
    await route.fulfill({ response: res, json: v });
  });
  await page.goto(`/r/${backtest}?trade=1`);
  await expect(page.getByTestId("trade-settle-note")).toContainText("worth what the official closing price makes it");
  await expect(page.getByTestId("trade-numbers")).toContainText("at expiration");
  settle = false;
  await page.getByTestId("open-prev").or(page.getByTestId("open-next")).first().click();
  await expect(page.getByTestId("open-trade")).not.toHaveAttribute("data-trade", "1");
  await expect(page.getByTestId("trade-settle-note")).toHaveCount(0);
});

// Round r1 #264: "Lost money", then the "After costs" heading, put the smallest loss first and read as "sorting did nothing";
// the heading was a columnheader role on a button, so it could not be found as a button either.
test("sorting the losing trades by After costs puts the worst loss first, and the heading is a button", async ({ page }) => {
  await page.goto(`/r/${backtest}?view=table`);
  await page.getByTestId("trades-loss").click();
  await page.getByTestId("sort-pnl").click();
  await expect(page.getByRole("columnheader", { name: /After costs/ })).toHaveAttribute("aria-sort", "ascending");
  const amounts = (await page.getByTestId("trade-row").allTextContents())
    .map((t) => Number((/([+-])\$([\d,]+\.\d\d)/.exec(t) ?? ["", "+", "NaN"]).slice(1).join("").replace(/,/g, "")));
  expect(amounts.length, "the seed has losing trades").toBeGreaterThan(1);
  expect(amounts.every((x) => x < 0)).toBe(true);
  expect(amounts).toEqual([...amounts].sort((a, b) => a - b));
  // and with every trade shown, the first click puts the best first
  await page.getByTestId("trades-all").click();
  await page.getByRole("button", { name: /^Order by Date/ }).click();
  await page.getByRole("button", { name: /^Order by After costs/ }).click();
  await expect(page.getByRole("columnheader", { name: /After costs/ })).toHaveAttribute("aria-sort", "descending");
});

// The account chart's axis (a canvas, so its formatter is checked here, in Node): a $9 move on a $100,000 account was
// written "$100K" at every tick (round r1 #335). Over a small range the ticks are whole dollars, or cents below $5.
test("the account chart's axis writes ticks that can be told apart over a small range", () => {
  expect([100_000, 100_002, 100_004].map(moneyAxis)).toEqual(["$100K", "$100K", "$100K"]); // the defect, kept as it is
  const small = moneyAxisFor(100_000, 100_009);
  expect([100_000, 100_002, 100_004].map(small)).toEqual(["$100,000", "$100,002", "$100,004"]);
  expect(moneyAxisFor(100_000, 100_003)(100_001.5)).toBe("$100,001.50");
  expect(moneyAxisFor(-100_009, -100_000)(-100_002)).toBe("-$100,002");
  // a wide range, or an account under $10,000, keeps the short form
  expect(moneyAxisFor(90_000, 130_000)).toBe(moneyAxis);
  expect(moneyAxisFor(5_000, 5_009)).toBe(moneyAxis);
});

// The patch to frontend/src/pages/v12/Result.tsx (w5-backtestpage R1) is applied (w6-frontend), so this runs (it was test.fixme).
test("a withheld backtest shows none of its unconfirmed values, not even as raw JSON", async ({ page, request }) => {
  const FAKE = "e2ew5withhd1";
  const real = await (await request.get(`/api/lib/results/${backtest}`)).json();
  const view = {
    ...real, id: FAKE, status: "withheld", backtest: null, study: null,
    headline: "Withheld: a check of this backtest failed.",
    answer: { lead: "This result is withheld: a check of its trades failed, so it has no figures.", points: [] },
    check: { agree: false, method: "audit", line: "A check of the trades' exits failed.", failed: [{ name: "exits", detail: "" }] },
    notes: [], coverage: null,
    // synthetic unconfirmed values, distinctive enough to be found anywhere on the page
    unconfirmed: { net_pnl: 7335.41, p_value: 0.228, trades: 71, what_this_is: "values of a calculation whose check failed" },
  };
  await page.route(`**/api/lib/results/${FAKE}`, (r) => r.fulfill({ json: view }));
  await page.goto(`/r/${FAKE}`);
  await expect(page.getByTestId("withheld")).toBeVisible();
  await expect(page.getByTestId("unconfirmed")).toHaveCount(0);
  for (const s of ["7335.41", "7,335", "0.228", "net_pnl", "p_value"]) await expect(page.locator("body")).not.toContainText(s);
});

/* The older run page (/results/<id>): a call exercised into shares holds the shares' value as buying power, and the page said
   "Max BP used $58,354, 58% of equity" for a one-call strategy with no word why (round r1 #248). A SYNTHETIC run with the
   fields the page reads; the count of exercises is the record's own (diagnostics.exercises). */
test("the older run page says a run's largest buying power can come from an exercise into shares", async ({ page }) => {
  const dates = ["2024-12-20", "2024-12-23"];
  const run = (id: string, exercises: number) => ({
    id, kind: "backtest", status: "done", name: "synthetic call exercised into shares", config: {}, summary: { mode: "trades" }, error: null,
    result: {
      metrics: { trades: 1, net_pnl: 12, warnings: [], total_commissions: 1, total_slippage: 1, max_bp_used: 58354, max_capital_utilization: 0.58 },
      meta: { pricing: "trades", synthetic: false, sessions: 2, runtime_seconds: 1, config_hash: "0", dataset_versions: { SPY: "v" },
        events_version: "e", engine_version: "7.2.0", execution: {}, capital: {}, data_quality: { missing_sessions: 0 }, benchmark: "SPY" },
      config: { start: dates[0], end: dates[1], capital: { initial_capital: 100000, cash_benchmark_rate: 0 }, strategies: [{}] },
      series: { dates, equity: [100000, 100012], benchmark: [null, null], cash: [100000, 100000], drawdown: [0, 0], rolling_sharpe: [null, null],
        bp_used: [58354, 0], greeks: { delta: [0, 0], gamma: [0, 0], theta: [0, 0], vega: [0, 0] }, vix: [null, null], open_positions: [1, 0], monthly: [] },
      distributions: {}, breakdowns: {}, diagnostics: { skipped_entries: {}, exercises },
    },
  });
  for (const [id, n] of [["e2ew5exerc01", 1], ["e2ew5exerc00", 0]] as const) {
    await page.route(`**/api/runs/${id}`, (r) => r.fulfill({ json: run(id, n) }));
    await page.route(`**/api/backtests/${id}/trades`, (r) => r.fulfill({ json: [] }));
  }
  await page.goto("/results/e2ew5exerc01");
  await expect(page.getByText("58% of equity · 1 exercise into shares")).toBeVisible();
  await page.goto("/results/e2ew5exerc00");
  await expect(page.getByText("58% of equity", { exact: true })).toBeVisible();
  await expect(page.getByText(/exercise into shares/)).toHaveCount(0);
});

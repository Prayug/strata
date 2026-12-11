/* V13 round r1: the older run pages under /results must never crash or go blank.
   - A research backtest that stopped to ask (summary.outcome "needs_decision", status "done", no result: the server sends
     it that way by design) crashed /results/<id> with "Cannot read properties of undefined (reading 'metrics')". The page
     now says it has no result, why it stopped and which choices it offered, and links the raw record.
   - A record whose shape the page does not expect is caught by the result page's error boundary: it says what failed and
     links the raw record instead of React Router's developer error page.
   Both use stand-in routes (page.route) with SYNTHETIC records shaped like the stored ones; nothing here is real data. */
import { expect, test } from "@playwright/test";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const backend = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../backend");
const venv = path.join(backend, ".venv/bin/python");
const python = process.env.STRATA_PYTHON || (fs.existsSync(venv) ? venv : "python");

const STOPPED = {
  id: "e2ew4nodec01", kind: "backtest", status: "done", name: "synthetic put spread that stopped to ask", strategy_id: null,
  config: { strategies: [] }, config_hash: "0000000000000000", dataset_versions: {}, engine_version: "7.0.2", synthetic: 0,
  progress: 1, message: "complete", error: "interrupted: server restarted while the job was running",
  summary: {
    outcome: "needs_decision", mode: "historical", symbols: ["SPY"],
    decision: {
      reason: "None of the 12 qualifying sessions has usable bid/ask quotes (synthetic reason for this test).",
      choices: [
        { id: "mode:trades", label: "Use option trade prices instead", kind: "mode", detail: "Execute on observed option trade prints." },
        { id: "mode:study", label: "Run the market study on the underlying", kind: "mode", detail: "Not the option position's profit or loss." },
      ],
    },
  },
  created_at: "2026-11-28T02:06:35+00:00",
};

test("a backtest that stopped to ask opens as a page that says it has no result, and why", async ({ page }) => {
  await page.route(`**/api/runs/${STOPPED.id}`, (r) => r.fulfill({ json: STOPPED }));
  await page.goto(`/results/${STOPPED.id}`);
  const box = page.getByTestId("run-no-result");
  await expect(box).toBeVisible();
  await expect(box).toContainText("stopped before any trade was simulated, so it has no result");
  await expect(box).toContainText("None of the 12 qualifying sessions has usable bid/ask quotes");
  await expect(box).toContainText("Use option trade prices instead");
  await expect(box).toContainText("interrupted: server restarted");
  await expect(box.getByRole("link", { name: "Open the raw stored record" })).toHaveAttribute("href", `/api/runs/${STOPPED.id}`);
  await expect(page.getByText("Unexpected Application Error")).toHaveCount(0);
  await expect(page.getByText("Net P&L")).toHaveCount(0); // no figure is drawn for a run that has none
});

test("the run list marks a run that stopped to ask instead of showing an empty period", async ({ page }) => {
  await page.route("**/api/backtests?*", (r) => r.fulfill({ json: [{ ...STOPPED, config: undefined }] }));
  await page.goto("/results");
  await expect(page.getByText("NO RESULT: STOPPED TO ASK")).toBeVisible();
});

test("a stored record of an unexpected shape shows what failed and the raw record, never a developer error page", async ({ page }) => {
  const odd = { ...STOPPED, id: "e2ew4shape01", summary: {}, error: null, result: { metrics: { trades: 1 }, meta: {}, config: {} } };
  await page.route(`**/api/runs/${odd.id}`, (r) => r.fulfill({ json: odd }));
  await page.goto(`/results/${odd.id}`);
  const box = page.getByTestId("result-failed");
  await expect(box).toBeVisible();
  await expect(box).toContainText(`This page could not show result ${odd.id}`);
  await expect(box.getByRole("link", { name: "Open the raw stored record" })).toHaveAttribute("href", `/api/runs/${odd.id}`);
  await expect(page.getByText("Unexpected Application Error")).toHaveCount(0);
});

/* The trade list of a confirmed backtest (the seeded synthetic XYZ fixture of tests.e2e_seed --v12): an exit filled at the
   minute its rule fired is "on time", never "at the planned time" (which read as "held to the planned exit" on stopped
   trades), the rule that closed it is named when the row carries it, and the price columns say what their number is. */
test.describe("trade list words", () => {
  let backtest = "";
  test.beforeAll(async ({ request }) => {
    test.setTimeout(300_000);
    execFileSync(python, ["-m", "tests.e2e_seed", "--v12", process.env.E2E_DATA_DIR!], { cwd: backend, stdio: "pipe", timeout: 280_000 });
    const r = await request.get("/api/lib/entries?q=XYZ&limit=50");
    const entries: any[] = (await r.json()).entries.filter((e: any) => e.ref.startsWith("result:"));
    const heads = await Promise.all(entries.map(async (e) => (await request.get(`/api/lib/results/${e.ref.slice(7)}`)).json()));
    backtest = heads.find((h) => h.kind === "backtest" && h.status === "confirmed")?.id ?? "";
    expect(backtest, "the seed holds a confirmed backtest").toBeTruthy();
  });

  test("an on-time stop is called on time and named as the stop; the price columns explain their sign", async ({ page }) => {
    await page.route(`**/api/lib/results/${backtest}/trades*`, async (route) => {
      const res = await route.fetch();
      const body = await res.json();
      // the row as a server with the exit reason would send it (the reason is added here; the rest is the seed's own row)
      // engine 7.2.3 (w6-backend): a row also carries the server's own words for its exit (`exit_words`), which the table shows
      // in place of its own wording; they are left out here, so that this checks the page's wording for a row without them
      body.rows = body.rows.map(({ exit_words: _w, ...r }: any) => ({ ...r, exit_kind: "on_time", exit_label: "at the planned time", exit_reason: "stop_loss" }));
      // and one row as a two-leg credit spread whose net price the server signs (a credit negative)
      // round r2 A13 (w7-backtestpage): the exit net is signed as the position was opened, so a buy-back of a sold spread is negative and
      // is money paid: a debit. The fixture said exit_price 0.1 (money received), which the page now rightly reads as "credit $0.10".
      body.rows[0] = { ...body.rows[0], entry_price: -0.06, exit_price: -0.1,
        legs: [{ side: "sell", contracts: 1, strike: 484, right: "P", kind: "option" }, { side: "buy", contracts: 1, strike: 479, right: "P", kind: "option" }] };
      await route.fulfill({ response: res, json: body });
    });
    await page.goto(`/r/${backtest}`);
    const table = page.getByTestId("trades-table");
    await expect(table).toBeVisible();
    await expect(table.getByTestId("trade-row").first()).toContainText("Stop, on time");
    await expect(table).not.toContainText("at the planned time");
    await expect(table.getByRole("columnheader", { name: "Price in" })).toHaveAttribute("title", /not their sum/);
    await expect(table.getByText("credit $0.06")).toHaveCount(1);
    await expect(table.getByText("debit $0.10")).toHaveCount(1);
  });
});

/* The older run page of a backtest filled on recorded option trades: its badge says trade prints, never "observed quotes",
   and the trade flags are words, not code. A SYNTHETIC run with the fields the page reads, nothing more. */
test("a run filled on trade prints is badged as such and its flags are words", async ({ page }) => {
  const id = "e2ew4trades1";
  const dates = ["2024-02-01", "2024-02-02"];
  const run = {
    id, kind: "backtest", status: "done", name: "synthetic call bought on trade prints", config: {}, summary: { mode: "trades" }, error: null,
    notices: ["(synthetic) A correction made since applies to this run."],  // recheck E: the run page's notice line
    result: {
      metrics: { trades: 1, net_pnl: -10, warnings: [], total_commissions: 1, total_slippage: 1 },
      meta: { pricing: "trades", synthetic: false, sessions: 2, runtime_seconds: 1, config_hash: "0", dataset_versions: { SPY: "v" },
        events_version: "e", engine_version: "7.2.0", execution: {}, capital: {}, data_quality: { missing_sessions: 0 }, benchmark: "SPY" },
      config: { start: dates[0], end: dates[1], capital: { initial_capital: 100000, cash_benchmark_rate: 0 }, strategies: [{}] },
      series: { dates, equity: [100000, 99990], benchmark: [null, null], cash: [100000, 100000], drawdown: [0, 0], rolling_sharpe: [null, null],
        bp_used: [0, 0], greeks: { delta: [0, 0], gamma: [0, 0], theta: [0, 0], vega: [0, 0] }, vix: [null, null], open_positions: [0, 0], monthly: [] },
      distributions: {}, breakdowns: {}, diagnostics: { skipped_entries: {} },
    },
  };
  const trade = { id: 1, entry_ts: 1706797800, exit_ts: 1706817600, entry_time: "2024-02-01T10:30", exit_time: "2024-02-01T16:00", legs: [],
    entry_dte: 0, short_delta: null, units: 1, entry_cash: -100, pnl: -10, return_on_risk: -0.1, mfe: 0, mae: -10, holding_minutes: 330,
    entry_vix: null, exit_reason: "time_exit", flags: ["trade_based_fill", "stale_quotes"] };
  await page.route(`**/api/runs/${id}`, (r) => r.fulfill({ json: run }));
  await page.route(`**/api/backtests/${id}/trades`, (r) => r.fulfill({ json: [trade] }));
  await page.goto(`/results/${id}`);
  await expect(page.getByText("HISTORICAL OPTIONS · TRADE PRINTS (NO BID/ASK)")).toBeVisible();
  await expect(page.getByText("OBSERVED QUOTES")).toHaveCount(0);
  // recheck E: the page said "This run may be out of date." where its Library row says "May change: a correction made since applies to
  // it" (STALE_LINE3.affected, the level the Library gives exactly these runs): one wording for both
  await expect(page.getByTestId("run-notices")).toContainText("May change: a correction made since applies to it. (synthetic) A correction made since applies to this run.");
  await expect(page.getByTestId("run-notices")).not.toContainText("This run may be out of date.");
  await page.getByRole("tab", { name: /Trades/ }).click();
  await expect(page.getByText("filled at a recorded trade (no bid/ask); a price used was old")).toBeVisible();
  await expect(page.getByText("trade_based_fill stale_quotes")).toHaveCount(0);
});

/* V13 final walk (w9shell): /results/<id> said "This run is marked finished, but no result is stored for it" of discovery, graph,
   experiment, optimization and fills-check runs that do have a stored result; and a cancelled run showed a red error box
   "Run cancelled: cancelled". SYNTHETIC records through stand-in routes. */
test("a finished run of a kind this page does not draw says its result is stored and where it is drawn, never that none is stored", async ({ page }) => {
  const opt = { ...STOPPED, id: "e2ew9opt0001", kind: "optimization", name: "synthetic parameter search", summary: {}, error: null, result: { trials: [] } };
  const graph = { ...STOPPED, id: "e2ew9graph01", kind: "graph", name: "synthetic research plan", summary: {}, error: null, config: { session: "e2ew9sess001" } };
  await page.route(`**/api/runs/${opt.id}`, (r) => r.fulfill({ json: opt }));
  await page.route(`**/api/runs/${graph.id}`, (r) => r.fulfill({ json: graph }));
  await page.goto(`/results/${opt.id}`);
  const box = page.getByTestId("run-other-kind");
  await expect(box).toContainText("This run is a parameter search, and its result is stored. This page draws backtests and studies only");
  await expect(box.getByRole("link", { name: "its own page" })).toHaveAttribute("href", `/optimize/${opt.id}`);
  await expect(page.getByText("no result is stored")).toHaveCount(0);
  await page.goto(`/results/${graph.id}`);
  await expect(box).toContainText("This run is a research plan");
  await expect(box.getByRole("link", { name: "the notebook it was made in" })).toHaveAttribute("href", "/ask/e2ew9sess001");
  await expect(page.getByText("no result is stored")).toHaveCount(0);
});

test("a cancelled run says so calmly, how far it had got, and that nothing was stored", async ({ page }) => {
  const run = { ...STOPPED, id: "e2ew9cancel1", status: "cancelled", progress: 0.632, message: "cancelled", error: null, summary: {} };
  await page.route(`**/api/runs/${run.id}`, (r) => r.fulfill({ json: run }));
  await page.goto(`/results/${run.id}`);
  await expect(page.getByTestId("run-cancelled")).toContainText("This run was cancelled before it finished, at 63%. Nothing was stored");
  await expect(page.getByText("Run cancelled: cancelled")).toHaveCount(0);
});

test("a fills check names the notebook tab that draws it, or says that no page draws it; an interrupted run prints its error, not its last progress", async ({ page }) => {
  // recheck F: the page said the check is shown "with the backtest it checks ... (its Performance tab)" and linked /results/<backtest>, which
  // draws no fills check: only a notebook's Execution tab does (lab/Report.tsx ExecutionCheck)
  const target = { ...STOPPED, id: "e2ew11bt0001", summary: {}, error: null, config: { session: "e2ew11sess01" } };
  const orphan = { ...STOPPED, id: "e2ew11bt0002", summary: {}, error: null, config: {} };
  const check = (id: string, t: string) => ({ ...STOPPED, id, kind: "hires", name: "synthetic fills check", summary: { status: "ran" }, error: null, config: { target: t } });
  for (const r of [target, orphan, check("e2ew11hr0001", target.id), check("e2ew11hr0002", orphan.id)]) await page.route(`**/api/runs/${r.id}`, (x) => x.fulfill({ json: r }));
  await page.goto("/results/e2ew11hr0001");
  const where = page.getByTestId("run-other-kind-where");
  await expect(where).toContainText("under that backtest's Execution tab");
  await expect(where.getByRole("link", { name: "the notebook that ran the backtest it checks" })).toHaveAttribute("href", "/ask/e2ew11sess01");
  await expect(where).not.toContainText("Performance tab");
  await page.goto("/results/e2ew11hr0002");
  // the last check: the page must not claim that no notebook is recorded or that no page draws the check (a notebook can have run the
  // backtest without the backtest's record naming it); it says only what it knows
  await expect(where).toContainText("Only a notebook draws a fills check, under the Execution tab of the backtest it checks (e2ew11bt0002). This page cannot say which notebook that is: the backtest's own record does not name one.");
  await expect(where).toContainText("The raw stored record (the link on this page) holds its summary.");
  await expect(where).not.toContainText("No page draws it");
  await expect(where).not.toContainText("no notebook is recorded");
  await expect(where.getByRole("link")).toHaveCount(0);
  // recheck G: "Run error: session 2021-12-27 (501/1496)" was the last progress message printed as the error
  const failed = { ...STOPPED, id: "e2ew11int001", status: "error", message: "session 2021-12-27 (501/1496)", summary: {} };
  await page.route(`**/api/runs/${failed.id}`, (x) => x.fulfill({ json: failed }));
  await page.goto(`/results/${failed.id}`);
  await expect(page.getByText("Run error: interrupted: server restarted while the job was running")).toBeVisible();
  await expect(page.getByText("Where it stopped: session 2021-12-27 (501/1496)")).toBeVisible();
  await expect(page.getByText("Run error: session 2021-12-27")).toHaveCount(0);
});

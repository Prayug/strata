/* V13 round r1, last frontend pass (w6).
   - A withheld result shows none of its unconfirmed values anywhere, not even as raw JSON (triage rank 10).
   - A backtest that made no trade (view.empty) shows what was skipped and why, and no zero-dollar statistic.
   - Engine 7.2.3 fields (w6-FIELDS): the costs section prints the server's sentence on the prices targets and stops are checked on
     and the average slippage per share; a trade row says how it was closed in the server's `exit_words`; the trade drawer says a
     late stop in the server's `exit.note`, and the page adds no words of its own to it.
   - The trade drawer's body takes the focus, so PageDown scrolls it (#333).
   - /r/<a lab id> opens the lab's page (users r1 A12).
   The view and the rows are the seeded SYNTHETIC XYZ backtest of tests.e2e_seed --v12; every engine 7.2.3 field, the withheld
   record and the lab id are stand-ins sent by routes. Nothing here is real data. */
import { expect, test } from "@playwright/test";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const backend = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../backend");
const venv = path.join(backend, ".venv/bin/python");
const python = process.env.STRATA_PYTHON || (fs.existsSync(venv) ? venv : "python");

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

test("a withheld backtest shows none of its unconfirmed values, not even as raw JSON", async ({ page, request }) => {
  const FAKE = "e2ew6withhd1";
  const real = await (await request.get(`/api/lib/results/${backtest}`)).json();
  const view = {
    ...real, id: FAKE, status: "withheld", backtest: null, study: null,
    headline: "Withheld: a check of this backtest failed.",
    answer: { lead: "This result is withheld: a check of its trades failed, so it has no figures.", points: [] },
    check: { agree: false, method: "audit", line: "A check of the trades' exits failed.", failed: [{ name: "exits", detail: "" }] },
    notes: [], coverage: null,
    unconfirmed: { net_pnl: 7335.41, p_value: 0.228, trades: 71, what_this_is: "values of a calculation whose check failed" },
  };
  await page.route(`**/api/lib/results/${FAKE}`, (r) => r.fulfill({ json: view }));
  await page.goto(`/r/${FAKE}`);
  await expect(page.getByTestId("withheld")).toBeVisible();
  await expect(page.getByTestId("unconfirmed")).toHaveCount(0);
  for (const s of ["7335.41", "7,335", "0.228", "net_pnl", "p_value"]) await expect(page.locator("body")).not.toContainText(s);
});

test("a backtest that made no trade shows what was skipped and no zero-dollar figure", async ({ page }) => {
  await page.route(`**/api/lib/results/${backtest}`, async (route) => {
    const res = await route.fetch();
    const view = await res.json();
    view.empty = true;
    view.backtest = { ...view.backtest, figures: { ...view.backtest.figures, net_pnl: 0, max_drawdown_dollars: 0, max_drawdown_percent: 0, trades: 0 },
      entries: { ...view.backtest.entries, moments: 3, trades: 0, skipped: [{ reason: "no contract met the strike rule", count: 3 }] } };
    await route.fulfill({ response: res, json: view });
  });
  await page.goto(`/r/${backtest}`);
  await expect(page.getByTestId("backtest-view")).toHaveAttribute("data-empty", "true");
  await expect(page.getByTestId("bt-skipped")).toContainText("no contract met the strike rule");
  await expect(page.getByTestId("backtest-figures")).toHaveCount(0);
  await expect(page.getByTestId("bt-costs")).toHaveCount(0);
  await expect(page.getByTestId("trades-table")).toHaveCount(0);
  await expect(page.getByTestId("backtest-view")).not.toContainText("largest fall from a peak");
});

test("engine 7.2.3: the costs say what targets and stops were checked on, and the rows and the drawer say a late stop in the server's words", async ({ page }) => {
  const WORDS = "Targets and stops are checked on recorded prices; slippage is charged on the fills.";
  const late = { reason: "stop_loss", rule: "stop", reached_time: "13:43", carried_out_time: "13:54", minutes_later: 11, waited_for: ["575 put"],
    beyond_level_dollars: 96, words: "reached 13:43, carried out 11 minutes later: the 575 put had not traded" };
  const NOTE = "The stop was reached at 13:43 on the legs' last known prices; the 575 put had not traded in the five minutes before, so it was " +
    "carried out 11 minutes later, at 13:54, the first minute every leg had a recent trade. It was carried out $96.00 beyond the stop's level (at recorded prices).";
  await page.route(`**/api/lib/results/${backtest}`, async (route) => {
    const res = await route.fetch();
    const view = await res.json();
    view.backtest = { ...view.backtest, trigger_basis: "recorded", trigger_basis_words: WORDS,
      slippage_per_share: { dollars: 0.004689, cents: 0.469, dollars_a_contract: 0.4689, basis: "engine" },
      costs: { ...view.backtest.costs, slippage: Math.max(1, view.backtest.costs.slippage) } };
    await route.fulfill({ response: res, json: view });
  });
  await page.route(`**/api/lib/results/${backtest}/trades`, async (route) => {
    const res = await route.fetch();
    const body = await res.json();
    body.rows = body.rows.map((r: any, i: number) => (i === 0
      ? { ...r, exit_kind: "delayed", exit_reason: "stop_loss", exit_words: `stop, ${late.words}`, exit_late: late }
      : { ...r, exit_words: "planned closing time, on time", exit_late: null }));
    await route.fulfill({ response: res, json: body });
  });
  await page.route(new RegExp(`/api/lib/results/${backtest}/trades/\\d+$`), async (route) => {
    const res = await route.fetch();
    const v = await res.json();
    v.exit = { ...v.exit, kind: "delayed", label: "carried out late", note: NOTE, late_price_exit: late };
    v.row = { ...v.row, exit_words: `stop, ${late.words}`, exit_late: late };
    await route.fulfill({ response: res, json: v });
  });
  await page.goto(`/r/${backtest}`);
  await expect(page.getByTestId("bt-trigger-basis")).toHaveText(WORDS);
  await expect(page.getByTestId("bt-slippage-per-share")).toHaveText("Slippage charged on the fills averaged $0.0047 a share (0.47 cents), $0.47 a contract.");
  const rows = page.getByTestId("trades-table").getByTestId("trade-row");
  await expect(rows.first()).toContainText("Stop, reached 13:43, carried out 11 minutes later: the 575 put had not traded");
  await expect(rows.nth(1)).toContainText("Planned closing time, on time");
  await rows.first().click();
  await expect(page.getByTestId("trade-exit")).toHaveText(NOTE);
  await expect(page.getByTestId("trade-exit-block")).not.toContainText("later than planned");
});

test("the trade drawer's body has the focus, so PageDown scrolls it", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 560 });
  await page.goto(`/r/${backtest}`);
  await page.getByTestId("trade-row").first().click();
  await expect(page.getByTestId("trade-exit-block")).toBeAttached();
  const body = page.locator(".v12-sheet-body");
  await expect.poll(() => body.evaluate((e) => document.activeElement === e)).toBe(true);
  expect(await body.evaluate((e) => e.scrollHeight > e.clientHeight), "the drawer is taller than the window").toBe(true);
  await page.keyboard.press("PageDown");
  await expect.poll(() => body.evaluate((e) => e.scrollTop)).toBeGreaterThan(0);
});

test("an address /r/<lab id> opens the lab's page; an unknown id still says there is no such result", async ({ page }) => {
  await page.route("**/api/lab/page-of/e2ew6labid01", (r) => r.fulfill({ json: { page: "/discover" } }));
  await page.goto("/r/e2ew6labid01");
  await expect(page).toHaveURL(/\/discover$/);
  await page.goto("/r/e2ew6nothing1");
  await expect(page.getByTestId("result-missing")).toContainText("There is no saved result with the id");
});

/* W9 (result pages, the last fix pass): what the final walk of 11 Dec found on the result pages and the Library, each test named
   after the behaviour it pins down.
   - C-C: a result whose only reason is that sessions were stored after it ("data") says that, not "a correction made since applies";
     the Library's filter offers "may change (new data)".
   - C-D: the Library's "not out of date" filter lists no entry that carries `stale` (an older run its own page calls out of date).
   - C-E: "Change and run again" answered by an identical stored record (`reused: true`) opens it and says so in one line.
   - results-shell D7: a result run again shows its main figures and the earlier record's side by side.
   - stored D: an older backtest that did not record how its trades were closed does not call every trade "on time".
   - results-shell D10: "Where did the money go?" gives the server's figures to the cent.
   Every changed field is SYNTHETIC, served with page.route over the seeded XYZ results (tests.e2e_seed --v12): these test what the
   page does with what the server sends, not the server's arithmetic. */
import { expect, test, type APIRequestContext, type Page, type Route } from "@playwright/test";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const DIR = process.env.E2E_DATA_DIR!;
const backend = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../backend");
const venv = path.join(backend, ".venv/bin/python");
const python = process.env.STRATA_PYTHON || (fs.existsSync(venv) ? venv : "python");

let study = "";
let backtest = "";

async function findSaved(request: APIRequestContext) {
  const r = await request.get("/api/lib/entries?q=XYZ&limit=50");
  expect(r.ok()).toBeTruthy();
  const entries: any[] = (await r.json()).entries.filter((e: any) => e.ref.startsWith("result:"));
  const heads = await Promise.all(entries.map(async (e) => (await request.get(`/api/lib/results/${e.ref.slice(7)}`)).json()));
  study = heads.find((h) => h.kind === "study" && h.status === "confirmed")?.id ?? "";
  backtest = heads.find((h) => h.kind === "backtest" && h.status === "confirmed")?.id ?? "";
  expect(study && backtest, "the seed holds a confirmed study and a confirmed backtest").toBeTruthy();
}

test.beforeAll(async ({ request }) => {
  test.setTimeout(300_000);
  execFileSync(python, ["-m", "tests.e2e_seed", "--v12", DIR], { cwd: backend, stdio: "pipe", timeout: 280_000 });
  await findSaved(request);
});

/** The result view of `id` as the server sends it, changed by `edit` (SYNTHETIC fields). */
async function editView(page: Page, id: string, edit: (v: any) => any) {
  await page.route(new RegExp(`/api/lib/results/${id}(\\?.*)?$`), async (route: Route) => {
    const res = await route.fetch();
    await route.fulfill({ response: res, json: edit(await res.json()) });
  });
}

test("a result whose only reason is sessions stored after it says so, not that a correction applies (C-C)", async ({ page }) => {
  await editView(page, backtest, (v) => ({ ...v, stale: { engine: v.engine_version, current: v.engine_version, level: "data", can_rerun: true,
    reasons: ["(synthetic) Its period has no end date, and 4 sessions were stored after its last one."] } }));
  await page.goto(`/r/${backtest}`);
  const note = page.getByTestId("stale-note");
  await expect(note).toContainText("This result may change: sessions were stored after it was made.");
  await expect(note).not.toContainText("a correction made since applies");
  await expect(note).not.toContainText("earlier engine");
});

test("the Library says 'may change (new data)' and its 'not out of date' filter lists no entry that carries stale (C-C, C-D)", async ({ page }) => {
  let marked: string[] = [];
  await page.route(/\/api\/lib\/entries(\?.*)?$/, async (route) => {
    const res = await route.fetch();
    const body = await res.json();
    const results = body.entries.filter((e: any) => e.ref.startsWith("result:"));
    expect(results.length).toBeGreaterThan(1);
    // SYNTHETIC: one result whose sessions were stored after it, one older entry its own page calls out of date
    marked = [results[0].ref, results[1].ref];
    body.entries = body.entries.map((e: any) => (e.ref === results[0].ref
      ? { ...e, title: `W9DATA ${e.title}`, stale: { engine: "7.2.4", current: "7.2.4", level: "data", can_rerun: true, reasons: ["(synthetic) 4 sessions were stored after its last one."] } }
      : e.ref === results[1].ref
        ? { ...e, title: `W9AFFECTED ${e.title}`, stale: { engine: null, current: "7.2.4", level: "affected", can_rerun: false, reasons: ["(synthetic) This run may be out of date."] } }
        : { ...e, stale: null }));
    await route.fulfill({ response: res, json: body });
  });
  await page.goto("/library");
  await expect(page.getByText(/^W9DATA /)).toBeVisible();
  const row = page.getByTestId("entry").filter({ hasText: "W9DATA" });
  await expect(row.getByTestId("entry-stale")).toHaveAttribute("data-level", "data");
  await expect(row.getByTestId("entry-stale")).toContainText("May change: sessions were stored after it was made");
  const filter = page.getByTestId("filter-stale");
  await expect(filter.locator("option", { hasText: "may change (new data)" })).toHaveCount(1);
  await filter.selectOption({ label: "no" });
  await expect(page.getByTestId("entry").first()).toBeVisible();
  await expect(page.getByTestId("entry").filter({ hasText: "W9DATA" })).toHaveCount(0);
  await expect(page.getByTestId("entry").filter({ hasText: "W9AFFECTED" })).toHaveCount(0);
  await expect(page.getByTestId("entry").getByTestId("entry-stale")).toHaveCount(0);
  expect(marked.length).toBe(2);
});

test("a run answered by an identical stored record opens it and says the question was already answered (C-E)", async ({ page }) => {
  let runs = 0;
  // SYNTHETIC: the engine's answer that an identical current record (the seeded study) is stored
  await page.route("**/api/plan/run", (route) => { runs++; return route.fulfill({ json: { result_id: study, status: "confirmed", headline: "stand-in", reused: true } }); });
  await page.goto(`/r/${backtest}`);
  await page.getByTestId("run-again-open").getByRole("button", { name: "Change and run again" }).click();
  await page.getByTestId("run-again-body").getByTestId("run-again-from").fill("2024-01-01");
  await page.getByTestId("run-again-check").click();
  await expect(page.getByTestId("run-again-run")).toBeEnabled();
  await page.getByTestId("run-again-run").click();
  await page.waitForURL((u) => u.pathname.endsWith(`/r/${study}`));
  await expect(page.getByTestId("result-reused")).toContainText("This exact question was already answered on");
  expect(runs).toBe(1);
  // opened by its address (no run behind it), the same page says nothing of the kind (a reload of the same history entry keeps
  // its state, and the line, which is still true then; a new visit has none)
  await page.goto("/library");
  await page.goto(`/r/${study}`);
  await expect(page.getByTestId("result-question")).toBeVisible();
  await expect(page.getByTestId("result-reused")).toHaveCount(0);
});

test("a result run again shows its main figures beside the earlier record's, from the two records (results-shell D7)", async ({ page }) => {
  const EARLIER = "aaaaaaaaaaaa";
  const real = await (await page.request.get(`/api/lib/results/${backtest}`)).json();
  const fromEntry = { ref: `result:${EARLIER}`, kind: "backtest", title: "SYNTHETIC earlier result", headline: "", symbol: "XYZ", status: "confirmed",
    created: "2026-12-07T21:03:00Z", source: "website", source_label: "", href: `/r/${EARLIER}`, group: "", seq: null, uses: [], consulted: [] };
  await editView(page, backtest, (v) => ({ ...v, neighbours: { ...v.neighbours, run_again_from: fromEntry } }));
  // SYNTHETIC earlier record: the seeded backtest with other figures and a stale note
  await page.route(new RegExp(`/api/lib/results/${EARLIER}(\\?.*)?$`), (route) => route.fulfill({ json: { ...real, id: EARLIER,
    stale: { engine: null, current: "7.2.4", level: "affected", can_rerun: true, reasons: ["(synthetic) a correction"] },
    backtest: { ...real.backtest, figures: { ...real.backtest.figures, trades: 706 }, costs: { ...real.backtest.costs, net: 5988 } } } }));
  await page.goto(`/r/${backtest}`);
  const line = page.getByTestId("lineage-figures");
  await expect(line).toContainText("The earlier result: 706 trades, +$5,988.00 after costs.");
  await expect(line).toContainText(`This one: ${real.backtest.figures.trades} trades`);
  await expect(line.getByRole("link", { name: "the earlier result" })).toHaveAttribute("href", `/r/${EARLIER}`);
});

test("an older backtest that did not record how its trades were closed does not call them on time (stored D)", async ({ page }) => {
  await editView(page, backtest, (v) => ({ ...v, engine_version: null,
    stale: { engine: null, current: "7.2.4", level: "affected", can_rerun: true,
      reasons: ["Its trades do not record how each one was closed (on time, at an older price, at settlement), when the exit was decided, or how old each price was: engine 7.1.0 records them. (synthetic)"] } }));
  await page.route(new RegExp(`/api/lib/results/${backtest}/trades(\\?.*)?$`), async (route) => {
    const res = await route.fetch();
    const body = await res.json();
    body.rows = body.rows.map(({ exit_price_age_seconds: _a, ...r }: any) => ({ ...r, exit_kind: "on_time", exit_label: "at the planned time",
      exit_reason: "time_exit", exit_words: "planned closing time, on time" }));
    await route.fulfill({ response: res, json: body });
  });
  await page.goto(`/r/${backtest}`);
  const table = page.getByTestId("trades-table");
  await expect(table.getByTestId("trade-row").first()).toContainText("Planned closing time; how it was carried out was not recorded");
  await expect(table).not.toContainText("Planned closing time, on time");
  await expect(page.getByTestId("result")).not.toContainText("Every trade was closed on time");
  await expect(page.getByTestId("result")).toContainText("was not recorded by the engine that made this result");
});

test("Where did the money go? gives the server's figures to the cent (results-shell D10)", async ({ page }) => {
  // SYNTHETIC costs of a loss over $10,000 (the final walk's Strategy D, 3% slippage)
  await editView(page, backtest, (v) => ({ ...v, backtest: { ...v.backtest, costs: { before_costs: -2908, slippage: 7117.32, commissions: 988.4,
    net: -11013.72, profitable_before_costs: false, profitable_after_costs: false } } }));
  await page.goto(`/r/${backtest}`);
  const costs = page.getByTestId("bt-costs");
  await expect(costs).toContainText("made the loss $11,013.72");
  await expect(costs).toContainText("-$11,013.72");
  await expect(costs).not.toContainText("$11,014");
});

test("a result run again from an identical plan says that nothing was changed, whatever the earlier title says (recheck J)", async ({ page }) => {
  // recheck J: /r/30babe0c4459 read "Run again from <title> (changed: ... -1 → -2) (date)", which read as this run's change, although the
  // two records' plans are identical. SYNTHETIC earlier record: the seeded backtest under another id and title.
  const EARLIER = "bbbbbbbbbbbb";
  const real = await (await page.request.get(`/api/lib/results/${backtest}`)).json();
  const fromEntry = { ref: `result:${EARLIER}`, kind: "backtest", title: "SYNTHETIC earlier (changed: commission per contract ($): 0 → 0.65)", headline: "",
    symbol: "XYZ", status: "confirmed", created: "2026-12-07T21:03:00Z", source: "website", source_label: "", href: `/r/${EARLIER}`, group: "", seq: null, uses: [], consulted: [] };
  await editView(page, backtest, (v) => ({ ...v, neighbours: { ...v.neighbours, run_again_from: fromEntry } }));
  let earlierPlan: any = real.plan;
  await page.route(new RegExp(`/api/lib/results/${EARLIER}(\\?.*)?$`), (route) => route.fulfill({ json: { ...real, id: EARLIER, plan: earlierPlan } }));
  await page.goto(`/r/${backtest}`);
  const line = page.getByTestId("lineage-source");
  await expect(line).toContainText("Nothing was changed: the plan is the same as that result's, and it was calculated again.");
  // a plan that differs is not called the same
  earlierPlan = { ...real.plan, synthetic_difference: 1 };
  await page.reload();
  await expect(line).toContainText("Run again from SYNTHETIC earlier");
  await expect(page.getByTestId("lineage-same-plan")).toHaveCount(0);
});

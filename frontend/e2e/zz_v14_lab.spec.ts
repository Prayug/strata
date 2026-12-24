/* The lab's pages (/discover). The seeded server has an empty lab (the first test reads it as it is); the others answer the lab's
   routes with made-up payloads through page.route: their figures describe no market. */
import { expect, test, type Page } from "@playwright/test";

const VERDICT: Record<string, [string, string, string, string, string]> = {
  Rejected: ["failed", "Did not hold up", "loss", "Lost money after costs", "It lost money after costs even in the years it was chosen on."],
  Inconclusive: ["open", "Could not be decided", "search", "Best of many tries", "It is the best of many settings that were tried."],
  "Promising but unvalidated": ["promising", "Made money on later years too, not proven", "waiting", "Final test not used", "It passed on the later years. The one final test on the newest years has not been used."],
};
const said = (cls: string) => { const [verdict, verdict_words, key, short, text] = VERDICT[cls]; return { name: "", verdict, verdict_words, why: [{ key, short, text, written: "" }], old_engine: null }; };
const SUMMARY = { families: 3, configurations: 412, candidates: 1, validated: 1, holdouts_spent: 0, findings: 2, investigations: 0,
  by_class: { Rejected: 1, Inconclusive: 0, Exploratory: 0, "Promising but unvalidated": 1, "Survived historical validation": 0, "Awaiting prospective validation": 0 },
  years: { development: ["2016-01-04", "2021-12-31"], validation: ["2022-01-03", "2024-12-31"], holdout: ["2025-01-02", "2026-12-10"] },
  investigation_limits: { defaults: { families: 8, configurations: 4000, seconds: 300, candidates_per_family: 3 }, hard_caps: { families: 12, configurations: 10000, seconds: 900, candidates_per_family: 3 }, max_grid: 2500 } };
const row = (id: string, cls: string, title: string) => ({ id, class: cls, title, family: id, team: "synthetic", investigation: null, symbol: "SPY", trials_family: 25, trials_program: 412,
  synthetic_data: true, holdout: "not evaluated", ...said(cls), find: `${id} ${title}`.toLowerCase(), reasons: [cls === "Rejected" ? "not positive on development after costs" : "validation the same sign but not significant"],
  dev_trades: 300, dev_mean_bp: cls === "Rejected" ? -1.5 : 4.2, dev_ci_bp: [1.1, 7.3], val_trades: cls === "Rejected" ? null : 150, val_mean_bp: cls === "Rejected" ? null : 2.1, holdout_mean_bp: null });
const split = (s: string, mean: number) => ({ split: s, evaluation: s === "development" ? "e0000001" : "e0000002", trades: 300, sessions: 1500, first: "2016-01-04", last: "2021-12-31",
  mean_bp: mean, ci_bp: [mean - 3, mean + 3], p_one_sided: 0.01, excess_mean_bp: mean - 0.5, excess_ci_bp: [mean - 4, mean + 2], excess_p: 0.03,
  placebo: { p: 0.01, mean_bp: 0.2, range_95: [-2, 2], draws: 1000 }, mean_bp_2x: mean - 1, mean_bp_4x: mean - 3, mean_bp_optimistic: mean, win_rate: 0.55, profit_factor: 1.3,
  max_drawdown_bp: 300, worst_day_bp: -120, exits: { time: 300 }, time: "2026-12-11T12:00:00+00:00", data_fingerprint: "synthetic:abc" });
const FULL = { said: said("Promising but unvalidated"), record: { id: "f-good", classification: "Promising but unvalidated", classification_reasons: ["validation the same sign but not significant"], hypothesis: "Synthetic: a planted gap-down drift.",
  mechanism: "Planted in the synthetic bars.", rules: { symbol: "SPY", kind: "intraday", entry: { type: "time", at: 1 }, direction: "long", filters: [{ feature: "gap_bp", max: -20 }], exit: { at: 60 } },
  family: "f-good", team: "synthetic", configurations_tested_family: 25, configurations_tested_program: 412, synthetic_data: true, candidate: "c-1", failure_modes: ["Synthetic."],
  sensitivity: { stability: { stable: true, share_positive: 1, neighbours: 4, own_over_median: 1.2 }, family_wise: { spa_p: 0.01 } }, limitations: "Synthetic test record." },
  splits: [split("development", 4.2), split("validation", 2.1)], charts: { per_year: [], cumulative: [], heatmap: null, cost_stress: null },
  holdout: { available: true, confirm: "evaluate the holdout once", status: null, candidate: "c-1" } };

const usdSplit = (s: string, mean: number, net: number) => ({ split: s, evaluation: `T/${s === "development" ? "e0000187" : "e0000247"}`, trades: 180, sessions: 241, first: "2024-01-18",
  last: "2024-12-31", period_basis: "evaluation_period", mean_bp: null, ci_bp: null, p_one_sided: null, excess_mean_bp: null, excess_ci_bp: null, excess_p: null, placebo: null,
  mean_bp_2x: null, mean_bp_4x: null, mean_bp_optimistic: null, win_rate: 0.711, profit_factor: 1.87, max_drawdown_bp: null, worst_day_bp: null, exits: null, time: null,
  data_fingerprint: null, unit: "usd", mean, ci: [mean - 18.6, mean + 18.6], p_value: 0.0015, p_kind: "two_sided_t", mean_2x: null, mean_4x: null, excess_mean: null,
  excess_ci: null, worst: -480.82, worst_kind: "trade", max_drawdown: 865.71, net_total: net });
const OPTIONS = { said: said("Inconclusive"), record: { id: "o-1", classification: "Inconclusive", classification_reasons: ["synthetic reason"], hypothesis: "Synthetic: an options plan.",
  rules: { kind: "options_plan", plan: {} }, family: "o-1", team: "synthetic", configurations_tested_family: 40, configurations_tested_program: 40, synthetic_data: true },
  splits: [usdSplit("development", 30.42, 5475.05), usdSplit("validation", 21.99, 4969.94)],
  charts: { per_year: [], cumulative: [{ split: "development", evaluation: "T/e0000187", sessions: 241, x: [0, 240], x_kind: "session_index", y_bp: null, unit: "usd", y: [0, 5475.05] }],
            heatmap: null, heatmap_missing: "options", cost_stress: null },
  holdout: { available: false, confirm: null, status: null, candidate: "c-1" }, unit: "usd", validation: "ok", validation_reason: null,
  read_only: "this record can be read but not added to (synthetic)", rerun: { available: false, reason: "read_only", detail: "this record can be read but not added to (synthetic)" },
  listed: { row: "o-1", merged_into: null, also_recorded_as: ["o-1-family"] } };
const bpSplit = { split: "development", evaluation: "T/e0000791", trades: 1179, sessions: 1511, first: "2016-01-04", last: "2021-12-31", mean_bp: 3.39, ci_bp: [-0.66, 7.85],
  p_one_sided: 0.062, excess_mean_bp: 3.39, excess_ci_bp: [-0.69, 7.97], excess_p: 0.06, placebo: null, mean_bp_2x: 2.39, mean_bp_4x: 0.39, mean_bp_optimistic: 3.39,
  win_rate: 0.537, profit_factor: 1.1, max_drawdown_bp: 1585, worst_day_bp: -309, exits: null, time: null, data_fingerprint: "synthetic:abc", unit: "bp", mean: 3.39, ci: [-0.66, 7.85] };
const REFUSED = { said: said("Rejected"), record: { id: "b-1", classification: "Rejected", classification_reasons: ["indistinguishable from zero on development"], hypothesis: "Synthetic: a refused validation.",
  rules: { symbol: "SPY", kind: "intraday", entry: { type: "time", at: 30 }, direction: "long", exit: { at: "eod" } }, family: "b-1", team: "synthetic",
  configurations_tested_family: 1, configurations_tested_program: 40, synthetic_data: true },
  splits: [bpSplit], charts: { per_year: [], cumulative: [], heatmap: null, heatmap_missing: "single_configuration", cost_stress: null },
  holdout: { available: false, confirm: null, status: null, candidate: null }, unit: "bp", validation: "refused",
  validation_reason: "The custom signal 'synthetic' changed its entries when bars after the decision were replaced: it reads the future",
  read_only: null, rerun: { available: true, reason: null, detail: null }, listed: { row: "b-1", merged_into: null, also_recorded_as: [] } };


const claude = (page: Page, chosen: boolean) => page.route("**/api/ask/status", (r) => r.fulfill({ json: { chosen, provider: chosen ? "claude_code" : null, claude_code: { found: true, ready: true, version: "test" } } }));
async function stub(page: Page, summary: Record<string, unknown> = {}, rows: Record<string, unknown>[] = [row("f-good", "Promising but unvalidated", "Synthetic: a planted gap-down drift."), row("f-bad", "Rejected", "Synthetic: an idea that failed.")], posted: unknown[] = []) {
  await page.route("**/api/lab/summary", (r) => r.fulfill({ json: { ...SUMMARY, ...summary } }));
  await page.route("**/api/lab/findings?*", (r) => r.fulfill({ json: { findings: rows, total: rows.length, trials_program: 412 } }));
  await page.route("**/api/lab/findings/*", (r) => { const id = r.request().url().split("/").at(-1); return r.fulfill({ json: id === "o-1" ? OPTIONS : id === "b-1" ? REFUSED : FULL }); });
  await page.route("**/api/lab/findings/f-good/holdout", async (r) => {
    posted.push(r.request().postDataJSON());
    await r.fulfill({ json: { finding: "f-good", candidate: "c-1", holdout: {}, class_before: "Promising but unvalidated", class: "Survived historical validation", reasons: [] } });
  });
  await page.route("**/api/lab/rerun/**", (r) => r.fulfill({ status: 405, json: { detail: "Method Not Allowed" } }));
  await page.route("**/api/lab/investigations", (r) => r.fulfill({ json: { investigations: [] } }));
}
/** Opens one part of an idea's page. */
const part = async (page: Page, id: string) => { const p = page.getByTestId(id); if (!(await p.evaluate((e) => (e as HTMLDetailsElement).open))) await p.locator("summary").first().click(); return p; };

test("an empty lab says so and offers to look into something", async ({ page }) => {
  await page.goto("/discover");
  await expect(page.getByTestId("dv-summary")).toContainText("The lab has not tried anything yet.");
  await expect(page.getByTestId("dv-finding-rows")).toHaveCount(0);
  await expect(page.getByTestId("dv-ask")).toBeVisible();
});

test("option ideas are said to rest on the years they were tried on, which are not those of the share ideas", async ({ page }) => {
  await stub(page, { option_years: { development: ["2024-01-18", "2024-12-31"], validation: ["2025-01-02", "2025-12-31"], holdout: ["2026-01-02", "2026-12-10"] }, option_ideas: 22, findings: 181 }, [row("f-good", "Promising but unvalidated", "Synthetic: a planted gap-down drift.")]);
  await page.goto("/discover");
  const said = page.getByTestId("dv-summary");
  await expect(said).toContainText("An idea about shares was chosen on 2016 to 2021, and the best were tried once more on 2022 to 2024.");
  await expect(said).toContainText("The 22 option ideas rest on less: chosen on 2024, tried once more on 2025.");
});

test("the conclusion comes first; an idea is found by verdict, by reason and by its everyday name; a failed one says why", async ({ page }) => {
  const pair = { ...row("cand-D-relvol-pair", "Inconclusive", "Synthetic: a pair."), name: "Relative volume pair", find: "cand d relvol pair relative volume pair" };
  await stub(page, {}, [row("f-good", "Promising but unvalidated", "Synthetic: a planted gap-down drift."), row("f-bad", "Rejected", "Synthetic: an idea that failed."), pair]);
  await page.goto("/discover");
  await expect(page.getByTestId("dv-summary")).toContainText("The lab tried 412 rules and found none that holds up.");
  await expect(page.getByTestId("dv-summary")).toContainText("Each idea was chosen on 2016 to 2021, and the best were tried once more on 2022 to 2024.");
  const rows = page.getByTestId("dv-finding-row");
  await expect(rows).toHaveCount(3);
  await page.getByTestId("dv-class-filter").selectOption("Rejected");
  await expect(rows).toHaveCount(1);
  await expect(rows).toContainText("Did not hold up");
  await expect(rows).toContainText("Lost money after costs");
  await page.getByTestId("dv-clear").click();
  await page.getByTestId("dv-reason-search").click();
  await expect(rows).toHaveCount(1);
  await expect(page).toHaveURL(/why=search/);
  await page.getByTestId("dv-clear").click();
  await page.getByTestId("dv-search").fill("relative volume");
  await expect(rows).toHaveCount(1);
  await expect(rows).toContainText("Relative volume pair");
});

test("each idea's figures are in the unit the server gives, and a refused try is not called an untried one", async ({ page }) => {
  const opt = { ...row("o-1", "Inconclusive", "Synthetic: an options structure."), dev_mean_bp: null, dev_ci_bp: null, val_mean_bp: null, dev_trades: 180, val_trades: 226, unit: "usd", dev_mean: 30.42, val_mean: 12.5, validation: "ok", validation_reason: null };
  const refused = { ...row("r-1", "Rejected", "Synthetic: a refused try."), unit: "bp", dev_mean: -1.5, val_mean: null, val_trades: null, validation: "refused", validation_reason: "the signal reads the session's close" };
  await stub(page, {}, [opt, refused]);
  await page.goto("/discover");
  const rows = page.getByTestId("dv-finding-row");
  await expect(rows.nth(0)).toContainText("+$30.42");
  await expect(rows.nth(0)).toContainText("+$12.50");
  await expect(rows.nth(0)).not.toContainText(" bp");
  await expect(rows.nth(1)).toContainText("−1.50 bp");
  await expect(rows.nth(1)).toContainText("refused");
  await expect(rows.nth(1)).not.toContainText("not tried");
  await expect(page.getByTestId("dv-units-note")).toContainText("1 bp is $1 for every $10,000 traded; option ideas are in dollars per trade");
});

test("Back from an idea keeps the filter, the search and the place in the list", async ({ page }) => {
  await stub(page, {}, Array.from({ length: 60 }, (_, i) => row(`f-${i}`, i % 2 ? "Rejected" : "Inconclusive", `Synthetic idea number ${i}`)));
  await page.goto("/discover");
  await page.getByTestId("dv-class-filter").selectOption("Rejected");
  await page.getByTestId("dv-search").fill("idea");
  await expect(page).toHaveURL(/class=Rejected/);
  await expect(page).toHaveURL(/q=idea/);
  const rows = page.getByTestId("dv-finding-row"), link = page.getByRole("link", { name: /Synthetic idea number 51/ });
  await link.scrollIntoViewIfNeeded();
  const before = await page.evaluate(() => document.getElementById("main")!.scrollTop);
  expect(before).toBeGreaterThan(500);
  await link.click();
  await expect(page).toHaveURL(/finding=f-51/);
  await page.goBack();
  await expect(page.getByTestId("dv-class-filter")).toHaveValue("Rejected");
  await expect(page.getByTestId("dv-search")).toHaveValue("idea");
  await expect(rows).toHaveCount(30);
  await expect.poll(() => page.evaluate(() => document.getElementById("main")!.scrollTop)).toBe(before);
  // the page's own way back leads to the same narrowed list
  await rows.first().getByRole("link").click();
  await page.getByTestId("dv-back").click();
  await expect(page).toHaveURL(/class=Rejected/);
});

test("the final test is used only after its consequence is acknowledged, with the server's own confirmation", async ({ page }) => {
  const posted: unknown[] = [];
  await stub(page, {}, undefined, posted);
  await page.goto("/discover?finding=f-good");
  await expect(page.getByTestId("dv-verdict")).toContainText("Made money on later years too, not proven.");
  await expect(page.getByTestId("dv-synthetic")).toBeVisible();
  await expect(page.getByTestId("dv-stretches")).toContainText("+2.10 bp");
  await expect(await part(page, "dv-splits")).toContainText("Validation");
  await part(page, "dv-holdout");
  await expect(page.getByTestId("dv-holdout-spend")).toBeDisabled();
  await page.getByTestId("dv-holdout-understood").check();
  await page.getByTestId("dv-holdout-spend").click();
  await expect(page.getByTestId("dv-holdout-result")).toContainText("Survived historical validation");
  expect(posted).toEqual([{ confirm: "evaluate the holdout once" }]);
});

test("a question for the lab goes to Claude and nowhere else", async ({ page }) => {
  await stub(page);
  const sent: any[] = [];
  await page.route("**/api/ask", async (r) => { sent.push(r.request().postDataJSON()); await r.fulfill({ json: { conversation: "stub-conv", turn: 1 } }); });
  await page.route("**/api/ask/stub-conv**", (r) => r.fulfill({ status: 404, json: { detail: "stub" } }));
  let notebook = 0;
  await page.route("**/api/lab/sessions**", (r) => { notebook += r.request().method() === "POST" ? 1 : 0; return r.continue(); });
  await claude(page, false);
  await page.goto("/discover");
  await page.getByTestId("dv-ask").fill("Do QQQ's opening-range breaks hold after a quiet day?");
  await page.getByTestId("dv-ask").press("Enter");
  await expect(page.getByText("No assistant is chosen, so a question cannot be asked here.")).toBeVisible();
  expect(sent).toHaveLength(0);
  await expect.poll(() => page.evaluate(() => localStorage.getItem("strata.draft.lab"))).toContain("after a quiet day?");
  await page.unroute("**/api/ask/status");
  await claude(page, true);
  await page.reload();
  await expect(page.getByTestId("dv-ask")).toHaveValue("Do QQQ's opening-range breaks hold after a quiet day?");
  await expect(page.getByTestId("answered-by")).toBeVisible();
  await page.getByTestId("dv-ask").press("Enter");
  await expect(page).toHaveURL(/\/c\/stub-conv$/);
  expect(sent).toHaveLength(1);
  expect(sent[0].text).toMatch(/^Investigate this with Strata's research lab, in its bounded discovery mode/);
  expect(sent[0].text).toContain("Do QQQ's opening-range breaks hold after a quiet day?");
  expect(notebook).toBe(0);
});

test("a record that can only be read says so, says what can be done, and offers no box", async ({ page }) => {
  const help = "This research record was put together from several research teams' own records. To ask questions of your own, quit Strata, then move the folder aside.";
  await stub(page, { read_only: "this copy's lab record is a merged program record", read_only_help: help });
  await page.goto("/discover");
  await expect(page.getByTestId("dv-read-only-top")).toBeVisible();
  await expect(page.getByTestId("dv-ask-read-only")).toContainText(help);
  await expect(page.getByTestId("dv-ask-read-only")).not.toContainText("merged program record");
  await expect(page.getByTestId("dv-ask")).toHaveCount(0);
});

test("beside a closed record a question can be asked: it is said where the answer is kept, and the ideas of one's own can be told apart", async ({ page }) => {
  const help = "The ideas that came with this record stay as they are: it is closed. What you ask is kept in a record of your own beside it, and is judged against everything tried in both.";
  await stub(page, { read_only: "this copy's lab record is a merged program record", read_only_help: help, can_ask: true, own: { findings: 1, investigations: 1, configurations: 9 } },
    [{ ...row("mine", "Inconclusive", "Synthetic: asked by the owner."), own: true }, { ...row("theirs", "Rejected", "Synthetic: of the closed record."), own: false }]);
  await page.goto("/discover");
  await expect(page.getByTestId("dv-read-only-top")).toHaveText("One of these ideas is your own. The others are a closed record that stays as it is.");
  await expect(page.getByTestId("dv-ask")).toBeVisible();
  await expect(page.getByTestId("dv-ask-own")).toHaveText(help);
  await expect(page.getByTestId("dv-ask-read-only")).toHaveCount(0);
  await page.getByTestId("dv-kind-filter").selectOption({ label: "Your own ideas" });
  await expect(page.getByTestId("dv-finding-row")).toHaveCount(1);
  await expect(page.getByTestId("dv-finding-row").first()).toContainText("yours");
});

test("an options idea is shown in dollars from its own backtest, and cannot be run again on a record that is only read", async ({ page }) => {
  await stub(page);
  await page.goto("/discover?finding=o-1");
  await expect(page.getByTestId("dv-stretches")).toContainText("+$30.42");
  await part(page, "dv-why");
  const answer = page.getByTestId("dv-answer");
  await expect(answer).toContainText("+$30.42 per trade after costs over 180 trades, 95% interval +$11.82 to +$49.02");
  await expect(answer).toContainText("On validation it made +$21.99 per trade over 180 trades");
  await expect(answer).not.toContainText(" bp");
  const table = await part(page, "dv-splits");
  await expect(table).toContainText("+$5,475.05");
  await expect(page.getByTestId("dv-split-table")).not.toContainText(" bp");
  await expect(await part(page, "dv-cumulative")).toContainText("it added up to +$5,475");
  await expect(await part(page, "dv-costs")).toContainText("holds no figures for this options plan at higher costs");
  await part(page, "dv-rerun");
  await expect(page.getByTestId("dv-rerun-button")).toBeDisabled();
  await expect(page.getByTestId("dv-rerun-unavailable")).toContainText("read-only");
  await part(page, "dv-assumptions");
  await expect(page.getByTestId("dv-also-recorded").getByRole("link", { name: "o-1-family" })).toBeVisible();
});

test("a refused try says so with its reason, and a request that could not run is not called a failed reproduction", async ({ page }) => {
  await stub(page);
  await page.goto("/discover?finding=b-1");
  await expect(page.getByText("Its try on later years was refused")).toContainText("it reads the future");
  await part(page, "dv-why");
  await expect(page.getByTestId("dv-validation-refused")).toContainText("attempted and refused");
  await expect(page.getByTestId("dv-answer")).not.toContainText("It was not taken to validation");
  await part(page, "dv-rerun");
  await page.getByTestId("dv-rerun-button").click();
  const res = page.getByTestId("dv-rerun-result");
  await expect(res).toContainText("It could not be run again, so nothing was compared");
  await expect(res).toContainText("nothing was compared. The engine that is running is older than these pages");
  await expect(res).not.toContainText("Not everything reproduced");
});

test("an options idea does not present the share rules' fills and costs as its own; a share idea keeps them", async ({ page }) => {
  const SHARE_TEXT = "Costs per side of notional SPY 0.5 bp, QQQ 0.5 bp, IWM 1.0 bp, plus 0.5 bp on a stop fill; stressed at 2x and 4x. No overnight position.";
  await stub(page);
  await page.route("**/api/lab/findings/o-1", (r) => r.fulfill({ json: { ...OPTIONS, record: { ...OPTIONS.record, execution_assumptions: SHARE_TEXT } } }));
  await page.route("**/api/lab/findings/b-1", (r) => r.fulfill({ json: { ...REFUSED, record: { ...REFUSED.record, execution_assumptions: SHARE_TEXT } } }));
  await page.goto("/discover?finding=o-1");
  await part(page, "dv-assumptions");
  await expect(page.getByTestId("dv-execution")).toContainText("an options plan is charged its own commissions and slippage");
  await expect(page.getByText("Costs per side of notional", { exact: false })).toHaveCount(0);
  await page.goto("/discover?finding=b-1");
  await part(page, "dv-assumptions");
  await expect(page.getByTestId("dv-execution")).toContainText(SHARE_TEXT);
});

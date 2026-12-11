/* V13 fix9 (final walk on a copy of the owner's data, /discover?finding=...): an options finding is shown in dollars, never as basis
   points; a validation that was refused says so with its reason; "Run it again" on a read-only record is disabled with the reason; a
   request that could not run is said as "could not be run again", never as a failed reproduction. The lab's routes are answered with
   SYNTHETIC payloads through page.route: the figures are made up for the test and describe no market. */
import { expect, test, type Page } from "@playwright/test";

const SUMMARY = { families: 1, configurations: 40, candidates: 1, validated: 1, holdouts_spent: 0, findings: 1, investigations: 0,
  by_class: { Rejected: 0, Inconclusive: 1, Exploratory: 0, "Promising but unvalidated": 0, "Survived historical validation": 0, "Awaiting prospective validation": 0 } };
const usdSplit = (s: string, mean: number, net: number) => ({ split: s, evaluation: `T/${s === "development" ? "e0000187" : "e0000247"}`, trades: 180, sessions: 241, first: "2024-01-18",
  last: "2024-12-31", period_basis: "evaluation_period", mean_bp: null, ci_bp: null, p_one_sided: null, excess_mean_bp: null, excess_ci_bp: null, excess_p: null, placebo: null,
  mean_bp_2x: null, mean_bp_4x: null, mean_bp_optimistic: null, win_rate: 0.711, profit_factor: 1.87, max_drawdown_bp: null, worst_day_bp: null, exits: null, time: null,
  data_fingerprint: null, unit: "usd", mean, ci: [mean - 18.6, mean + 18.6], p_value: 0.0015, p_kind: "two_sided_t", mean_2x: null, mean_4x: null, excess_mean: null,
  excess_ci: null, worst: -480.82, worst_kind: "trade", max_drawdown: 865.71, net_total: net });
const OPTIONS = { record: { id: "o-1", classification: "Inconclusive", classification_reasons: ["synthetic reason"], hypothesis: "Synthetic: an options plan.",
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
const REFUSED = { record: { id: "b-1", classification: "Rejected", classification_reasons: ["indistinguishable from zero on development"], hypothesis: "Synthetic: a refused validation.",
  rules: { symbol: "SPY", kind: "intraday", entry: { type: "time", at: 30 }, direction: "long", exit: { at: "eod" } }, family: "b-1", team: "synthetic",
  configurations_tested_family: 1, configurations_tested_program: 40, synthetic_data: true },
  splits: [bpSplit], charts: { per_year: [], cumulative: [], heatmap: null, heatmap_missing: "single_configuration", cost_stress: null },
  holdout: { available: false, confirm: null, status: null, candidate: null }, unit: "bp", validation: "refused",
  validation_reason: "The custom signal 'synthetic' changed its entries when bars after the decision were replaced: it reads the future",
  read_only: null, rerun: { available: true, reason: null, detail: null }, listed: { row: "b-1", merged_into: null, also_recorded_as: [] } };

async function stub(page: Page) {
  await page.route("**/api/lab/summary", (r) => r.fulfill({ json: SUMMARY }));
  await page.route("**/api/lab/findings/o-1", (r) => r.fulfill({ json: OPTIONS }));
  await page.route("**/api/lab/findings/b-1", (r) => r.fulfill({ json: REFUSED }));
  await page.route("**/api/lab/rerun/**", (r) => r.fulfill({ status: 405, json: { detail: "Method Not Allowed" } }));
}

test("an options finding is shown in dollars from its own backtest, and its rerun is disabled on a read-only record", async ({ page }) => {
  await stub(page);
  await page.goto("/discover?finding=o-1");
  const answer = page.getByTestId("dv-answer");
  await expect(answer).toContainText("+$30.42 per trade after costs over 180 trades, 95% interval +$11.82 to +$49.02");
  await expect(answer).toContainText("On validation it made +$21.99 per trade over 180 trades");
  await expect(answer).not.toContainText(" bp");
  await expect(page.getByTestId("dv-split-table")).toContainText("+$5,475.05");
  await expect(page.getByTestId("dv-split-table")).not.toContainText(" bp");
  await expect(page.getByTestId("dv-cumulative")).toContainText("it ended at +$5,475");
  await expect(page.getByTestId("dv-costs-options")).toBeVisible();
  await expect(page.getByTestId("dv-costs")).not.toContainText("does not stay positive at doubled costs");
  await expect(page.getByTestId("dv-rerun-button")).toBeDisabled();
  await expect(page.getByTestId("dv-rerun-unavailable")).toContainText("read-only");
  await expect(page.getByTestId("dv-rerun")).not.toContainText("Each rerun is recorded");
  await expect(page.getByTestId("dv-also-recorded").getByRole("link", { name: "o-1-family" })).toBeVisible();
});

test("a refused validation says so with its reason, and a request that could not run is not called a failed reproduction", async ({ page }) => {
  await stub(page);
  await page.goto("/discover?finding=b-1");
  await expect(page.getByTestId("dv-validation-refused")).toContainText("attempted and refused");
  await expect(page.getByTestId("dv-validation-refused")).toContainText("it reads the future");
  await expect(page.getByTestId("dv-answer")).not.toContainText("It was not taken to validation");
  await page.getByTestId("dv-rerun-button").click();
  const res = page.getByTestId("dv-rerun-result");
  await expect(res).toContainText("It could not be run again, so nothing was compared");
  await expect(res).toContainText("could not be run again (Method Not Allowed)");
  await expect(res).not.toContainText("Not everything reproduced");
});

test("an options finding does not present the share rules' fills and costs as its own; a share finding keeps them", async ({ page }) => {
  // recheck D: under "This is an options plan" the page printed the record's share-engine text ("Costs per side of notional SPY 0.5 bp ...
  // stressed at 2x and 4x. No overnight position."), which every record carries and which does not describe an options plan
  const SHARE_TEXT = "Costs per side of notional SPY 0.5 bp, QQQ 0.5 bp, IWM 1.0 bp, plus 0.5 bp on a stop fill; stressed at 2x and 4x. No overnight position.";
  await stub(page);
  await page.route("**/api/lab/findings/o-1", (r) => r.fulfill({ json: { ...OPTIONS, record: { ...OPTIONS.record, execution_assumptions: SHARE_TEXT } } }));
  await page.route("**/api/lab/findings/b-1", (r) => r.fulfill({ json: { ...REFUSED, record: { ...REFUSED.record, execution_assumptions: SHARE_TEXT } } }));
  await page.goto("/discover?finding=o-1");
  await expect(page.getByTestId("dv-execution")).toContainText("The record also carries the share rules' standard text on fills and costs, which does not describe an options plan; an options plan is charged its own commissions and slippage.");
  await expect(page.getByText("Costs per side of notional", { exact: false })).toHaveCount(0);
  await page.goto("/discover?finding=b-1");
  await expect(page.getByTestId("dv-execution")).toContainText(SHARE_TEXT);
});

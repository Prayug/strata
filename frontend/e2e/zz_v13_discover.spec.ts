/* V13 /discover: the research lab's page. The seeded e2e server has an empty lab (the first test reads it as it is). The others answer
   the lab's routes with SYNTHETIC payloads through page.route, so that a Promising finding exists whose holdout can be offered: the
   figures in them are made up for the test and describe no market. */
import { expect, test, type Page } from "@playwright/test";

const SHOTS = process.env.U2_SHOTS; // a scratch folder for screenshots, when given

test("an empty lab says so in words and offers to start an investigation", async ({ page }) => {
  await page.goto("/discover");
  await expect(page.getByTestId("dv-summary")).toContainText("The lab has recorded nothing yet");
  await expect(page.getByTestId("dv-findings-empty")).toBeVisible();
  await expect(page.getByTestId("dv-investigations-empty")).toBeVisible();
  await expect(page.getByLabel("What should the lab investigate?")).toBeVisible();
});

const SUMMARY = { families: 3, configurations: 412, candidates: 1, validated: 1, holdouts_spent: 0, findings: 2, investigations: 0,
  by_class: { Rejected: 1, Inconclusive: 0, Exploratory: 0, "Promising but unvalidated": 1, "Survived historical validation": 0, "Awaiting prospective validation": 0 },
  investigation_limits: { defaults: { families: 8, configurations: 4000, seconds: 300, candidates_per_family: 3 }, hard_caps: { families: 12, configurations: 10000, seconds: 900, candidates_per_family: 3 }, max_grid: 2500 } };
const row = (id: string, cls: string, title: string) => ({ id, class: cls, title, family: id, team: "synthetic", investigation: null, symbol: "SPY", trials_family: 25, trials_program: 412,
  synthetic_data: true, holdout: "not evaluated", reasons: [cls === "Rejected" ? "not positive on development after costs" : "validation the same sign but not significant"],
  dev_trades: 300, dev_mean_bp: cls === "Rejected" ? -1.5 : 4.2, dev_ci_bp: [1.1, 7.3], val_trades: cls === "Rejected" ? null : 150, val_mean_bp: cls === "Rejected" ? null : 2.1, holdout_mean_bp: null });
const split = (s: string, mean: number) => ({ split: s, evaluation: s === "development" ? "e0000001" : "e0000002", trades: 300, sessions: 1500, first: "2016-01-04", last: "2021-12-31",
  mean_bp: mean, ci_bp: [mean - 3, mean + 3], p_one_sided: 0.01, excess_mean_bp: mean - 0.5, excess_ci_bp: [mean - 4, mean + 2], excess_p: 0.03,
  placebo: { p: 0.01, mean_bp: 0.2, range_95: [-2, 2], draws: 1000 }, mean_bp_2x: mean - 1, mean_bp_4x: mean - 3, mean_bp_optimistic: mean, win_rate: 0.55, profit_factor: 1.3,
  max_drawdown_bp: 300, worst_day_bp: -120, exits: { time: 300 }, time: "2026-12-11T12:00:00+00:00", data_fingerprint: "synthetic:abc" });
const FULL = { record: { id: "f-good", classification: "Promising but unvalidated", classification_reasons: ["validation the same sign but not significant"], hypothesis: "Synthetic: a planted gap-down drift.",
  mechanism: "Planted in the synthetic bars.", rules: { symbol: "SPY", kind: "intraday", entry: { type: "time", at: 1 }, direction: "long", filters: [{ feature: "gap_bp", max: -20 }], exit: { at: 60 } },
  family: "f-good", team: "synthetic", configurations_tested_family: 25, configurations_tested_program: 412, synthetic_data: true, candidate: "c-1", failure_modes: ["Synthetic."],
  sensitivity: { stability: { stable: true, share_positive: 1, neighbours: 4, own_over_median: 1.2 }, family_wise: { spa_p: 0.01 } }, limitations: "Synthetic test record." },
  splits: [split("development", 4.2), split("validation", 2.1)], charts: { per_year: [], cumulative: [], heatmap: null, cost_stress: null },
  holdout: { available: true, confirm: "evaluate the holdout once", status: null, candidate: "c-1" } };

async function stub(page: Page, posted: unknown[]) {
  await page.route("**/api/lab/summary", (r) => r.fulfill({ json: SUMMARY }));
  await page.route("**/api/lab/findings?*", (r) => r.fulfill({ json: { findings: [row("f-good", "Promising but unvalidated", "Synthetic: a planted gap-down drift."), row("f-bad", "Rejected", "Synthetic: an idea that failed.")], total: 2, trials_program: 412 } }));
  await page.route("**/api/lab/findings/f-good", (r) => r.fulfill({ json: FULL }));
  await page.route("**/api/lab/findings/f-good/holdout", async (r) => {
    posted.push(r.request().postDataJSON());
    await r.fulfill({ json: { finding: "f-good", candidate: "c-1", holdout: {}, class_before: "Promising but unvalidated", class: "Survived historical validation", reasons: [] } });
  });
  await page.route("**/api/lab/investigations", (r) => r.fulfill({ json: { investigations: [] } }));
}

test("nothing survived is said plainly; the list filters by class; a rejected finding is listed with why", async ({ page }) => {
  await stub(page, []);
  await page.goto("/discover");
  await expect(page.getByTestId("dv-summary")).toContainText("Nothing has survived historical validation.");
  await expect(page.getByTestId("dv-summary")).toContainText("412 configurations");
  await expect(page.getByTestId("dv-finding-row")).toHaveCount(2);
  await page.getByTestId("dv-class-filter").selectOption("Rejected");
  await expect(page.getByTestId("dv-finding-row")).toHaveCount(1);
  await expect(page.getByTestId("dv-finding-row")).toContainText("not positive on development after costs");
  await expect(page.getByText(/profitable strategy/i)).toHaveCount(0);
});

test("the holdout is spent only after the consequence is acknowledged, with the server's confirmation text", async ({ page }) => {
  const posted: unknown[] = [];
  await stub(page, posted);
  await page.goto("/discover?finding=f-good");
  await expect(page.getByTestId("dv-synthetic")).toBeVisible();
  await expect(page.getByTestId("dv-split-table")).toContainText("Validation");
  const spend = page.getByTestId("dv-holdout-spend");
  await expect(spend).toBeDisabled();
  if (SHOTS) await page.getByTestId("dv-holdout").screenshot({ path: `${SHOTS}/holdout-offer.png` });
  await page.getByTestId("dv-holdout-understood").check();
  await spend.click();
  await expect(page.getByTestId("dv-holdout-result")).toContainText("Survived historical validation");
  expect(posted).toEqual([{ confirm: "evaluate the holdout once" }]);
});

test("the question box starts a conversation whose text tells the assistant to use the lab", async ({ page }) => {
  await stub(page, []);
  let sent: any = null;
  await page.route("**/api/ask/status", (r) => r.fulfill({ json: { chosen: true, claude_code: { found: true, ready: true, version: "test" } } }));
  await page.route("**/api/ask", async (r) => { sent = r.request().postDataJSON(); await r.fulfill({ json: { conversation: "stub-conv", turn: 1 } }); });
  await page.route("**/api/ask/stub-conv**", (r) => r.fulfill({ status: 404, json: { detail: "stub" } }));
  await page.goto("/discover");
  await page.getByLabel("What should the lab investigate?").fill("Do QQQ's opening-range breaks hold after a quiet day?");
  await page.getByLabel("Start the investigation").click();
  await expect(page).toHaveURL(/\/c\/stub-conv$/);
  expect(sent.text).toMatch(/^Investigate this with Strata's research lab, in its bounded discovery mode/);
  expect(sent.text).toContain("Do QQQ's opening-range breaks hold after a quiet day?");
});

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

/* Final walk on the owner's data (fix pass w9discover). The payloads are SYNTHETIC, made up for the test: they describe no market. */
async function stubWith(page: Page, summary: Record<string, unknown>, rows: Record<string, unknown>[]) {
  await page.route("**/api/lab/summary", (r) => r.fulfill({ json: { ...SUMMARY, ...summary } }));
  await page.route("**/api/lab/findings?*", (r) => r.fulfill({ json: { findings: rows, total: rows.length, trials_program: 412 } }));
  await page.route("**/api/lab/findings/*", (r) => r.fulfill({ json: FULL }));
  await page.route("**/api/lab/investigations", (r) => r.fulfill({ json: { investigations: [] } }));
}

test("a record that can only be read says so at the top in plain words, and the question box does not invite a question", async ({ page }) => {
  // final walk D4: read-only was said only under every row, in jargon, while the section's lede still invited a question
  const help = "This research record was put together from several research teams' own records. To ask questions of your own, quit Strata, then move the folder aside.";
  await stubWith(page, { read_only: "this copy's lab record is a merged program record", read_only_help: help }, [row("f-good", "Promising but unvalidated", "Synthetic: a planted gap-down drift.")]);
  await page.goto("/discover");
  const top = page.getByTestId("dv-read-only-top");
  await expect(top).toContainText(help);
  const topY = (await top.boundingBox())!.y, listY = (await page.getByTestId("dv-findings").boundingBox())!.y;
  expect(topY).toBeLessThan(listY);
  await expect(page.getByTestId("dv-ask-read-only")).toContainText(help);
  await expect(page.getByTestId("dv-ask-read-only")).not.toContainText("merged program record");  // the server's plain words replace its jargon
  await expect(page.getByTestId("dv-ask-lede-read-only")).toBeVisible();
  await expect(page.getByText("Describe an idea or a question")).toHaveCount(0);
  await expect(page.getByLabel("What should the lab investigate?")).toBeDisabled();
});

test("each row prints its figures in the unit the server gives; a validated options row is not 'not validated'; a refused validation says so", async ({ page }) => {
  // final walk D2/D3/D6/D13 (contract C-A): options rows were "not validated" whenever val_mean_bp was null; no unit was defined
  const opt = { ...row("o-1", "Inconclusive", "Synthetic: an options structure."), dev_mean_bp: null, dev_ci_bp: null, val_mean_bp: null, dev_trades: 180, val_trades: 226,
    unit: "usd", dev_mean: 30.42, val_mean: 12.5, validation: "ok", validation_reason: null };
  const refused = { ...row("r-1", "Rejected", "Synthetic: a refused validation."), unit: "bp", dev_mean: -1.5, val_mean: null, val_trades: null, validation: "refused",
    validation_reason: "the signal reads the session's close" };
  const old = { ...row("v-1", "Inconclusive", "Synthetic: a server without the unit fields."), dev_mean_bp: null, dev_ci_bp: null, val_mean_bp: null, val_trades: 145 };
  await stubWith(page, {}, [opt, refused, old]);
  await page.goto("/discover");
  const rows = page.getByTestId("dv-finding-row");
  await expect(rows.nth(0)).toContainText("development +$30.42 per trade over 180 trades");
  await expect(rows.nth(0)).toContainText("validation +$12.50 per trade over 226");
  await expect(rows.nth(0)).not.toContainText(" bp");
  await expect(rows.nth(0)).not.toContainText("not validated");
  await expect(rows.nth(1)).toContainText("validation refused: the signal reads the session's close");
  await expect(rows.nth(2)).toContainText("validated over 145 trades");
  await expect(rows.nth(2)).not.toContainText("not validated");
  const note = page.getByTestId("dv-units-note");
  await expect(note).toContainText("simulated trades");
  await expect(note).toContainText("1 bp is $1 on $10,000");
  await expect(note).toContainText("dollars per trade");
});

test("Back from a finding keeps the class filter, the search and the place in the list", async ({ page }) => {
  // final walk D9: Back put the list at the top with every class shown
  const many = Array.from({ length: 60 }, (_, i) => row(`f-${i}`, i % 2 ? "Rejected" : "Inconclusive", `Synthetic idea number ${i}`));
  await stubWith(page, {}, many);
  await page.goto("/discover");
  await page.getByTestId("dv-class-filter").selectOption("Rejected");
  await page.getByTestId("dv-search").fill("idea");
  await expect(page).toHaveURL(/class=Rejected/);
  await expect(page).toHaveURL(/q=idea/);
  const link = page.getByRole("link", { name: "Synthetic idea number 51" });
  await link.scrollIntoViewIfNeeded();
  const before = await page.evaluate(() => document.getElementById("main")!.scrollTop);
  expect(before).toBeGreaterThan(500);
  await link.click();
  await expect(page).toHaveURL(/finding=f-51/);
  await page.goBack();
  await expect(page.getByTestId("dv-class-filter")).toHaveValue("Rejected");
  await expect(page.getByTestId("dv-search")).toHaveValue("idea");
  await expect(page.getByTestId("dv-finding-row")).toHaveCount(30);
  await expect.poll(() => page.evaluate(() => document.getElementById("main")!.scrollTop)).toBeGreaterThan(before - 5);
});

test("the teams' notes are shown as written, with a key to only the terms that occur in them", async ({ page }) => {
  // final walk D7: "OFFICER JUDGMENT", "first officer", "review M1" were shown with nothing saying what they are
  const noted = { ...row("n-1", "Rejected", "Synthetic: a noted idea."), reasons: ["OFFICER JUDGMENT: the first officer kept the harness's class (review M1)."] };
  await stubWith(page, {}, [noted]);
  await page.goto("/discover");
  const key = page.getByTestId("dv-notes-key");
  await expect(key).toContainText("shown as written");
  await key.getByText("What the terms in these notes mean").click();
  await expect(key).toContainText("OFFICER JUDGMENT");
  await expect(key).toContainText("harness");
  await expect(key).toContainText("H1 to H5, M1, E1");
  await expect(key).not.toContainText("SPA");  // a term that does not occur is not defined
  await expect(page.getByTestId("dv-finding-row")).toContainText("OFFICER JUDGMENT: the first officer kept the harness's class (review M1).");
});

test("the key defines BH and the placebo as the lab computes them; the protocol sentence names a reviewer's judgment; list bp figures keep the server's two decimals", async ({ page }) => {
  // recheck A: BH was "for the number of configurations tried" (it is over the candidates' validation p-values, docs/LAB.md 107/144/148)
  // and the placebo "the same number of trades entered at random times" (stats.py placebo(): the real trades moved to random sessions).
  // recheck B: nine Rejected rows made money over fewer than 100 trades by a reviewer's judgment, which the sentence did not allow.
  // recheck C: 4.9472 sent as 4.95 was printed "+5.0" (rounded twice).
  const noted = { ...row("n-2", "Rejected", "Synthetic: a noted idea."), dev_mean_bp: 4.95, dev_ci_bp: [-1.25, 11.15], dev_trades: 62,
    reasons: ["OFFICER JUDGMENT: BH 0.114; placebo p 0.42."] };
  await stubWith(page, {}, [noted]);
  await page.goto("/discover");
  const key = page.getByTestId("dv-notes-key");
  await key.getByText("What the terms in these notes mean").click();
  await expect(key).toContainText("a correction of each candidate's validation p-value for the number of candidates evaluated on validation in the whole program");
  await expect(key).not.toContainText("configurations tried in the whole program");
  await expect(key).toContainText("the real trades, at the same times of day and in the same direction, moved to sessions drawn at random");
  await expect(key).not.toContainText("the same number of trades entered at random times");
  await expect(page.getByText("unless a reviewer's judgment, shown in the finding's reasons, set another class")).toBeVisible();
  const r = page.getByTestId("dv-finding-row");
  await expect(r).toContainText("development +4.95 bp per trade over 62 trades (−1.25 to +11.15 bp)");
  await expect(r).not.toContainText("+5.0 bp");
});

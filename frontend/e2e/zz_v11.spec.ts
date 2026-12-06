/* End-to-end for V11, the research agent, on the seeded fixture store (backend/tests/e2e_seed.py: LNG has 1,500 daily sessions).
   The model is the scripted test provider: it answers from a script this file writes (`STRATA_SCRIPTED_LLM`, set by
   playwright.config.ts), so the whole flow runs without a network or a real model. Everything else is the application itself:
   the tools run the plans on the fixture store, and the notebook draws what the agent stored.

   (a) a question answered directly: headline, figures, chart, the plan card; (b) a part of the plan rewritten in plain words:
   the plan waits with the changed part marked, and Run runs it; (c) a clarifying question answered by a button; (d) a decline;
   (e) a plan imported as JSON, checked, added and run; (f) a figure opens the sessions behind it; (g) backtests on TST (the
   seeded option prints): the verified lines say what was checked for a backtest, and an answer resting on two results shows
   each one's own check. A withheld result cannot be produced on this store, so the withheld alert is not driven here.
   Screenshots of each state go to $V11_SHOTS (default test-results/v11-shots). The file is named to run last: it switches the
   application to the research agent and back. */
import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const SHOTS = process.env.V11_SHOTS || "test-results/v11-shots";
const shot = async (page: Page, name: string) => {
  fs.mkdirSync(SHOTS, { recursive: true });
  // the notebook scrolls inside the page, so a tall window shows the whole turn
  const size = page.viewportSize()!;
  await page.setViewportSize({ width: size.width, height: 2400 });
  await page.waitForTimeout(250);
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`) });
  await page.setViewportSize(size);
};

// the plan of question (a): after LNG falls 2% or more, how often does it close above its open
const FALL = { type: "compare", left: "prev_day_change_percent", op: "<=", right: -2 };
const UP = { type: "frequency", outcome: { type: "compare", left: "close", op: ">", right: "open" } };
const PLAN = { kind: "study", symbol: "LNG", where: [FALL], measure: UP, assumptions: ["no period given: the whole stored history"] };
const PLAN_2022 = { kind: "study", symbol: "LNG", period: { start: "2022-01-01" }, where: [FALL], measure: UP };
const PLAN_OTH = { kind: "study", symbol: "OTH", measure: UP };
const FOLLOWUPS = [{ text: "Does the same hold on OTH?", why: "the other stored ticker" }];
// a finish whose explanation holds no number of its own, so that the number check of the agent keeps it
const finish = { name: "finish", arguments: { result_ids: ["$LAST_RESULT"], explanation: "The sessions after a fall are compared with every stored session.", followups: FOLLOWUPS } };

// (g) TST has option trade prints on one session (backend/tests/test_v3_agent.trade_store): an entry at 10:30 opens a trade there,
// an entry at 10:00 has no recorded price within five minutes, so it opens none (an "empty" backtest whose checks all passed)
const LEG = { id: "c", side: "buy", right: "call", strike: { type: "atm" }, expiration: { days: 0 } };
const BT_TRADE = { kind: "backtest", symbol: "TST", legs: [LEG], entry: { at: ["10:30"] }, exits: { time: "15:55" } };
const BT_NONE = { kind: "backtest", symbol: "TST", legs: [LEG], entry: { at: ["10:00"] }, exits: { time: "15:55" } };
const finishBt = { name: "finish", arguments: { result_ids: ["$LAST_RESULT"], explanation: "The call is bought at 10:30 and sold before the close." } };

const Q_DIRECT = "v11 direct: after LNG falls 2% or more, how often does it close above its open?";
const Q_CLARIFY = "v11 bounce: how often does it bounce?";
const Q_DECLINE = "v11 earnings: what did LNG do after its earnings?";
const SCRIPT = {
  turns: [
    { when: "v11 direct", steps: [{ tool_calls: [{ name: "run_study", arguments: { plan: PLAN, question: Q_DIRECT } }] }, { tool_calls: [finish] }] },
    // the part "over the whole stored history" rewritten as "from 2022 on": the agent proposes the changed plan, which waits
    { when: "from 2022 on", steps: [{ tool_calls: [{ name: "propose_plan", arguments: { plan: PLAN_2022, uncertain: ["You changed the period; the rest of the plan is as before."] } }] }] },
    { when: "v11 bounce", steps: [{ tool_calls: [{ name: "ask_user", arguments: { question: "Which ticker do you mean?", options: ["OTH, closes above its open", "LNG, closes above its open"] } }] }] },
    { when: "oth, closes above its open", steps: [{ tool_calls: [{ name: "run_study", arguments: { plan: PLAN_OTH, question: "OTH, closes above its open" } }] }, { tool_calls: [finish] }] },
    { when: "v11 one backtest", steps: [{ tool_calls: [{ name: "run_backtest", arguments: { plan: BT_TRADE, question: "v11 one backtest" } }] }, { tool_calls: [finishBt] }] },
    // two runs and no finish: the answer rests on both results of the turn
    { when: "v11 two backtests", steps: [{ tool_calls: [{ name: "run_backtest", arguments: { plan: BT_TRADE } }, { name: "run_backtest", arguments: { plan: BT_NONE } }] }, { text: "Both are run." }] },
    { when: "v11 earnings", steps: [{ tool_calls: [{ name: "decline", arguments: { reason: "Earnings dates are not stored, so what LNG did after its earnings cannot be measured here.", possible: "How LNG behaved after a large move can be measured instead." } }] }] },
  ],
};

const start = async (page: Page, text: string) => {
  await page.goto("/");
  const box = page.getByTestId("home-ask");
  await box.fill(text);
  await box.press("Enter");
  await expect(page).toHaveURL(/\/ask\/[0-9a-f]+/);
};

test.describe.configure({ mode: "serial" });

test.beforeAll(async ({ request }) => {
  const dir = process.env.E2E_DATA_DIR;
  expect(dir, "playwright.config.ts sets E2E_DATA_DIR").toBeTruthy();
  fs.writeFileSync(path.join(dir!, "scripted_llm.json"), JSON.stringify(SCRIPT, null, 1));
  const r = await request.put("/api/settings", { data: { settings: { "llm.provider": "scripted", "ai.engine": "tools" } } });
  expect(r.ok(), await r.text()).toBeTruthy();
});

test.afterAll(async ({ request }) => {
  await request.put("/api/settings", { data: { settings: { "llm.provider": "auto", "ai.engine": "auto" } } });
});

test("(a, b, f) a direct answer with its plan; a figure opens its sessions; a part of the plan rewritten waits, then runs", async ({ page }) => {
  await start(page, Q_DIRECT);
  // (a) the answer first: headline, figures, one chart; then the plan in plain English, verified
  await expect(page.getByTestId("headline").last()).toContainText("LNG", { timeout: 60_000 });
  await expect(page.getByTestId("figures")).toBeVisible();
  await expect(page.getByTestId("plan-chart")).toBeVisible();
  const card = page.getByTestId("plan-card").last();
  await expect(card).toContainText("How this was read");
  await expect(card.getByTestId("plan-parts").getByTestId("plan-part")).toHaveCount(4); // instrument, period, the condition, what is measured
  await expect(card.getByTestId("plan-verified")).toHaveAttribute("data-status", "same");
  await expect(card.getByTestId("plan-verified")).toHaveText("✓ The two calculations agree"); // a study: the label the server gives that kind of result
  const line = page.getByTestId("check").last(); // the line under the figures: the server's label for a study, then what was done
  await expect(line.locator(".kicker")).toHaveText("✓ The two calculations agree"); // before V11's labels it read "Fully verified"
  await expect(line).toContainText("Calculated twice by independently written code");
  await expect(page.getByTestId("plan-assumptions")).toContainText("no period given");
  await expect(page.getByTestId("plan-json")).toHaveCount(0); // advanced material stays behind the disclosure
  await page.getByTestId("plan-details-toggle").click();
  await expect(page.getByTestId("plan-trace")).toContainText("run_study");
  await expect(page.getByTestId("plan-json")).toContainText('"symbol": "LNG"');
  await shot(page, "v11_a_answer");

  // (f) a figure with its sessions behind it opens them in the sheet
  await page.locator('button[data-testid="figure"]').first().click();
  const sheet = page.getByTestId("explore-sheet");
  await expect(sheet.getByTestId("obs-table")).toBeVisible({ timeout: 30_000 });
  expect(await sheet.locator("tbody tr").count()).toBeGreaterThan(0);
  await shot(page, "v11_f_rows");
  await sheet.getByRole("button", { name: "Close" }).click();

  // (b) the period is rewritten in plain words; the whole plan comes back, waiting, with that part marked
  const period = card.locator('[data-testid="plan-part"][data-path="period"]');
  await period.getByTestId("plan-part-text").click();
  await period.getByTestId("plan-part-input").fill("from 2022 on");
  await shot(page, "v11_b_editing");
  await period.getByTestId("plan-part-submit").click();
  const waiting = page.getByTestId("plan-waiting").last();
  await expect(waiting).toBeVisible({ timeout: 60_000 });
  await expect(waiting).toHaveAttribute("data-live", "true");
  await expect(waiting.getByTestId("plan-reasons")).toContainText("You changed the period");
  await expect(waiting.locator('[data-testid="plan-part"][data-changed]')).toHaveCount(1);
  await expect(waiting.locator('[data-testid="plan-part"][data-path="period"]')).toHaveAttribute("data-changed", "true");
  await expect(waiting.locator('[data-testid="plan-part"][data-path="period"]')).toContainText("2022");
  await shot(page, "v11_b_waiting");
  const before = await page.getByTestId("headline").count();
  await waiting.getByTestId("plan-run").click();
  await expect(page.getByTestId("plan-card").last().locator('[data-path="period"]')).toContainText("2022", { timeout: 60_000 });
  await expect(page.getByTestId("headline").last()).toContainText("LNG");
  expect(await page.getByTestId("plan-waiting").last().getAttribute("data-live")).toBe("false");
  expect(await page.getByTestId("headline").count()).toBeGreaterThanOrEqual(before);
  await shot(page, "v11_b_run");
});

test("(c) a clarifying question is answered with a button", async ({ page }) => {
  await start(page, Q_CLARIFY);
  const ask = page.getByTestId("clarify").last();
  await expect(ask).toContainText("Which ticker do you mean?", { timeout: 60_000 });
  await shot(page, "v11_c_question");
  await ask.getByTestId("clarify-option").filter({ hasText: "OTH, closes above its open" }).click();
  await expect(page.getByTestId("headline").last()).toContainText("OTH", { timeout: 60_000 });
  await expect(page.getByTestId("plan-card").last().locator('[data-path="symbol"]')).toContainText("OTH");
  await shot(page, "v11_c_answered");
});

test("(d) what cannot be done is declined, with the reason", async ({ page }) => {
  await start(page, Q_DECLINE);
  const no = page.getByTestId("declined").last();
  await expect(no).toContainText("Earnings dates are not stored", { timeout: 60_000 });
  await expect(page.getByTestId("headline")).toHaveCount(0);
  await shot(page, "v11_d_declined");
});

test("(e) a plan written elsewhere is imported, checked, added and run", async ({ page }) => {
  await start(page, Q_DECLINE); // any notebook: the import is a secondary action of the notebook
  await expect(page.getByTestId("declined").last()).toBeVisible({ timeout: 60_000 });
  await page.getByTestId("notebook-more").click();
  await page.getByTestId("open-import").click();
  const sheet = page.getByTestId("import-plan");
  // a plan with a mistake: the problems are listed with where they are, and it cannot be added
  await sheet.getByTestId("import-text").fill(JSON.stringify({ kind: "study", symbol: "LNG", measure: { type: "frequency" } }));
  await sheet.getByTestId("import-check").click();
  await expect(sheet.getByTestId("import-problems")).toBeVisible({ timeout: 30_000 });
  await expect(sheet.getByTestId("import-add")).toBeDisabled();
  await shot(page, "v11_e_problems");
  await sheet.getByTestId("import-text").fill(JSON.stringify(PLAN, null, 2));
  await sheet.getByTestId("import-check").click();
  await expect(sheet.getByTestId("import-reading")).toContainText("LNG", { timeout: 30_000 });
  await shot(page, "v11_e_checked");
  await sheet.getByTestId("import-add").click();
  await expect(sheet).toHaveCount(0);
  const waiting = page.getByTestId("plan-waiting").last();
  await expect(waiting).toContainText("imported", { timeout: 30_000 });
  await expect(waiting).toHaveAttribute("data-live", "true");
  await shot(page, "v11_e_waiting");
  await waiting.getByTestId("plan-run").click();
  await expect(page.getByTestId("headline").last()).toContainText("LNG", { timeout: 60_000 });
  await expect(page.getByTestId("plan-chart")).toBeVisible();
  await shot(page, "v11_e_run");
});

test("(g) a backtest says what was checked for a backtest; an answer on two results shows each one's own check", async ({ page }) => {
  await start(page, "v11 one backtest: buy a TST call at 10:30");
  await expect(page.getByTestId("headline").last()).toContainText("TST", { timeout: 60_000 });
  const card = page.getByTestId("plan-card").last();
  await expect(card).toHaveAttribute("data-kind", "backtest");
  await expect(card.getByTestId("plan-verified")).toHaveText("✓ All checks passed");
  const line = page.getByTestId("check").last();
  await expect(line).toHaveAttribute("data-status", "same");
  await expect(line.locator(".kicker")).toHaveText("✓ All checks passed");
  await expect(line).toContainText("the compiled engine settings were read back and match the plan; every trade was audited against the plan by separately written code");
  await expect(line).not.toContainText("Calculated twice by independently written code"); // the sentence of a study
  await shot(page, "v11_g_backtest");

  await start(page, "v11 two backtests: at 10:30 and at 10:00");
  await expect(page.getByTestId("plan-card")).toHaveCount(2, { timeout: 60_000 });
  const parts = page.getByTestId("check").last().getByTestId("check-part");
  await expect(parts).toHaveCount(2);
  await expect(parts.nth(0).locator(".kicker")).toHaveText("✓ Result 1: All checks passed");
  await expect(parts.nth(0)).toContainText("every trade was audited against the plan by separately written code");
  await expect(parts.nth(1).locator(".kicker")).toHaveText("✓ Result 2: The entry moments agree");
  await expect(parts.nth(1)).toContainText("no trade was opened, so no trade was audited");
  await expect(parts.nth(1)).not.toContainText("every trade passed");
  // each plan card shows its own result's label; the empty one does not say that no session met the conditions
  const cards = page.getByTestId("plan-card");
  await expect(cards.nth(0).getByTestId("plan-verified")).toHaveText("✓ All checks passed");
  await expect(cards.nth(1).getByTestId("plan-verified")).toHaveAttribute("data-status", "empty");
  await expect(cards.nth(1).getByTestId("plan-verified")).toHaveText("The entry moments agree");
  await expect(page.getByTestId("check-disagrees")).toHaveCount(0);
  const figs = await page.locator('[data-testid="figures"] .figure').allTextContents();
  expect(figs.length).toBeGreaterThan(0);
  for (const n of figs) expect(n).toMatch(/Result [12]: /); // every figure names the result it is from
  await shot(page, "v11_g_two_backtests");
});

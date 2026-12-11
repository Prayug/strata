/* End-to-end for V11, the research agent: four states of its notebook that e2e/zz_v11.spec.ts does not drive. The model is the
   scripted test provider, as there (`STRATA_SCRIPTED_LLM`, set by playwright.config.ts; this file writes its own script); the
   tools run the plans on the seeded fixture store (backend/tests/e2e_seed.py).

   (1) a withheld result, a study and a backtest. A withheld result cannot come from this store by itself, and `finish` only
       names a result run in the same notebook. So a plan is first run in the notebook (its result is stored and known there);
       then backend/tests/e2e_v11_states.py runs the same plan again through the toolkit on the same store, with one input of a
       check changed (the second calculation of a study leaves out one session; the audit of a backtest reports a net result one
       dollar off), so that the application's own code writes the withheld record under the same id; then the next message
       finishes on that id. The notebook must say it is withheld and why, give no figure, and still show the plan.
   (2) the scripted model fails (its script file is not valid JSON): the error is said plainly, with no answer and no figure.
   (3) a plan waiting for a go-ahead is discarded: nothing runs, and the notebook says so.
   (4) review mode ("ai.exec_mode": "review"): a question the agent would answer at once waits with its plan; Run runs it.
   Every setting changed here is put back in afterAll, and the script file is rewritten valid. */
import { expect, test, type Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const DIR = process.env.E2E_DATA_DIR!;
const SCRIPT_FILE = () => path.join(DIR, "scripted_llm.json");
const backend = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../backend");
const venv = path.join(backend, ".venv/bin/python");
const python = process.env.STRATA_PYTHON || (fs.existsSync(venv) ? venv : "python");

const FALL = { type: "compare", left: "prev_day_change_percent", op: "<=", right: -2 };
const UP = { type: "frequency", outcome: { type: "compare", left: "close", op: ">", right: "open" } };
// plans of their own (not those of zz_v11.spec.ts), so that a stored result with their id can only come from this file
const PLAN_W = { kind: "study", symbol: "LNG", period: { start: "2021-01-01" }, where: [FALL], measure: UP };
const LEG = { id: "c", side: "buy", right: "call", strike: { type: "atm" }, expiration: { days: 0 } };
const BT_W = { kind: "backtest", symbol: "TST", legs: [LEG], entry: { at: ["10:30"] }, exits: { time: "15:55" }, assumptions: ["one call, bought at 10:30"] };
const PLAN_D = { kind: "study", symbol: "OTH", where: [FALL], measure: UP };
const PLAN_R = { kind: "study", symbol: "LNG", period: { start: "2020-01-01" }, where: [FALL], measure: UP };
const finish = (ids: string[]) => ({ name: "finish", arguments: { result_ids: ids, explanation: "The sessions after a fall are compared with every stored session." } });

const baseTurns: any[] = [
  { when: "v11 state run study", steps: [{ tool_calls: [{ name: "run_study", arguments: { plan: PLAN_W } }] }, { tool_calls: [finish(["$LAST_RESULT"])] }] },
  { when: "v11 state run backtest", steps: [{ tool_calls: [{ name: "run_backtest", arguments: { plan: BT_W } }] }, { tool_calls: [finish(["$LAST_RESULT"])] }] },
  { when: "v11 state propose", steps: [{ tool_calls: [{ name: "propose_plan", arguments: { plan: PLAN_D } }] }] },
  { when: "v11 state review", steps: [{ tool_calls: [{ name: "run_study", arguments: { plan: PLAN_R } }] }, { tool_calls: [finish(["$LAST_RESULT"])] }] },
];
const writeScript = (extra: any[] = []) => fs.writeFileSync(SCRIPT_FILE(), JSON.stringify({ turns: [...extra, ...baseTurns] }, null, 1));

/* the stored result of `plan` made withheld by the application's own code (backend/tests/e2e_v11_states.py) */
const withhold = (plan: object) => JSON.parse(execFileSync(python, ["-m", "tests.e2e_v11_states", DIR, JSON.stringify(plan)], {
  cwd: backend, encoding: "utf-8", timeout: 120_000,
  env: { ...process.env, STRATA_DATA_DIR: DIR, STRATA_OFFLINE: "1", STRATA_SECRET_STORE: "file" },
}).trim().split("\n").pop()!);

const start = async (page: Page, text: string) => {
  await page.goto("/");
  const box = page.getByTestId("home-ask");
  await box.fill(text);
  await box.press("Enter");
  await expect(page).toHaveURL(/\/ask\/[0-9a-f]+/);
};
const say = async (page: Page, text: string) => {
  const box = page.getByTestId("composer");
  await box.fill(text);
  await box.press("Enter");
};

let saved: Record<string, unknown> = {};
test.describe.configure({ mode: "serial" });

test.beforeAll(async ({ request }) => {
  expect(DIR, "playwright.config.ts sets E2E_DATA_DIR").toBeTruthy();
  const now = (await (await request.get("/api/settings")).json()).settings;
  saved = { "llm.provider": now["llm.provider"], "ai.engine": now["ai.engine"], "ai.exec_mode": now["ai.exec_mode"] };
  writeScript();
  const r = await request.put("/api/settings", { data: { settings: { "llm.provider": "scripted", "ai.engine": "tools", "ai.exec_mode": "quick" } } });
  expect(r.ok(), await r.text()).toBeTruthy();
});

test.afterAll(async ({ request }) => {
  writeScript();
  await request.put("/api/settings", { data: { settings: saved } });
});

/* run `plan` in a notebook (`runText` matches its turn of the script), make its stored result withheld, then finish on that id */
const withheldTurn = async (page: Page, plan: object, runText: string, symbol: string) => {
  await start(page, runText);
  await expect(page.getByTestId("headline").last()).toContainText(symbol, { timeout: 60_000 });
  await expect(page.getByTestId("check-disagrees")).toHaveCount(0);
  const w = withhold(plan);
  expect(w.existed, "the notebook's run stored a result with the same id").toBe(true);
  expect(w.status).toBe("withheld");
  writeScript([{ when: "v11 state show withheld", steps: [{ tool_calls: [finish([w.result_id])] }] }]);
  await say(page, "v11 state show withheld: that result again");
  const alert = page.getByTestId("check-disagrees");
  await expect(alert).toBeVisible({ timeout: 60_000 });
  return { alert, w };
};

test("(1a) a withheld study: said to be withheld and why, no figure, the plan still shown", async ({ page }) => {
  const { alert } = await withheldTurn(page, PLAN_W, "v11 state run study: after LNG falls 2% or more since 2021, how often does it close above its open?", "LNG");
  await expect(alert.locator(".kicker").first()).toHaveText("Withheld: the two calculations do not agree");
  await expect(alert).toContainText("Two independent calculations of this plan do not agree, so no figure is given as the answer.");
  await expect(alert).toContainText("No figure is shown for this result.");
  await expect(page.getByTestId("headline")).toHaveText(/^Withheld: /);
  await expect(page.getByTestId("content-answer")).toContainText("The first difference is in the sessions selected");
  await expect(page.getByTestId("figures")).toHaveCount(0);
  await expect(page.getByTestId("figure")).toHaveCount(0);
  await expect(page.getByTestId("plan-chart")).toHaveCount(0);
  await expect(page.getByTestId("check")).toHaveCount(0); // the line of a verified answer is not drawn under a withheld one
  const card = page.getByTestId("plan-card").last();
  await expect(card).toHaveAttribute("data-kind", "study");
  await expect(card.locator('[data-testid="plan-part"][data-path="period"]')).toContainText("2021");
  await expect(card.getByTestId("plan-verified")).toHaveAttribute("data-status", "differs");
  await expect(card.getByTestId("plan-verified")).toContainText("Withheld");
});

test("(1b) a withheld backtest: said to be withheld and which check failed, no figure, the plan still shown", async ({ page }) => {
  const { alert } = await withheldTurn(page, BT_W, "v11 state run backtest: buy a TST call at 10:30", "TST");
  await expect(alert.locator(".kicker").first()).toHaveText("Withheld: 1 check failed");
  await expect(alert).toContainText(`1 check of this backtest failed ("the audit's figures equal the record's"), so no figure is given as the answer.`);
  await expect(alert).toContainText("No figure is shown for this result.");
  await expect(page.getByTestId("headline")).toHaveText(/^Withheld: /);
  await expect(page.getByTestId("figures")).toHaveCount(0);
  await expect(page.getByTestId("figure")).toHaveCount(0);
  await expect(page.getByTestId("plan-chart")).toHaveCount(0);
  await expect(page.getByTestId("check")).toHaveCount(0);
  const card = page.getByTestId("plan-card").last();
  await expect(card).toHaveAttribute("data-kind", "backtest");
  await expect(card.getByTestId("plan-assumptions")).toContainText("one call, bought at 10:30");
  await expect(card.getByTestId("plan-verified")).toHaveAttribute("data-status", "differs");
  await expect(card.getByTestId("plan-verified")).toContainText("Withheld");
});

// The check's detail lists the record's own unconfirmed figures (net_pnl, against the audit's): the answer that says "No figure
// is shown for this result" must not show them. Checked for the field name and for the value itself (the record's unconfirmed
// net_pnl, read back by the helper), as written in full, to 2 and to 1 decimal places. V13 (w6-frontend, round r1 triage rank
// 10): they are no longer shown under Technical details either (they were, with a line saying they are not an answer), since a
// figure on a page is read as an answer whatever the note beside it says.
test("(1c) a withheld backtest does not show its unconfirmed net result anywhere in the answer", async ({ page }) => {
  const { w } = await withheldTurn(page, BT_W, "v11 state run backtest: buy a TST call at 10:30", "TST");
  const v = Number(w.hidden.net_pnl);
  expect(Number.isFinite(v), "the withheld record holds an unconfirmed net_pnl").toBe(true);
  const answer = page.getByTestId("content-answer");
  await expect(answer).toContainText("No figure is shown for this result.");
  for (const shown of new Set([String(v), v.toFixed(2), v.toFixed(1)])) {
    await expect.soft(answer, `the withheld net result ${shown}`).not.toContainText(shown, { timeout: 2_000 });
  }
  await expect(answer).not.toContainText("net_pnl", { timeout: 2_000 });
  await page.getByTestId("level-technical").last().click();
  await expect(page.getByTestId("check-technical").last()).toBeVisible();
  await expect(page.getByTestId("withheld-technical")).toHaveCount(0);
  // the technical level replaces content-answer; the withheld answer's whole article is read (not the page: the notebook's first,
  // confirmed run of the same plan above it shows its own net result, which is this value)
  const article = page.getByTestId("answer").last();
  for (const shown of new Set([String(v), v.toFixed(2), v.toFixed(1)])) {
    await expect.soft(article, `the withheld net result ${shown}, at the technical level`).not.toContainText(shown, { timeout: 2_000 });
  }
});

// Neither calculation's values at their first difference (here the number of sessions each selected) are in the answer: the
// headline and the lines under it say what the two calculations differ in, not by how much. V13 (w6-frontend, round r1 triage
// rank 10): not under Technical details either (they were, with a line saying they are not an answer).
test("(1d) a withheld study does not show either calculation's values in the answer", async ({ page }) => {
  const { w } = await withheldTurn(page, PLAN_W, "v11 state run study: after LNG falls 2% or more since 2021, how often does it close above its open?", "LNG");
  const { first, second } = w.hidden;
  expect(first, "the withheld record names the values of its first difference").not.toBeUndefined();
  const answer = page.getByTestId("content-answer");
  await expect(answer).toContainText("No figure is shown for this result.");
  await expect.soft(answer).not.toContainText(`${first} against ${second}`, { timeout: 2_000 });
  const asWord = (x: unknown) => new RegExp(`(?<![\\d.])${String(x).replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![\\d.])`);
  await expect(page.getByTestId("headline")).not.toHaveText(asWord(first), { timeout: 2_000 });
  await expect(page.getByTestId("headline")).not.toHaveText(asWord(second), { timeout: 2_000 });
  await page.getByTestId("level-technical").last().click();
  await expect(page.getByTestId("check-technical").last()).toBeVisible();
  await expect(page.getByTestId("withheld-technical")).toHaveCount(0);
  await expect(page.getByTestId("answer").last()).not.toContainText(`${first} against ${second}`, { timeout: 2_000 });
});

test("(2) the model fails: the error is said plainly, with no answer and no figure", async ({ page }) => {
  fs.writeFileSync(SCRIPT_FILE(), "{ this is not JSON");
  try {
    await start(page, "v11 state error: how often does LNG close above its open?");
    const err = page.getByTestId("tools-error").last();
    await expect(err).toBeVisible({ timeout: 60_000 });
    await expect(err).toContainText("No answer was made");
    await expect(err).toContainText("The model could not be used: the script file of the scripted test model is not valid JSON. Nothing was guessed.");
  } finally {
    writeScript();
  }
  await expect(page.getByTestId("answer")).toHaveCount(0);
  await expect(page.getByTestId("headline")).toHaveCount(0);
  await expect(page.getByTestId("figures")).toHaveCount(0);
  await expect(page.getByTestId("plan-card")).toHaveCount(0);
});

test("(3) a plan waiting for a go-ahead is discarded: it is not run, and the notebook says so", async ({ page }) => {
  const results = path.join(DIR, "plan_results");
  const stored = () => (fs.existsSync(results) ? fs.readdirSync(results).filter((f) => f.endsWith(".json")).length : 0);
  await start(page, "v11 state propose: after OTH falls 2% or more, how often does it close above its open?");
  const waiting = page.getByTestId("plan-waiting").last();
  await expect(waiting).toHaveAttribute("data-live", "true", { timeout: 60_000 });
  await expect(waiting.locator('[data-testid="plan-part"][data-path="symbol"]')).toContainText("OTH");
  const before = stored();
  await waiting.getByTestId("plan-discard").click();
  const done = page.getByTestId("plan-waiting").last();
  await expect(done).toHaveAttribute("data-resolved", "discarded", { timeout: 30_000 });
  await expect(done).toHaveAttribute("data-live", "false");
  await expect(done.getByTestId("plan-not-run")).toContainText("Discarded: nothing was run.");
  await expect(page.getByTestId("plan-run")).toHaveCount(0);
  await expect(page.getByTestId("note").last()).toHaveText("Discarded: that plan was not run.");
  await expect(page.getByTestId("headline")).toHaveCount(0);
  await expect(page.getByTestId("plan-card")).toHaveCount(0);
  expect(stored(), "no result was stored").toBe(before);
});

test("(4) review mode: a question answered at once otherwise waits with its plan; Run runs it", async ({ page, request }) => {
  const r = await request.put("/api/settings", { data: { settings: { "ai.exec_mode": "review" } } });
  expect(r.ok(), await r.text()).toBeTruthy();
  try {
    await start(page, "v11 state review: after LNG falls 2% or more since 2020, how often does it close above its open?");
  } finally {
    await request.put("/api/settings", { data: { settings: { "ai.exec_mode": saved["ai.exec_mode"] ?? "quick" } } }); // a notebook keeps the mode it was opened with
  }
  const waiting = page.getByTestId("plan-waiting").last();
  await expect(waiting).toHaveAttribute("data-live", "true", { timeout: 60_000 });
  await expect(waiting.getByTestId("plan-reasons")).toContainText("Review mode is on: every plan is shown before it runs.");
  await expect(waiting.locator('[data-testid="plan-part"][data-path="period"]')).toContainText("2020");
  await expect(page.getByTestId("headline")).toHaveCount(0);
  await waiting.getByTestId("plan-run").click();
  await expect(page.getByTestId("headline").last()).toContainText("LNG", { timeout: 60_000 });
  await expect(page.getByTestId("figures")).toBeVisible();
  await expect(page.getByTestId("plan-card").last().locator('[data-path="period"]')).toContainText("2020");
  await expect(page.getByTestId("plan-card").last().getByTestId("plan-verified")).toHaveAttribute("data-status", "same");
  const resolved = page.getByTestId("plan-waiting").first();
  await expect(resolved).toHaveAttribute("data-resolved", "run");
});

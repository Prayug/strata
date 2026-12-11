/* V13, the result page's two actions:
   - "Change and run again" (pages/v12/RunAgain.tsx) against the real engine: the seeded XYZ study (synthetic fixture prices of
     backend/tests/test_v11_backtest.py, added by `tests.e2e_seed --v12`) with a shorter period is checked, run, and opens as a
     new result; the plan unchanged gives the same id and the page says so; a broken plan shows the engine's own problems and
     Run stays disabled.
   - "Ask about this result" (pages/v12/AskAbout.tsx) with stand-in routes (page.route), not the real Claude Code: what is
     posted to /api/ask for a result made inside a conversation and for one that was not, and a refusal shown in words.
   Runs after zz_v12 (it seeds the same results; run twice, the seed does nothing the second time). */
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
  // the seeded study has no period of its own (the whole stored history), so a period written here is a change
  study = heads.find((h) => h.kind === "study" && h.question === "How often does XYZ close above its open?" && !h.plan?.period?.start)?.id ?? "";
  backtest = heads.find((h) => h.kind === "backtest" && h.status === "confirmed")?.id ?? "";
  expect(study && backtest, "the seed holds the v12 study and a confirmed backtest").toBeTruthy();
}

test.beforeAll(async ({ request }) => {
  test.setTimeout(300_000);
  execFileSync(python, ["-m", "tests.e2e_seed", "--v12", DIR], { cwd: backend, stdio: "pipe", timeout: 280_000 });
  await findSaved(request);
});

async function openRunAgain(page: Page, id: string) {
  await page.goto(`/r/${id}`);
  await expect(page.getByTestId("run-again")).toBeVisible();
  await page.getByTestId("run-again-open").getByRole("button", { name: "Change and run again" }).click();
  await expect(page.getByTestId("run-again-body")).toBeVisible();
}

test("v13 change and run again: a shorter period is checked, run, and opens as a new result", async ({ page }) => {
  test.setTimeout(180_000);
  await openRunAgain(page, study);
  const run = page.getByTestId("run-again-run");
  await expect(run).toBeDisabled();                                         // nothing checked yet
  await expect(page.getByTestId("run-again-changes")).toContainText("Nothing yet");
  await page.getByTestId("run-again-body").getByTestId("run-again-from").fill("2024-03-27");
  await page.getByTestId("run-again-to").fill("2024-04-05");
  await expect(page.getByTestId("run-again-changes")).toContainText("Period: the whole stored history → 27 Mar 2024 to 5 Apr 2024");
  await expect(run).toBeDisabled();
  await page.getByTestId("run-again-check").click();
  await expect(page.getByTestId("run-again-reading")).toContainText("XYZ");
  await expect(page.getByTestId("run-again-reading")).toContainText("2024-03-27");
  await expect(run).toBeEnabled();
  // an edit after the check disables Run again until the plan is checked again
  await page.getByTestId("run-again-to").fill("2024-04-04");
  await expect(run).toBeDisabled();
  await expect(page.getByTestId("run-again-stale")).toBeVisible();
  await page.getByTestId("run-again-to").fill("2024-04-05");
  await page.getByTestId("run-again-check").click();
  await expect(run).toBeEnabled();
  await run.click();
  await page.waitForURL((u) => /\/r\/[0-9a-f]{12}$/.test(u.pathname) && !u.pathname.endsWith(study), { timeout: 120_000 });
  const fresh = page.url().split("/r/")[1];
  await expect(page.getByTestId("result-question")).toContainText("How often does XYZ close above its open? (changed: period: the whole stored history → 27 Mar 2024 to 5 Apr 2024)");
  // the new result is a stored result of its own, with the period in its plan; the old one is unchanged
  const view = await (await page.request.get(`/api/lib/results/${fresh}`)).json();
  expect(view.plan.period).toEqual({ start: "2024-03-27", end: "2024-04-05" });
  const old = await (await page.request.get(`/api/lib/results/${study}`)).json();
  expect(old.plan.period?.start ?? null).toBeNull();
  // the form starts again from the new result's own plan
  await page.getByTestId("run-again-open").getByRole("button", { name: "Change and run again" }).click();
  // w5-shell: a result run again from this page names its source under "Where did this come from?", whose row has the testid
  // run-again-from too, so the date field is looked for inside the form
  await expect(page.getByTestId("provenance").getByTestId("run-again-from")).toBeVisible();
  await expect(page.getByTestId("run-again-body").getByTestId("run-again-from")).toHaveValue("2024-03-27");
});

test("v13 change and run again: nothing changed cannot be run; an engine answer with this result's id is said in words (stand-in run)", async ({ page }) => {
  await openRunAgain(page, backtest);
  await page.getByTestId("run-again-check").click();
  await expect(page.getByTestId("run-again-reading")).toBeVisible();
  await expect(page.getByTestId("run-again-run")).toBeDisabled();          // the stored plan as it is: running it would only store it again
  // a change whose run the engine answers with this same id (answered by this file: no stored record is written over)
  let runs = 0;
  await page.route("**/api/plan/run", (route) => { runs++; return json(route, { result_id: backtest, status: "confirmed", headline: "stand-in" }); });
  await page.getByTestId("run-again-body").getByTestId("run-again-from").fill("2024-01-01");
  await page.getByTestId("run-again-check").click();
  await expect(page.getByTestId("run-again-run")).toBeEnabled();
  await page.getByTestId("run-again-run").click();
  await expect(page.getByTestId("run-again-same")).toContainText("Same calculation, nothing changed");
  await expect(page.getByTestId("run-again-same")).toContainText(backtest);
  expect(runs).toBe(1);
  expect(page.url()).toContain(`/r/${backtest}`);
});

test("v13 change and run again: a broken plan shows the engine's problems and cannot be run", async ({ page }) => {
  await openRunAgain(page, study);
  await page.getByTestId("run-again-json-open").getByRole("button", { name: "Edit the plan as JSON" }).click();
  const box = page.getByTestId("run-again-json");
  await box.fill("{ not json");
  await expect(page.getByTestId("run-again-json-error")).toContainText("The JSON does not read");
  await expect(page.getByTestId("run-again-check")).toBeDisabled();
  const plan = JSON.parse(JSON.stringify((await (await page.request.get(`/api/lib/results/${study}`)).json()).plan));
  delete plan.measure;
  await box.fill(JSON.stringify(plan, null, 2));
  await expect(page.getByTestId("run-again-changes")).toContainText("Other parts of the plan edited by hand");
  await page.getByTestId("run-again-check").click();
  await expect(page.getByTestId("run-again-problems")).toContainText("measure");
  await expect(page.getByTestId("run-again-run")).toBeDisabled();
  await page.getByTestId("run-again-reset").click();
  await expect(page.getByTestId("run-again-changes")).toContainText("Nothing yet");
});

/* ------------------------------------------------------------------------------------------------ ask about this result */

const READY = { engine: "claude_code", chosen: true, sign_in_here: false,
  claude_code: { found: true, version: "stand-in", signed_in: true, ready: true, problem: null, what_to_do: null } };
const CONV = "c0ffeec0ffee";
const json = (route: Route, body: any, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

async function standIn(page: Page, onAsk: (body: any) => { status: number; body: any }) {
  await page.route(/\/api\/ask(\/|$|\?)/, async (route: Route) => {
    const url = new URL(route.request().url());
    if (url.pathname === "/api/ask/status") return json(route, READY);
    if (url.pathname === "/api/ask" && route.request().method() === "POST") {
      const r = onAsk(route.request().postDataJSON());
      return json(route, r.body, r.status);
    }
    if (url.pathname === `/api/ask/${CONV}`) return json(route, { id: CONV, title: "stand-in", created: "2026-12-11T05:00:00Z", running: false, turns: [] });
    if (url.pathname.endsWith("/stream")) return route.fulfill({ status: 200, contentType: "text/event-stream", body: "" });
    return route.continue();
  });
}

test("v13 ask about this result: a result without a conversation starts a new one that names it", async ({ page }) => {
  const posted: any[] = [];
  await standIn(page, (b) => { posted.push(b); return { status: 200, body: { conversation: CONV, turn: 1 } }; });
  await page.goto(`/r/${study}`);
  const box = page.getByTestId("ask-about-input");
  await expect(box).toBeVisible();
  await expect(page.getByTestId("ask-about-plan-note")).toContainText("count toward your Claude plan");
  await box.fill("Is that more than on a random day?");
  await box.press("Enter");
  await page.waitForURL(`**/c/${CONV}`);
  expect(posted).toEqual([{ text: `About result ${study} ("How often does XYZ close above its open?"): Is that more than on a random day?`, conversation: null }]);
});

test("v13 ask about this result: a result made in a conversation asks there; a refusal is shown in words", async ({ page, request }) => {
  const FAKE = "abcabcabcabc";
  const real = await (await request.get(`/api/lib/results/${study}`)).json();
  const view = { ...real, id: FAKE, origin: { via: "mcp", session: "s", seq: 1, conversation: CONV, consulted: [], uses: [], batch: null } };
  await page.route(`**/api/lib/results/${FAKE}`, (route) => json(route, view));
  const posted: any[] = [];
  let refuse = true;
  await standIn(page, (b) => {
    posted.push(b);
    return refuse ? { status: 409, body: { detail: "A turn is already running in this conversation; wait for it to finish or stop it." } }
      : { status: 200, body: { conversation: CONV, turn: 2 } };
  });
  await page.goto(`/r/${FAKE}`);
  await expect(page.getByTestId("ask-about-where")).toContainText("the conversation this result came from");
  const box = page.getByTestId("ask-about-input");
  await box.fill("And on Mondays?");
  await box.press("Enter");
  const refused = page.getByTestId("ask-about-refused");
  await expect(refused).toContainText("A turn is already running in this conversation");
  await expect(refused.getByRole("link", { name: "Open the conversation" })).toHaveAttribute("href", `/c/${CONV}`);
  refuse = false;
  await box.press("Enter");
  await page.waitForURL(`**/c/${CONV}`);
  expect(posted).toEqual([
    { text: `About result ${FAKE}: And on Mondays?`, conversation: CONV },
    { text: `About result ${FAKE}: And on Mondays?`, conversation: CONV },
  ]);
});

test("v13 ask about this result: nothing is offered while Claude Code is not ready", async ({ page }) => {
  await page.route("**/api/ask/status", (route) => json(route, { ...READY, claude_code: { ...READY.claude_code, ready: false, signed_in: false } }));
  await page.goto(`/r/${study}`);
  await expect(page.getByTestId("study-view")).toBeVisible();
  await expect(page.getByTestId("ask-about")).toHaveCount(0);
});

/* ------------------------------------------------------------------------------------------------ a futures result */

test("v13 a futures result is drawn by its own page, and its plan goes through the same check with the symbol changed (stand-in view)", async ({ page, request }) => {
  // A synthetic view: a real seeded study's record with asset_class "future" and a futures plan written here. The check route is
  // answered by this file, so this pins down only what the page sends; the engine's handling of futures plans is not exercised.
  const FAKE = "f00df00df00d";
  const real = await (await request.get(`/api/lib/results/${study}`)).json();
  const plan = { kind: "futures_study", symbol: "NQ", bar_minutes: 5, period: { start: "2026-09-10" }, measure: { type: "stand-in" } };
  const view = { ...real, id: FAKE, asset_class: "future", symbol: "NQ", plan, origin: null };
  await page.route(`**/api/lib/results/${FAKE}`, (route) => json(route, view));
  const checked: any[] = [];
  await page.route("**/api/plan/check", (route) => {
    checked.push(route.request().postDataJSON());
    return json(route, { valid: true, kind: "futures_study", reading: "On ES (stand-in reading).", parts: [] });
  });
  await page.goto(`/r/${FAKE}`);
  await expect(page.getByTestId("study-view")).toHaveCount(0);            // not drawn as a stock study
  await page.getByTestId("run-again-open").getByRole("button", { name: "Change and run again" }).click();
  await expect(page.getByTestId("run-again-symbol").locator("option")).toHaveText(["NQ", "MNQ", "ES", "MES", "RTY", "M2K", "YM", "MYM"]);
  await page.getByTestId("run-again-symbol").selectOption("ES");
  await page.getByTestId("run-again-check").click();
  await expect(page.getByTestId("run-again-reading")).toContainText("stand-in reading");
  expect(checked).toEqual([{ plan: { ...plan, symbol: "ES" } }]);
});

/* End-to-end for the V12 pages, on the seeded server of playwright.config.ts (never the owner's site or data).
   The saved results come from backend/tests/e2e_seed.py (`v12_results`, run by beforeAll below into the running server's
   throw-away folder): one study and three backtests on the fixture symbol XYZ, run by the project's own command line: a call
   every session, a call only after a session that rose (two sessions), a put every session. This file runs last (zz_) because
   the symbol adds a dataset that e2e/lab.spec.ts counts.

   The conversation page is tested with STAND-IN events: the browser's requests to /api/ask are answered by this file
   (page.route), not by Claude Code. That checks the page's plumbing only (replay, one card per result id, progress, usage,
   the final text replacing the streamed one, Stop); it is no evidence that the real program or the server's bridge works.
   The result cards in it are the real seeded results, read from the real server. */
import { expect, test, type APIRequestContext, type Page, type Route } from "@playwright/test";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const DIR = process.env.E2E_DATA_DIR!;
const backend = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../backend");
const venv = path.join(backend, ".venv/bin/python");
const python = process.env.STRATA_PYTHON || (fs.existsSync(venv) ? venv : "python");

const SHOTS = process.env.V12_SHOTS_DIR || "";
async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: true });
}

interface Saved { study: string; every: string; afterRise: string; puts: string }
let saved: Saved;

async function findSaved(request: APIRequestContext): Promise<Saved> {
  const r = await request.get("/api/lib/entries?q=XYZ&limit=50");
  expect(r.ok()).toBeTruthy();
  const entries: any[] = (await r.json()).entries.filter((e: any) => e.ref.startsWith("result:"));
  const heads = await Promise.all(entries.map(async (e) => (await request.get(`/api/lib/results/${e.ref.slice(7)}`)).json()));
  const study = heads.find((h) => h.kind === "study")?.id;
  // the call after a rise is the backtest whose entry has a condition (it traded on two sessions)
  const afterRise = heads.find((h) => h.kind === "backtest" && (h.plan?.entry?.where ?? []).length > 0)?.id;
  const others = heads.filter((h) => h.kind === "backtest" && h.id !== afterRise);
  const every = others.find((h) => JSON.stringify(h.plan).includes('"right":"call"'))?.id;
  const puts = others.find((h) => JSON.stringify(h.plan).includes('"right":"put"'))?.id;
  expect(study && every && afterRise && puts, "the seed holds the four v12 results").toBeTruthy();
  return { study, every, afterRise, puts } as Saved;
}

test.beforeAll(async ({ request }) => {
  test.setTimeout(300_000);
  execFileSync(python, ["-m", "tests.e2e_seed", "--v12", DIR], { cwd: backend, stdio: "pipe", timeout: 280_000 });
  saved = await findSaved(request);
});

test("v12 home renders with recent research", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("home")).toBeVisible();
  await expect(page.getByText("Ask what the market has done before.")).toBeVisible();
  await expect(page.getByTestId("home-ask")).toBeVisible();
  await expect(page.getByTestId("recent").getByTestId("entry").first()).toBeVisible();
  await expect(page.getByTestId("recent")).toContainText("How often does XYZ close above its open?");
  await shot(page, "home");
});

test("v12 library lists the saved results", async ({ page }) => {
  await page.goto("/library");
  await expect(page.getByTestId("library")).toBeVisible();
  const rows = page.getByTestId("library").getByTestId("entry");
  await expect(rows.filter({ hasText: "XYZ" }).first()).toBeVisible();
  await expect(page.getByTestId("library")).toContainText("How often does XYZ close above its open?");
  await expect(page.getByTestId("library")).toContainText("Calls every session, calls after a rise, or puts every session");
  await shot(page, "library");
});

test("v12 study page shows its figure and the sessions table opens a session", async ({ page }) => {
  await page.goto(`/r/${saved.study}`);
  await expect(page.getByTestId("study-view")).toBeVisible();
  await expect(page.getByTestId("hero").first()).toContainText("40.0%");
  await shot(page, "study");
  const row = page.getByTestId("session-row").first();
  await row.scrollIntoViewIfNeeded();
  await row.click();
  const sheet = page.getByTestId("session-sheet");
  await expect(sheet).toBeVisible();
  await expect(sheet.getByTestId("session-candles").locator("canvas").first()).toBeVisible();
  await shot(page, "study-session");
});

test("v12 backtest page: account curve, trade filters, a trade in the inspector with both charts", async ({ page }) => {
  await page.goto(`/r/${saved.every}`);
  await expect(page.getByTestId("backtest-view")).toBeVisible();
  await expect(page.getByTestId("bt-equity").locator("canvas").first()).toBeVisible();
  const rows = page.getByTestId("trade-row");
  await expect(rows).toHaveCount(9);
  await page.getByTestId("trades-win").click();
  await expect(rows).toHaveCount(1);
  await page.getByTestId("trades-loss").click();
  await expect(rows).toHaveCount(8);
  await page.getByTestId("trades-all").click();
  await expect(rows).toHaveCount(9);
  await shot(page, "backtest");
  await rows.first().click();
  const sheet = page.getByTestId("trade-sheet");
  await expect(sheet).toBeVisible();
  await expect(sheet.getByTestId("trade-underlying").locator("canvas").first()).toBeVisible();
  await expect(sheet.getByTestId("trade-contract").first().locator("canvas").first()).toBeVisible();
  await shot(page, "backtest-trade");
});

test("v12 comparison: leaving a strategy out works the page out again", async ({ page }) => {
  await page.goto(`/compare?ids=${saved.every},${saved.afterRise},${saved.puts}`);
  await expect(page.getByTestId("compare")).toBeVisible();
  const title = page.getByTestId("compare-title");
  await expect(title).toContainText(/^3 /);
  await page.getByTestId("scope-common").click();
  await expect(title).toContainText("3 strategies over 2 common sessions");
  const table = page.getByTestId("side-by-side");
  await expect(table).toBeVisible();
  const before = await table.innerText();
  await shot(page, "compare");
  await page.getByTestId("strategy-toggle").nth(1).click();
  await expect(title).toContainText("2 strategies over 9 common sessions");
  await expect(table).not.toHaveText(before);
  await shot(page, "compare-two");
});

/* ------------------------------------------------------------------------------------------------ the conversation */
const SID = "e2e0c0ffee01";
const sse = (evs: any[]) => evs.map((e) => `data: ${JSON.stringify(e)}\n\n`).join("");
const iso = (msAgo = 0) => new Date(Date.now() - msAgo).toISOString();

test("conversation page plumbing (stand-in events, not the real Claude Code)", async ({ page }) => {
  const r1 = saved.every, r2 = saved.afterRise, r3 = saved.puts;
  const Q1 = "Stand-in question: calls or puts on XYZ?";
  const Q2 = "Stand-in follow-up: and after a rise?";
  const usage = { windows: [{ name: "five_hour", percent: 42, resets: null }], status: "allowed", extra_usage: false };
  const runningStep = { id: "s1", tool: "run_backtests", label: "Running 3 backtests", status: "running", seconds: null, result_id: null };
  const turn1Final = {
    n: 1, question: Q1, status: "done", text: "**Final answer.** Calls every session made the most over these sessions; see `" + r1 + "`.",
    steps: [{ ...runningStep, status: "done", seconds: 12.5, done: 3, total: 3 }], results: [r1, r2, r3], error: null,
    figures_check: { checked: 2, not_found: [] }, seconds: 72, started: iso(80_000), model: "opus", usage,
  };
  const running1 = { ...turn1Final, status: "running", text: "", steps: [], results: [], figures_check: null, seconds: null, usage: null };
  const conv = { id: SID, title: Q1, created: iso(90_000), running: true, turns: [running1] as any[] };
  // what the stream holds: the running part of turn 1 (replayed on every connection), then its end once `end1` is set
  const part1 = [
    { type: "start", turn: 1, model: "opus" },
    { type: "text", delta: "Streamed words between tool calls. " },
    { type: "step", step: runningStep },
    { type: "result", result_id: r1, head: { result_id: r1 } },           // early: before the step has finished
    { type: "progress", step: "s1", done: 1, total: 3, label: "1 of 3 backtests finished" },
    { type: "result", result_id: r1, head: { result_id: r1 } },           // the same result again
    { type: "usage", ...usage },
    { type: "progress", step: "s1", done: 2, total: 3, label: "2 of 3 backtests finished" },
  ];
  const end1 = [
    { type: "result", result_id: r2, head: { result_id: r2 } },
    { type: "result", result_id: r3, head: { result_id: r3 } },
    { type: "step", step: { ...runningStep, status: "done", seconds: 12.5 } },
    { type: "text", delta: "More streamed words." },
    { type: "done", turn: turn1Final },
  ];
  const running2 = {
    n: 2, question: Q2, status: "running", text: "", steps: [], results: [], error: null, figures_check: null, seconds: null,
    started: iso(), model: "opus", usage: null,
  };
  const stopped = "You stopped this answer before it was finished.", again = "Ask again when you are ready.";
  const stopErr = { kind: "stopped", message: stopped, what_to_do: again };
  const turn2Final = { ...running2, status: "stopped", text: "Partial: it starts from `" + r2 + "`", error: stopErr, seconds: 9, usage };
  const part2 = [
    { type: "start", turn: 2, model: "opus" },
    { type: "text", delta: "Partial: it starts from `" + r2 + "`" },
    { type: "step", step: { id: "s2", tool: "get_result", label: "Reading a result", status: "running", seconds: null, result_id: null } },
  ];
  const end2 = [{ type: "error", error: stopErr }, { type: "done", turn: turn2Final }];
  let phase: "1" | "1-end" | "2" | "2-end" = "1";
  let streams = 0;
  const posted: any[] = [];

  await page.route(/\/api\/ask(\/|$|\?)/, async (route: Route) => {
    const req = route.request();
    const url = new URL(req.url());
    const json = (body: any) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
    if (url.pathname === `/api/ask/${SID}/stream`) {
      streams++;
      const evs = phase === "1" ? part1 : phase === "1-end" ? [...part1, ...end1] : phase === "2" ? part2 : [...part2, ...end2];
      if (phase === "1-end") { conv.running = false; conv.turns = [turn1Final]; }
      if (phase === "2-end") { conv.running = false; conv.turns = [turn1Final, turn2Final]; }
      return route.fulfill({ status: 200, headers: { "content-type": "text/event-stream", "cache-control": "no-cache" }, body: sse(evs) });
    }
    if (url.pathname === `/api/ask/${SID}/stop` && req.method() === "POST") { phase = "2-end"; return json({ stopped: true }); }
    if (url.pathname === `/api/ask/${SID}`) return json(conv);
    if (url.pathname === "/api/ask" && req.method() === "POST") {
      posted.push(req.postDataJSON());
      conv.running = true;
      conv.turns = [turn1Final, running2];
      phase = "2";
      return json({ conversation: SID, turn: 2 });
    }
    if (url.pathname === "/api/ask/status") {
      const cc = { found: true, version: "0.0.0", signed_in: true, ready: true, problem: null, what_to_do: null };
      return json({ engine: "claude_code", chosen: true, claude_code: cc });
    }
    return route.fulfill({ status: 404, contentType: "application/json", body: JSON.stringify({ detail: "not in this stand-in" }) });
  });

  // ---- a page opened in the middle of turn 1: the stream replays it from its start
  await page.goto(`/c/${SID}`);
  const turn = page.getByTestId("turn").first();
  await expect(turn.getByTestId("turn-question")).toHaveText(Q1);
  await expect(turn.getByTestId("turn-answer")).toContainText("Streamed words between tool calls.");
  await expect(turn.getByTestId("turn-step-state")).toHaveText("2 of 3 backtests finished");
  await expect(turn.getByTestId("turn-usage")).toHaveText("42% of this plan's five-hour allowance used.");
  await expect(turn.getByTestId("turn-stop")).toBeVisible();
  // one line for a result reported twice (and again on every replay)
  await expect(turn.getByTestId("turn-result")).toHaveCount(1);
  // answer first: the answer comes before the progress block, the results after it
  const parts = '[data-testid="turn-answer"],[data-testid="turn-progress"],[data-testid="turn-results"]';
  const order = await turn.evaluate((el, sel) => [...el.querySelectorAll(sel)]
    .map((x) => x.getAttribute("data-testid")), parts);
  expect(order).toEqual(["turn-answer", "turn-progress", "turn-results"]);
  // V14: the next question can be typed meanwhile (it is refused in words, and kept, until this answer is there: zz_v14_conversation)
  await expect(page.getByTestId("follow-up-ask")).toBeEnabled();
  await shot(page, "conversation-running");

  // ---- the turn ends: the stored text replaces the streamed one, three results, progress folded away
  phase = "1-end";
  await expect(turn).toHaveAttribute("data-status", "done");
  await expect(turn.getByTestId("turn-answer")).toContainText("Final answer.");
  await expect(turn.getByTestId("turn-answer")).not.toContainText("Streamed words");
  await expect(turn.getByTestId("turn-progress")).toHaveCount(0);
  await expect(turn.getByTestId("turn-result")).toHaveCount(3);
  // what to compare is the server's choice (different rules at one cost setting), said in words; the link names those results
  await expect(turn.getByTestId("turn-compare")).toContainText("Compare the 3 strategies tested on XYZ");
  await expect(turn.getByTestId("turn-compare")).toHaveAttribute("data-chosen", "offer");
  expect((await turn.getByTestId("turn-compare").getByRole("link").getAttribute("href")) || "").toMatch(/^\/compare\?ids=[0-9a-f]{12}(,[0-9a-f]{12}){2}$/);
  await expect(turn.getByTestId("turn-how")).toContainText("Answered in 1 min");
  await expect(turn.getByTestId("turn-how")).not.toHaveAttribute("open", "");
  await expect(turn.getByTestId("turn-usage")).toHaveText("42% of this plan's five-hour allowance used.");
  await expect(turn.getByTestId("md-result-link")).toHaveAttribute("href", `/r/${r1}`);
  // no turn runs: the stream is not opened again and again
  const opened = streams;
  await page.waitForTimeout(2500);
  expect(streams).toBe(opened);
  await shot(page, "conversation-done");

  // ---- a follow-up, then Stop
  await page.getByTestId("follow-up-ask").fill(Q2);
  await page.getByTestId("follow-up-ask").press("Enter");
  await expect.poll(() => posted.length).toBe(1);
  expect(posted[0]).toEqual({ text: Q2, conversation: SID, request: expect.stringMatching(/^[0-9a-f]{24}$/) });  // V14: the question's own name, so that a lost reply never asks it twice
  const second = page.getByTestId("turn").nth(1);
  await expect(second.getByTestId("turn-question")).toHaveText(Q2);
  await expect(second.getByTestId("turn-stop")).toBeVisible();
  // an earlier result named in a later answer stays a link
  await expect(second.getByTestId("md-result-link")).toHaveAttribute("href", `/r/${r2}`);
  await second.getByTestId("turn-stop").click();
  await expect(second).toHaveAttribute("data-status", "stopped");
  await expect(second.getByTestId("turn-stopped")).toHaveText(`${stopped} ${again}`);
  await expect(second.getByTestId("turn-error")).toHaveCount(0);
  await expect(second.getByTestId("turn-retry")).toBeVisible();
  await expect(page.getByTestId("follow-up-ask")).toBeEnabled();
  // the first turn is untouched
  await expect(turn.getByTestId("turn-result")).toHaveCount(3);
  await shot(page, "conversation-stopped");
});

test("missing-prices panel plumbing (stand-in routes, no download and no real fetch job)", async ({ page, request }) => {
  // A withheld backtest whose trades needed recorded prices that were never downloaded. The view is a real seeded backtest's,
  // altered here; the routes of the fetch are answered by this file. This checks the panel only: what it says, that the
  // button starts one job, that progress and Stop show, and that the end is read from the job's record.
  const FAKE = "feedfacecafe", JOB = "job-stand-in";
  const real = await (await request.get(`/api/lib/results/${saved.every}`)).json();
  const view = {
    ...real, id: FAKE, status: "withheld", backtest: null, study: null,
    headline: "Withheld: recorded prices its trades needed were never downloaded.",
    answer: { lead: "This result is withheld: recorded prices its trades needed were never downloaded.", points: [] },
    check: { agree: false, method: "second calculation", line: "Recorded prices its trades needed were never downloaded.", failed: [] },
    notes: [], unconfirmed: null, coverage: { pairs_needed: 40, pairs_missing: 3, trades_affected: 2, truncated: false },
  };
  const what = "3 contract-days (2 contracts over 3 sessions) that 2 trades of this backtest were held through are not stored; "
    + "fetching them from Stand-in takes 1 request, about 3 seconds, and then the plan runs again.";
  const est = { pairs: 3, requests: 1, est_seconds: 3, source: "standin", label: "Stand-in", possible: true, why_not: null, sessions: 3, pairs_to_fetch: 3, outside_window: 0 };
  const missing = { result_id: FAKE, symbol: "XYZ", pairs_needed: 40, pairs_missing: 3, trades_affected: 2, sessions: 3, contracts: 2,
    first: "2024-01-19", last: "2024-01-23", missing: [], missing_listed: 0, estimate: est, what };
  let phase: "idle" | "running" | "done" | "cancelled" = "idle";
  let fills = 0, cancels = 0;
  let now: any = missing;                                                     // what the stand-in says is missing at this moment
  let summary: any = { result_id: saved.every, status: "confirmed", pairs_missing_before: 3, pairs_missing_after: 0,
    fetched: { pairs_ok: 3, pairs_empty: 0, pairs_failed: 0, pairs_unavailable: 0, errors: [] } };
  const json = (route: Route, body: any, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
  await page.route(`**/api/lib/results/${FAKE}`, (route) => json(route, view));
  await page.route(`**/api/plan/results/${FAKE}/missing`, (route) => json(route, now));
  await page.route(`**/api/plan/results/${FAKE}/fill`, (route) => { fills++; phase = "running"; return json(route, { ...now, id: JOB, job: JOB }); });
  await page.route(`**/api/jobs/${JOB}/stream`, (route) => route.fulfill({
    status: 200, headers: { "content-type": "text/event-stream", "cache-control": "no-cache" },
    body: sse([{ id: JOB, status: "running", progress: 0.4, message: "fetching 3 missing contract-days" }]),   // then the stream drops
  }));
  await page.route(`**/api/jobs/${JOB}/cancel`, (route) => { cancels++; phase = "cancelled"; return json(route, { ok: true }); });
  await page.route(`**/api/runs/${JOB}`, (route) => json(route, phase === "done"
    ? { id: JOB, kind: "result_fill", status: "done", name: "stand-in", progress: 1, message: "complete", created_at: iso(), summary }
    : phase === "cancelled"
      ? { id: JOB, kind: "result_fill", status: "cancelled", name: "stand-in", progress: 0.4, message: "cancelled", created_at: iso() }
      : { id: JOB, kind: "result_fill", status: "running", name: "stand-in", progress: 0.4, message: "fetching", created_at: iso() }));

  await page.goto(`/r/${FAKE}`);
  const panel = page.getByTestId("missing-prices");
  await expect(panel.getByTestId("missing-what")).toHaveText(what);
  await expect(page.getByTestId("withheld")).toBeVisible();
  await panel.getByTestId("missing-fetch").click();
  await expect(panel.getByTestId("missing-progress")).toContainText("40%");
  await expect(panel.getByTestId("missing-progress")).toContainText("fetching 3 missing contract-days");
  await expect(panel.getByTestId("missing-stop")).toBeVisible();
  await expect(panel.getByTestId("missing-fetch")).toHaveCount(0);            // one job at a time
  expect(fills).toBe(1);
  await shot(page, "missing-prices-running");
  phase = "done";                                                             // the stream is gone: the end comes from the job's record
  await expect(panel.getByTestId("missing-ended")).toContainText("The prices were fetched and the plan ran again.", { timeout: 15_000 });
  await expect(panel.getByTestId("missing-new-result")).toHaveAttribute("href", `/r/${saved.every}`);
  await expect(panel.getByTestId("missing-progress")).toHaveCount(0);
  // the route here still answers as before the fetch (as a real one does for a moment): the closing line stands alone, with
  // no sentence about what was missing and no offer to fetch it again
  await expect(panel.getByTestId("missing-what")).toHaveCount(0);
  await expect(panel.getByTestId("missing-fetch")).toHaveCount(0);
  expect(cancels).toBe(0);
  await shot(page, "missing-prices-done");

  // After a reload the job's own line is gone: the route says which result the plan was run again as, with the way there.
  const storedWhat = `The prices this result was missing are stored now, and the plan was run again: it has a result, under the id ${saved.every}.`;
  now = { ...missing, pairs_missing: 0, sessions: 0, contracts: 0, estimate: null, stored_since: true,
    run_again_as: { result_id: saved.every, status: "confirmed" }, can_run_again: false, what: storedWhat };
  phase = "idle";
  await page.reload();
  await expect(panel.getByTestId("missing-what")).toContainText(storedWhat);
  await expect(panel.getByTestId("missing-new-result")).toHaveAttribute("href", `/r/${saved.every}`);
  await expect(panel.getByTestId("missing-fetch")).toHaveCount(0);
  await expect(panel.getByTestId("missing-run-again")).toHaveCount(0);
  await expect(panel.getByTestId("missing-ended")).toHaveCount(0);
  await shot(page, "missing-prices-run-again-as");

  // The prices are stored but the plan was never run again (its run failed, or they arrived another way): one button runs it.
  now = { ...now, run_again_as: null, can_run_again: true, what: "The prices this result was missing are stored now, but the plan has not been run again since." };
  summary = { result_id: saved.every, status: "confirmed", pairs_missing_before: 0, pairs_missing_after: 0, fetched: {} };
  await page.reload();
  await expect(panel.getByTestId("missing-what")).toContainText("has not been run again since");
  await expect(panel.getByTestId("missing-fetch")).toHaveCount(0);
  await panel.getByTestId("missing-run-again").click();
  await expect(panel.getByTestId("missing-progress")).toBeVisible();
  expect(fills).toBe(2);
  phase = "done";
  await expect(panel.getByTestId("missing-ended")).toContainText("The plan ran again.", { timeout: 15_000 });
  await expect(panel.getByTestId("missing-ended")).not.toContainText("were fetched");
  await expect(panel.getByTestId("missing-run-again")).toHaveCount(0);

  // Stop part-way: what was fetched before it is kept, and the panel says how much (from what is still missing afterwards).
  now = missing;
  phase = "idle";
  await page.reload();
  await panel.getByTestId("missing-fetch").click();
  await expect(panel.getByTestId("missing-stop")).toBeVisible();
  now = { ...missing, pairs_missing: 1, sessions: 1, contracts: 1, what: "1 contract-day is still missing." };
  await panel.getByTestId("missing-stop").click();
  await expect(panel.getByTestId("missing-ended")).toHaveText("Stopped. 2 contract-days had been fetched by then and are kept; the plan was not run again.", { timeout: 15_000 });
  expect(cancels).toBe(1);
  await expect(panel.getByTestId("missing-fetch")).toHaveText("Fetch what is still missing and run it again");
  await shot(page, "missing-prices-stopped");

  // A download that could not fetch everything says how much it could not, and why, beside the new result.
  summary = { result_id: saved.every, status: "withheld", pairs_missing_before: 1, pairs_missing_after: 1,
    fetched: { pairs_ok: 0, pairs_empty: 0, pairs_failed: 1, pairs_unavailable: 0, errors: ["2024-01-23: the provider answered 500"] } };
  phase = "idle";
  await page.reload();                                                        // the stand-in gives every job the same id: start from a clean page
  await panel.getByTestId("missing-fetch").click();
  await expect(panel.getByTestId("missing-progress")).toBeVisible();
  phase = "done";
  await expect(panel.getByTestId("missing-ended")).toContainText(
    "The plan ran again and its result is still withheld. 1 contract-day could not be fetched (2024-01-23: the provider answered 500).", { timeout: 15_000 });
});

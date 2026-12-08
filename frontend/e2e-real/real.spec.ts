/* The owner's three hands-on questions, asked through the website, answered by the Claude Code program installed on this
   computer with the owner's own sign-in. See real.config.ts for how to run it and what it costs (plan allowance, minutes).

   What it proves when it passes: a question typed into the website is answered by Claude Code through Strata's own
   tools, the answer and its results appear on the conversation page, a follow-up continues the same conversation, the
   results open as pages, and Stop ends a running turn and leaves no process behind. It asserts nothing about what the
   answer says: that is read by a person, from the files this test writes (REAL_OUT, next to the data copy by default). */
import { expect, test, type Locator, type Page } from "@playwright/test";
import { execSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

const OUT = process.env.REAL_OUT as string;
const DATA = process.env.REAL_DATA_DIR as string;
fs.mkdirSync(OUT, { recursive: true });

const Q1 = "How often does SPY's first five-minute candle predict the direction of the remaining trading session? "
  + "Sample size, accuracy, baseline comparison.";
const Q2 = "Backtest buying one ATM SPY 0DTE call at 6:35 AM Pacific when the first five-minute candle is green, and one ATM put "
  + "when it is red. Exit at 12:30 PM Pacific. Use actual historical option trades, include fees, and report net profit, win "
  + "rate, average trade, maximum drawdown and missing data. Do not substitute theoretical prices.";
const Q3 = "Now compare five strategies on that same setup (one ATM SPY 0DTE option bought at 6:35 AM Pacific, closed at 12:30 PM "
  + "Pacific, actual historical option trades, $0.70 commission per contract). A: a call when the first five-minute candle is "
  + "green and a put when it is red. B: a call every day. C: a put every day. D: the reverse of A (a put after a green candle, "
  + "a call after a red one). E: like A, but only when the first candle moved at least 0.25%. Look at each with 0%, 1% and 3% "
  + "slippage. Which did best after costs, is any difference between them statistically meaningful, and how much of it is "
  + "costs, single outlier trades and the market's own drift?";

type Log = { at: number; steps: string[]; results: string; text_chars: number };

function save(name: string, value: unknown) {
  fs.writeFileSync(path.join(OUT, name), typeof value === "string" ? value : JSON.stringify(value, null, 1));
}

async function chooseClaudeCode(page: Page) {
  await page.goto("/");
  await expect(page.getByTestId("home")).toBeVisible();
  const offer = page.getByTestId("claude-code-offer");
  const chosen = page.getByTestId("answered-by");
  await expect(offer.or(chosen).or(page.getByTestId("ask-problem")).first()).toBeVisible({ timeout: 60_000 });
  if (await offer.isVisible()) await offer.getByRole("button").click();   // the one click that chooses Claude Code (in the COPY's settings)
  await expect(chosen).toBeVisible({ timeout: 60_000 });
}

/** Wait until the last turn on the page has ended; keep a log of what the page showed meanwhile. */
async function follow(page: Page, name: string, maxMinutes: number): Promise<{ status: string; seconds: number; log: Log[] }> {
  const turn = page.getByTestId("turn").last();
  await expect(turn).toBeVisible({ timeout: 60_000 });
  const t0 = Date.now();
  const log: Log[] = [];
  let shots = 0;
  for (;;) {
    const status = (await turn.getAttribute("data-status")) || "";
    const secs = Math.round((Date.now() - t0) / 1000);
    const steps = await turn.getByTestId("turn-step").evaluateAll((els) => els.map((e) => `[${e.getAttribute("data-status")}] ${(e.textContent || "").trim()}`));
    const results = (await turn.getByTestId("turn-results-count").evaluateAll((els) => els.map((e) => (e.textContent || "").trim())))[0] || "";
    const text = (await turn.innerText()).length;
    const last = log[log.length - 1];
    if (!last || last.steps.join("|") !== steps.join("|") || last.results !== results) log.push({ at: secs, steps, results, text_chars: text });
    if (secs >= 20 * (shots + 1) && shots < 12) { shots += 1; await page.screenshot({ path: path.join(OUT, `${name}-running-${shots}.png`) }); }
    if (status && status !== "running") return { status, seconds: secs, log };
    if (secs > maxMinutes * 60) throw new Error(`${name}: still running after ${maxMinutes} minutes`);
    await page.waitForTimeout(1500);
  }
}

async function record(page: Page, name: string, question: string, r: { status: string; seconds: number | null; log: Log[] },
                      turn: Locator = page.getByTestId("turn").last()) {
  const ids = await turn.locator('a[href^="/r/"]').evaluateAll((els) => Array.from(new Set(els.map((e) => (e.getAttribute("href") || "").slice(3, 15)))));
  const link = turn.locator('a[href^="/compare"]').first();   // asked for only when it is there: a missing one would be waited for
  const compare = (await link.count()) ? await link.getAttribute("href") : null;
  save(`${name}.json`, { question, status: r.status, seconds_on_the_page: r.seconds, result_ids: ids, compare, log: r.log, url: page.url() });
  save(`${name}.txt`, await turn.innerText());
  await page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage: true });
  return { ids, compare };
}

/** How many turns an opened conversation shows. Read only once they are drawn: a count taken straight after the page
    opens is 0, and a test that waits for "one more than before" then fails although the question was asked. */
async function turnsShown(page: Page): Promise<number> {
  await expect(page.getByTestId("turn").first()).toBeVisible({ timeout: 60_000 });
  await expect(page.getByTestId("follow-up-ask")).toBeVisible({ timeout: 60_000 });
  let n = -1;
  for (let same = 0; same < 3;) {
    const now = await page.getByTestId("turn").count();
    same = now === n ? same + 1 : 0;
    n = now;
    await page.waitForTimeout(400);
  }
  return n;
}

/** A stored backtest's page and its first trade, as pictures and text. */
async function openBacktest(page: Page, name: string, id: string) {
  await page.goto(`/r/${id}`);
  await expect(page.getByText("Every trade")).toBeVisible({ timeout: 60_000 });
  save(`${name}-result.txt`, await page.locator("body").innerText());
  await page.screenshot({ path: path.join(OUT, `${name}-result.png`), fullPage: true });
  await page.getByTestId("trade-row").first().click();
  await expect(page.getByText("Why it was opened")).toBeVisible({ timeout: 60_000 });
  await page.waitForTimeout(2500);
  await page.screenshot({ path: path.join(OUT, `${name}-trade.png`) });
}

/** The first of these results that is a confirmed backtest (asked of the library, not guessed from the page). */
async function firstBacktest(page: Page, ids: string[]): Promise<string> {
  for (const id of ids) {
    const r = await page.request.get(`/api/lib/results/${id}`);
    if (!r.ok()) continue;
    const v = await r.json();
    if (v.kind === "backtest" && v.status === "confirmed") return id;
  }
  return "";
}

function kept_json(name: string): any {
  const f = path.join(OUT, name);
  try { return JSON.parse(fs.readFileSync(f, "utf8")); } catch { return null; }
}

function toolServers(): string[] {
  const all = execSync("pgrep -fl strata.mcp_server || true", { encoding: "utf8" }).split("\n").filter(Boolean);
  return all.filter((l) => l.includes(DATA));
}

test.describe.configure({ mode: "default" });   // one worker, in order; a later test still runs when an earlier one failed

const KEPT = path.join(OUT, "conversation.txt");
const kept = () => (fs.existsSync(KEPT) ? fs.readFileSync(KEPT, "utf8").trim() : "");

test("1. the first-candle question is answered on the website by Claude Code", async ({ page }) => {
  await chooseClaudeCode(page);
  await page.getByTestId("home-ask").fill(Q1);
  await page.getByTestId("home-ask").press("Enter");
  await page.waitForURL(/\/c\/[0-9a-f]+/, { timeout: 60_000 });
  fs.writeFileSync(KEPT, new URL(page.url()).pathname);
  const r = await follow(page, "q1", 12);
  const { ids } = await record(page, "q1", Q1, r);
  expect(r.status, "the turn ended as done").toBe("done");
  expect(ids.length, "the answer links at least one stored result").toBeGreaterThan(0);
  await page.goto(`/r/${ids[0]}`);
  await expect(page.getByText("Where did this come from?")).toBeVisible({ timeout: 60_000 });
  await page.screenshot({ path: path.join(OUT, "q1-result.png"), fullPage: true });
});

test("2. a follow-up runs the options backtest in the same conversation", async ({ page }) => {
  const conversation = kept();
  expect(conversation, "the first test made a conversation").not.toBe("");
  await page.goto(conversation);
  const before = await turnsShown(page);
  await page.getByTestId("follow-up-ask").fill(Q2);
  await page.getByTestId("follow-up").getByRole("button", { name: "Ask" }).click();
  await expect(page.getByTestId("turn")).toHaveCount(before + 1, { timeout: 60_000 });
  const r = await follow(page, "q2", 15);
  const { ids } = await record(page, "q2", Q2, r);
  expect(r.status).toBe("done");
  expect(ids.length).toBeGreaterThan(0);
  const bt = await firstBacktest(page, ids);
  expect(bt, "the answer links a confirmed backtest").not.toBe("");
  await openBacktest(page, "q2", bt);
});

test("2b. the first two answers already stored in the conversation are recorded (no question is asked)", async ({ page }) => {
  // For a conversation whose first two questions were answered in an earlier run: writes the same files tests 1 and 2
  // write, from the stored turns, without asking anything again.
  const conversation = kept();
  expect(conversation, "an earlier run made a conversation").not.toBe("");
  await page.goto(conversation);
  expect(await turnsShown(page), "the conversation holds the first two questions").toBeGreaterThanOrEqual(2);
  for (const [i, name, question] of [[0, "q1", Q1], [1, "q2", Q2]] as const) {
    const turn = page.getByTestId("turn").nth(i);
    await turn.scrollIntoViewIfNeeded();
    const status = (await turn.getAttribute("data-status")) || "";
    const { ids } = await record(page, name, question, { status, seconds: null, log: [] }, turn);
    expect(status, `${name} ended as done`).toBe("done");
    expect(ids.length, `${name} links at least one stored result`).toBeGreaterThan(0);
  }
  const ids = (kept_json("q2.json")?.result_ids as string[]) ?? [];
  const bt = await firstBacktest(page, ids);
  expect(bt, "the second answer links a confirmed backtest").not.toBe("");
  await openBacktest(page, "q2", bt);
});

test("3. the five-strategy comparison, with progress while it runs", async ({ page }) => {
  const conversation = kept();
  expect(conversation).not.toBe("");
  await page.goto(conversation);
  const before = await turnsShown(page);
  await page.getByTestId("follow-up-ask").fill(Q3);
  await page.getByTestId("follow-up").getByRole("button", { name: "Ask" }).click();
  await expect(page.getByTestId("turn")).toHaveCount(before + 1, { timeout: 60_000 });
  const r = await follow(page, "q3", 22);
  const { ids, compare } = await record(page, "q3", Q3, r);
  expect(r.status).toBe("done");
  expect(ids.length, "several backtests were stored").toBeGreaterThan(1);
  if (compare) {
    await page.goto(compare);
    await expect(page.getByText("Is one really better than another?")).toBeVisible({ timeout: 90_000 });
    await page.waitForTimeout(2500);
    save("q3-compare.txt", await page.locator("body").innerText());
    await page.screenshot({ path: path.join(OUT, "q3-compare.png"), fullPage: true });
  }
});

const Q3_ALONE = Q3.replace("Now compare", "Compare").replace("on that same setup", "on one setup");
const KEPT3 = path.join(OUT, "conversation-q3.txt");

test("3b. the five-strategy comparison asked as a conversation of its own, with progress while it runs", async ({ page }) => {
  // The same question, worded to stand alone, for when the first conversation cannot take it as a clean follow-up.
  await chooseClaudeCode(page);
  await page.getByTestId("home-ask").fill(Q3_ALONE);
  await page.getByTestId("home-ask").press("Enter");
  await page.waitForURL(/\/c\/[0-9a-f]+/, { timeout: 60_000 });
  fs.writeFileSync(KEPT3, new URL(page.url()).pathname);
  const r = await follow(page, "q3", 22);
  const { ids, compare } = await record(page, "q3", Q3_ALONE, r);
  expect(r.status).toBe("done");
  expect(ids.length, "several backtests were stored").toBeGreaterThan(1);
  if (compare) {
    await page.goto(compare);
    await expect(page.getByText("Is one really better than another?")).toBeVisible({ timeout: 90_000 });
    await page.waitForTimeout(2500);
    save("q3-compare.txt", await page.locator("body").innerText());
    await page.screenshot({ path: path.join(OUT, "q3-compare.png"), fullPage: true });
  }
});

test("3c. the stored comparison answer and the comparison it offers are recorded (no question is asked)", async ({ page }) => {
  const conversation = fs.existsSync(KEPT3) ? fs.readFileSync(KEPT3, "utf8").trim() : "";
  expect(conversation, "test 3b made a conversation").not.toBe("");
  await page.setViewportSize({ width: 1280, height: 2400 });
  await page.goto(conversation);
  await turnsShown(page);
  const turn = page.getByTestId("turn").last();
  const status = (await turn.getAttribute("data-status")) || "";
  const { ids, compare } = await record(page, "q3-stored", Q3_ALONE, { status, seconds: null, log: [] }, turn);
  expect(status).toBe("done");
  expect(ids.length, "several backtests were stored").toBeGreaterThan(1);
  expect(compare, "the answer offers a comparison").not.toBeNull();
  const line = turn.getByTestId("turn-compare");
  save("q3-compare-line.txt", await line.innerText());
  save("q3-table.txt", await turn.getByTestId("turn-table").innerText());
  expect(await turn.getByTestId("turn-row").count(), "one row a backtest").toBe(ids.length);
  await line.scrollIntoViewIfNeeded();
  await page.waitForTimeout(1500);
  await page.screenshot({ path: path.join(OUT, "q3-results.png") });
  await page.setViewportSize({ width: 1280, height: 900 });
  await line.getByRole("link").click();
  await expect(page.getByText("Is one really better than another?")).toBeVisible({ timeout: 90_000 });
  await page.waitForTimeout(2500);
  save("q3-compare.txt", await page.locator("body").innerText());
  await page.screenshot({ path: path.join(OUT, "q3-compare.png"), fullPage: true });
});

test("4. Stop ends a running turn and leaves no tool server behind", async ({ page }) => {
  await chooseClaudeCode(page);
  await page.getByTestId("home-ask").fill(Q3_ALONE);
  await page.getByTestId("home-ask").press("Enter");
  await page.waitForURL(/\/c\/[0-9a-f]+/, { timeout: 60_000 });
  const turn = page.getByTestId("turn").last();
  await expect(turn.getByTestId("turn-step").first()).toBeVisible({ timeout: 120_000 });   // a tool call has begun
  await page.waitForTimeout(15_000);
  const before = toolServers();
  expect(before.length, "the turn's own tool server is running before Stop (so the check after it means something)").toBeGreaterThan(0);
  await page.screenshot({ path: path.join(OUT, "stop-before.png") });
  await page.getByTestId("turn-stop").click();
  await expect(turn).toHaveAttribute("data-status", "stopped", { timeout: 45_000 });
  await page.waitForTimeout(8_000);
  const after = toolServers();
  save("stop.json", { tool_servers_before_stop: before.length, tool_servers_after_stop: after.length, text: await turn.innerText() });
  await page.screenshot({ path: path.join(OUT, "stop-after.png") });
  expect(after.length, "no tool server of this data folder survives a Stop").toBe(0);
});

test("5. the finished conversation reads well at two widths (no question is asked)", async ({ page }) => {
  const conversations = [kept(), fs.existsSync(KEPT3) ? fs.readFileSync(KEPT3, "utf8").trim() : ""].filter(Boolean);
  expect(conversations.length, "an earlier test made a conversation").toBeGreaterThan(0);
  for (const [i, conversation] of conversations.entries()) {
    for (const width of [1280, 800]) {
      await page.setViewportSize({ width, height: 900 });
      await page.goto(conversation);
      await expect(page.getByTestId("turn").first()).toBeVisible({ timeout: 60_000 });
      await expect(page.getByTestId("result-card").or(page.getByTestId("turn-table")).first()).toBeVisible({ timeout: 60_000 });
      await page.waitForTimeout(2500);   // charts draw
      const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      expect(wide, `nothing runs off the side at ${width} px`).toBeLessThanOrEqual(1);
      await page.screenshot({ path: path.join(OUT, `conversation${i ? "-q3" : ""}-${width}.png`), fullPage: true });
    }
  }
});

test("6. a backtest withheld for missing prices offers to fetch them, and the fetch makes a new result", async ({ page }) => {
  const id = process.env.REAL_WITHHELD || "";
  test.skip(!id, "set REAL_WITHHELD to the id of a result withheld for missing prices (and REAL_DOTENV=1 or REAL_KEYCHAIN=1 to let the server fetch)");
  await page.goto(`/r/${id}`);
  const panel = page.getByTestId("missing-prices");
  await expect(panel.getByTestId("missing-what")).toBeVisible({ timeout: 60_000 });
  save("missing-what.txt", await panel.innerText());
  await page.screenshot({ path: path.join(OUT, "missing-before.png"), fullPage: true });
  const fetchButton = panel.getByTestId("missing-fetch");
  if (process.env.REAL_DOTENV !== "1" && process.env.REAL_KEYCHAIN !== "1") {   // without the provider's key the page says why nothing can be fetched, and offers no button
    await expect(fetchButton).toHaveCount(0);
    return;
  }
  await fetchButton.click();
  await expect(panel.getByTestId("missing-progress").or(panel.getByTestId("missing-ended")).first()).toBeVisible({ timeout: 30_000 });
  await page.screenshot({ path: path.join(OUT, "missing-running.png") });
  await expect(panel.getByTestId("missing-ended")).toBeVisible({ timeout: 10 * 60_000 });
  save("missing-ended.txt", await panel.innerText());
  await expect(panel.getByTestId("missing-fetch"), "nothing is offered to fetch once the fetch has made a result").toHaveCount(0);
  await page.waitForTimeout(3000);   // the page has asked how things stand now
  save("missing-settled.txt", await panel.innerText());
  await expect(panel.getByTestId("missing-fetch")).toHaveCount(0);
  await page.screenshot({ path: path.join(OUT, "missing-after.png"), fullPage: true });
  const link = panel.getByTestId("missing-new-result");
  await expect(link, "the fetch ended with a new result").toBeVisible();
  const href = (await link.getAttribute("href")) || "";
  save("missing-new-result.txt", href);
  await link.click();
  await expect(page.getByText("Where did this come from?")).toBeVisible({ timeout: 60_000 });
  await page.waitForTimeout(2500);
  await page.screenshot({ path: path.join(OUT, "missing-new-result.png"), fullPage: true });
});


test("7. the stored backtest, single trades and the comparison are explored (no question is asked)", async ({ page }) => {
  // What the questions above left in the library, used the way a person would: filters, one trade and the next, a trade whose
  // exit was not an ordinary one, strategies switched off and on, both scopes, other costs, the sessions behind a difference.
  // REAL_BACKTEST / REAL_COMPARE name a result or a comparison link directly.
  test.setTimeout(240_000);
  const q2 = kept_json("q2.json"), q3 = kept_json("q3-stored.json") ?? kept_json("q3.json");
  const ids: string[] = [process.env.REAL_BACKTEST || "", ...((q2?.result_ids as string[]) ?? []), ...((q3?.result_ids as string[]) ?? [])].filter(Boolean);
  const compare: string = process.env.REAL_COMPARE || q3?.compare || "";
  test.skip(ids.length === 0 && !compare, "no stored backtest or comparison to explore yet (run tests 2 and 3 first)");
  await page.setViewportSize({ width: 1280, height: 900 });
  const report: Record<string, any> = {};

  const bt = await firstBacktest(page, ids);
  if (bt) {
    await page.goto(`/r/${bt}`);
    await expect(page.getByTestId("backtest-view")).toBeVisible({ timeout: 60_000 });
    await page.getByTestId("bt-trades").scrollIntoViewIfNeeded();
    const rows = page.getByTestId("trade-row");
    await expect(rows.first()).toBeVisible({ timeout: 60_000 });
    const count = async () => (await page.getByTestId("trades-count").innerText()).trim();
    report.backtest = bt;
    report.charts_drawn = await page.locator("canvas").evaluateAll((els) => els.filter((c) => (c as HTMLCanvasElement).width > 50 && (c as HTMLCanvasElement).height > 50).length);
    expect(report.charts_drawn, "the account, drawdown and spread charts are drawn").toBeGreaterThan(1);
    report.all = await count();
    await page.getByTestId("trades-win").click(); report.made_money = await count();
    await page.getByTestId("trades-loss").click(); report.lost_money = await count();
    await page.getByTestId("trades-all").click();
    expect(report.made_money).not.toBe(report.all);
    // by how the trade was closed: only that kind is listed, and one such trade says so in words
    report.exits = {};
    for (const k of ["on_time", "older_trade", "delayed", "settlement"]) {
      const b = page.getByTestId(`trades-exit-${k}`);
      if (!(await b.count())) continue;
      await b.click();
      const listed = await rows.evaluateAll((els) => els.map((e) => e.getAttribute("data-exit")));
      expect(listed.length > 0 && listed.every((x) => x === k), `only ${k} trades are listed`).toBe(true);
      const entry: Record<string, any> = { count: await count() };
      if (k !== "on_time") {
        await rows.first().click();
        await expect(page.getByTestId("trade-exit")).toBeVisible({ timeout: 60_000 });
        expect(await page.getByTestId("trade-exit").getAttribute("data-kind")).toBe(k);
        entry.first = { summary: await page.getByTestId("trade-summary").innerText(), how_closed: await page.getByTestId("trade-exit").innerText() };
        await page.waitForTimeout(2000);
        await page.screenshot({ path: path.join(OUT, `explore-trade-${k}.png`) });
        await page.keyboard.press("Escape");
        await expect(page.getByTestId("trade-exit")).toHaveCount(0);
      }
      report.exits[k] = entry;
    }
    if (await page.getByTestId("trades-exit-all").count()) await page.getByTestId("trades-exit-all").click();
    // a month, found by typing it
    await page.getByTestId("trades-search").fill("2025-03");
    report.march_2025 = await count();
    await page.getByTestId("trades-search").fill("");
    // one trade and the next: why it was opened, both price charts, how it was closed, the numbers
    await rows.first().click();
    await expect(page.getByText("Why it was opened")).toBeVisible({ timeout: 60_000 });
    await expect(page.getByTestId("trade-numbers")).toBeVisible();
    await expect(page.getByTestId("trade-underlying")).toBeVisible();
    await expect(page.getByTestId("trade-contract").first()).toBeVisible();
    const first = await page.getByTestId("trade-summary").innerText();
    await page.waitForTimeout(2500);
    report.trade_1 = { summary: first, how_closed: await page.getByTestId("trade-exit").innerText(), numbers: await page.getByTestId("trade-numbers").innerText(),
                       charts: await page.locator('[role="dialog"] canvas').count() };
    expect(report.trade_1.charts, "the underlying's chart and the contract's chart are drawn").toBeGreaterThan(1);
    await page.screenshot({ path: path.join(OUT, "explore-trade-1.png") });
    await page.getByTestId("trade-next").click();
    await expect(page.getByTestId("trade-summary")).not.toHaveText(first, { timeout: 30_000 });
    report.trade_2 = { summary: await page.getByTestId("trade-summary").innerText() };
    await page.keyboard.press("Escape");
  }

  if (compare) {
    await page.goto(compare);
    await expect(page.getByTestId("compare-title")).toBeVisible({ timeout: 90_000 });
    await expect(page.getByText("Is one really better than another?")).toBeVisible({ timeout: 90_000 });
    const toggles = page.getByTestId("strategy-toggle");
    const on = () => toggles.evaluateAll((els) => els.filter((e) => e.getAttribute("aria-pressed") === "true").length);
    report.compared = await toggles.count();
    const before = await on();
    const table = async () => (await page.getByTestId("cmp-table").innerText()).trim();
    const whole = await table();
    await toggles.last().click();
    expect(await on(), "one strategy switched off").toBe(before - 1);
    await expect.poll(table, { timeout: 60_000, message: "the table is worked out again without it" }).not.toBe(whole);
    await page.screenshot({ path: path.join(OUT, "explore-compare-one-off.png"), fullPage: true });
    report.one_off = await table();
    await toggles.last().click();
    expect(await on()).toBe(before);
    await expect.poll(table, { timeout: 60_000 }).toBe(whole);
    // each strategy's own full history, then only the sessions all of them traded
    await page.getByTestId("scope-full").click();
    await expect(page.getByTestId("scope-full")).toHaveAttribute("aria-pressed", "true");
    await expect.poll(table, { timeout: 60_000 }).not.toBe(whole);
    report.full_history = await table();
    if (await page.getByTestId("scope-common").isEnabled()) {
      await page.getByTestId("scope-common").click();
      await expect.poll(table, { timeout: 60_000 }).not.toBe(report.full_history);
      report.common_sessions = await table();
    }
    report.pairs = (await page.getByTestId("cmp-pairs").innerText()).trim();
    // other costs, recalculated without running anything again
    const costs = page.getByTestId("costs");
    if (await costs.count()) {
      const as_run = await table();
      const choice = costs.getByRole("button", { name: "3%" });
      if (await choice.count()) {
        await choice.first().click();
        await expect.poll(table, { timeout: 60_000, message: "every figure is worked out again at 3% slippage" }).not.toBe(as_run);
        report.at_3_percent_slippage = await table();
        report.costs_note = (await page.getByTestId("cmp-costs").innerText()).trim().slice(0, 1500);
        await page.screenshot({ path: path.join(OUT, "explore-compare-3pct.png"), fullPage: true });
        await costs.getByRole("button", { name: "as run" }).last().click();
      }
    } else {
      report.costs_note = (await page.getByTestId("cmp-costs").innerText()).trim().slice(0, 800);
    }
    // the sessions behind the difference of two strategies, and one of them opened
    const top = page.getByTestId("top-sessions");
    if (await top.count()) {
      report.top_sessions = (await top.innerText()).trim().slice(0, 1200);
      await top.locator("tbody tr").first().click();
      await expect(page.getByTestId("session-day")).toBeVisible({ timeout: 60_000 });
      await page.waitForTimeout(2000);
      report.session_opened = (await page.getByTestId("session-day").innerText()).trim();
      await page.screenshot({ path: path.join(OUT, "explore-compare-session.png") });
      await page.keyboard.press("Escape");
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), "no sideways scroll at 1280 px").toBe(true);
  }
  save("explore.json", report);
});

const Q_PLAIN = "In two plain sentences: what did the options backtest in your second answer find? "
  + "Use only what you have already calculated in this conversation, and run nothing new.";

test("8. after an interrupted turn, a follow-up that needs no new calculation is answered", async ({ page }) => {
  const conversation = kept();
  expect(conversation, "an earlier test made a conversation").not.toBe("");
  await page.goto(conversation);
  const before = await turnsShown(page);
  await page.getByTestId("follow-up-ask").fill(Q_PLAIN);
  await page.getByTestId("follow-up").getByRole("button", { name: "Ask" }).click();
  await expect(page.getByTestId("turn")).toHaveCount(before + 1, { timeout: 60_000 });
  const r = await follow(page, "plain", 6);
  await record(page, "plain", Q_PLAIN, r);
  expect(r.status, "an answer made only of what earlier turns calculated is kept as an answer").toBe("done");
});

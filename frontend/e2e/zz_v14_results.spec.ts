/* The way from a question to an answer and on: the first page, the Library, the page of one result, a changed run, a question about it, the
   comparison, and the search window. The results are the made-up ones of e2e/seeded.ts, whose figures follow from ten days of XYZ: it closed
   above its open on 4 of them; a call bought every day made $195 on 9 trades, of which one won. Where a question would go to Claude Code, this
   file answers in its place: nothing here shows that the real program works. */
import { expect, test, type Page, type Route } from "@playwright/test";
import { seeded, type Seeded } from "./seeded";

const json = (route: Route, body: any, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
let id: Seeded;
test.beforeAll(async ({ request }) => { test.setTimeout(300_000); id = await seeded(request); });

const newId = (url: URL, not: string) => /^\/r\/[0-9a-f]{12}$/.test(url.pathname) && !url.pathname.endsWith(not);
const view = async (page: Page, rid: string) => (await page.request.get(`/api/lib/results/${rid}`)).json();

/* ------------------------------------------------------------------------------------------------ the first page */
test("the first page: a box to type in, who answers, what is stored, and the last results with what they said", async ({ page }) => {
  let sent = 0;
  await page.route("**/api/ask", (r) => { if (r.request().method() === "POST") sent++; return r.continue(); });
  await page.goto("/");
  const box = page.getByTestId("home-ask");
  await expect(box).toBeFocused();
  await expect(page.getByTestId("home").locator(".who")).toContainText("Strata's own reader answers");
  await expect(page.getByTestId("stored-history")).toContainText("XYZ by the minute since 22 Mar 2024 and option trades since 25 Mar 2024");
  const [last] = (await (await page.request.get("/api/lib/entries?recent=true&limit=1")).json()).entries;
  await expect(page.getByTestId("recent").getByTestId("entry").first()).toContainText(last.title);
  await expect(page.getByTestId("recent").getByTestId("entry").first()).toContainText(last.figure || last.headline);
  // what is typed is kept until it is sent, also over a reload
  await box.fill("How often does XYZ close above its open on a Friday?");
  await page.reload();
  await expect(box).toHaveValue("How often does XYZ close above its open on a Friday?");
  await box.fill("");
  expect(sent).toBe(0);
});

test("a ready question runs with one press; changed first, it asks and calculates what was changed", async ({ page }) => {
  test.setTimeout(120_000);
  await page.goto("/");
  const row = page.locator('[data-testid="ready-row"][data-id="day-after"]');
  await expect(row.getByTestId("ready-question")).toHaveText("After LNG falls 1% or more in a day, how often is the next day up?");
  await row.getByTestId("ready-run").click();
  await page.waitForURL((u) => newId(u, "-"), { timeout: 60_000 });
  const first = page.url().split("/r/")[1];
  await expect(page.getByTestId("result-lead")).toContainText(/\d+ of [\d,]+ days \(\d+\.\d%\)/);

  await page.goBack();
  await row.getByTestId("ready-change").click();
  await row.getByTestId("field-percent").fill("2");
  await expect(row.getByTestId("ready-question")).toHaveText("After LNG falls 2% or more in a day, how often is the next day up?");
  await row.getByTestId("ready-run").click();
  await page.waitForURL((u) => newId(u, first), { timeout: 60_000 });
  const plan = JSON.stringify((await view(page, page.url().split("/r/")[1])).plan);
  expect(plan).toContain("-2");
  expect(plan).not.toBe(JSON.stringify((await view(page, first)).plan));
});

/* ------------------------------------------------------------------------------------------------ the Library */
test("the Library: an answer is found by its words or its number, and two of them open side by side", async ({ page }) => {
  await page.goto("/library");
  const rows = page.getByTestId("library").getByTestId("entry"), find = page.getByTestId("library-search");
  await find.fill("after an up day");
  await expect(rows).toHaveCount(1);
  await expect(rows.first()).toContainText("It lost $90.00 on 2 trades.");
  await find.fill(id.study);
  await expect(rows).toHaveCount(1);
  await expect(rows.first()).toContainText("XYZ: How often it closes above its open");
  await find.fill("no such thing anywhere");
  await expect(page.getByTestId("library-empty")).toBeVisible();
  await page.goto("/library?q=XYZ&kind=backtest");
  await expect(rows.filter({ hasText: "Same-day ATM" }).first()).toBeVisible();
  await rows.filter({ hasText: "ATM put" }).getByRole("checkbox").first().check();
  await rows.filter({ hasText: "after an up day" }).getByRole("checkbox").check();
  await page.getByTestId("compare-picked").click();
  await expect(page.getByTestId("compare-title")).toContainText("2 backtests on XYZ");
});

/* ------------------------------------------------------------------------------------------------ one result */
test("a study says its count first; a day opens beside the list; filter and day are still there after a reload", async ({ page }) => {
  await page.goto(`/r/${id.study}`);
  await expect(page.getByTestId("result-lead")).toHaveText("It happened on 4 of 10 days (40.0%).");
  const rows = page.getByTestId("session-row"), open = page.getByTestId("open-day");
  await expect(rows).toHaveCount(10);
  await page.getByTestId("sessions-hit").click();
  await expect(rows).toHaveCount(4);
  await rows.nth(2).click();
  await expect(open).toHaveAttribute("data-day", "2024-03-28");
  await expect(open.getByTestId("session-candles").locator("canvas").first()).toBeVisible();
  await page.keyboard.press("ArrowDown");
  await expect(open).toHaveAttribute("data-day", "2024-03-26");
  await expect(open).toContainText("+1.40%");
  await page.reload();
  await expect(rows).toHaveCount(4);
  await expect(open).toHaveAttribute("data-day", "2024-03-26");
  await page.getByTestId("sessions-miss").click();
  await expect(rows).toHaveCount(6);                       // a day that closed where it opened did not close above it
});

test("a backtest says what it kept, that no costs were counted, and shows every trade with both of its charts", async ({ page }) => {
  await page.goto(`/r/${id.call}`);
  await expect(page.getByTestId("result-lead")).toHaveText("It made $195.00 on 9 trades.");
  await expect(page.getByTestId("result-second")).toHaveText("No commission and no slippage were counted, so a real account would have kept less.");
  await expect(page.getByTestId("bt-account")).toContainText("Started at $100,000.00, ended at $100,195.00.");
  await expect(page.getByTestId("what-if")).toContainText("Without the best trade");
  await expect(page.getByTestId("what-if")).toContainText("-$360");
  const rows = page.getByTestId("trade-row"), open = page.getByTestId("open-trade");
  await expect(rows).toHaveCount(9);
  await page.getByTestId("trades-win").click();
  await expect(rows).toHaveCount(1);
  await expect(open.getByTestId("open-pnl")).toHaveText("+$555.00");
  await page.getByTestId("trades-loss").click();
  await expect(rows).toHaveCount(8);
  await page.getByTestId("trades-all").click();
  await expect(rows).toHaveCount(9);
  await rows.nth(1).click();
  await expect(open.getByTestId("trade-chart").locator("canvas").first()).toBeVisible();
  await expect(open.getByTestId("trade-exit")).toContainText("15:55");
  const at = await open.getAttribute("data-trade");
  await page.getByTestId("open-next").click();
  await expect(open).not.toHaveAttribute("data-trade", at!);
});

/* ------------------------------------------------------------------------------------------------ change and run again */
async function change(page: Page, rid: string) {
  await page.goto(`/r/${rid}`);
  await page.getByTestId("do-change").click();
  await expect(page.getByTestId("run-again-body")).toBeVisible();
}

test("the account's other views: how the trades spread, with a bar over zero named as holding both; no part opens on nothing", async ({ page }) => {
  // SYNTHETIC bars, as an older record holds them: the second one spans $0 (a new record splits its bars at zero)
  await page.route(new RegExp(`/api/lib/results/${id.call}(\\?.*)?$`), async (route) => {
    const res = await route.fetch(), v = await res.json();
    v.backtest.histogram = { edges: [-600, -100, 400, 900], counts: [5, 25, 6] };
    await route.fulfill({ response: res, json: v });
  });
  await page.goto(`/r/${id.call}`);
  await page.getByTestId("account-spread").click();
  const note = page.getByTestId("histogram-straddle");
  await expect(note).toContainText("The grey bar spans $0.00 (from -$100.00 to $400.00, 25 trades)");
  await expect(note).toContainText("it is not a count of losing or of winning trades");
  await expect(page.getByTestId("bt-account")).toContainText("Half made more than -$45.00, half less. The best made +$555, the worst -$45.");
  await page.getByTestId("account-fall").click();
  await expect(page.getByTestId("bt-drawdown").locator("canvas").first()).toBeVisible();
  await page.getByTestId("account-months").click();
  await expect(page.getByTestId("bt-months")).toContainText("2024");
  await page.getByTestId("account-table").click();
  await expect(page.getByTestId("bt-account").getByRole("table")).toContainText("26 Mar 2024");
  // every part under the trades holds something when it is opened, and each trade closed on time is said once, as that
  for (const part of await page.locator(".folds details, details.more").all()) {
    if (!(await part.isVisible())) continue;
    await part.evaluate((d) => { (d as HTMLDetailsElement).open = true; });
    await expect.poll(() => part.evaluate((d) => d.textContent!.length - (d.querySelector("summary")?.textContent!.length ?? 0)), { message: await part.locator("summary").first().innerText() }).toBeGreaterThan(10);
  }
  await expect(page.getByTestId("exits-on-time")).toContainText("Every trade was closed on time");
});

test("the account's line is read day by day with the keyboard, and Return opens a trade closed that day", async ({ page }) => {
  await page.goto(`/r/${id.call}`);
  const line = page.getByTestId("bt-equity").getByRole("img");
  await expect(line).toHaveAttribute("aria-label", /^The account day by day, from .+ to .+\. The arrow keys go from day to day, Return opens a trade closed on it\.$/);
  await line.focus();
  await page.keyboard.press("End");
  const tip = page.getByTestId("bt-equity").locator(".v12-tip");
  await expect(tip).toContainText("Closed trade");
  const last = await tip.innerText();
  await page.keyboard.press("ArrowLeft");
  await expect(tip).not.toHaveText(last);
  await expect(page.getByTestId("bt-equity").locator("[aria-live]")).toHaveText(/^\d+ \w{3} \d{4}: \$[\d,]+\.\d\d\. Closed trade \d+ /);
  const n = (await tip.innerText()).match(/trade (\d+)/)![1];
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("open-trade")).toHaveAttribute("data-trade", n);
  await line.focus();
  await page.keyboard.press("Tab");
  await expect(tip).toHaveCount(0);
});

test("a date typed into a date field by hand is that date: nothing runs with the years on the way to it", async ({ page }) => {
  await change(page, id.study);
  const from = page.getByTestId("run-again-from"), said = page.getByTestId("run-again-changes");
  await expect(from).not.toHaveValue("");                                        // the first stored day is in it
  await from.focus();                                                            // on its first part, the month
  await page.keyboard.type("0327202", { delay: 20 });                            // the year is not written out yet: it was taken for the year 202
  await expect(from).toHaveValue("0202-03-27");
  await expect(said).toContainText("from 27 Mar 2024");
  await page.keyboard.type("3");
  await expect(from).toHaveValue("2023-03-27");
  await expect(said).toContainText("from 27 Mar 2023");
  await page.getByTestId("run-again-to").focus();
  await expect(from).toHaveValue("2023-03-27");
});

test("change and run again: only the period changes, a new result opens, and each names the other", async ({ page }) => {
  test.setTimeout(120_000);
  await change(page, id.study);
  await expect(page.getByTestId("run-again-changes")).toContainText("Nothing is changed yet.");
  await expect(page.getByTestId("run-again-to")).toHaveValue("2024-04-05");      // no date in the plan: the field holds the last stored day, not today's
  await page.getByTestId("run-again-from").fill("2024-03-27");
  await page.getByTestId("run-again-to").fill("2024-04-04");
  await expect(page.getByTestId("run-again-changes")).toContainText("Everything else stays as it was.");
  await page.getByTestId("run-again-run").click();
  await page.waitForURL((u) => newId(u, id.study), { timeout: 90_000 });
  const fresh = page.url().split("/r/")[1].split("?")[0];
  await expect(page.getByTestId("result-lead")).toHaveText("It happened about half the time: 3 of 6 days (50.0%).");
  await expect(page.getByTestId("result-title")).toHaveText("XYZ: How often it closes above its open");
  await expect(page.getByTestId("lineage-source")).toBeVisible();
  const now = await view(page, fresh), before = await view(page, id.study);
  expect(now.plan.period).toEqual({ start: "2024-03-27", end: "2024-04-04" });
  expect(before.plan.period?.start ?? null).toBeNull();
  expect({ ...now.plan, period: null }).toEqual({ ...before.plan, period: null });
  await page.goto(`/r/${id.study}`);
  await expect(page.getByTestId("result-lineage")).toBeVisible();
});

test("a calculation started from a page has its Stop in the sidebar within about a second, although the first look comes before the engine knows of it", async ({ page }) => {
  let begun = 0, stopped = false;
  const item = { id: "w1", kind: "study", title: "XYZ: How often it closes above its open", by: "website", status: "running", started: Date.now() / 1000, ended: null, done: 0, total: 1, now: "Reading the days", results: [], href: null, error: null, can_stop: true };
  await page.route("**/api/work", (r) => r.fulfill({ json: { active: begun && Date.now() - begun > 150 && !stopped ? [item] : [], recent: [], at: Date.now() / 1000 } }));
  await page.route("**/api/work/w1/stop", (r) => { stopped = true; return r.fulfill({ json: { stopped: true } }); });
  await page.route("**/api/plan/run", async (r) => { begun = Date.now(); while (!stopped) await new Promise((go) => setTimeout(go, 50)); await r.fulfill({ status: 409, json: { detail: "It was stopped." } }); });
  await change(page, id.study);
  await expect(page.getByTestId("run-again-to")).toHaveValue("2024-04-05");
  await page.getByTestId("run-again-to").fill("2024-04-03");
  await expect(page.getByTestId("run-again-changes")).toContainText("Everything else stays as it was.");
  await page.waitForTimeout(700);   // the list has just been asked for: the next regular look is three seconds away
  await page.getByTestId("run-again-run").click();
  await expect(page.getByTestId("job-cancel")).toBeVisible({ timeout: 2000 });
  await page.getByTestId("job-cancel").click();
  await expect(page.getByTestId("job")).toHaveCount(0);
  await expect(page.getByTestId("run-again-run")).toBeEnabled();
});

test("run again with nothing changed gives the stored result back and says so", async ({ page }) => {
  await change(page, id.call);
  await page.getByTestId("run-again-run").click();
  await expect(page.getByTestId("result-reused")).toBeVisible({ timeout: 60_000 });
  expect(new URL(page.url()).pathname).toBe(`/r/${id.call}`);
});

test("a plan the engine cannot read is refused in words before anything runs", async ({ page }) => {
  let runs = 0;
  await page.route("**/api/plan/run", (r) => { runs++; return r.abort(); });
  await change(page, id.study);
  await page.getByTestId("run-again-reading-open").locator("summary").click();
  const text = page.getByTestId("run-again-json"), run = page.getByTestId("run-again-run");
  await text.fill("{ not a plan");
  await expect(page.getByTestId("run-again-json-error")).toContainText("does not read yet");
  await expect(run).toBeDisabled();
  const plan = { ...(await view(page, id.study)).plan };
  delete plan.measure;
  await text.fill(JSON.stringify(plan));
  await expect(page.getByTestId("run-again-problems")).toContainText(/measure/i);
  await expect(run).toBeDisabled();
  await page.getByTestId("run-again-reset").click();
  await expect(page.getByTestId("run-again-changes")).toContainText("Nothing is changed yet.");
  await expect(run).toBeEnabled();
  expect(runs).toBe(0);
});

/* ------------------------------------------------------------------------------------------------ ask about a result (stand-in for Claude Code) */
const READY = { engine: "claude_code", chosen: true, sign_in_here: false, claude_code: { found: true, version: "stand-in", signed_in: true, ready: true, problem: null, what_to_do: null } };
const CONV = "c0ffeec0ffee";
async function standIn(page: Page, onAsk: (body: any) => { status: number; body: any }, status: any = READY) {
  await page.route(/\/api\/ask(\/|$|\?)/, async (route) => {
    const at = new URL(route.request().url()).pathname;
    if (at === "/api/ask/status") return json(route, status);
    if (at === "/api/ask" && route.request().method() === "POST") { const r = onAsk(route.request().postDataJSON()); return json(route, r.body, r.status); }
    if (at === `/api/ask/${CONV}`) return json(route, { id: CONV, title: "stand-in", created: "2026-12-11T05:00:00Z", running: false, turns: [] });
    if (at.endsWith("/stream")) return route.fulfill({ status: 200, contentType: "text/event-stream", body: "" });
    return route.continue();
  });
}

test("a question about a result starts a conversation that names it", async ({ page }) => {
  const posted: any[] = [];
  await standIn(page, (b) => { posted.push(b); return { status: 200, body: { conversation: CONV, turn: 1 } }; });
  await page.goto(`/r/${id.study}`);
  await page.getByTestId("do-ask").click();
  const box = page.getByTestId("ask-about-input");
  await expect(box).toBeFocused();
  await expect(page.getByTestId("answered-by")).toContainText("counts toward your Claude plan");
  await box.fill("Is that more than on a random day?");
  await box.press("Enter");
  await page.waitForURL(`**/c/${CONV}`);
  expect(posted).toHaveLength(1);
  expect(posted[0].conversation).toBeNull();
  expect(posted[0].text).toContain(id.study);
  expect(posted[0].text).toMatch(/: Is that more than on a random day\?$/);
});

test("a result made in a conversation asks there; a refusal keeps what was typed, and it can be sent again", async ({ page, request }) => {
  const FAKE = "abcabcabcabc", real = await (await request.get(`/api/lib/results/${id.study}`)).json();
  await page.route(`**/api/lib/results/${FAKE}`, (r) => json(r, { ...real, id: FAKE, origin: { via: "mcp", session: "s", seq: 1, conversation: CONV, consulted: [], uses: [], batch: null } }));
  const posted: any[] = [];
  let refuse = true;
  await standIn(page, (b) => { posted.push(b); return refuse ? { status: 409, body: { detail: "The answer before this one is still being written." } } : { status: 200, body: { conversation: CONV, turn: 2 } }; });
  await page.goto(`/r/${FAKE}?do=ask`);
  await expect(page.getByTestId("panel-ask").getByRole("link", { name: "the conversation this came from" })).toHaveAttribute("href", `/c/${CONV}`);
  const box = page.getByTestId("ask-about-input");
  await box.fill("And on Mondays?");
  await box.press("Enter");
  await expect(page.getByTestId("ask-note")).toHaveText("The answer before this one is still being written. Your question is still here.");
  await expect(box).toHaveValue("And on Mondays?");
  refuse = false;
  await box.press("Enter");
  await page.waitForURL(`**/c/${CONV}`);
  expect(posted.map((p) => p.conversation)).toEqual([CONV, CONV]);
  expect(posted[0].request).toBe(posted[1].request);       // the same question, not a second one
});

test("while Claude Code cannot answer, the box says why and sends nothing to anybody else", async ({ page }) => {
  const posted: any[] = [];
  await standIn(page, (b) => { posted.push(b); return { status: 500, body: {} }; }, { ...READY, claude_code: { ...READY.claude_code, ready: false, signed_in: false, problem: "Claude Code is not signed in.", what_to_do: "Sign in once." } });
  await page.goto(`/r/${id.study}?do=ask`);
  await expect(page.getByTestId("ask-problem")).toContainText("Claude Code is not signed in.");
  await page.getByTestId("ask-about-input").fill("Why?");
  await page.getByTestId("ask-about-input").press("Enter");
  await expect(page.getByTestId("ask-about-input")).toHaveValue("Why?");
  expect(posted).toEqual([]);
});

test("on the first page there is a way on without signing in: Strata's own reader takes this one question, and only when told to", async ({ page }) => {
  test.setTimeout(90_000);
  const posted: any[] = [], sent: string[] = [];
  page.on("request", (r) => { if (r.method() !== "GET") sent.push(`${r.method()} ${new URL(r.url()).pathname}`); });
  await standIn(page, (b) => { posted.push(b); return { status: 500, body: {} }; }, { ...READY, claude_code: { ...READY.claude_code, ready: false, signed_in: false, problem: "Claude Code is not signed in.", what_to_do: "Sign in once." } });
  await page.goto("/");
  const box = page.getByTestId("home-ask"), other = page.getByTestId("ask-own-reader");
  await expect(page.getByTestId("ask-problem")).toContainText("Claude Code is not signed in.");
  await expect(other).toHaveCount(0);                     // nothing is typed, so there is nothing to hand over
  await box.fill("After LNG falls 1% or more in a day, how often is the next day up?");
  await box.press("Enter");
  await expect(box).toHaveValue(/^After LNG falls/);
  expect(sent).toEqual([]);
  await box.fill("What did my dentist say?");
  await other.click();
  await expect(page.getByTestId("ask-note")).toContainText("but not this one. Your question is still here.");
  await expect(page.getByTestId("unread")).toContainText("Claude Code, once it is signed in and ready, or an older notebook");
  await box.fill("After LNG falls 1% or more in a day, how often is the next day up?");
  await other.click();
  await page.waitForURL((u) => newId(u, "-"), { timeout: 60_000 });
  await expect(page.getByTestId("result-question")).toContainText("After LNG falls 1% or more in a day");
  expect(posted).toEqual([]);
  expect(new Set(sent)).toEqual(new Set(["POST /api/plan/read", "POST /api/plan/run"]));
});

/* ------------------------------------------------------------------------------------------------ the comparison */
test("a comparison leads with who made most, can be limited to the days all of them traded, and is worked out again without one of them", async ({ page }) => {
  await page.goto(`/compare?ids=${id.call},${id.afterRise},${id.put}`);
  const title = page.getByTestId("compare-title"), lead = page.getByTestId("compare-lead"), rows = page.getByTestId("strategy");
  await expect(title).toHaveText("3 backtests on XYZ");
  await expect(lead).toContainText("Two of the three made money.");
  await expect(rows).toHaveCount(3);
  await expect(rows.nth(1)).toContainText("-$90");
  await page.getByTestId("scope-same").click();
  await expect(rows.nth(0).locator("td")).toContainText(["2", "-$90"]);
  await expect(rows.nth(2).locator("td")).toContainText(["2", "+$510"]);
  await page.getByTestId("scope-all").click();
  await page.getByTestId("strategy-toggle").nth(1).click();
  await expect(page).toHaveURL(/off=/);
  await expect(lead).toContainText("Both made the same: $195.00.");
  await page.reload();
  await expect(lead).toContainText("Both made the same: $195.00.");
});

/* ------------------------------------------------------------------------------------------------ out of date (made-up reasons) */
test("a result that a later correction may change says so on its row and on its page, with the reason and the way to run it again", async ({ page }) => {
  const stale = { engine: "7.1.0", current: "7.3.0", level: "affected", reasons: ["May be affected: (made up) a late exit is priced differently now"], can_rerun: true };
  await page.route("**/api/lib/entries**", async (r) => { const res = await r.fetch(), j = await res.json(); j.entries = j.entries.map((e: any) => ({ ...e, stale: e.ref === `result:${id.study}` ? stale : null })); await r.fulfill({ response: res, json: j }); });
  await page.route(`**/api/lib/results/${id.study}`, async (r) => { const res = await r.fetch(); await r.fulfill({ response: res, json: { ...(await res.json()), stale } }); });
  await page.goto("/library?q=XYZ");
  await expect(page.getByTestId("entry-stale")).toHaveCount(1);
  await page.getByTestId("entry").filter({ has: page.getByTestId("entry-stale") }).getByRole("link").first().click();
  const note = page.getByTestId("stale-note");
  await expect(note).toHaveAttribute("data-level", "affected");
  await expect(note.getByTestId("stale-why")).toContainText("a late exit is priced differently now");
  await expect(note.getByTestId("stale-run-again")).toBeVisible();
});

test("a result of today's calculation carries no such note, and an unknown number says there is no such result", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto(`/r/${id.study}`);
  await expect(page.getByTestId("result-lead")).toBeVisible();
  await expect(page.getByTestId("stale-note")).toHaveCount(0);
  await page.goto("/r/0123456789ab");
  await expect(page.getByTestId("result-missing")).toBeVisible();
  expect(errors).toEqual([]);
});

/* ------------------------------------------------------------------------------------------------ getting about */
test("every place is in the sidebar or under All tools, by one name, and has a key", async ({ page }) => {
  await page.goto("/library");
  const side = page.getByTestId("frame");
  for (const name of ["Ask", "Library", "Futures", "Practice", "Account rules", "Lab findings", "All tools", "Data", "Settings"]) await expect(side.getByRole("link", { name, exact: true })).toBeVisible();
  await side.getByRole("link", { name: "Futures", exact: true }).click();
  await expect(page).toHaveURL(/\/futures$/);
  await expect(side.getByRole("link", { name: "Futures", exact: true })).toHaveAttribute("aria-current", "page");
  await page.goto("/library");
  await page.keyboard.press("g");
  await page.keyboard.press("v");
  await expect(page).toHaveURL(/\/discover$/);
});

test("the search window finds a page, a saved result by any of its words, and runs of every kind", async ({ page }) => {
  await page.route("**/api/runs/search?*", async (r) => {
    const kinds = (new URL(r.request().url()).searchParams.get("kind") ?? "").split(",");
    const all = [{ id: "e2ew11opt001", kind: "optimization", name: "MADE UP zqxwopt grid search", status: "done", created_at: "2026-12-11T10:00:00Z" },
      { id: "e2ew11ml0001", kind: "ml", name: "MADE UP zqxwml model fit", status: "done", created_at: "2026-12-11T10:00:00Z" }];
    await json(r, all.filter((x) => kinds.includes(x.kind)));
  });
  const search = page.getByRole("dialog", { name: "Search and commands" }), input = page.locator("[cmdk-input]"), items = page.locator("[cmdk-item]");
  await page.goto("/library");
  await page.keyboard.press("Meta+k");
  await input.fill("account rules");
  await expect(items.first()).toContainText("Account rules");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/account$/);
  await page.keyboard.press("Meta+k");
  await input.fill("put 15:55 XYZ");
  await expect(page.getByTestId("palette-library").locator("[cmdk-item]").filter({ hasText: "Same-day ATM put" }).first()).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(search).toHaveCount(0);
  await page.keyboard.press("Meta+k");
  await input.fill("zqxwml");
  await expect(items.filter({ hasText: "MADE UP zqxwml model fit" })).toBeVisible();
  await input.fill("zqxwopt");
  await expect(items.filter({ hasText: "MADE UP zqxwopt grid search" })).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/optimize\/e2ew11opt001$/);
});

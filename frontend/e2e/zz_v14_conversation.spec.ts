/* V14: the page a conversation is read on (/c/:sid) and the box its questions are typed in. The assistant's routes and the results are
   answered by a small stand-in (page.route) that keeps to the engine's rules: its answers and figures are made up, no Claude Code is
   started and no provider is asked. Everything else comes from the seeded server. */
import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const PLANS = JSON.parse(fs.readFileSync(path.resolve(here, "../../backend/tests/plan_changes.json"), "utf8"));
const SID = "e2e14c0ffee0";
const A = "a1".repeat(6), B = "b2".repeat(6);
const READY = { engine: "claude_code", chosen: true, claude_code: { found: true, version: "2.1.339 (Claude Code)", signed_in: true, ready: true, problem: null, what_to_do: null } };
const SIGNED_OUT = { engine: "claude_code", chosen: true, sign_in_here: true, claude_code: { found: true, version: "2.1.339 (Claude Code)", signed_in: false, ready: false,
  problem: "Claude Code is not signed in on this computer.", what_to_do: "Press Sign in to Claude: Claude Code's own sign-in opens in a Terminal window." } };

const OWN_READER = { ...READY, engine: "rules", chosen: false, otherwise: { kind: "built_in", name: "Strata's own reader", paid: false } };
const NOT_SENT = "This question was not sent: Claude Code is not chosen to answer questions now. The choice is under Settings.";

const iso = (secondsAgo = 0) => new Date(Date.now() - secondsAgo * 1000).toISOString();
type T = Record<string, any>;
const turn = (n: number, question: string, more: T = {}): T => ({ n, question, status: "done", text: "It lost $100.00 after costs.", steps: [], results: [], error: null,
  figures_check: { checked: 0, not_found: [] }, figures_rule: 3, rests_on: [], changes: [], labels: {}, seconds: 67, started: iso(600), model: "claude-opus-5-6", usage: null, ...more });
const written = (n: number, question: string, more: T = {}): T => turn(n, question, { status: "running", text: "", figures_check: null, seconds: null, started: iso(), ...more });
const step = (id: string, label: string, more: T = {}) => ({ id, tool: "run_backtest", label, status: "done", seconds: 4.2, result_id: null, ...more });

/** The stand-in: the conversation `s.turns`, what its stream says (`s.events`, from the beginning at every connection), and what was
    posted. A question sent twice under one request is one question, as in ai/claude_code.py. */
async function assistant(page: Page, turns: T[] = [], status: any = READY) {
  const s = { turns, events: [] as T[], posted: [] as T[], arrived: 0, stops: 0, status, down: false, lose: "" as "" | "the question" | "the reply", next: (n: number, q: string) => written(n, q) };
  const known = new Map<string, number>();
  await page.route(/\/api\/ask(\/|$|\?)/, async (route) => {
    const req = route.request(), at = new URL(req.url()).pathname, json = (body: any, code = 200) => route.fulfill({ status: code, json: body });
    if (at === "/api/ask/status") return s.status === "refused" ? route.abort("connectionrefused") : json(typeof s.status === "function" ? await s.status() : s.status);
    if (s.down) return route.abort("connectionrefused");
    if (at === `/api/ask/${SID}/stream`) return route.fulfill({ status: 200, headers: { "content-type": "text/event-stream" }, body: s.events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join("") });
    if (at === `/api/ask/${SID}/stop`) {
      s.stops++;
      s.turns = s.turns.map((t) => (t.status === "running" ? { ...t, status: "stopped", error: { kind: "stopped", message: "You stopped this answer before it was finished.", what_to_do: "Ask again when you are ready." } } : t));
      return json({ stopped: true });
    }
    if (at === "/api/ask" && req.method() === "POST") {
      if (s.lose === "the question") { s.lose = ""; return route.abort("connectionreset"); }
      const b = req.postDataJSON();
      if (!known.has(b.request) && s.status.chosen === false) return json({ detail: NOT_SENT }, 409);
      s.posted.push(b);
      if (!known.has(b.request)) {
        known.set(b.request, s.turns.length + 1);
        s.turns = [...s.turns, s.next(s.turns.length + 1, b.text)];
        s.arrived++;
      }
      if (s.lose === "the reply") { s.lose = ""; return route.abort("connectionreset"); }
      return json({ conversation: SID, turn: known.get(b.request) });
    }
    if (at === `/api/ask/${SID}`) return json({ id: SID, title: s.turns[0]?.question ?? "", created: iso(700), running: s.turns.at(-1)?.status === "running", turns: s.turns });
    return json({ detail: "not in this stand-in" }, 404);
  });
  return s;
}

/** Results by their id, as far as the page of a conversation reads them. */
async function results(page: Page, views: Record<string, T>) {
  const whole = (id: string, v: T) => ({ id, kind: "backtest", status: "confirmed", symbol: "SPY", title: `Result ${id}`, question: "", headline: "", plan: {}, stale: null, created: iso(900), ...v });
  await page.route(/\/api\/lib\/results\/[0-9a-f]{12}(\/card)?$/, (route) => {
    const id = route.request().url().match(/results\/([0-9a-f]{12})/)![1];
    return id in views ? route.fulfill({ json: whole(id, views[id]) }) : route.fulfill({ status: 404, json: { detail: "There is no stored result with this number." } });
  });
  await page.route("**/api/lib/offer?*", (route) => route.fulfill({ json: { offer: null } }));
}
const CALLS = { [A]: { title: "SPY: Same-day ATM call, 10:00 to 15:30", conclusion: { lead: "It lost $9,835 after costs on 250 trades." } },
  [B]: { title: "SPY: Same-day ATM call, 10:00 to 11:00", conclusion: { lead: "It lost $3,909 after costs on 250 trades." } } };

/** Opens the conversation as the owner does: by its line on the first page. */
async function openIt(page: Page) {
  const line = { ref: `conversation:${SID}`, kind: "conversation", title: "The conversation of this test", headline: "", symbol: null, status: null, created: iso(700), source: "claude_code",
    source_label: "Claude Code", href: `/c/${SID}`, group: `c${SID}`, seq: null, uses: [], consulted: [], subtitle: "" };
  await page.route("**/api/lib/entries?*", (r) => r.fulfill({ json: { entries: [line], total: 1 } }));
  await page.goto("/");
  await page.getByTestId("recent").getByRole("link", { name: line.title }).click();
  await expect(page.getByTestId("turn").first()).toBeVisible();
}
const box = (page: Page) => page.getByTestId("follow-up-ask");
const nth = (page: Page, n: number) => page.locator(`[data-testid=turn][data-n="${n}"]`);
const scroller = (page: Page) => page.getByTestId("page-scroll");
const fromEnd = (page: Page) => scroller(page).evaluate((e) => Math.round(e.scrollHeight - e.clientHeight - e.scrollTop));

/* ------------------------------------------------------------------------------------------------ reading */
test("an answer reads from its conclusion to who wrote it: its results, what each changed, and one line on its figures", async ({ page }) => {
  await results(page, CALLS);
  await assistant(page, [
    turn(1, "Buy a same-day SPY call at 10:00 and sell it at 15:30", { text: "It lost $9,835.44 over 250 trades. Only 61 of them made money.", results: [A],
      figures_check: { checked: 3, not_found: [], in: [{ id: A, figures: ["$9,835.44", "250", "61"] }] }, steps: [step("s1", "Looking at what data is stored"), step("s2", "Running a backtest")] }),
    turn(2, `About result ${A} ("Buy a same-day SPY call"): Same trade, but exit at 11:00`, { text: "**Leaving earlier lost less.**\n\nIt lost $3,909.04.", results: [B],
      changes: [{ id: B, from: A, changes: ["close at 15:30 → 11:00", "commission $0.70 → $0.35 a contract"], also: [] }], figures_check: { checked: 1, not_found: [], in: [{ id: B, figures: ["$3,909.04"] }] } }),
  ]);
  await page.goto(`/c/${SID}`);
  const one = nth(page, 1), two = nth(page, 2);
  await expect(one.getByTestId("turn-question")).toHaveText("Buy a same-day SPY call at 10:00 and sell it at 15:30");
  await expect(one.getByTestId("turn-lead")).toHaveText("It lost $9,835.44 over 250 trades.");
  await expect(one.getByTestId("turn-answer")).toContainText("Only 61 of them made money.");
  await expect(one.getByTestId("turn-result")).toHaveCount(1);
  await expect(one.getByTestId("card-title")).toHaveText("SPY: Same-day ATM call, 10:00 to 15:30");
  await expect(one.getByTestId("card-lead")).toHaveText("It lost $9,835 after costs on 250 trades.");
  await expect(one.getByTestId("card-open")).toHaveAttribute("href", `/r/${A}`);
  await expect(one.getByTestId("turn-changes")).toHaveCount(0);
  await expect(one.getByTestId("figures-check")).toHaveText("All 3 figures in this answer were found in the calculated results.");
  await expect(one.getByTestId("turn-how").locator("summary")).toHaveText("Answered in 1 min 7 s by Claude Code (Opus 5.6). How it was worked out: 2 steps");
  await one.getByTestId("turn-how").locator("summary").click();
  await expect(one.getByTestId("turn-step")).toHaveCount(2);
  await expect(one.getByTestId("figures-where")).toContainText("SPY: Same-day ATM call, 10:00 to 15:30: $9,835.44, 250, 61");
  // the question that came from a result's page names that result, not its number
  await expect(two.locator("header")).toContainText("You asked about SPY: Same-day ATM call, 10:00 to 15:30");
  await expect(two.getByTestId("turn-question")).toHaveText("Same trade, but exit at 11:00");
  await expect(two.getByTestId("turn-changes")).toContainText("Changed from the one before: close at 15:30 → 11:00; commission $0.70 → $0.35 a contract. Nothing else.");
  await expect(two.getByTestId("compare-two")).toHaveAttribute("href", `/compare?ids=${A},${B}`);
  // the design: no line longer than the reading width, no headline above 26 px, and no number of a result in what is read
  const [widest, largest] = await page.getByTestId("conversation").evaluate((e) => [
    Math.max(...[...e.querySelectorAll(".turn-ask, .turn-a, .cv-results, .turn-foot, .askbox")].map((x) => x.getBoundingClientRect().width)),
    Math.max(...[...e.querySelectorAll("*")].map((x) => parseFloat(getComputedStyle(x).fontSize)))]);
  expect(widest).toBeLessThanOrEqual(760);
  expect(largest).toBeLessThanOrEqual(26);
  expect(await page.getByTestId("conversation").innerText()).not.toMatch(/\b[0-9a-f]{12}\b/);
});

test("a figure with the wrong sign, one said of the wrong side, a limit that does not fit, one that was never calculated, a chart nobody saw and what was not checked are each said in words", async ({ page }) => {
  await results(page, CALLS);
  const text = "It made $9,835.44, about $812.55 for each winner. It won two-thirds of the time, on 162 trades, so in more than half of them. As the chart above shows, it rose all summer.";
  await assistant(page, [turn(1, "Was it good?", { text, rests_on: [A, B],
    figures_check: { checked: 3, not_found: ["$9,835.44", "$812.55", "162", "more than half"], sign: ["$9,835.44"], opposite: [{ figure: "162", held: "lost" }], side: [{ figure: "more than half", held: "35.2%" }], not_checked: ["two-thirds"], in: [{ id: A, figures: ["250"] }], chart: "As the chart above shows, it rose all summer." } })]);
  await page.goto(`/c/${SID}`);
  await expect(page.getByTestId("figures-check-sign")).toHaveText("$9,835.44: the results hold this figure with the opposite sign. A gain is written as a loss, or a loss as a gain.");
  await expect(page.getByTestId("figures-check-side")).toHaveText("“more than half” does not fit: the results hold 35.2%.");
  await expect(page.getByTestId("figures-check-opposite")).toHaveText("162: the results hold this for what lost, not for what won.");
  await expect(page.getByTestId("figures-check")).toHaveText("$812.55: in no calculated result. Claude worked it out, or wrote it down without a calculation.");
  await expect(page.getByTestId("figures-check-chart")).toContainText("Claude is given numbers and has seen no chart, but it writes: “As the chart above shows, it rose all summer.”");
  await expect(page.getByTestId("figures-not-checked")).toContainText("Not checked: “two-thirds”.");
  await expect(page.getByTestId("turn-rests-on")).toHaveText("This answer rests on SPY: Same-day ATM call, 10:00 to 15:30 and SPY: Same-day ATM call, 10:00 to 11:00, calculated earlier.");
  await page.getByTestId("turn-rests-on").getByRole("link").first().click();
  await expect(page).toHaveURL(new RegExp(`/r/${A}$`));
});

test("an answer stored before V14 opens, says that an earlier rule checked it, and its changes are worked out from the two plans", async ({ page }) => {
  // every pair of plans that backend/tests/test_v14_followup.py holds the engine's words to: the page says the same, or what `page` says of it today
  const put = (plan: any, at: (string | number)[], value: any) => {
    const next = structuredClone(plan);
    let x = next;
    for (const k of at.slice(0, -1)) x = x[k];
    const last = at.at(-1)!;
    if (Array.isArray(x) && last === x.length) x.push(value); else if (value === null) delete x[last]; else x[last] = value;
    return next;
  };
  const views: Record<string, T> = {}, turns: T[] = [];
  const { version: _v, figures_rule: _r, rests_on: _o, changes: _c, labels: _l, ...old } = { version: 0, ...turn(0, "") } as T;
  PLANS.pairs.forEach((p: any, i: number) => {
    const before = PLANS.plans[p.plan], after = p.set.reduce((plan: any, [at, value]: any) => put(plan, at, value), before);
    const kind = before.kind === "study" ? "study" : "backtest", ids = [0, 1].map((k) => (0xabc0000000 + i * 2 + k).toString(16).padStart(12, "0"));
    views[ids[0]] = { plan: before, kind };
    views[ids[1]] = { plan: after, kind };
    turns.push({ ...old, n: 2 * i + 1, question: "before", results: [ids[0]] }, { ...old, n: 2 * i + 2, question: p.name, results: [ids[1]], figures_check: { checked: 2, not_found: [] } });
  });
  await results(page, views);
  await assistant(page, turns);
  await page.goto(`/c/${SID}`);
  await expect(page.getByTestId("turn")).toHaveCount(turns.length);
  await expect(nth(page, 2).getByTestId("figures-not-checked")).toHaveText("They were checked by an earlier rule, which could miss a figure said the wrong way round.");
  for (const [i, p] of PLANS.pairs.entries()) {
    const says: string[] = p.page ?? p.says, line = nth(page, 2 * i + 2).getByTestId("turn-changes");
    await expect(line, p.name).toContainText(says.length ? `Changed from the one before: ${says.join("; ")}. Nothing else.` : "The same plan as the result before it, calculated again.");
  }
});

test("many backtests of one answer are one table, in the order and under the names they were asked for", async ({ page }) => {
  const ids = [0, 1, 3, 5, 10].map((n) => n.toString(16).repeat(12).slice(0, 12)), row = (after: number) => ({ trades: 250, before_costs: -7770, costs: 7770 + after, after_costs: after, made_money_percent: 24.7, costs_words: "at $0.70 a contract" });
  await results(page, Object.fromEntries(ids.map((id, i) => [id, { title: "SPY: Same-day ATM call, 10:00 to 15:30", row: row(-8000 - 500 * i),
    // the third had been run before by itself: its own record knows nothing of this batch
    batch: i === 2 ? null : { id: "b", index: i, of: 5, label: `slip ${i}` } }])));
  await assistant(page, [turn(1, "And with other slippage?", { text: "It loses at every setting.", results: ids, labels: Object.fromEntries(ids.map((id, i) => [id, `${[0, 1, 3, 5, 10][i]}% slippage`])) })]);
  await page.goto(`/c/${SID}`);
  await expect(page.getByTestId("turn-result")).toHaveCount(0);
  await expect(page.getByTestId("turn-row").getByTestId("card-open")).toHaveText(["0% slippage", "1% slippage", "3% slippage", "5% slippage", "10% slippage"]);
  await expect(page.getByTestId("turn-row").nth(2)).toContainText("-$9,000.00");
  await expect(page.getByTestId("turn-compare").getByRole("link")).toHaveText("Compare these 5 backtests");
  await expect(page.getByTestId("turn-compare").getByRole("link")).toHaveAttribute("href", `/compare?ids=${ids.join(",")}`);
});

/* ------------------------------------------------------------------------------------------------ asking */
test("the next question can be typed while an answer is written, is refused in words until it is there, and is never lost", async ({ page }) => {
  await results(page, CALLS);
  const s = await assistant(page, [turn(1, "First"), written(2, "Second")]);
  s.events = [{ type: "start", turn: 2, model: "opus" }, { type: "step", step: step("s1", "Running a backtest: the same call, sold at 11:00", { status: "running", seconds: null }) }];
  await page.goto(`/c/${SID}`);
  await expect(page.getByTestId("turn-now")).toHaveText("Running a backtest: the same call, sold at 11:00");
  await expect(page.getByTestId("turn-elapsed")).toBeVisible();
  await box(page).fill("And on Fridays?");
  await box(page).press("Enter");
  await expect(page.getByTestId("ask-note")).toContainText("It was not sent: an answer was still being written.");
  await expect(box(page)).toHaveValue("And on Fridays?");
  expect(s.posted).toEqual([]);
  // it is still there after a reload, and after another page was opened
  await page.reload();
  await expect(box(page)).toHaveValue("And on Fridays?");
  await page.goto("/library");
  await page.goto(`/c/${SID}`);
  await expect(box(page)).toHaveValue("And on Fridays?");
  // once the answer is there, pressing Enter twice asks once, and the box is empty for the next one
  s.turns = [s.turns[0], turn(2, "Second", { text: "It lost less." })];
  s.events = [{ type: "start", turn: 2 }, { type: "done", turn: s.turns[1] }];
  await expect(nth(page, 2)).toHaveAttribute("data-status", "done");
  await box(page).press("Enter");
  await box(page).press("Enter");
  await expect(nth(page, 3).getByTestId("turn-question")).toHaveText("And on Fridays?");
  await expect(box(page)).toHaveValue("");
  await page.waitForTimeout(400);
  expect(s.posted).toEqual([{ text: "And on Fridays?", conversation: SID, request: expect.stringMatching(/^[0-9a-f]{24}$/) }]);
});

test("when only the reply is lost, the question is asked once", async ({ page }) => {
  const s = await assistant(page, [turn(1, "First")]);
  await page.goto(`/c/${SID}`);
  // the engine took it: the page finds it there and goes on
  s.lose = "the reply";
  await box(page).fill("And on Fridays?");
  await box(page).press("Enter");
  await expect(nth(page, 2).getByTestId("turn-question")).toHaveText("And on Fridays?");
  await expect(box(page)).toHaveValue("");
  expect(s.arrived).toBe(1);
  s.turns = [s.turns[0], turn(2, "And on Fridays?")];
  s.events = [{ type: "done", turn: s.turns[1] }];
  await expect(nth(page, 2)).toHaveAttribute("data-status", "done");
  // the reply is lost and the conversation cannot be read either: the words stay, and sending them again is the same question
  s.lose = "the reply";
  await box(page).fill("And on Mondays?");
  await page.route(`**/api/ask/${SID}`, (r) => r.abort("connectionrefused"));
  await box(page).press("Enter");
  await expect(page.getByTestId("ask-note")).toContainText("Your question is still here.");
  await expect(box(page)).toHaveValue("And on Mondays?");
  await page.unroute(`**/api/ask/${SID}`);
  await box(page).press("Enter");
  await expect(box(page)).toHaveValue("");
  await expect(page.getByTestId("turn")).toHaveCount(3);
  const mondays = s.posted.filter((b) => b.text === "And on Mondays?");
  expect(mondays.length).toBe(2);
  expect(mondays[0].request).toBe(mondays[1].request);
  expect(s.arrived).toBe(2);
});

test("when another reader was chosen in another window, a question sent before this one knows is refused and kept; coming back to the window is enough to know", async ({ page }) => {
  const s = await assistant(page, [turn(1, "How often does SPY close above its open?")]);
  await openIt(page);
  await expect(page.getByTestId("answered-by")).toContainText("Answered by Claude Code");
  s.status = OWN_READER;
  await box(page).fill("And QQQ?");
  await box(page).press("Enter");
  await expect(page.getByTestId("ask-note")).toHaveText(`${NOT_SENT} Your question is still here.`);
  await expect(page.getByTestId("claude-code-offer")).toContainText("No assistant is chosen, so a question cannot be asked here.");
  await expect(box(page)).toHaveValue("And QQQ?");
  expect(s.posted).toHaveLength(0);

  s.status = READY;
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(page.getByTestId("answered-by")).toContainText("Answered by Claude Code");
  await box(page).press("Enter");
  await expect(page.getByTestId("turn")).toHaveCount(2);
  await expect(box(page)).toHaveValue("");
  expect(s.arrived).toBe(1);

  s.status = OWN_READER;
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(page.getByTestId("claude-code-offer")).toBeVisible();
});

test("a question that never reached the engine stays in the box", async ({ page }) => {
  const s = await assistant(page, [turn(1, "First")]);
  await page.goto(`/c/${SID}`);
  await expect(page.getByTestId("answered-by")).toBeVisible();
  s.lose = "the question";
  await box(page).fill("And on Fridays?");
  await box(page).press("Enter");
  await expect(page.getByTestId("ask-note")).toContainText("Your question is still here.");
  await expect(page.getByTestId("turn")).toHaveCount(1);
  await page.reload();
  await expect(box(page)).toHaveValue("And on Fridays?");
  expect(s.arrived).toBe(0);
});

for (const at of ["/", `/c/${SID}`]) {
  const where = at === "/" ? "on the first page" : "in a conversation", id = at === "/" ? "home-ask" : "follow-up-ask";
  const Q = "Would SPY have been a good hold for someone who hates losses, all in all?";
  test(`${where}: a question is sent to nobody while it is not known who answers`, async ({ page }) => {
    let say = () => {};
    const late = new Promise<void>((r) => { say = r; });
    const s = await assistant(page, at === "/" ? [] : [turn(1, "First")], async () => { await late; return READY; });
    const plans: string[] = [];
    page.on("request", (r) => { if (r.method() === "POST" && /\/api\/(plan|chat|research|v8)\//.test(r.url())) plans.push(r.url()); });
    // it answers late: the question waits, and goes to Claude Code when that is known to answer
    await page.goto(at);
    await page.getByTestId(id).fill(Q);
    await page.getByTestId(id).press("Enter");
    await expect(page.getByTestId("who-checking")).toBeVisible();
    await page.waitForTimeout(2500);
    expect(s.posted).toEqual([]);
    say();
    await expect.poll(() => s.posted.length).toBe(1);
    expect(s.posted[0].text).toBe(Q);
    expect(plans).toEqual([]);
  });
  test(`${where}: when it cannot be found out who answers, or Claude Code is signed out, nothing is sent and the words stay`, async ({ page }) => {
    const s = await assistant(page, at === "/" ? [] : [turn(1, "First")], "refused");
    const others: string[] = [];
    page.on("request", (r) => { if (r.method() === "POST" && /\/api\/(plan|chat|research|v8)\//.test(r.url())) others.push(r.url()); });
    await page.goto(at);
    await page.getByTestId(id).fill(Q);
    await page.getByTestId(id).press("Enter");
    await expect(page.getByTestId("who-unknown")).toContainText("Nothing was sent.");
    await page.reload();
    await expect(page.getByTestId(id)).toHaveValue(Q);
    s.status = SIGNED_OUT;
    await page.reload();
    await expect(page.getByTestId("ask-problem")).toContainText("Claude Code is not signed in on this computer.");
    await expect(page.getByTestId("ask-problem").getByTestId("sign-in-claude")).toBeVisible();
    await page.getByTestId(id).press("Enter");
    await page.waitForTimeout(500);
    await expect(page.getByTestId(id)).toHaveValue(Q);
    expect(s.posted).toEqual([]);
    expect(others).toEqual([]);
  });
}

test("an older notebook keeps what was typed until it was taken, sends its first question once, and says who read each one", async ({ page }) => {
  const said = (id: number, text: string, interpreter: string) => [{ id, session_id: "7", role: "user", kind: "text", content: { text } }, { id: id + 1, session_id: "7", role: "assistant", kind: "text", content: { text: `An answer to ${text}`, interpreter } }];
  let messages: any[] = [], refuse = true, by = "built-in rules";
  const sent: string[] = [];
  await page.route(/\/api\/ai\/sessions\/7(\/messages)?(\?.*)?$/, async (r) => {
    if (r.request().method() === "GET") return r.fulfill({ json: { session: { id: "7", title: "A notebook", state: {} }, messages, versions: [] } });
    const { text } = r.request().postDataJSON();
    sent.push(text);
    if (refuse) return r.abort("connectionrefused");
    messages = [...messages, ...said(messages.length + 1, text, by)];
    return r.fulfill({ json: { messages: messages.slice(-2) } });
  });
  // the question it was opened with is refused: it is in the box, also after a reload, and is not sent again by itself
  await page.goto("/library");
  await page.evaluate(() => sessionStorage.setItem("v8-first-7", "Does the first candle matter?"));
  await page.goto("/ask/7");
  const composer = page.getByTestId("composer");
  await expect(page.getByTestId("composer-note")).toHaveText("It was not sent. What you typed is still here.");
  await expect(composer).toHaveValue("Does the first candle matter?");
  await page.reload();
  await expect(composer).toHaveValue("Does the first candle matter?");
  expect(sent.length).toBe(1);
  refuse = false;
  await composer.press("Enter");
  await expect(page.getByTestId("note")).toHaveText("An answer to Does the first candle matter?");
  await expect(composer).toHaveValue("");
  await expect(page.getByTestId("read-by")).toHaveText("Read by Strata's own reader, not by an assistant.");
  // a follow-up that fails, and then one that a model read
  refuse = true;
  await composer.fill("And on Fridays?");
  await composer.press("Enter");
  await expect(page.getByTestId("composer-note")).toBeVisible();
  await expect(composer).toHaveValue("And on Fridays?");
  refuse = false;
  by = "anthropic:claude-opus-5-5 (the built-in readers could not place all of it)";
  await composer.press("Enter");
  await expect(page.getByTestId("read-by")).toHaveText("Read by claude-opus-5-5 through your own key, which Anthropic bills. Strata's own reader could not place all of it.");
  await expect(composer).toHaveValue("");
  by = "ollama:qwen2.5:14b";
  await composer.fill("And on Mondays?");
  await composer.press("Enter");
  await expect(page.getByTestId("read-by")).toHaveText("Read by qwen2.5:14b, a model on this Mac.");
  // opened again while its first question was on its way: the notebook holds it already
  await page.evaluate(() => sessionStorage.setItem("v8-first-7", "And on Mondays?"));
  const before = sent.length;
  await page.reload();
  await expect(page.getByTestId("read-by")).toBeVisible();
  await page.waitForTimeout(400);
  expect(sent.length).toBe(before);
});

test("on the first page: what is typed while a ready question is calculated is there afterwards, and the one that was sent is gone", async ({ page }) => {
  await assistant(page, [], { ...READY, engine: "auto", chosen: false, otherwise: { kind: "built_in", name: "Strata's own reader", paid: false } });
  await results(page, CALLS);
  let finish = () => {};
  const read: string[] = [];
  await page.route("**/api/plan/read", (r) => { read.push(r.request().postDataJSON().question); return r.fulfill({ json: { id: "x", plans: [{ kind: "study" }], labels: null } }); });
  await page.route("**/api/plan/run", async (r) => { await new Promise<void>((done) => { finish = done; }); await r.fulfill({ json: { result_id: A, status: "confirmed", headline: null } }); });
  const home = page.getByTestId("home-ask"), Q = "How often does SPY close above its open?", NEXT = "And how large are the days on which it falls?";
  for (const next of [NEXT, null]) {
    await page.goto("/");
    await home.fill(Q);
    await home.press("Enter");
    await expect.poll(() => read.length).toBe(next ? 1 : 2);
    if (next) await home.fill(next);
    await page.waitForTimeout(500);
    finish();
    await expect(page).toHaveURL(new RegExp(`/r/${A}`));
    await page.goto("/");
    await expect(home).toHaveValue(next ?? "");
  }
  expect(read).toEqual([Q, Q]);
});

/* ------------------------------------------------------------------------------------------------ while it is written, and when it goes wrong */
test("a question that ends while another page is open says so, and opens from there; one that was stopped says nothing", async ({ page }) => {
  await results(page, CALLS);
  const s = await assistant(page, [written(1, "How often did SPY close up?")]);
  const item = { id: `ask:${SID}`, kind: "question", title: "How often did SPY close up?", by: "claude", status: "running", started: Date.now() / 1000 - 70, ended: null, done: 0, total: 0, now: "Reading", results: [], href: `/c/${SID}`, error: null, can_stop: true };
  let active: T[] = [item];
  await page.route("**/api/work", (route) => route.fulfill({ json: { active, recent: [], at: Date.now() / 1000 } }));
  await page.route("**/api/work/*/stop", (route) => { active = []; return route.fulfill({ json: { stopped: true } }); });
  await page.goto("/settings");
  await expect(page.getByTestId("job")).toContainText("How often did SPY close up?");
  s.turns = [turn(1, "How often did SPY close up?", { status: "failed", error: { kind: "x", message: "It ended early.", what_to_do: "" } })];
  active = [];
  await expect(page.getByText("Not answered: “How often did SPY close up?”")).toBeVisible();
  active = [item];
  await expect(page.getByTestId("job")).toBeVisible();
  s.turns = [turn(1, "How often did SPY close up?")];
  active = [];
  await expect(page.getByText("Answered: “How often did SPY close up?”", { exact: true })).toBeVisible();
  await page.locator("[data-sonner-toast]").filter({ hasText: "Answered:" }).filter({ hasNotText: "Not answered:" }).getByRole("button", { name: "Open" }).click();
  await expect(page).toHaveURL(new RegExp(`/c/${SID}$`));
  await expect(nth(page, 1)).toHaveAttribute("data-status", "done");
  // stopped from the sidebar of another page: nothing more is said
  await page.goto("/settings");
  active = [item];
  await expect(page.getByTestId("job")).toBeVisible();
  await page.getByTestId("job-cancel").click();
  await expect(page.getByTestId("job")).toHaveCount(0);
  await page.waitForTimeout(800);
  await expect(page.locator("[data-sonner-toast]")).toHaveCount(0);
});

test("an answer that is being written can be stopped; stopped and failed ones say why, and can be asked again without touching the next question", async ({ page }) => {
  await results(page, CALLS);
  const s = await assistant(page, [turn(1, "First"), written(2, "Second")]);
  s.events = [{ type: "start", turn: 2, model: "opus" }, { type: "text", delta: "So far it looks " }, { type: "result", result_id: B, head: null },
    { type: "step", step: step("s1", "Running 15 backtests", { tool: "run_backtests", status: "running", seconds: null }) }, { type: "progress", step: "s1", done: 3, total: 15, label: "3 of 15 backtests finished" }];
  await page.goto(`/c/${SID}`);
  const two = nth(page, 2);
  await expect(two.getByTestId("turn-now")).toHaveText("Running 15 backtests, 3 of 15 backtests finished");
  await expect(two.getByTestId("turn-result")).toHaveCount(1);
  await expect(two.getByTestId("turn-step")).not.toBeVisible();
  await box(page).fill("The next question");
  s.events = [];
  let listed = 0;
  page.on("request", (r) => { if (r.url().endsWith("/api/work")) listed++; });
  await two.getByTestId("turn-stop").click();
  await expect(two).toHaveAttribute("data-status", "stopped");
  await expect.poll(() => listed, { message: "the sidebar's list of what is running is asked for again at once", timeout: 1000 }).toBeGreaterThan(0);
  await expect(two.getByTestId("turn-stopped")).toHaveText("You stopped this answer before it was finished. Ask again when you are ready.");
  expect(s.stops).toBe(1);
  await expect(two.getByTestId("turn-progress")).toHaveCount(0);
  // asking the same again is a question of its own; what stands in the box for later is not touched
  await two.getByTestId("turn-retry").click();
  await expect(nth(page, 3).getByTestId("turn-question")).toHaveText("Second");
  await expect(box(page)).toHaveValue("The next question");
  expect(s.posted.map((b) => b.text)).toEqual(["Second"]);
  await expect(two.getByTestId("turn-retry")).toHaveCount(0);
  // it fails this time: the reason, what to do, and what had been written stays readable but is not passed off as an answer
  s.turns = [...s.turns.slice(0, 2), turn(3, "Second", { status: "failed", text: "SPY closed higher on 54.3% of days.", figures_check: null, seconds: 3,
    error: { kind: "tools_unavailable", message: "Strata's research tools were still starting. The answer is not kept.", what_to_do: "Ask again." } })];
  s.events = [{ type: "done", turn: s.turns[2] }];
  const three = nth(page, 3);
  await expect(three.getByTestId("turn-error")).toHaveText("Strata's research tools were still starting. The answer is not kept. Ask again.");
  await expect(three.getByText("SPY closed higher on 54.3% of days.")).not.toBeVisible();
  await three.getByTestId("turn-refused").locator("summary").click();
  await expect(three.getByText("SPY closed higher on 54.3% of days.")).toBeVisible();
  await expect(three.getByTestId("turn-retry")).toBeVisible();
});

test("a page opened again in the middle of an answer shows all of it, and what is stored takes its place at the end", async ({ page }) => {
  await results(page, CALLS);
  const s = await assistant(page, [written(1, "First")]);
  s.events = [{ type: "start", turn: 1, model: "opus" }, { type: "text", delta: "Words that came before the page was opened. " }];
  await page.goto(`/c/${SID}`);
  await expect(page.getByTestId("turn-answer")).toHaveText("Words that came before the page was opened.");
  s.events = [...s.events, { type: "text", delta: "And after." }];
  await page.reload();
  await expect(page.getByTestId("turn-answer")).toHaveText("Words that came before the page was opened. And after.");
  // the engine goes away for a moment: it is said, nothing on the page is lost, and it goes on by itself
  s.down = true;
  await expect(page.getByTestId("conversation-unreachable")).toBeVisible();
  await expect(page.getByTestId("turn-question")).toHaveText("First");
  s.down = false;
  s.turns = [turn(1, "First", { text: "It lost $3,909.04.", results: [B] })];
  s.events = [{ type: "done", turn: s.turns[0] }];
  await expect(page.getByTestId("turn")).toHaveAttribute("data-status", "done");
  await expect(page.getByTestId("turn-answer")).toHaveText("It lost $3,909.04.");
  await expect(page.getByTestId("conversation-unreachable")).toHaveCount(0);
});

const long = (k: number) => Array.from({ length: k }, (_, i) => `Paragraph ${i + 1}. The loss is spread over the year, a little on most days, which is what paying for time looks like.`).join("\n\n");

test("a conversation opens at its last answer, and Back returns to the line that was read", async ({ page }) => {
  await results(page, CALLS);
  await assistant(page, [turn(1, "First", { text: long(20) }), turn(2, "Second", { text: long(20), results: [A, B] })]);
  await openIt(page);
  await expect(nth(page, 2).getByTestId("turn-question")).toBeInViewport();
  await expect(nth(page, 2).getByText("Paragraph 5.")).toBeInViewport();
  await expect(nth(page, 1).getByTestId("turn-question")).not.toBeInViewport();
  await nth(page, 2).getByTestId("card-open").first().scrollIntoViewIfNeeded();
  await page.waitForTimeout(400);
  const at = await scroller(page).evaluate((e) => e.scrollTop);
  await nth(page, 2).getByTestId("card-open").first().click();
  await expect(page).toHaveURL(new RegExp(`/r/${A}$`));
  await page.goBack();
  await expect(nth(page, 2).getByTestId("turn-question")).toBeAttached();
  await expect.poll(() => scroller(page).evaluate((e) => e.scrollTop)).toBe(at);
});

test("the page follows new text only while the reader is at its end; a finished answer is shown from its beginning", async ({ page }) => {
  await results(page, CALLS);
  const s = await assistant(page, [turn(1, "First", { text: long(12) }), turn(2, "Second", { text: long(12) })]);
  s.next = (n, q) => written(n, q);
  await page.goto("/library");
  await page.goto(`/c/${SID}`);
  await box(page).fill("Third");
  s.events = [{ type: "start", turn: 3 }, { type: "text", delta: long(8) }];
  await box(page).press("Enter");
  await expect(nth(page, 3).getByText("Paragraph 8.")).toBeInViewport();
  expect(await fromEnd(page)).toBeLessThan(5);
  s.events = [{ type: "start", turn: 3 }, { type: "text", delta: long(16) }];
  await expect(nth(page, 3).getByText("Paragraph 16.")).toBeInViewport();
  // the reader goes up: the page stays where it was put while the text grows below
  await scroller(page).hover();
  await page.mouse.wheel(0, -500);
  await expect.poll(() => fromEnd(page)).toBeGreaterThan(300);
  const at = await scroller(page).evaluate((e) => e.scrollTop);
  s.events = [{ type: "start", turn: 3 }, { type: "text", delta: long(24) }];
  await expect(nth(page, 3).getByText("Paragraph 24.")).toBeAttached();
  await page.waitForTimeout(300);
  expect(await scroller(page).evaluate((e) => e.scrollTop)).toBe(at);
  await page.getByTestId("to-the-end").click();
  await expect.poll(() => fromEnd(page)).toBeLessThan(5);
  // finished while it was followed: its first line is what is read next
  s.turns = [...s.turns.slice(0, 2), turn(3, "Third", { text: `It lost less.\n\n${long(24)}`, results: [B] })];
  s.events = [{ type: "done", turn: s.turns[2] }];
  await expect(nth(page, 3).getByTestId("turn-lead")).toHaveText("It lost less.");
  await expect(nth(page, 3).getByTestId("turn-question")).toBeInViewport();
  await expect(nth(page, 3).getByTestId("turn-lead")).toBeInViewport();
});

test("everything can be reached with the keyboard and is never behind the box; at 900 pixels nothing is wider than the window", async ({ page }) => {
  await page.setViewportSize({ width: 900, height: 700 });
  await results(page, CALLS);
  const t = (n: number) => turn(n, `Question ${n}`, { text: "It lost $9,835.44. " + "The loss is spread over the year. ".repeat(12), results: [n % 2 ? A : B], steps: [step("s1", "Running a backtest")], rests_on: [A],
    changes: n > 1 ? [{ id: n % 2 ? A : B, from: n % 2 ? B : A, changes: ["close at 15:30 → 11:00"], also: [] }] : [] });
  await assistant(page, [t(1), t(2), t(3), t(4)]);
  await openIt(page);
  await expect(page.getByTestId("card-lead")).toHaveCount(4);
  expect(await scroller(page).evaluate((e) => e.scrollWidth - e.clientWidth)).toBe(0);
  // the page opens with the focus on its heading, and the first stop from there leads straight to the box
  await expect(page.locator("h1")).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Write the next question" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(box(page)).toBeFocused();
  await page.locator("h1").focus();
  await page.keyboard.press("Tab");
  const seen = new Set<string>();
  for (let i = 0; i < 40; i++) {
    await page.keyboard.press("Tab");
    const s = await page.evaluate(() => {
      const e = document.activeElement as HTMLElement, r = e.getBoundingClientRect(), top = document.querySelector("[data-testid=follow-up]")!.getBoundingClientRect().top;
      return { box: !!e.closest("[data-testid=follow-up]"), hidden: r.bottom > top + 1 || r.top < -1, name: `${e.closest("[data-n]")?.getAttribute("data-n")} ${e.dataset.testid ?? e.tagName}` };
    });
    if (s.box) break;
    expect(s.hidden, s.name).toBe(false);
    seen.add(s.name);
  }
  for (const n of [1, 2, 3, 4]) for (const what of ["card-open", "SUMMARY", "named-result"]) expect([...seen]).toContain(`${n} ${what}`);
  await expect(box(page)).toBeFocused();
});

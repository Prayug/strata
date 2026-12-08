/* End-to-end for one promise of the strategy IDE that e2e/v5.spec.ts does not check: Save, "Run the backtest" and "Replay the
   entry rule" act on the strategy whose text is ON SCREEN, and the label says "✓ valid" about that text only.

   The page asks the server for a verdict a moment after the text changes, and the answer takes time. So there are stretches in
   which the text on screen has no verdict yet, and an answer can arrive for a text that is no longer there. Each test makes
   such a stretch last by holding one request back (page.route) and then does what a user could do inside it.

   On the seeded server of playwright.config.ts (fixture symbol TST). Nothing here is saved or run on it: what Save and Run
   send is answered by this file and kept for the assertions. The verdicts, the compact text of an opened strategy and the
   replay are the server's own. */
import { expect, test, type Page, type Request, type Route } from "@playwright/test";

/* The strategy the tests type into the editor: one call on the fixture symbol. The stop's value tells the texts apart. */
const strategy = (stop: number, name = "IDE test") => ({
  name, symbol: "TST",
  legs: [{ id: "lc", side: "buy", right: "C", quantity: 1, dte: 0, dte_mode: "exact", strike: { method: "atm_offset", value: 0 } }],
  entry: { conditions: { kind: "group", op: "and", children: [{ kind: "cond", type: "expr", params: { expr: "from_open_pct <= -0.2" } }] } },
  exits: { stop_loss: { enabled: true, mode: "pct", value: stop } },
});
const text = (stop: number) => JSON.stringify(strategy(stop), null, 2);
const stopOf = (s: any): number => s?.exits?.stop_loss?.value;
const RUN = "ide-test-run";
/** The label beside the strategy's name, when it reads `words`: "✓ valid", "checking…", "✕ does not parse", "✕ 1 problem". */
const label = (page: Page, words: string) => page.getByTestId("ide").getByText(words, { exact: true });
const validates = (r: Request, stop: number) => r.method() === "POST" && new URL(r.url()).pathname === "/api/ide/validate" && stopOf(r.postDataJSON().strategy) === stop;

/** The server's verdict on the text whose stop is `stop`. Set it up before that text is put in the editor. */
const verdictOn = (page: Page, stop: number) => {
  const verdict = page.waitForResponse((r) => validates(r.request(), stop)).then((r) => r.json());
  verdict.catch(() => {}); // when an earlier line fails, nobody reads this: the test's end is then not reported as a second error
  return verdict;
};

/** Hold back the server's verdict on the text whose stop is `stop` until release() is called: for that long the text is on
    screen without a verdict. `asked` resolves once the page has asked for it. */
async function hold(page: Page, stop: number) {
  let release = () => {}, seen = () => {};
  const gate = new Promise<void>((r) => { release = r; }), asked = new Promise<void>((r) => { seen = r; });
  await page.route("**/api/ide/validate", async (route) => {
    if (!validates(route.request(), stop)) return route.fallback(); // another hold, or the server
    seen();
    await gate;
    await route.continue();
  });
  return { asked, release };
}

/** The IDE with the strategy whose stop is `stop` typed in and validated. `sent` lists, in order, what Save, Run and the
    replay send from then on. `saved` is what the Open menu offers. */
async function ide(page: Page, stop: number, saved: any[] = []) {
  const sent: string[] = [];
  const json = (route: Route, body: unknown) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
  await page.route(/\/api\/strategies(\/[\w-]+)?$/, (route) => {
    const req = route.request(), id = new URL(req.url()).pathname.split("/")[3];
    if (req.method() === "GET" && !id) return json(route, saved);
    if (!(req.method() === "POST" && !id) && !(req.method() === "PUT" && id)) return route.continue();
    const config = req.postDataJSON().config;
    sent.push(`Save: stop ${stopOf(config)} ${id ? `over ${id}` : "as a new strategy"}`);
    return json(route, { id: id || "ide-test-new", name: config.name, symbol: config.symbol, config });
  });
  await page.route("**/api/backtests", (route) => {
    if (route.request().method() !== "POST") return route.continue();
    sent.push(`Run: stop ${stopOf(route.request().postDataJSON().config.strategies[0])}`);
    return json(route, { id: RUN, cached: true });
  });
  await page.route(`**/api/runs/${RUN}`, (route) => json(route, { id: RUN, status: "queued" }));
  page.on("request", (r) => { if (r.method() === "POST" && new URL(r.url()).pathname === "/api/ide/debug") sent.push(`Replay: stop ${stopOf(r.postDataJSON().strategy)}`); });
  await page.goto("/ide");
  const editor = page.getByTestId("code-editor").locator("textarea");
  await expect(editor).not.toHaveValue("");     // the page has put its own starting text in the editor; it does that once
  const verdict = verdictOn(page, stop);
  await editor.fill(text(stop));
  expect(await verdict).toMatchObject({ ok: true, errors: [] });
  await expect(label(page, "✓ valid")).toBeVisible();
  return { editor, sent };
}

test("while a changed text is still being checked the IDE says so, and nothing is saved, run or replayed", async ({ page }) => {
  const { editor, sent } = await ide(page, 30);
  const save = page.getByRole("button", { name: "Save", exact: true }), run = page.getByTestId("ide-run"), replay = page.getByTestId("debug-run");
  // with the verdict on the text on screen, all three can be used
  await expect(save).toBeEnabled();
  await page.getByTestId("ide-tab-backtest").click();
  await expect(run).toBeEnabled();
  await page.getByTestId("ide-tab-debug").click();
  await expect(replay).toBeEnabled();           // (the fixture store has a session to replay)
  // the text changes: stop 45. The server's verdict on it is held back, so this state lasts until the test lets go
  const checking = await hold(page, 45);
  await editor.fill(text(45));
  await checking.asked;
  // the label is about the text on screen: being checked, and not "valid" on the strength of the text before it
  await expect.soft(label(page, "checking…")).toBeVisible({ timeout: 2_000 });
  await expect.soft(label(page, "✓ valid")).toBeHidden({ timeout: 1_000 });
  // a click now sends nothing (forced: it is made whatever the button's state, as a mouse click is), and no error is claimed
  await expect.soft(replay).toBeDisabled({ timeout: 1_000 });
  await expect.soft(page.getByTestId("debugger")).toContainText("Checking the text…", { timeout: 1_000 });
  await replay.click({ force: true });
  await page.getByTestId("ide-tab-backtest").click();
  await expect.soft(run).toBeDisabled({ timeout: 1_000 });
  await expect.soft(page.getByTestId("ide-backtest")).toContainText("Checking the text…", { timeout: 1_000 });
  await expect.soft(page.getByTestId("ide-backtest")).not.toContainText("Fix the errors first", { timeout: 1_000 });
  await run.click({ force: true });
  await expect.soft(save).toBeDisabled({ timeout: 1_000 });
  await save.click({ force: true });
  // the verdict arrives. Nothing was sent meanwhile: neither the strategy of the text before (stop 30) nor an unchecked one
  checking.release();
  await expect(label(page, "✓ valid")).toBeVisible();
  expect(sent).toEqual([]);
  // and now each acts on the text on screen
  await save.click();
  await run.click();
  await page.getByTestId("ide-tab-debug").click();
  await replay.click();
  await expect.poll(() => sent.length).toBe(3);
  expect(sent).toEqual(["Save: stop 45 as a new strategy", "Run: stop 45", "Replay: stop 45"]);
});

test("a verdict that arrives late, on a text that is no longer on screen, changes nothing", async ({ page }) => {
  const { editor, sent } = await ide(page, 30);
  await page.getByTestId("ide-tab-backtest").click();
  // the verdict on the text with stop 45 is held back; meanwhile the text changes again, and that text is validated at once
  const slow = await hold(page, 45);
  await editor.fill(text(45));
  await slow.asked;
  const newer = verdictOn(page, 60);
  await editor.fill(text(60));
  expect(await newer).toMatchObject({ ok: true, errors: [] });
  await expect(label(page, "✓ valid")).toBeVisible();
  // now the older text's verdict arrives
  const late = page.waitForResponse((r) => validates(r.request(), 45));
  slow.release();
  await (await late).finished();
  await page.evaluate(() => fetch("/api/health").then((r) => r.text())); // one more round trip from the page: it has dealt with that answer by now
  // the page still goes by the verdict on the text on screen, and it is that text's strategy that is run and saved
  await expect(label(page, "✓ valid")).toBeVisible();
  await page.getByTestId("ide-run").click();
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect.poll(() => sent.length).toBe(2);
  expect(sent).toEqual(["Run: stop 60", "Save: stop 60 as a new strategy"]);
});

test("opening a saved strategy: until its text is on screen, Save and Run act on the text that is", async ({ page }) => {
  const { editor, sent } = await ide(page, 30, [{ id: "ide-test-other", name: "OTHER", symbol: "TST", config: strategy(77, "OTHER") }]);
  const save = page.getByRole("button", { name: "Save", exact: true }), run = page.getByTestId("ide-run");
  await page.getByTestId("ide-tab-backtest").click();
  // the opened strategy's text is asked of the server (its compact form); that answer is held back
  let arrive = () => {}, seen = () => {};
  const gate = new Promise<void>((r) => { arrive = r; }), asked = new Promise<void>((r) => { seen = r; });
  await page.route("**/api/ide/compact", async (route) => { seen(); await gate; await route.continue(); });
  await page.getByRole("button", { name: "Open", exact: true }).click();
  await page.getByRole("menuitem", { name: "OTHER" }).click();
  await asked;
  // the editor still shows the strategy with stop 30: that is what runs, and what is saved, and not over the opened one
  await expect(editor).toHaveValue(text(30));
  await run.click();
  await save.click();
  await expect.poll(() => sent.length).toBe(2);
  expect(sent).toEqual(["Run: stop 30", "Save: stop 30 as a new strategy"]);
  // its text arrives; once that text has its verdict, Run and Save act on the opened strategy
  const opened = verdictOn(page, 77);
  arrive();
  await expect(editor).toHaveValue(/"OTHER"/);
  expect(await opened).toMatchObject({ ok: true, errors: [] });
  await expect(label(page, "✓ valid")).toBeVisible();
  await run.click();
  await save.click();
  await expect.poll(() => sent.length).toBe(4);
  expect(sent.slice(2)).toEqual(["Run: stop 77", "Save: stop 77 over ide-test-other"]);
});

test("an opened strategy takes the place of the text and of its verdict: the earlier text, typed back, is checked again", async ({ page }) => {
  const { editor, sent } = await ide(page, 30, [{ id: "ide-test-other", name: "OTHER", symbol: "TST", config: strategy(77, "OTHER") }]);
  const run = page.getByTestId("ide-run");
  await page.getByTestId("ide-tab-backtest").click();
  // OTHER is opened, and the server's verdict on its text is held back: the page has no verdict on what is on screen
  const opened = await hold(page, 77);
  await page.getByRole("button", { name: "Open", exact: true }).click();
  await page.getByRole("menuitem", { name: "OTHER" }).click();
  await expect(editor).toHaveValue(/"OTHER"/);
  await opened.asked;
  // the text that was there before is typed back. The verdict it had then went when OTHER took its place (the shared store
  // holds OTHER's strategy now), so it is checked again before anything can act on it
  const again = await hold(page, 30);
  await editor.fill(text(30));
  await again.asked;
  await expect.soft(label(page, "checking…")).toBeVisible({ timeout: 2_000 });
  await expect.soft(run).toBeDisabled({ timeout: 1_000 });
  await run.click({ force: true });
  again.release();
  opened.release();
  await expect(label(page, "✓ valid")).toBeVisible();
  expect(sent).toEqual([]);
  await run.click();
  await expect.poll(() => sent.length).toBe(1);
  expect(sent).toEqual(["Run: stop 30"]);
});

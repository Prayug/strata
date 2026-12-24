/* /account: a stored backtest under account rules. The server's data are the SYNTHETIC fixture store of backend/tests/e2e_seed.py (symbol
   XYZ, hand-written prices), so no figure here is a market result: the tests read the server's own answer and check that the page says the
   same, opens any start, keeps its place in the address, and never shows an answer as if it belonged to other settings. */
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { seeded } from "./seeded";

const RULES = { starting_balance: 50000, profit_target: 3000, drawdown: { kind: "trailing_end_of_day", amount: 2000 } };

test.beforeAll(async ({ request }) => { test.setTimeout(300_000); await seeded(request); });

async function aBacktest(request: APIRequestContext): Promise<string> {
  const r = await request.get("/api/lib/entries?kind=backtest&limit=50");
  const entries = (await r.json()).entries as { ref: string; status: string | null }[];
  const e = entries.find((x) => x.ref.startsWith("result:") && x.status !== "withheld");
  expect(e, "the e2e seed stores confirmed backtests").toBeTruthy();
  return e!.ref.slice(7);
}
const link = (id: string, rules: unknown, size: string | number = 1) => `/account?backtest=${id}&rules=${encodeURIComponent(JSON.stringify(rules))}&size=${encodeURIComponent(size)}`;
const box = (page: Page, key: string) => page.locator(`[data-path="${key}"] input`);
const rate = async (request: APIRequestContext, id: string, rules: unknown, size = 1) => (await request.post("/api/account/pass-rate", { data: { result_id: id, rules, size } })).json();

test("from a backtest, one press answers it under the rules on the screen, with the server's own counts", async ({ page, request }) => {
  const id = await aBacktest(request);
  await page.goto(`/r/${id}`);
  await page.getByTestId("do-account").click();
  await expect(page).toHaveURL(new RegExp(`backtest=${id}`));
  await expect(page.getByTestId("account-lead")).toBeVisible();
  await expect(page.getByTestId("account-backtest")).toHaveValue(id);
  await expect(box(page, "starting_balance")).toHaveValue("50000"); // the first labelled example fills the form
  const at = new URL(page.url()).searchParams;
  const said = await rate(request, id, JSON.parse(at.get("rules")!), Number(at.get("size")));
  const r = said.conservative;
  const n = r.passed + r.failed;
  await expect(page.getByTestId("account-counts")).toContainText(`${r.passed} passed, ${r.failed} failed`);
  if (n) await expect(page.getByTestId("account-counts")).toContainText(`${((100 * r.passed) / n).toFixed(2)}%`);
  await expect(page.getByTestId("starts-all")).toContainText(String(said.starts));
  await page.getByTestId("account-limits").locator("summary").click();
  await expect(page.getByTestId("account-limits")).toContainText("Nothing here places an order");
  await page.getByTestId("account-years").locator("summary").click();
  await expect(page.getByTestId("account-by-year").getByRole("table")).toBeVisible();
});

test("a start opens as its own account, day by day, and the address brings it back", async ({ page, request }) => {
  const id = await aBacktest(request);
  await page.goto(link(id, RULES));
  const open = page.getByTestId("open-start");
  await expect(open).toBeVisible();
  const first = await open.getAttribute("data-start");
  await open.getByTestId("open-next").click();
  await expect(open).not.toHaveAttribute("data-start", first!);
  const second = (await open.getAttribute("data-start"))!;
  const one = await (await request.post("/api/account/one", { data: { result_id: id, rules: RULES, size: 1, start_day: second } })).json();
  await expect(open).toContainText(one.ended.balance.toLocaleString("en-US", { maximumFractionDigits: 0 }).slice(0, 4));
  await open.locator("details summary").click();
  await expect(open.getByTestId("open-start-days").locator("tbody tr")).toHaveCount(one.daily.length);
  await expect(page).toHaveURL(new RegExp(`start=${second}`));
  await page.reload();
  await expect(page.getByTestId("open-start")).toHaveAttribute("data-start", second);
  // a day's trades open in the backtest itself
  await page.getByTestId("open-start").locator("details summary").click();
  await page.getByTestId("open-start-days").getByRole("link").first().click();
  await expect(page).toHaveURL(new RegExp(`/r/${id}\\?trade=\\d+`));
});

test("a changed field marks the answer as the one before, and the drawdown kind compared start by start names the first rule", async ({ page, request }) => {
  const id = await aBacktest(request);
  await page.goto(link(id, RULES));
  await expect(page.getByTestId("account-lead")).toBeVisible();
  await box(page, "profit_target").fill("100");
  await expect(page.getByTestId("account-changed")).toContainText("before your change");
  await page.getByTestId("account-rerun").click();
  await expect(page.getByTestId("account-changed")).toHaveCount(0);
  expect(JSON.parse(new URL(page.url()).searchParams.get("rules")!).profit_target).toBe(100);
  const other = { ...RULES, profit_target: 100, drawdown: { kind: "static", amount: 2000 } };
  await page.getByTestId("account-whatif-drawdown").selectOption("static");
  await page.getByTestId("account-whatif-run").click();
  await expect(page.getByTestId("account-whatif-answer")).toContainText("With the change");
  const c = (await (await request.post("/api/account/pass-rate", { data: { result_id: id, rules: { ...RULES, profit_target: 100 }, size: 1, compare_with: { rules: other } } })).json()).comparison;
  await expect(page.getByTestId("account-whatif-answer")).toHaveText(c.answer);
  // another choice takes the answer away: it never stays under a field it does not belong to
  await page.getByTestId("account-whatif-drawdown").selectOption("");
  await expect(page.getByTestId("account-whatif-answer")).toHaveCount(0);
});

// what was worked out below an answer belongs to its strategy, its rules and its size: once stood 14.7% there under rules that give 11.6%
test("nothing worked out for the settings before stays under the new ones, not even while they are being worked out", async ({ page, request }) => {
  const id = await aBacktest(request);
  await page.goto(link(id, RULES));
  await expect(page.getByTestId("open-start")).toBeVisible();
  const work = async () => {
    await page.getByTestId("account-whatif-size").locator("input").or(page.locator("input[data-testid=account-whatif-size]")).first().fill("2");
    await page.getByTestId("account-whatif-run").click();
    await expect(page.getByTestId("account-whatif-answer")).toBeVisible();
    if (!(await page.getByTestId("account-mc-run").isVisible())) await page.getByTestId("account-mc").locator("summary").first().click();
    await page.getByTestId("account-mc-run").click();
    await expect(page.getByTestId("account-mc-result")).toBeVisible();
  };
  await work();
  await box(page, "profit_target").fill("6000");
  await page.getByTestId("account-run").click();
  await expect(page.getByTestId("account-changed")).toHaveCount(0);
  await expect(page.getByTestId("account-whatif-answer")).toHaveCount(0);
  await expect(page.getByTestId("account-mc-result")).toHaveCount(0);
  await work();
  // another size, answered slowly: until it is there, all that is shown is of the size before, the opened account too
  const asked: number[] = [];
  let answer = () => {};
  const held = new Promise<void>((go) => { answer = go; });
  page.on("request", (r) => { if (r.url().endsWith("/api/account/one")) asked.push(r.postDataJSON().size); });
  await page.route("**/api/account/pass-rate", async (route) => { await held; await route.continue(); });
  await page.getByTestId("account-size").fill("3");
  await page.getByTestId("account-run").click();
  await expect(page.getByTestId("account-changed")).toContainText("still those of the settings before");
  await page.waitForTimeout(600);
  expect(asked).toEqual([]);
  answer();
  await expect(page.getByTestId("account-changed")).toHaveCount(0);
  await expect(page.getByTestId("account-whatif-answer")).toHaveCount(0);
  await expect(page.getByTestId("account-mc-result")).toHaveCount(0);
  await expect(page.getByTestId("open-start")).toBeVisible();
  expect(new Set(asked)).toEqual(new Set([3]));
});

test("rules that cannot be read are refused in words", async ({ page, request }) => {
  const id = await aBacktest(request);
  await page.goto(link(id, RULES));
  await expect(page.getByTestId("account-lead")).toBeVisible();
  await box(page, "starting_balance").fill("fifty thousand");
  await page.getByTestId("account-run").click();
  await expect(page.getByTestId("account-error")).toContainText(/starting balance: .*number/i);
  await expect(page.getByTestId("account-error")).toContainText("Correct the fields named here");
  await expect(page.getByTestId("account-lead")).toHaveCount(0);
});

test("a rule set is kept under a name, a taken name is asked about, and deleting asks first", async ({ page }) => {
  await page.goto("/account");
  const save = async (name: string) => { await page.getByTestId("account-save-open").click(); await page.getByLabel("Save these rules as").fill(name); await page.getByTestId("account-save").click(); };
  await save("E2E rules");
  await expect(page.getByText("Saved as “E2E rules”.")).toBeVisible();
  const mine = page.getByTestId("account-ruleset").locator("optgroup[label='Your rule sets'] option");
  await expect(mine).toHaveText(["E2E rules"]);
  await box(page, "profit_target").fill("4321");
  await save("E2E rules");
  await expect(page.getByTestId("account-replace")).toContainText("Nothing was saved");
  await page.getByTestId("account-replace-yes").click();
  await expect(page.getByText("Saved as “E2E rules”.")).toBeVisible();
  await page.reload();
  await page.getByTestId("account-ruleset").selectOption("E2E rules");
  await expect(box(page, "profit_target")).toHaveValue("4321");
  await page.getByTestId("account-delete").click();
  await expect(page.getByTestId("account-delete-ask")).toContainText("cannot be brought back");
  await expect(mine).toHaveCount(1);
  await page.getByTestId("account-delete-yes").click();
  await expect(mine).toHaveCount(0);
});

// a link runs exactly its question, and one whose rules cannot be read runs nothing and says so
test("a link with rules and size fills the form and runs that question", async ({ page, request }) => {
  const id = await aBacktest(request);
  await page.goto(link(id, { ...RULES, drawdown: { ...RULES.drawdown, stops_rising_at: 0 } }, 2));
  await expect(page.getByTestId("account-lead")).toBeVisible();
  await expect(box(page, "starting_balance")).toHaveValue("50000");
  await expect(page.getByTestId("account-size")).toHaveValue("2");
  await expect(page.getByTestId("account-more-rules")).toContainText("stops rising at the starting balance");
  await expect(page.getByTestId("account-changed")).toHaveCount(0);
  await page.goto(`/account?backtest=${id}&rules=%7Bbad&size=1`);
  await expect(page.getByTestId("account-link-problem")).toContainText("nothing was run");
  await expect(page.getByTestId("account-lead")).toHaveCount(0);
});

// with no profit target no start can pass: the answer is how often the account survived, and no pass rate or interval stands anywhere
test("an account with no profit target is answered as survival, with no pass rate anywhere", async ({ page, request }) => {
  const id = await aBacktest(request);
  const rules = { starting_balance: 50000, drawdown: { kind: "trailing_intraday", amount: 2000 } };
  await page.goto(link(id, rules));
  await expect(page.getByTestId("account-lead")).toContainText(/survived/);
  await expect(page.getByTestId("account-counts")).toContainText("no pass rate is given");
  await page.getByTestId("account-limits").locator("summary").click();
  await expect(page.getByTestId("account-outcome")).not.toContainText("%");
  await expect(page.getByTestId("account-interval")).toHaveCount(0);
  await expect(page.getByTestId("starts-passed")).toHaveCount(0);
  await expect(page.getByTestId("account-limits")).toContainText("No interval is given: the rules have no profit target");
  await expect(page.getByTestId("account-limits")).not.toContainText("pass rate promises");
});

// "1,5" once ran size 1 and wrote "1,5" into the address: the address carries only a number that ran
test("a size that is not a number runs nothing and says so", async ({ page, request }) => {
  const id = await aBacktest(request);
  await page.goto(link(id, RULES));
  await expect(page.getByTestId("account-lead")).toBeVisible();
  for (const bad of ["1,5", "", "0", "-2", "two"]) {
    await page.getByTestId("account-size").fill(bad);
    await page.getByTestId("account-run").click();
    await expect(page.getByTestId("account-size-problem")).toContainText("not a number above zero, so nothing was run");
    await expect(page.getByTestId("account-changed")).toBeVisible();
    expect(new URL(page.url()).searchParams.get("size")).toBe("1");
  }
  await page.getByTestId("account-size").fill(" 1.5 ");
  await expect(page.getByTestId("account-size-problem")).toHaveCount(0);
  await page.getByTestId("account-size").press("Enter");
  await expect(page.getByTestId("account-changed")).toHaveCount(0);
  await expect(page.getByTestId("account-contracts")).toContainText("1.5 contract");
  expect(new URL(page.url()).searchParams.get("size")).toBe("1.5");
  await page.goto(link(id, RULES, "1,5"));
  await expect(page.getByTestId("account-size-problem")).toBeVisible();
  await expect(page.getByTestId("account-size")).toHaveValue("1,5");
  await expect(page.getByTestId("account-lead")).toHaveCount(0);
  await expect(page.getByTestId("account-error")).toHaveCount(0);
});

// a saved rule sets file that cannot be read is named, never listed as empty, and never written over
test("an unreadable rule sets file is named, and saving into it is refused with the file left as it was", async ({ page }) => {
  const file = path.join(process.env.E2E_DATA_DIR!, "account", "rule_sets.json");
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const damaged = '{"Mine A": {"rules": {"starting_balance": 50000}}, "Mine B": {"rules": {"starting_balance": 100000}},}\n';
  fs.writeFileSync(file, damaged);
  try {
    await page.goto("/account");
    await expect(page.getByTestId("account-rulesets-unreadable")).toContainText("cannot be read");
    await expect(page.getByTestId("account-rulesets-unreadable")).toContainText("rule_sets.json");
    await page.getByTestId("account-save-open").click();
    await page.getByLabel("Save these rules as").fill("E2E new");
    await page.getByTestId("account-save").click();
    await expect(page.getByTestId("account-save-error")).toContainText("Nothing was saved");
    expect(fs.readFileSync(file, "utf8")).toBe(damaged);
  } finally {
    fs.rmSync(file, { force: true });
  }
});

test("rules changed from an example say they started from it; back to its values, the example's source returns", async ({ page }) => {
  await page.goto("/account");
  const set = page.getByTestId("account-ruleset");
  const example = (await set.locator("optgroup[label^='Examples'] option").first().textContent()) || "";
  await set.selectOption({ label: example });
  await page.getByTestId("account-more-rules").click();
  const src = box(page, "source"), target = box(page, "profit_target");
  const own = await src.inputValue(), was = await target.inputValue();
  await target.fill(String(Number(was || "0") + 500));
  await expect(src).toHaveValue(`started from the example “${example}”, then changed`);
  await expect(page.getByTestId("account-changed-from-example")).toBeVisible();
  await target.fill(was);
  await expect(src).toHaveValue(own);
  await expect(page.getByTestId("account-changed-from-example")).toHaveCount(0);
});

test("without a backtest the newest ones are offered; a link to something that has no trades says why", async ({ page, request }) => {
  await page.goto("/account");
  await page.getByTestId("account-choose").getByRole("link").first().click();
  await expect(page.getByTestId("account-lead")).toBeVisible();
  const studies = (await (await request.get("/api/lib/entries?kind=study&limit=20")).json()).entries as { ref: string; status: string | null }[];
  const study = studies.find((e) => e.ref.startsWith("result:") && e.status !== "withheld");
  if (study) {
    await page.goto(`/account?backtest=${study.ref.slice(7)}`);
    await expect(page.getByTestId("account-unknown-backtest")).toContainText("has no trades to follow");
    await expect(page.getByTestId("account-lead")).toHaveCount(0);
  }
  await page.goto("/account?backtest=000000000000");
  await expect(page.getByTestId("account-unknown-backtest")).toContainText("There is no saved backtest called “000000000000”");
  await expect(page.getByTestId("account-choose")).toBeVisible();
});

/* V13 /account: a stored backtest under account rules. The e2e server's data are the SYNTHETIC fixture store of
   backend/tests/e2e_seed.py (symbol XYZ, hand-written prices), so the figures are not market results: the test checks that the
   page answers in a sentence, shows its limits, refuses bad rules in words, and saves rule sets under the user's names. */
import { expect, test } from "@playwright/test";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const backend = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../backend");
const venv = path.join(backend, ".venv/bin/python");
const python = process.env.STRATA_PYTHON || (fs.existsSync(venv) ? venv : "python");

// the stored backtests are the ones zz_v12 seeds (e2e_seed --v12); seed them here when this file runs on its own
test.beforeAll(async ({ request }) => {
  test.setTimeout(300_000);
  const r = await request.get("/api/lib/entries?kind=backtest&limit=50");
  if (!((await r.json()).entries as { ref: string }[]).some((e) => e.ref.startsWith("result:"))) {
    execFileSync(python, ["-m", "tests.e2e_seed", "--v12", process.env.E2E_DATA_DIR!], { cwd: backend, stdio: "pipe", timeout: 280_000 });
  }
});

async function aBacktest(request: import("@playwright/test").APIRequestContext): Promise<string> {
  const r = await request.get("/api/lib/entries?kind=backtest&limit=50");
  const entries = (await r.json()).entries as { ref: string; status: string | null }[];
  const e = entries.find((x) => x.ref.startsWith("result:") && x.status !== "withheld");
  expect(e, "the e2e seed stores confirmed backtests").toBeTruthy();
  return e!.ref.slice(7);
}

test("the account page answers first, with what limits the answer", async ({ page, request }) => {
  const id = await aBacktest(request);
  await page.goto(`/account?result=${id}`);
  await expect(page.getByRole("heading", { level: 1, name: /survived my account's rules/ })).toBeVisible();
  await expect(page.getByTestId("account-backtest")).toHaveValue(id);
  await expect(page.getByLabel("Starting balance ($)")).toHaveValue("50000"); // the first labelled example fills the form
  await page.getByTestId("account-run").click();
  await expect(page.getByTestId("account-lead")).toContainText(/Started on each of the \d+ trading days/);
  await expect(page.getByRole("heading", { name: "What limits this answer?" })).toBeVisible();
  await expect(page.getByTestId("account-limits")).toContainText("Nothing on this page places or routes an order");
  await expect(page.getByTestId("account-by-year").getByRole("table")).toBeVisible();
});

test("rules the simulator cannot read are refused in words", async ({ page, request }) => {
  const id = await aBacktest(request);
  await page.goto(`/account?result=${id}`);
  await page.getByLabel("Starting balance ($)").fill("fifty thousand");
  await page.getByTestId("account-run").click();
  await expect(page.getByTestId("account-error")).toContainText(/starting balance: .*number/i);
  // w4-account: the page now says "Correct the fields named here" (it said "Correct the rules above", though the fields named
  // are not all above the message)
  await expect(page.getByTestId("account-error")).toContainText("Correct the fields named here");
  await expect(page.getByTestId("account-lead")).toHaveCount(0);
});

test("a rule set is saved under the user's own name and deleted again", async ({ page }) => {
  await page.goto("/account");
  await page.getByLabel("Save these rules as").fill("E2E rules");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  // w4-account: the saved note now says where to find the rule set again (it said "Saved as ... in the data folder.")
  await expect(page.getByText("Saved as “E2E rules”. Next time, pick it under “Start from”.")).toBeVisible();
  await expect(page.getByTestId("account-ruleset").locator("optgroup[label='Your rule sets'] option")).toHaveText(["E2E rules"]);
  await page.getByRole("button", { name: "Delete “E2E rules”" }).click();
  await expect(page.getByTestId("account-ruleset").locator("optgroup[label='Your rule sets']")).toHaveCount(0);
});

// w5-account (address parameters ?backtest=&rules=&size=): a link runs exactly its question, a link whose rules cannot be read
// runs nothing and says so, and a run from the form writes its question into the address
test("a link with rules and size fills the form and runs that question; a run puts its question in the address", async ({ page, request }) => {
  const id = await aBacktest(request);
  const rules = { starting_balance: 50000, profit_target: 3000, drawdown: { kind: "trailing_end_of_day", amount: 2000, stops_rising_at: 0 } };
  await page.goto(`/account?backtest=${id}&rules=${encodeURIComponent(JSON.stringify(rules))}&size=2`);
  await expect(page.getByTestId("account-linked")).toContainText("Opened from a link");
  await expect(page.getByTestId("account-lead")).toContainText(/Started on each of the \d+ trading days/);
  await expect(page.getByLabel("Starting balance ($)")).toHaveValue("50000");
  await expect(page.locator("#acc-size")).toHaveValue("2");
  await page.goto(`/account?backtest=${id}&rules=%7Bbad&size=1`);
  await expect(page.getByTestId("account-link-problem")).toContainText("nothing was run");
  await expect(page.getByTestId("account-lead")).toHaveCount(0);
  await page.goto(`/account?backtest=${id}`);
  await page.getByTestId("account-run").click();
  await expect(page.getByTestId("account-lead")).toBeVisible();
  expect(new URL(page.url()).searchParams.get("rules")).toContain("starting_balance");
});

// fix7 account2 (held-out users r2 A4): with no profit target no start can pass. The page led with "passed 0 times ... 0.0%", an interval of
// "0.0% to 85.3%", "if every one had passed, 65.2%" and an empty "How long did passing take?". The server now says `answer_kind: "survival"`
// and the page leads with its survival sentence and shows none of those; with a target the pass-rate answer is unchanged.
test("an account with no profit target is answered as survival, with no pass rate anywhere on the page", async ({ page, request }) => {
  const id = await aBacktest(request);
  const rules = { starting_balance: 50000, drawdown: { kind: "trailing_intraday", amount: 2000 } };
  await page.goto(`/account?backtest=${id}&rules=${encodeURIComponent(JSON.stringify(rules))}&size=1`);
  await expect(page.getByTestId("account-lead")).toContainText(/survived to the end of the data \d+ times and failed \d+ times/);
  await expect(page.getByTestId("account-lead")).toContainText("no pass rate is given");
  await expect(page.getByTestId("account-outcome")).not.toContainText("%");
  await expect(page.getByTestId("account-interval")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "How long did passing take?" })).toHaveCount(0);
  await expect(page.getByTestId("account-limits")).toContainText("No interval is given: the rules have no profit target");
  await expect(page.getByTestId("account-drawdown-basis")).toContainText("closed trades at the end of each day");
  // V13 final walk (w9shell): rules without a target have no pass rate, so the footer does not speak of one
  await expect(page.getByTestId("account-limits")).not.toContainText("pass rate promises");
  const withTarget = { ...rules, profit_target: 3000 };
  await page.goto(`/account?backtest=${id}&rules=${encodeURIComponent(JSON.stringify(withTarget))}&size=1`);
  await expect(page.getByTestId("account-lead")).toContainText(/Started on each of the \d+ trading days/);
  await expect(page.getByRole("heading", { name: "How long did passing take?" })).toBeVisible();
});

// w7-account (review 2 S2-2): a Size that is not a number above zero runs nothing and says so beside the box. "1,5" once ran size 1
// (a fallback), answered a question nobody asked and wrote "1,5" into the address; the address now carries only the number that ran.
test("a size that is not a number runs nothing and says so; the address carries the size that ran", async ({ page, request }) => {
  const id = await aBacktest(request);
  await page.goto(`/account?backtest=${id}`);
  await expect(page.getByLabel("Starting balance ($)")).toHaveValue("50000");
  for (const bad of ["1,5", "", "0", "-2", "two"]) {
    await page.locator("#acc-size").fill(bad);
    await page.getByTestId("account-run").click();
    await expect(page.getByTestId("account-size-problem")).toContainText("not a number above zero, so nothing was run");
    await expect(page.getByTestId("account-lead")).toHaveCount(0);
    expect(new URL(page.url()).searchParams.get("size")).toBeNull();
  }
  await page.locator("#acc-size").fill(" 1.5 ");
  await expect(page.getByTestId("account-size-problem")).toHaveCount(0);
  await page.getByTestId("account-run").click();
  await expect(page.getByTestId("account-lead")).toBeVisible();
  await expect(page.getByTestId("account-contracts")).toContainText("the size 1.5 multiplies that");
  expect(new URL(page.url()).searchParams.get("size")).toBe("1.5");
  // a link whose size is not a number fills the form and runs nothing (it once ran nothing only because the server refused NaN)
  await page.goto(`/account?backtest=${id}&rules=${encodeURIComponent(JSON.stringify({ starting_balance: 50000, drawdown: { kind: "static", amount: 2000 } }))}&size=1%2C5`);
  await expect(page.getByTestId("account-size-problem")).toBeVisible();
  await expect(page.locator("#acc-size")).toHaveValue("1,5");
  await expect(page.getByTestId("account-lead")).toHaveCount(0);
  await expect(page.getByTestId("account-error")).toHaveCount(0);
});

// w7-account (review 2 S2-1): a saved rule sets file that cannot be read is named, never listed as empty, and never written over
test("an unreadable rule sets file is named, and saving into it is refused with the file left as it was", async ({ page }) => {
  const file = path.join(process.env.E2E_DATA_DIR!, "account", "rule_sets.json");
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const damaged = '{"Mine A": {"rules": {"starting_balance": 50000}}, "Mine B": {"rules": {"starting_balance": 100000}},}\n';
  fs.writeFileSync(file, damaged);
  try {
    await page.goto("/account");
    await expect(page.getByTestId("account-rulesets-unreadable")).toContainText("cannot be read");
    await expect(page.getByTestId("account-rulesets-unreadable")).toContainText("rule_sets.json");
    await page.getByLabel("Save these rules as").fill("E2E new");
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByTestId("account-save-error")).toContainText("Nothing was saved");
    expect(fs.readFileSync(file, "utf8")).toBe(damaged);
  } finally {
    fs.rmSync(file, { force: true });
  }
});

// V13 final walk (w9shell): after a rule was edited, the form and the answer's readback still named the example as the rules' source
test("rules changed from an example say they started from it and were changed; back to its values, the example's source returns", async ({ page }) => {
  await page.goto("/account");
  const set = page.getByTestId("account-ruleset");
  const example = (await set.locator("optgroup[label^='Examples'] option").first().textContent()) || "";
  await set.selectOption({ label: example });
  const src = page.getByLabel("Source (for your record)");
  const own = await src.inputValue();
  const target = page.getByLabel(/profit target/i).first();
  const was = await target.inputValue();
  await target.fill(String(Number(was || "0") + 500));
  await expect(src).toHaveValue(`started from the example “${example}”, then changed`);
  await expect(page.getByTestId("account-changed-from-example")).toBeVisible();
  await target.fill(was);
  await expect(src).toHaveValue(own);
  await expect(page.getByTestId("account-changed-from-example")).toHaveCount(0);
});

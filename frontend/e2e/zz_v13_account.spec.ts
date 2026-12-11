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

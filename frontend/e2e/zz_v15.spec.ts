/* V15. The smallest step of an option's price: a result whose slippage comes to less than a cent says what the same trades make with a cent on each fill,
   and where that is written as the caution says, that very amount comes out of the real engine. XYZ is made up (e2e/seeded.ts): a call bought at $0.96
   every day and sold at $0.51, on one day at $6.51. And a known answer that moved with a correction, which this file gives in the server's place. */
import { expect, test, type Page } from "@playwright/test";
import { seeded, type Seeded } from "./seeded";

let id: Seeded;
test.beforeAll(async ({ request }) => { test.setTimeout(300_000); id = await seeded(request); });

/** "Change and run again" of a result: `fill` changes its boxes, `said` is what the page then calls changed. Gives the new result's id. */
async function runAgain(page: Page, of: string, said: string, fill: (box: (path: string) => ReturnType<Page["locator"]>) => Promise<void>): Promise<string> {
  await page.goto(`/r/${of}?do=change`);
  await expect(page.getByTestId("run-again-changes")).toContainText("Nothing is changed yet.");
  await fill((path) => page.locator(`[data-path="${path}"] input`));
  await expect(page.getByTestId("run-again-changes")).toHaveText(said);
  await page.getByTestId("run-again-run").click();
  await page.waitForURL((u) => /^\/r\/[0-9a-f]{12}$/.test(u.pathname) && !u.pathname.endsWith(of), { timeout: 90_000 });
  return new URL(page.url()).pathname.slice(3);
}

test("a cent on every fill: what the caution says it comes to is what comes out, and the pages say at which costs", async ({ page }) => {
  test.setTimeout(180_000);
  // seven days of its own. 1% of $0.96 and of $0.51 is less than a cent, 1% of $6.51 is not: 13 of the 14 fills
  const thin = await runAgain(page, id.call, "Changed: Dates every stored day → 26 Mar 2024 to 4 Apr 2024; Slippage 0% → 1% of each price. Everything else stays as it was.", async (box) => {
    await expect(page.getByTestId("run-again-from")).toHaveValue("2024-03-25");      // the stored days have arrived
    await page.getByTestId("run-again-from").fill("2024-03-26");
    await page.getByTestId("run-again-to").fill("2024-04-04");
    await box("costs.slippage_percent").fill("1");
  });
  const lead = page.getByTestId("result-lead"), careful = page.getByTestId("bt-findings-fold");
  await expect(lead).toHaveText("It made $268.71 after costs on 7 trades.");
  await careful.locator("summary").click();
  await expect(careful).toContainText("On 13 of the 14 option fills the plan's slippage of 1% comes to less than one cent a share");
  await expect(careful).toContainText("With at least one cent on every fill the same trades make $265.49 instead of $268.71.");
  await expect(careful).toContainText('write 0.01 under "Least slippage" in "Change and run again".');

  const cent = await runAgain(page, thin, "Changed: Least slippage none → $0.01 a share. Everything else stays as it was.", (box) => box("costs.slippage_at_least").fill("0.01"));
  await expect(lead).toHaveText("It made $265.49 after costs on 7 trades.");
  await expect(page.getByTestId("what-if")).toContainText("1% slippage, at least $0.01 a share");
  await careful.locator("summary").click();
  await expect(careful).toContainText("How many trades");
  await expect(careful).not.toContainText("less than one cent");
  const costs = async (rid: string) => (await (await page.request.get(`/api/lib/results/${rid}`)).json()).plan.costs;
  expect(await costs(cent)).toEqual({ ...(await costs(thin)), slippage_at_least: 0.01 });

  await page.goto(`/compare?ids=${thin},${cent}`);
  await expect(page.getByTestId("compare-second")).toContainText("A and B make the same trades at different costs. B pays");
  await expect(page.getByTestId("costs-note")).toContainText("B keeps its least slippage of $0.01 a share");
});

test("a known answer that moved with a correction keeps the earlier one, with the reason", async ({ page }) => {
  const row = { id: "k1", group: "odds", question: "From 10:00, does XYZ gain 1% before it loses 0.5%?", should: "up first 2, down first 5", is: "up first 2, down first 5", state: "same", lacks: null, failed: null, result: null };
  const moved = { ...row, id: "k2", was: "up first 2, down first 6", moved: "One day is left out: it cannot be told which of the two prices came first." };
  await page.route("**/api/checkup", (r) => r.fulfill({ json: { running: null, older: { rows: [], saved: 0, can_change: 0, open: 0, seconds: 0 },
    known: { recorded: "2026-12-11", rows: [row, moved], same: 2, differs: 0, withheld: 0, open: 0, lacking: 0 } } }));
  await page.goto("/check");
  await expect(page.getByTestId("check-known")).toContainText("1 of the answers moved with a correction of the calculation since");
  const earlier = page.getByTestId("known-moved");
  await expect(earlier).toHaveCount(1);
  await expect(page.locator('[data-id="k2"]').getByTestId("known-moved").locator("summary")).toHaveText("Until version 15: up first 2, down first 6");
  await earlier.locator("summary").click();
  await expect(earlier).toHaveAttribute("open", "");
  await expect(earlier).toContainText("One day is left out: it cannot be told which of the two prices came first.");
});

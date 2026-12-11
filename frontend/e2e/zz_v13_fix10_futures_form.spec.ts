/* fix10: the Futures page can start a futures study itself ("Run a study now": ready plans whose numbers are fields, checked and
   run through /api/plan/check and /api/plan/run). The e2e server's data folder (backend/tests/e2e_seed.py) holds no futures bars, so
   here the block must be on the page, say why nothing can be run, keep every field and button off and ask the engine nothing.
   Running a plan on stored bars is proven against a sandbox server with the collected sample (fixes/w10-futures-form.md). */
import { expect, test } from "@playwright/test";

test("with no futures bars stored the run-a-study block is shown switched off with its reason and sends no plan", async ({ page, request }) => {
  expect((await (await request.get("/api/futures/overview")).json()).loaded).toBe(false);
  const plans: string[] = [];
  page.on("request", (r) => { if (r.url().includes("/api/plan/")) plans.push(r.url()); });
  await page.goto("/futures");
  const block = page.getByTestId("futures-run-section");
  await expect(block.getByRole("heading", { name: "Run a study now" })).toBeVisible();
  await expect(block).toContainText("a simulation on recorded history");
  await expect(block).toContainText("no ETF is used for a future");
  await expect(block).not.toContainText(/real[- ]time/i);
  await expect(page.getByTestId("futures-run-off")).toContainText("Nothing can be run yet: no intraday futures bars are stored");
  // the e2e store holds no sample either, so the reason points at the import form, not at a sample that is not there
  await expect(page.getByTestId("futures-run-off")).toContainText("Import your own bars below");
  const plansShown = block.getByTestId("futures-run-plan");
  await expect(plansShown).toHaveCount(3);
  await expect(plansShown.first()).toContainText("go up one distance before it went down another");
  for (const b of await block.getByTestId("futures-run-go").all()) await expect(b).toBeDisabled();
  for (const f of await block.getByTestId("futures-run-field").locator("input, select").all()) await expect(f).toBeDisabled();
  // the first plan's numbers are the page's own example: NQ, 40 points up before 20 down, from 09:30 New York
  const first = plansShown.first();
  await expect(first.getByTestId("futures-run-symbol")).toHaveValue("NQ");
  await expect(first.locator('[data-path="measure.target"] input')).toHaveValue("40");
  await expect(first.locator('[data-path="measure.stop"] input')).toHaveValue("20");
  await expect(first.locator('[data-path="measure.entries.at"] input')).toHaveValue("09:30");
  await page.waitForTimeout(800);   // longer than the pause before a check: none may be sent while it is off
  expect(plans).toEqual([]);
  // the assistant's questions are unchanged: with no bars they are not offered
  await expect(page.getByTestId("futures-examples")).toHaveCount(0);
});

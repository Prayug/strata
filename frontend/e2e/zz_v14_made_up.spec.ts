/** A library with an invented market says so on every page, in the wide and the narrow window, and one without the mark does not. */
import { expect, test } from "@playwright/test";
import { rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { DIR } from "./seeded";

const MARK = join(DIR, "MADE-UP MARKET.txt");
test.afterEach(() => rmSync(MARK, { force: true }));

test("a made-up market is named on every page as long as its mark is there", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("home")).toBeVisible();
  await expect(page.getByTestId("made-up")).toHaveCount(0);
  writeFileSync(MARK, "invented");
  for (const at of ["/", "/library", "/futures", "/practice", "/account", "/data", "/chain"]) {
    await page.goto(at);
    await expect(page.getByTestId("made-up")).toHaveText("A made-up market, for trying Strata out. Nothing here says anything about a real one.");
  }
  await expect(page.getByText("Made-up market", { exact: true })).toBeVisible();   // in the sidebar, which stays when the page is scrolled
  await page.setViewportSize({ width: 760, height: 800 });
  await expect(page.getByTestId("made-up")).toBeVisible();
  rmSync(MARK);
  await page.goto("/library");
  await expect(page.getByTestId("library")).toBeVisible();
  await expect(page.getByTestId("made-up")).toHaveCount(0);
});

/* V13 /futures. The e2e server's data folder (backend/tests/e2e_seed.py) holds no futures bars and no sample, so the page must say
   that in its first sentence, still list the contracts and sessions, and refuse a file it cannot read in words. Needs the futures
   router in strata/api/app.py. */
import { expect, test } from "@playwright/test";

test("with no futures bars the page says so first and still lists the contracts and sessions", async ({ page }) => {
  await page.goto("/futures");
  await expect(page.getByTestId("futures-lead")).toContainText("No futures bars are stored yet");
  await expect(page.getByRole("heading", { name: "Which contracts can I ask about?" })).toBeVisible();
  const table = page.getByTestId("futures-instruments-table").getByRole("table");
  await expect(table).toContainText("MNQ");
  await expect(table).toContainText("NQ bars, scaled");
  await expect(page.getByTestId("futures-clock")).toContainText("London session");
  await expect(page.getByTestId("futures-cannot")).toContainText("cannot support multi-year intraday history");
});

test("a file without a close column is refused in words and nothing is stored", async ({ page }) => {
  await page.goto("/futures");
  await page.getByTestId("futures-import-file").setInputFiles({ name: "bars.csv", mimeType: "text/csv",
    buffer: Buffer.from("Timestamp,Open,High,Low\n2026-12-01 08:30,1,2,0.5\n2026-12-01 08:31,1,2,0.5\n") });
  // w4-futures: a file of one contract month must now name that month (the form's default is one contract month, and a
  // file without it is refused for that before its columns are read), so the month is given and the refusal is the close column's
  await page.getByTestId("futures-import").getByPlaceholder("type it, for example NQZ2026").fill("NQZ2026");
  await page.getByTestId("futures-import-preview").click();
  await expect(page.getByTestId("futures-import-problem")).toContainText("close");
  await expect(page.getByTestId("futures-import-problem")).toContainText("Nothing was stored");
});

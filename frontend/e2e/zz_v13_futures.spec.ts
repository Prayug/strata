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

// w7-futures (S2-3): a second file of a contract month that is already stored merged into it without a word. The preview now says
// how many stored bars it would replace and the button stays off until the user ticks that they may be replaced.
test("a second file of a stored contract month says what it would replace and stores only after the user agrees", async ({ page }) => {
  const csv = (start: number, n: number) => "Timestamp,Open,High,Low,Close,Volume\n" + Array.from({ length: n }, (_, i) => {
    const m = start + i, px = 21000 + (i % 7);
    return `2026-12-01 ${String(8 + Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")},${px},${px + 1},${px - 1},${px},10`;
  }).join("\n") + "\n";
  const read = async (name: string, body: string) => {
    await page.getByTestId("futures-import-file").setInputFiles({ name, mimeType: "text/csv", buffer: Buffer.from(body) });
    await page.getByTestId("futures-import").getByPlaceholder("type it, for example NQZ2026").fill("NQH2027");
    await page.getByTestId("futures-import-preview").click();
    await expect(page.getByTestId("futures-import-report")).toBeVisible();
  };
  await page.goto("/futures");
  await read("first.csv", csv(30, 60));   // 08:30 to 09:29 Chicago, SYNTHETIC
  await expect(page.getByTestId("futures-import-existing")).toHaveCount(0);
  await page.getByTestId("futures-import-commit").click();
  await expect(page.getByTestId("futures-import-done")).toContainText("Stored 60 bars of NQH2027");
  await read("second.csv", csv(60, 60));  // 09:00 to 09:59: 30 of its times are stored already
  await expect(page.getByTestId("futures-import-existing")).toContainText("NQH2027 (1m) is already stored from an earlier import: 60 bars");
  await expect(page.getByTestId("futures-import-existing")).toContainText("30 stored bars would be replaced by this file's bars at the same times, and 30 would be added");
  await expect(page.getByTestId("futures-import-commit")).toBeDisabled();
  await page.getByTestId("futures-import-replace").check();
  await page.getByTestId("futures-import-commit").click();
  await expect(page.getByTestId("futures-import-done")).toContainText("30 stored bars were replaced by the file's and 30 added; the series now holds 90 bars (it held 60)");
});

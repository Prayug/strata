/* The Data page: one table of what is stored and what it can answer, and every rarer tool behind a line. The server of these tests is
   offline: nothing here may ask another computer for anything. */
import { expect, test } from "@playwright/test";

test("the first view says what is stored, a symbol opens what it can answer, and the choice stays in the address", async ({ page }) => {
  await page.goto("/data");
  await expect(page.getByRole("heading", { name: "Data", level: 1 })).toBeVisible();
  const table = page.getByTestId("stored-table");
  const cover = await (await page.request.get("/api/data/coverage")).json();
  for (const r of cover.filter((x: any) => !x.synthetic)) await expect(table.getByTestId(`readiness-${r.symbol}`)).toBeVisible();
  await table.getByTestId("readiness-LNG").click();
  await expect(page).toHaveURL(/symbol=LNG/);
  await expect(page.getByRole("heading", { name: "What the prices of LNG can answer today" })).toBeVisible();
  const lng = cover.find((x: any) => x.symbol === "LNG");
  await expect(page.getByTestId("capability-table").locator('[data-capability="daily"]')).toContainText(lng.daily.sessions.toLocaleString("en-US"));
  await expect(page.getByTestId("capability-table").locator('[data-capability="intraday"]')).toHaveAttribute("data-ready", "no");
  await page.reload();
  await expect(page.getByRole("heading", { name: "What the prices of LNG can answer today" })).toBeVisible();
  await expect(table.getByTestId("readiness-LNG")).toHaveAttribute("aria-pressed", "true");
});

test("every address of the earlier page still leads to its part", async ({ page }) => {
  for (const [tab, part, testid] of [["readiness", "On this Mac", "readiness-page"], ["coverage", "On this Mac", "readiness-page"], ["free", "Get more", "free-download"], ["collector", "Collector", "collector"],
    ["sources", "Details", "marketplace"], ["bulk", "Import", "bulk-import"], ["datasets", "Details", "details-datasets"], ["chain", "Details", "details-chain"], ["sandbox", "Details", "details-sandbox"], ["providers", "Get more", "more-providers"]]) {
    await page.goto(`/data?tab=${tab}`);
    await expect(page.getByRole("tab", { name: part, exact: true }), tab).toHaveAttribute("aria-selected", "true");
    await expect(page.getByTestId(testid), tab).toBeVisible();
  }
});

test("the parts are reached with the arrow keys, and a collector that was never on has missed nothing", async ({ page }) => {
  await page.goto("/data");
  await page.getByRole("tab", { name: "On this Mac" }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab", { name: "Get more" })).toBeFocused();
  await expect(page).toHaveURL(/tab=more/);
  await page.keyboard.press("ArrowRight");
  const col = page.getByTestId("collector");
  await expect(col).toContainText("It only reads market data: it cannot place, change or read orders.");
  await expect(col.getByTestId("collector-days")).toContainText("The collector has never been on.");
  await expect(col.locator('[data-state="missed"]')).toHaveCount(0);
  await expect(col.getByTestId("collector-run")).toBeDisabled();      // offline: the reason stands beside it
  await expect(col).toContainText("Strata was started in offline mode");
});

test("offline, no button that would fetch can be pressed, and none of them asked anything", async ({ page }) => {
  const sent: string[] = [];
  page.on("request", (r) => { if (r.method() === "POST" || /providers\?check=true|verify|collector\/health/.test(r.url())) sent.push(`${r.method()} ${new URL(r.url()).pathname}`); });
  await page.goto("/data?tab=free");
  await expect(page.getByTestId("free-download")).toBeDisabled();
  await expect(page.getByRole("button", { name: "Compare SPY with a second source" })).toBeDisabled();
  await page.goto("/data?tab=each");
  await page.getByRole("row", { name: /Cboe/ }).getByRole("button", { name: "Choose" }).click();
  const one = page.getByTestId("one-source");
  await expect(one.getByRole("button", { name: "Download" })).toBeDisabled();
  await expect(one.getByRole("button", { name: "How large is it?" })).toBeDisabled();
  await expect(one).toContainText("Strata was started in offline mode: nothing is fetched until it is started without it.");
  await expect(page.getByTestId("more-each")).not.toContainText("not set up here");   // offline is not "not set up"
  expect(sent).toEqual([]);
});

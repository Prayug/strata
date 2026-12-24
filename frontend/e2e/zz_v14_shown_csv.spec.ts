/* A filtered list gives its rows as a file: just those the page shows, in all four lists (trades and days, of shares and options and of futures). */
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { seeded } from "./seeded";

test.describe.configure({ mode: "serial" });

const lines = (csv: string) => csv.trim().split(/\r?\n/).slice(1);

/** The rows of the file behind "These 5 as CSV", and how many of them the page counts. */
async function shown(page: Page, request: APIRequestContext, count: string) {
  const link = page.getByTestId("shown-csv");
  await expect(link).toHaveText(/^(This one|These [\d,]+) as CSV$/);
  const r = await request.get((await link.getAttribute("href"))!);
  expect(r.status()).toBe(200);
  const [n, all] = (await page.getByTestId(count).innerText()).match(/[\d,]+/g)!.map((x) => Number(x.replace(/,/g, "")));
  const rows = lines(await r.text());
  expect(rows).toHaveLength(n);
  expect(r.headers()["content-disposition"]).toContain(`-${n}-of-${all}.csv`);
  return { rows, n, all };
}

test("the trades that are shown are the trades in the file", async ({ page, request }) => {
  const { call } = await seeded(request);
  await page.goto(`/r/${call}`);
  await expect(page.getByTestId("trades-count")).toHaveText("");
  await expect(page.getByTestId("shown-csv")).toHaveCount(0);               // every trade is shown: the file of all of them is the one above
  await page.getByTestId("trades-loss").click();
  const lost = await shown(page, request, "trades-count");
  expect(lost.n).toBeLessThan(lost.all);
  await page.getByTestId("trades-win").click();
  const won = await shown(page, request, "trades-count");
  expect(won.rows.filter((r) => lost.rows.includes(r))).toEqual([]);
});

test("the days that are shown are the days in the file", async ({ page, request }) => {
  const { study } = await seeded(request);
  await page.goto(`/r/${study}?show=hit`);
  const yes = await shown(page, request, "sessions-count");
  await page.goto(`/r/${study}?show=miss`);
  const no = await shown(page, request, "sessions-count");
  expect(yes.n + no.n).toBeLessThanOrEqual(yes.all);
  expect(yes.rows.every((r) => /\byes\b/.test(r)) && no.rows.every((r) => /\bno\b/.test(r))).toBe(true);
});

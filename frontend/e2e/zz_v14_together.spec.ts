/* Two questions of "how often" held against each other on the days both counted: chosen from an answer, read on one page, opened day by day. */
import { expect, test } from "@playwright/test";
import { seeded } from "./seeded";

test.describe.configure({ mode: "serial" });

/** closes above the day before: the first stored day has none before it, and another outcome than a close above the open */
const HIGHER = { kind: "study", symbol: "XYZ", measure: { type: "frequency", outcome: { type: "compare", left: "close", op: ">", right: "prev_close" } } };
let up = "", higher = "", some = "";

test.beforeAll(async ({ request }) => {
  up = (await seeded(request)).study;                                      // close above the open: 4 of 10 days
  const r = await request.post("/api/plan/run", { data: { plan: HIGHER, question: "How often does XYZ close above the day before?" } });
  expect(r.ok()).toBeTruthy();
  higher = (await r.json()).result_id ?? (await r.json()).id;
  expect(higher).toMatch(/^[0-9a-f]{12}$/);
  // the first question again with a condition added: only the days that opened above the day before
  const plan = (await (await request.get(`/api/lib/results/${up}`)).json()).plan;
  const f = await request.post("/api/plan/run", { data: { plan: { ...plan, where: [{ type: "compare", left: "open", op: ">", right: "prev_close" }] }, question: "The same after a higher open" } });
  expect(f.ok()).toBeTruthy();
  some = (await f.json()).result_id;
});

test("from one answer to the comparison, with the counts of only the days both counted", async ({ page, request }) => {
  const days = async (id: string) => { const m = (await (await request.get(`/api/lib/results/${id}/sessions?measure=0&outcome=all&limit=100`)).json()).rows; return new Map<string, string>(m.filter((x: any) => /^(hit|miss)$/.test(x.outcome)).map((x: any) => [x.date, x.outcome])); };
  const a = await days(up), b = await days(higher), both = [...a.keys()].filter((d) => b.has(d));
  expect(a.size).toBe(10);
  expect(b.size).toBeGreaterThan(1);
  expect(b.size).toBeLessThan(10);
  expect(both.length).toBe(b.size);
  const right = (m: Map<string, string>) => both.filter((d) => m.get(d) === "hit").length, only = both.filter((d) => a.get(d) === "hit" && b.get(d) === "miss").length;
  expect(only).toBeGreaterThan(0);

  await page.goto(`/r/${up}`);
  await page.getByTestId("do-compare").click();
  await page.getByRole("checkbox", { name: /closes above the day before/ }).check();
  await page.getByTestId("compare-go").click();
  await expect(page).toHaveURL(new RegExp(`/compare\\?ids=${up},${higher}`));
  await expect(page.getByTestId("compare-lead")).toHaveText(new RegExp(`^On the ${both.length} days both counted, .*${right(a)} .*${right(b)} `));
  await expect(page.getByTestId("odds-common")).toContainText(`${right(a)} of ${both.length}`);
  await expect(page.getByTestId("odds-own")).toContainText("4 of 10");
  await page.getByTestId("both-all").click();
  await expect(page.getByTestId("both-row")).toHaveCount(both.length);
  await expect(page.getByTestId("both-first")).toContainText(String(only));
});

test("a question beside itself with a condition added is told by the days the condition left out", async ({ page, request }) => {
  const hits = async (id: string) => { const m = (await (await request.get(`/api/lib/results/${id}/sessions?measure=0&outcome=all&limit=100`)).json()).rows; return [m.filter((x: any) => x.outcome === "hit").length, m.filter((x: any) => /^(hit|miss)$/.test(x.outcome)).length]; };
  const [a, n] = await hits(up), [b, m] = await hits(some);
  expect(m).toBeLessThan(n);
  await page.goto(`/compare?ids=${up},${some}`);
  await expect(page.getByTestId("compare-lead")).toHaveText(new RegExp(`^It happened on ${b} of the ${m} days B counted \\(.*\\) and on ${a} of the ${n} A counted `));
  await expect(page.getByTestId("compare-why")).toContainText(`On the ${n - m} days it left out, it happened on ${a - b} `);
  await expect(page.getByTestId("odds-left-out")).toContainText(`${a - b} of ${n - m}`);
  await expect(page.getByTestId("both-first")).toHaveCount(0);              // no day parts, so there is nothing to choose
});

test("a day opens beside its prices, and the page comes back as it was left", async ({ page }) => {
  await page.goto(`/compare?ids=${up},${higher}&show=all`);
  const third = page.getByTestId("both-row").nth(2), day = await third.innerText();
  await third.click();
  await expect(page.getByTestId("open-day")).toContainText(day.split("\n")[0]);
  await expect(page.getByTestId("both-side")).toHaveCount(2);
  const at = page.url();
  await page.reload();
  await expect(page.getByTestId("open-day")).toContainText(day.split("\n")[0]);
  await page.getByTestId("both-side").first().getByRole("link").click();
  await expect(page).toHaveURL(new RegExp(`/r/${up}\\?day=`));
  await page.goBack();
  await expect(page).toHaveURL(at);
});

test("a study beside a backtest is refused in a sentence, with a way on", async ({ page, request }) => {
  const { call } = await seeded(request);
  await page.goto(`/compare?ids=${up},${call}`);
  await expect(page.getByText("A backtest and a study cannot be held against each other")).toBeVisible();
});

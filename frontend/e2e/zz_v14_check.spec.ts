/* "Check the numbers": an answer an earlier version gave is found, calculated again by the real server, and set beside the new one day by day;
   on the page of either result the same difference is said. The earlier answer is made here: a copy of a real result of the made-up symbol XYZ,
   on days of its own, with one day counted the other way and the mark of version 7.2.4. The states that need the owner's prices are answered
   by this file in the server's place. */
import { expect, test, type Page, type Route } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { DIR, seeded } from "./seeded";

const OLD = "0000000000a1";
const json = (route: Route, body: any, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
let flipped = "";

test.beforeAll(async ({ request }) => {
  test.setTimeout(300_000);
  const id = await seeded(request);
  const folder = path.join(DIR, "plan_results"), rec = JSON.parse(fs.readFileSync(path.join(folder, `${id.study}.json`), "utf8"));
  const days = rec._raw.first.measure;
  const inside = (d: string) => d >= "2024-03-25" && d <= "2024-04-05";
  flipped = days.misses.find(inside);
  const plan = { ...rec.plan, period: { start: "2024-03-25", end: "2024-04-05" } };   // days of its own: no other result has this plan
  const old = { ...rec, result_id: OLD, plan, engine_version: "7.2.4", created: "2026-10-01T15:00:00+00:00", question: "How often did XYZ close above its open?", origin: null };
  const hits = [...days.hits, flipped].filter(inside).sort(), misses = days.misses.filter((d: string) => d !== flipped).filter(inside);
  old._raw = { ...rec._raw, first: { ...rec._raw.first, measure: { ...days, hits, misses, unknown: [], k: hits.length, n: hits.length + misses.length } } };
  old.figures = { ...rec.figures, measure: { ...rec.figures.measure, k: hits.length, n: hits.length + misses.length, percent: (100 * hits.length) / (hits.length + misses.length) } };
  for (const m of old.more = structuredClone(rec.more ?? [])) {   // its second count, on the same days
    const x = m._raw.first.measure;
    for (const k of ["hits", "misses", "unknown"]) if (x[k]) x[k] = x[k].filter(inside);
    if (x.values) x.values = x.values.filter((v: [string, number]) => inside(v[0]));
  }
  const head = Object.fromEntries(["result_id", "kind", "created", "question", "symbol", "status", "reading", "headline", "origin", "engine_version"].map((k) => [k, old[k]]));
  fs.writeFileSync(path.join(folder, `${OLD}.json`), JSON.stringify(old));
  fs.writeFileSync(path.join(folder, `${OLD}.head.json`), JSON.stringify(head));
});

const row = (page: Page) => page.locator(`[data-testid="check-row"][data-id="${OLD}"]`);

test("an earlier answer is calculated again, and the day that came out differently is named", async ({ page }) => {
  test.setTimeout(120_000);
  await page.goto("/library");
  await page.goto("/check");
  await expect(page.getByTestId("check-older-lead")).toContainText(/saved answers? /);
  // it may stand in a fold when another file of this run has checked something before
  const fold = page.getByTestId("check-open");
  if (await fold.count()) await fold.locator("summary").first().click();
  await expect(row(page)).toContainText("calculated 1 Oct");
  await expect(row(page)).toContainText(/\d of \d days/);
  const all = page.getByTestId("check-older-all"), some = page.getByTestId("check-older-run");
  await ((await all.count()) ? all : some).click();

  const differs = page.getByTestId("check-differs").locator(`[data-id="${OLD}"]`);
  await expect(differs).toBeVisible({ timeout: 60_000 });
  await expect(page.getByTestId("check-running")).toHaveCount(0, { timeout: 60_000 });
  await expect(differs.getByTestId("difference-words")).toContainText("came out differently");
  await differs.getByTestId("difference-open").click();
  const rows = differs.getByTestId("difference-rows").locator("tbody tr");
  await expect(rows.filter({ hasText: "it did not" })).toHaveCount(1);
  // the day leads to itself, in the later result
  await rows.filter({ hasText: "it did not" }).getByRole("link").click();
  await expect(page).toHaveURL(new RegExp(`/r/(?!${OLD})[0-9a-f]{12}\\?day=${flipped}`));
  await expect(page.getByTestId("lineage-source").getByTestId("difference-words")).toContainText("came out differently");
  await page.goBack();
  await expect(page.getByTestId("check-differs")).toBeVisible();
});

test("the earlier answer says what a new calculation found, and a check does not crowd out the last questions", async ({ page }) => {
  await page.goto(`/r/${OLD}`);
  const note = page.getByTestId("stale-note");
  await expect(note).toContainText("The same plan was calculated again");
  await expect(note.getByTestId("difference-words")).toContainText("came out differently");
  await note.getByTestId("stale-newer").click();
  await expect(page).not.toHaveURL(new RegExp(OLD));
  const now = page.url().split("/r/")[1].slice(0, 12);
  await page.goto("/");
  await expect(page.getByTestId("recent").getByTestId("entry").first()).toBeVisible();
  await expect(page.getByTestId("recent").locator(`a[href="/r/${now}"]`)).toHaveCount(0);
  await expect(page.getByTestId("side-recent").locator(`a[href="/r/${now}"]`)).toHaveCount(0);
  await page.goto(`/library?q=${now}`);
  await expect(page.getByTestId("entry")).toHaveCount(1);
  // the older one's row says that it was calculated again, no longer that it may change
  await page.goto(`/library?q=${OLD}`);
  const said = page.getByTestId("entry").filter({ has: page.locator(`a[href="/r/${OLD}"]`) }).getByTestId("entry-stale");
  await expect(said).toContainText("The same plan was calculated again on");
  await expect(said).not.toContainText("May change");
});

test("the questions with a known answer say what they need when their prices are not here", async ({ page }) => {
  await page.goto("/check");
  await expect(page.getByTestId("check-known-lead")).toHaveText("None of the 17 can be asked here: the prices they were worked out from are not stored on this Mac.");
  await expect(page.getByTestId("check-known-run")).toHaveCount(0);
  await page.getByTestId("known-lacking").locator("summary").click();
  await expect(page.getByTestId("known-row")).toHaveCount(17);
  await expect(page.locator('[data-id="spy-opening-candle"]')).toContainText("right on 1,385 of 2,720 days; always up, 1,470 of 2,720");
  await expect(page.locator('[data-id="spy-opening-candle"]')).toContainText("It needs SPY daily prices from 4 Jan 2016; none are stored.");
});

/* ------------------------------------------------------------------------------------------------ answered here in the server's place */
const A = (id: string, said: string) => ({ id, href: `/r/${id}`, title: `SPY: ${id}`, question: "", created: "2026-12-01T10:00:00+00:00", kind: "backtest", status: "confirmed", said });
const known = (over: any = {}) => ({ recorded: "2026-12-11", rows: [], same: 0, differs: 0, withheld: 0, open: 0, lacking: 0, ...over });
const K = (id: string, state: string, is: string | null) => ({ id, group: "odds", question: `Question ${id}`, should: "57 of 94 days", is, state, lacks: null, failed: null, result: is ? { id, href: `/r/${id}`, created: "2026-12-24T10:00:00+00:00" } : null });

test("a check under way is shown with its Stop, and nothing else can be started", async ({ page }) => {
  let stopped = "", running: any = { id: "w1", title: "Your earlier answers, calculated again", done: 3, total: 18, now: "SPY: Same-day ATM call", started: 0, stopping: false };
  await page.route("**/api/checkup", (r) => json(r, { running, older: { rows: [{ ...A("a00000000001", "−$1.00 on 1 trade"), state: "open", level: "affected", stale: { level: "affected", reasons: ["A stop was filled too late."] }, can_rerun: true, failed: null }], saved: 5, can_change: 1, open: 1, seconds: 3 },
    known: known({ rows: [K("k1", "open", null)], open: 1 }) }));
  await page.route("**/api/work/w1/stop", (r) => { stopped = "w1"; running = null; return json(r, { stopped: true }); });
  await page.goto("/check");
  await expect(page.getByTestId("check-running")).toContainText("3 of 18 done. SPY: Same-day ATM call");
  await expect(page.getByTestId("check-older-run")).toBeDisabled();
  await expect(page.getByTestId("check-known-run")).toBeDisabled();
  await expect(page.getByTestId("check-row")).toContainText("A stop was filled too late.");
  await page.getByTestId("check-stop").click();
  await expect(page.getByTestId("check-running")).toHaveCount(0);
  expect(stopped).toBe("w1");
  await expect(page.getByTestId("check-older-run")).toBeEnabled();
});

test("a known answer that does not come out is said to differ, with what came out instead", async ({ page }) => {
  await page.route("**/api/checkup", (r) => json(r, { running: null, older: { rows: [], saved: 3, can_change: 0, open: 0, seconds: 0 },
    known: known({ rows: [K("k1", "same", "57 of 94 days"), K("k2", "differs", "58 of 94 days"), K("k3", "open", null)], same: 1, differs: 1, open: 1 }) }));
  await page.goto("/check");
  await expect(page.getByTestId("check-older-lead")).toHaveText("All 3 saved answers are up to date: calculated by this version, on the prices stored now.");
  await expect(page.getByTestId("check-known-lead")).toHaveText("1 of 2 came out as they should; 1 did not. 1 more can be asked on the prices stored here.");
  await expect(page.locator('[data-id="k1"]')).toContainText("as it should");
  await expect(page.locator('[data-id="k2"]')).toContainText("differs 58 of 94 days");
  await expect(page.locator('[data-id="k3"]')).toContainText("not asked yet");
  await expect(page.getByTestId("check-known-run")).toHaveText("Ask it");
});

test("a check that cannot start says why, and an answer that could not be calculated keeps its reason", async ({ page }) => {
  await page.route("**/api/checkup", (r) => json(r, { running: null, older: { rows: [{ ...A("a00000000001", ""), state: "open", level: "data", stale: { level: "data", reasons: [] }, can_rerun: true, failed: "'QQQ' is not stored." }], saved: 1, can_change: 1, open: 1, seconds: 0 }, known: known() }));
  await page.route("**/api/checkup/run", (r) => json(r, { detail: "A check is already running. It can be stopped here or in the list at the side." }, 400));
  await page.goto("/check");
  await expect(page.getByTestId("check-row")).toContainText("It could not be calculated again: 'QQQ' is not stored.");
  await page.getByTestId("check-older-run").click();
  await expect(page.getByRole("alert")).toHaveText("A check is already running. It can be stopped here or in the list at the side.");
  await expect(page.getByTestId("check-older-run")).toBeEnabled();
});

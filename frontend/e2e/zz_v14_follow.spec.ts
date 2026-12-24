/* An answer followed forward, against the real server: it is frozen from its own page, waits for days that have not begun, is said on the
   answer, and can be stopped. That later days are counted rightly is tested on the server (backend/tests/test_v14_follow.py): here the clock
   is the real one, so none has ended yet. One counted idea is answered by this file in the server's place, to test how it is shown. */
import { expect, test, type Page } from "@playwright/test";
import { seeded, type Seeded } from "./seeded";

let id: Seeded;
test.beforeAll(async ({ request }) => { test.setTimeout(300_000); id = await seeded(request); });
const at = (page: Page, x: string) => page.getByTestId(x);

test("an answer is frozen from its page, on a rule chosen before the days are known", async ({ page }) => {
  await page.goto(`/r/${id.study}`);
  await at(page, "do-follow").click();
  await expect(page).toHaveURL(/do=follow/);
  await expect(at(page, "follow-new-rule")).toContainText("first 60 days");
  await at(page, "follow-after").fill("20");
  await expect(at(page, "follow-new-rule")).toContainText("first 20 days");
  await expect(at(page, "follow-chance")).toContainText("luck alone does that");
  await at(page, "follow-after").fill("5");
  await expect(at(page, "follow-new-rule")).toContainText("It is judged after 10 to 1,000 days.");
  await expect(at(page, "follow-go")).toBeDisabled();
  await at(page, "follow-after").fill("20");
  await at(page, "follow-idea").fill("XYZ closes above its open");
  await expect(at(page, "follow-go")).toBeEnabled();
  await at(page, "follow-go").click();
  await expect(page).toHaveURL(/\/forward\/[0-9a-f]+$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("XYZ closes above its open");
  await expect(at(page, "follow-lead")).toHaveText("Nothing has been counted yet.");
  await expect(at(page, "followed")).toContainText("The first day that can count is");
  await expect(at(page, "follow-rule")).toContainText("first 20 days");
  await expect(at(page, "follow-record")).toContainText("none was changed");
  await expect(at(page, "follow-look")).toHaveCount(0);   // no session has ended since: there is nothing to count
});

test("the answer says that it is followed, and the list shows it", async ({ page }) => {
  await page.goto(`/r/${id.study}`);
  await expect(at(page, "result-followed")).toContainText("Followed forward: only days from");
  await page.goto(`/r/${id.study}?do=follow`);
  await expect(at(page, "follow-held")).toContainText("followed already");
  await page.goto("/forward");
  const row = at(page, "follow-row").filter({ hasText: "XYZ closes above its open" });
  await expect(row).toHaveAttribute("data-state", "waiting");
  await expect(row).toContainText("0 of 20 days");
  await row.getByRole("link").click();
  await at(page, "follow-stop").click();
  await at(page, "follow-stop-yes").click();
  await expect(at(page, "follow-stop")).toHaveCount(0);
  await page.goto("/forward");
  await expect(row).toContainText("Stopped");
});

test("a strategy is judged on what its trades make after costs", async ({ page }) => {
  await page.goto(`/r/${id.call}?do=follow`);
  await expect(at(page, "follow-new-rule")).toHaveText("It holds up if the first 40 trades together make money after costs. Otherwise it failed.");
  await at(page, "follow-above").fill("5");
  await expect(at(page, "follow-new-rule")).toContainText("make more than $5.00 each on average after costs");
  await expect(at(page, "follow-chance")).toContainText("Its costs are frozen with it");
});

test("a counted idea: its verdict, the line to it, every day, and a later correction", async ({ page }) => {
  const days = Array.from({ length: 12 }, (_, i) => ({ date: `2026-11-${String(i + 2).padStart(2, "0")}`, judged: i < 10, right: i % 3 > 0, against: i % 2 === 0 }));
  const judge = { of: "days", after: 10, than: "other", above: null }, past = { of: "days", first: "2016-01-04", last: "2026-10-30", sessions: 2724, n: 2720, k: 1385, percent: 50.9191, against: { label: "Always guess up", k: 1470, n: 2720, percent: 54.0441 } };
  const idea = { id: "abc123", idea: "The candle calls the day", title: "SPY: Follow the opening candle", symbol: "SPY", active: true, frozen: "2026-10-31T01:00:00+00:00", first_session: "2026-11-02", source: id.study, judge, against: "Always guess up",
    rule: "It holds up if it is right on more of the first 10 days than “Always guess up”. Otherwise it failed.", costs: null, past, engine: "7.3.0", evaluated: "2026-11-17T22:00:00+00:00", state: "passed",
    lead: "It held up. It was right on 6 of the first 10 days (60.0%).", second: "“Always guess up” was right on 5 of them (50.0%).", why: "2 later days are written down too and do not change this.",
    tally: { n: 10, k: 6, percent: 60, against: { label: "Always guess up", k: 5, n: 10, percent: 50 } }, counted: 12, sessions: 13, first: "2026-11-02", last: "2026-11-18", waiting: 0, result: id.study, failed: null, awaiting_data: [] };
  await page.route("**/api/follow", (r) => r.fulfill({ json: { ideas: [idea] } }));
  await page.route("**/api/follow/abc123", (r) => r.fulfill({ json: { ...idea, days, aside: "Left out: 14 Nov 2026 (no SPY prices were stored).", missing: ["2026-11-14"], revisions: [{ session: "2026-11-05", at: "2026-11-20T00:00:00+00:00", what: "changed" }], sound: true, entries: 40, to_write: 4, ready: 3, plan: {}, hash: "f00" } }));
  await page.goto("/forward/abc123");
  await expect(at(page, "follow-lead")).toContainText("It held up. It was right on 6 of the first 10 days (60.0%).");
  await expect(at(page, "follow-look")).toHaveText("Count the 3 sessions since 18 Nov 2026");
  await expect(at(page, "follow-waiting")).toContainText("The prices of 1 later session are not stored here yet.");
  await expect(at(page, "followed")).toContainText("Right on 1,385 of 2,720 days (50.9%); “Always guess up” on 1,470 (54.0%).");
  await expect(at(page, "follow-left-out")).toHaveText("Left out: 14 Nov 2026 (no SPY prices were stored).");
  await at(page, "follow-chart").locator("svg").hover({ position: { x: 120, y: 60 } });
  await expect(at(page, "follow-chart").locator("figcaption")).toContainText(/^Day \d+, \d+ Nov 2026: (right|wrong), “Always guess up” (right|wrong), so/);
  await at(page, "follow-days").locator("summary").click();
  await expect(at(page, "follow-day")).toHaveCount(12);
  await expect(at(page, "follow-day").last()).toContainText("after it was judged");
  await at(page, "follow-revisions").locator("summary").click();
  await expect(at(page, "follow-revisions")).toContainText("5 Nov 2026");
});

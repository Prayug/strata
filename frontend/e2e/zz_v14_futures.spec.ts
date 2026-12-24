/* The Futures page on a store that holds no futures at first, then on five made-up days of NQ imported here through the page itself. The days are
   drawn so that every answer can be counted by hand: from 09:30 New York the price goes 60 points up on the first, 60 down on the second and the
   third, has one bar that touches both levels on the fourth, and does nothing on the fifth. So "+40 before -20" is 1 up, 2 down, 1 that one-minute
   bars cannot tell and 1 that reached neither; and one contract with those levels makes 40 - 20 - 20 - 20 + 0 = -20 points, -$400, before costs. */
import { expect, test, type Page } from "@playwright/test";

const P = 21000;
type Bar = [number, number, number, number];
const flat: Bar = [P, P + 1, P - 1, P];
const up = (i: number): Bar => (i < 60 ? [P + i, P + i + 1, P + i, P + i + 1] : [P + 60, P + 61, P + 59, P + 60]);
const down = (i: number): Bar => (i < 60 ? [P - i, P - i, P - i - 1, P - i - 1] : [P - 60, P - 59, P - 61, P - 60]);
const DAYS: [string, (i: number) => Bar][] = [["2026-11-30", up], ["2026-12-01", down], ["2026-12-02", down], ["2026-12-03", (i) => (i === 5 ? [P, P + 45, P - 25, P] : flat)], ["2026-12-04", () => flat]];
/** The regular session by the minute on the exchange's clock, 08:30 to 15:00 Chicago; `from` and `n` cut a piece out of a day. */
const rows = (day: string, bar: (i: number) => Bar, from = 0, n = 391) => Array.from({ length: n }, (_, k) => {
  const m = 510 + from + k;
  return [`${day} ${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`, ...bar(from + k), 100].join(",");
});
const file = (name: string, lines: string[], head = "Timestamp,Open,High,Low,Close,Volume") => ({ name, mimeType: "text/csv", buffer: Buffer.from([head, ...lines].join("\n") + "\n") });

async function give(page: Page, f: ReturnType<typeof file>, contract = "NQZ2026") {
  const form = page.getByTestId("futures-import");
  await page.getByTestId("futures-import-file").setInputFiles(f);
  await form.getByPlaceholder("type it, for example NQZ2026").fill(contract);
  await page.getByTestId("futures-import-preview").click();
  return form;
}

test.describe.configure({ mode: "serial" });

test("with nothing stored the page says so, keeps Run off with the reason, asks the engine nothing, and has the way in open", async ({ page, request }) => {
  expect((await (await request.get("/api/futures/overview")).json()).loaded).toBe(false);
  const asked: string[] = [];
  page.on("request", (r) => { if (r.url().includes("/api/plan/")) asked.push(r.url()); });
  await page.goto("/futures");
  await expect(page.getByTestId("futures-sample")).toContainText("No futures prices are stored on this Mac yet");
  await expect(page.getByTestId("futures-question")).toHaveText("From 09:30, does NQ go 40 points up before 20 down, by 16:00?");
  await expect(page.getByTestId("futures-run-go")).toBeDisabled();
  await expect(page.getByTestId("futures-money")).toContainText("There are no bars to run it on yet.");
  await expect(page.getByTestId("futures-import-file")).toBeVisible();
  await page.getByTestId("futures-instruments").locator("summary").click();
  await expect(page.getByTestId("futures-instruments-table")).toContainText("MNQ");
  await page.waitForTimeout(700);   // longer than the pause before a plan is checked
  expect(asked).toEqual([]);
});

test("a file without a closing price is refused in words, and nothing is stored", async ({ page, request }) => {
  await page.goto("/futures#import");
  await give(page, file("bars.csv", ["2026-12-01 08:30,1,2,0.5", "2026-12-01 08:31,1,2,0.5"], "Timestamp,Open,High,Low"));
  await expect(page.getByTestId("futures-import-problem")).toContainText("close");
  await expect(page.getByTestId("futures-import-problem")).toContainText("Nothing was stored");
  expect((await (await request.get("/api/futures/overview")).json()).loaded).toBe(false);
});

test("a file of five days is read, shown and stored, and the page then says what it holds", async ({ page }) => {
  await page.goto("/futures#import");
  await give(page, file("nq.csv", DAYS.flatMap(([d, bar]) => rows(d, bar))));
  await expect(page.getByTestId("futures-import-report")).toContainText("1,955");
  await page.getByTestId("futures-import-commit").click();
  await expect(page.getByTestId("futures-import-done")).toContainText("Stored 1,955 bars of NQZ2026");
  await page.goto("/futures");
  await expect(page.getByTestId("futures-lead")).toContainText("5 trading days");
});

/** Ask the question at this address with its button, and wait for the answer's page. */
async function ask(page: Page, address: string) {
  await page.goto(address);
  await page.getByTestId("futures-run-go").click();
  await page.waitForURL(/\/r\/[0-9a-f]{12}/, { timeout: 60_000 });
  await expect(page.getByTestId("result-lead")).toBeVisible();
  return page.url().match(/\/r\/([0-9a-f]{12})/)![1];
}
const says = (page: Page, id: string, text: string | RegExp) => expect(page.getByTestId(id)).toHaveText(text);
/** Each row of a list, in words: its cells joined by one space. */
const cells = async (page: Page, row: string) => Promise.all((await page.getByTestId(row).all()).map(async (r) => (await r.locator(":scope > span").allInnerTexts()).filter(Boolean).join(" ")));

test("+40 before -20 is counted as by hand, and so is +50", async ({ page }) => {
  await ask(page, "/futures");
  await says(page, "result-lead", "The target came first once in 3 (33.3%).");
  await says(page, "result-why", "In 1 of 5 entries one bar held both levels, and the bars do not say which came first, so it is left out of that share. Counting it as a stop the share is 25.0%, as a target 50.0%. 1 entry reached neither level in time.");
  expect(await cells(page, "day-row")).toEqual(["Fri 4 Dec 2026 neither", "Thu 3 Dec 2026 both in one bar 6 min", "Wed 2 Dec 2026 stop 20 min", "Tue 1 Dec 2026 stop 20 min", "Mon 30 Nov 2026 target 40 min"]);
  // ten points further: the bar that touched both now holds only the stop
  await ask(page, "/futures?target=50");
  await says(page, "result-lead", "The target came first once in 4 (25.0%).");
  await says(page, "result-why", "1 entry reached neither level in time.");
});

/** Until it is known who answers, Enter sends nothing: the page asks for it once more. */
const answers = (page: Page) => expect(page.getByTestId("answered-by-reader").or(page.getByTestId("claude-code-offer"))).toBeVisible();

test("the same question typed is the same calculation, on Futures and on Ask, and one that is not understood is sent nowhere", async ({ page }) => {
  const id = await ask(page, "/futures"), typed = "How often does NQ go +40 before -20 from 09:30 to 16:00 New York?";
  for (const [address, box] of [["/futures", "futures-ask-input"], ["/", "home-ask"]]) {
    await page.goto(address);
    if (address === "/") await answers(page);
    await page.getByTestId(box).fill(typed);
    await page.getByTestId(box).press("Enter");
    await page.waitForURL(new RegExp(`/r/${id}`), { timeout: 60_000 });
  }
  const runs: string[] = [];
  page.on("request", (r) => { if (r.method() === "POST" && /plan\/(run|batch)|claude-code\/ask|\/ask\//.test(r.url())) runs.push(r.url()); });
  await page.goto("/");
  await answers(page);
  await page.getByTestId("home-ask").fill("How long does NQ usually take to move 10 points after 09:30?");
  await page.getByTestId("home-ask").press("Enter");
  await expect(page.getByTestId("ask-note")).toContainText("but not this one. Your question is still here.");
  await expect(page.getByTestId("unread")).toContainText("On Futures you can ask about NQ by filling in fields");
  expect(runs).toEqual([]);
});

test("a time without a city is meant on the clock that Settings says, and the question the empty box suggests can be asked", async ({ page, request }) => {
  const settings = (v: object) => request.put("/api/settings", { data: { settings: v } }), typed = "How often does NQ go +40 before -20 from 06:30 to 13:00?";
  expect((await settings({ "ui.timezone": "America/Los_Angeles", "ui.timezone_confirmed": true })).ok()).toBeTruthy();
  try {
    await page.goto("/futures");
    const box = page.getByTestId("futures-ask-input");
    await box.fill(typed);
    await box.press("Enter");
    await page.waitForURL(/\/r\//, { timeout: 60_000 });
    await expect(page.getByTestId("result-lead")).toBeVisible();
    const plan = (await (await request.get(`/api/futures/results/${page.url().split("/r/")[1].split("?")[0]}`)).json()).plan;
    expect(plan.measure.entries.at).toMatchObject({ clock: "06:30", zone: "America/Los_Angeles" });     // at 06:30 New York there is not one bar here
    await page.goto("/futures");
    const suggested = (await box.getAttribute("placeholder"))!.replace(/^For example:?\s*/i, "");
    await box.fill(suggested);
    await box.press("Enter");
    await page.waitForURL(/\/r\//, { timeout: 60_000 });
  } finally {
    await settings({ "ui.timezone_confirmed": false });
  }
});

test("the trades of those levels add up to the cent, and the bar that cannot tell is said with what it is worth", async ({ page }) => {
  await page.goto("/futures?do=test");
  await expect(page.getByTestId("futures-money")).toHaveText("After costs a stop is -$409.50 and a target +$795.50: the target has to come first 34.0% of the time to break even.");
  await ask(page, "/futures?do=test");
  await says(page, "result-lead", "It lost $447.50 after costs on 5 trades.");
  await says(page, "result-second", "It was already losing $380.00 before any cost; costs added $67.50.");
  await says(page, "result-why", "In 1 trade one bar held both the stop and the target. It counts here as a stop; the other way round the result is $757.50, so these bars cannot say whether it makes or loses money. It covers too few days to tell this from luck.");
  expect(await cells(page, "trade-row")).toEqual(["Fri 4 Dec 2026 closed at 16:00 -$14.50", "Thu 3 Dec 2026 stop 09:36 -$409.50", "Wed 2 Dec 2026 stop 09:50 -$409.50", "Tue 1 Dec 2026 stop 09:50 -$409.50", "Mon 30 Nov 2026 target 10:11 +$795.50"]);
  // 20,000 dollars of nothing: 5 trades, 9 stepped fills of $5 (the target is filled at its price) and 10 commissions of $2.25
  await expect(page.getByTestId("futures-money")).toHaveText("Before costs -$380.00 slippage -$45.00 commissions -$22.50 after costs -$447.50 1 contract a trade, $20 a point.");
  await expect(page.getByTestId("futures-figures")).toContainText("-$1,243.00");   // 795.50 up, then 3 x 409.50 + 14.50 down
  await expect(page.getByTestId("futures-sides")).toContainText("Of 200 coin flips on these entries, 174 made as much as your plan or more.");
  await expect(page.getByTestId("open-why")).toContainText("Bought 1 contract at 21,000.25, the start of the 09:30 bar (06:30 Pacific), one step of slippage included. Closed at the set time at 16:00.");
});

test("a coin flip with its seed, and the micro contract at a tenth of the size", async ({ page }) => {
  await ask(page, "/futures?do=test&side=random&seed=1");
  await says(page, "result-lead", "A coin flip made $757.50 after costs on 5 trades.");
  await says(page, "result-second", "Before costs it made $820.00; costs took $62.50.");
  await says(page, "result-why", "In 1 trade one bar held both the stop and the target. It counts here as a stop; the other way round the result is $1,962.50. It covers too few days to tell this from luck.");
  expect((await cells(page, "trade-row")).map((r) => r.split(" ")[4])).toEqual(["long", "long", "short", "long", "long"]);
  // half a cent short of nothing: -$48.50 is one amount on this page, in every place that has no room for the cents
  await ask(page, "/futures?symbol=MNQ&do=test");
  await says(page, "result-lead", "It lost $48.50 after costs on 5 trades.");
  // (the charts with such places are drawn a moment after the sentence)
  await expect.poll(async () => [...new Set((await page.getByTestId("result").innerText()).match(/-\$4[89]\b(?!\.)/g) ?? [])]).toEqual(["-$48"]);
});

test("each end of a range is counted over the days, and a session that is not stored is named", async ({ page }) => {
  await ask(page, "/futures?do=break");
  await says(page, "result-lead", "After a break it went 20 points further before it turned back 3 times in 3 (100.0%).");
  await says(page, "result-second", "The high of 09:30 to 10:00 was broken on 1 of 5 days (20.0%) and its low on 2 of 5 (40.0%). Without drift it would go on 60.0% of the time.");
  await says(page, "result-why", "These days are too few to say whether the difference is more than chance.");
  await ask(page, "/futures?do=sessions");
  await says(page, "result-lead", "On these 5 days NQ moved most in the New York morning: 51 points from high to low on average, against 2 in the New York afternoon.");   // (61 + 61 + 61 + 70 + 2) / 5
  await says(page, "result-why", "These days are too few to say whether the difference is more than chance.");
  await expect(page.getByTestId("result-second")).toContainText("Asia and London could not be compared: no complete session of them is stored.");
});

test("a stop of nothing, one that cannot be read or never reached, and an entry in the daily break are refused before anything runs", async ({ page }) => {
  const runs: string[] = [];
  page.on("request", (r) => { if (r.url().endsWith("/api/plan/run")) runs.push(r.url()); });
  for (const [address, why] of [["/futures?stop=0", /A number above 0/], ["/futures?at=17:30&until=18:30", /17:00|closed|halt|break/i], ["/futures?stop=12,5", /Write 12\.5/],
    ["/futures?do=break&mins=1470", /from 1 to 390/], ["/futures?do=test&stop=50000", /as far as the price itself/]] as const) {
    await page.goto(address);
    await expect(page.getByTestId("futures-page")).toContainText(why);
    await expect(page.getByTestId("futures-run-go")).toBeDisabled();
  }
  expect(runs).toEqual([]);
});

test("weekdays are in the question, and an entry in the evening is called by the evening it is made on", async ({ page }) => {
  await page.goto("/futures?do=test&days=mon");
  await says(page, "futures-question", "What would 1 NQ contract have made, long at 09:30 on Mondays with a 20-point stop and a 40-point target, flat by 16:00?");
  await page.goto("/futures?do=test&days=mon&at=18:30");
  await says(page, "futures-question", "What would 1 NQ contract have made, long at 18:30 on Sunday evenings (Monday’s trading day) with a 20-point stop and a 40-point target, flat by 16:00?");
  await says(page, "futures-days-note", "Sunday evenings (Monday’s trading day)");
});

test("a saved test is changed to its micro contract in place, and every contract with prices is offered", async ({ page }) => {
  await ask(page, "/futures?do=test");
  await page.getByTestId("do-change").click();
  const symbol = page.getByTestId("run-again-symbol");
  await expect(symbol.locator("option")).toHaveCount(2);   // NQ, and MNQ priced from its bars; nothing else is stored
  await symbol.selectOption("MNQ");
  await page.getByLabel("Stop").fill("25");
  await page.getByTestId("run-again-run").click();
  await expect(page.getByTestId("result-lead")).toHaveText("It lost $78.50 after costs on 5 trades.", { timeout: 30_000 });   // 78.80 - 3 x 51.70 - 2.20
  await expect(page.getByTestId("lineage-source")).toContainText("NQ → MNQ");
  await expect(page.getByTestId("lineage-source")).toContainText("20 → 25");
  await expect(page.getByTestId("lineage-figures")).toContainText("Before: “It lost $447.50 after costs on 5 trades”. Now: “It lost $78.50 after costs on 5 trades”.");
});

test("an account that reaches zero is the first thing said, on the result and in the Library", async ({ page, request }) => {
  const first = await ask(page, "/futures?do=test");
  const { plan } = await (await request.get(`/api/futures/results/${first}`)).json();
  // $400: up to $1,195.50, then three stops of $409.50 take it to -$33.00 on 3 December; the trade of the 4th could not have been placed
  const small = await (await request.post("/api/plan/run", { data: { plan: { ...plan, account: { ...plan.account, equity: 400 } }, question: "with a $400 account" } })).json();
  await page.goto(`/r/${small.result_id}`);
  const said = "The $400 account was wiped out on 3 Dec 2026.";
  await says(page, "result-lead", said);
  await says(page, "result-second", "Counted as if it could have gone on, it lost $447.50 after costs on 5 trades; the one placed after that could not have been.");
  await expect(page.getByTestId("futures-wiped-out")).toContainText("3 Dec 2026");
  await page.goto("/library");
  await expect(page.getByTestId("library").getByTestId("entry").filter({ hasText: said })).toHaveCount(1);
});

test("a second file of a stored contract says what it would replace, and stores only once that is agreed to", async ({ page }) => {
  const [day, bar] = DAYS[0], stored = page.getByTestId("futures-import-existing");
  await page.goto("/futures#import");
  await give(page, file("first.csv", rows(day, bar, 0, 60)), "NQH2027");   // 08:30 to 09:29 Chicago
  await expect(page.getByTestId("futures-import-report")).toBeVisible();
  await expect(stored).toHaveCount(0);
  await page.getByTestId("futures-import-commit").click();
  await expect(page.getByTestId("futures-import-done")).toContainText("Stored 60 bars of NQH2027");
  await give(page, file("second.csv", rows(day, (i) => [P + i, P + i + 2, P + i - 1, P + i + 1], 30, 60)), "NQH2027");   // 09:00 to 09:59, with other prices
  await expect(stored).toContainText("30");
  await expect(page.getByTestId("futures-import-commit")).toBeDisabled();
  await page.getByTestId("futures-import-replace").check();
  await page.getByTestId("futures-import-commit").click();
  await expect(page.getByTestId("futures-import-done")).toContainText("30 bars replaced, 30 added");
  await expect(page.getByTestId("futures-import-done")).toContainText("now holds 90 bars");
});

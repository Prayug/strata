/* Blind Replay from the first press to the review: a hidden session, five decisions, the server stopped and started in the middle, and the
   benchmark. The prices are made up by backend/tests/test_v14_practice.py (NQ by the minute, five weeks), so no figure here is a market
   result; the page is held against the server's own answers, and the server's answers are proved in that test file. This file has a server
   and a data folder of its own, because it stops the server half-way and stores futures prices that the other files must not see. */
import { expect, test, type Page, type Response } from "@playwright/test";
import { execFileSync, spawn, type ChildProcess } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url)), backend = path.resolve(here, "../../backend");
const venv = path.join(backend, ".venv/bin/python"), python = process.env.STRATA_PYTHON || (fs.existsSync(venv) ? venv : "python");
const dist = process.env.E2E_DIST ? path.resolve(process.env.E2E_DIST) : path.resolve(here, "../dist");
let dir = "", port = 0, server: ChildProcess | null = null;
const at = (p: string) => `http://127.0.0.1:${port}${p}`;

async function start() {
  server = spawn(python, ["-m", "strata.cli", "serve", "--port", String(port)], { cwd: backend, stdio: "ignore", env: { ...process.env, STRATA_DATA_DIR: dir, STRATA_OFFLINE: "1", STRATA_SECRET_STORE: "file", STRATA_MAX_WORKERS: "1", STRATA_FRONTEND_DIST: dist } });
  await expect.poll(async () => { try { return (await fetch(at("/api/health"))).ok; } catch { return false; } }, { timeout: 60_000 }).toBe(true);
}
async function stop() {
  const p = server;
  server = null;
  if (!p || p.exitCode !== null) return;
  const gone = new Promise((done) => p.once("exit", done));
  p.kill("SIGTERM");
  await gone;
}

test.describe.configure({ mode: "serial" });
test.beforeAll(async () => {
  test.setTimeout(180_000);
  dir = fs.mkdtempSync(path.join(os.tmpdir(), "strata-practice-"));
  execFileSync(python, ["-c", "import sys, pathlib; from tests.test_v14_practice import world; world(pathlib.Path(sys.argv[1]))", dir], { cwd: backend, stdio: "pipe", timeout: 120_000, env: { ...process.env, STRATA_DATA_DIR: dir } });
  port = await new Promise<number>((done) => { const s = net.createServer().listen(0, "127.0.0.1", () => { const p = (s.address() as net.AddressInfo).port; s.close(() => done(p)); }); });
  await start();
});
test.afterAll(stop);

const DAY = /\b20\d\d-\d\d-\d\d\b|\b(Mon|Tues|Wednes|Thurs|Fri)day\b|\b\d{1,2} (Oct|Nov)[a-z]* 20\d\d\b|NQ[HMUZ]\d/;
/** Everything the page asked the practice server for. */
function listen(page: Page) {
  const got: { url: string; text: string }[] = [];
  page.on("response", async (r: Response) => { if (r.url().includes("/api/practice/")) try { got.push({ url: r.url(), text: await r.text() }); } catch { /* the page went on */ } });
  return got;
}
const sets = async (): Promise<{ id: string; state: string; decided: number }[]> => (await (await fetch(at("/api/practice/sets"))).json()).sets;
const setOf = async (id: string) => (await fetch(at(`/api/practice/sets/${id}`))).json();
const roundOf = async (id: string, n: number) => (await fetch(at(`/api/practice/sets/${id}/rounds/${n}`))).json();
const idOf = (page: Page) => /\/practice\/(p[0-9a-f]+)/.exec(page.url())![1];
/** The day that waits for a decision, with its chart: keys mean nothing before that. */
async function waiting(page: Page) {
  await page.goto(at(`/practice/${id}`));
  await expect(page.getByTestId("practice-decide")).toBeVisible();
}
let id = "";

test("a set is started from the Futures page, and only with rules that can be traded", async ({ page }) => {
  await page.goto(at("/futures"));
  await page.getByTestId("futures-practice").getByRole("link", { name: "Practice" }).click();
  await expect(page.getByRole("heading", { name: "Practice a hidden session" })).toBeVisible();
  const o = await (await fetch(at("/api/practice/check"), { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ settings: {}, count: 5, order: "random", allow_repeats: false }) })).json();
  await expect(page.getByTestId("practice-dates")).toContainText(`${o.dates.unseen} days you have not seen`);
  await expect(page.getByTestId("practice-money")).toHaveText(o.money.words);
  await page.getByTestId("practice-rules").locator("summary").click();
  await page.getByTestId("practice-stop_points").fill("0");
  await expect(page.locator('[data-path="stop_points"]')).toContainText(/stop/i);
  await expect(page.getByTestId("practice-start")).toBeDisabled();
  await page.getByTestId("practice-stop_points").fill("20");
  await expect(page.getByTestId("practice-start")).toBeEnabled();
  await page.getByTestId("practice-start").dblclick();     // a quick double click draws one set, not two
  await expect(page.getByTestId("practice-decide")).toBeVisible();
  id = idOf(page);
  expect((await sets()).map((s) => s.id)).toEqual([id]);
});

test("before the decision nothing that is sent or shown holds the date or a later price", async ({ page }) => {
  const got = listen(page);
  await page.goto(at(`/practice/${id}`));
  await expect(page.getByTestId("practice-decide")).toBeVisible();
  await expect(page.getByTestId("pr-read")).toContainText("09:34");
  await page.waitForTimeout(500);
  expect(got.length).toBeGreaterThan(0);
  for (const { url, text } of got) {
    expect(text, url).not.toMatch(DAY);
    const r = JSON.parse(text);
    if (r.bars) expect(Math.max(...r.bars.map((b: number[]) => b[0]))).toBe(-1);
  }
  expect(await page.locator("body").innerText()).not.toMatch(DAY);
  expect(await page.title()).not.toMatch(DAY);
  await fetch(at(`/api/practice/sets/${id}/rounds/2`)).then((r) => expect(r.status).toBe(409));
});

test("keys do nothing while a reason is typed, and one key alone never decides", async ({ page }) => {
  await waiting(page);
  const say = page.getByTestId("practice-thesis");
  await say.click();
  await page.keyboard.type("long lows, sell x");
  await expect(say).toHaveValue("long lows, sell x");
  for (const c of ["long", "short", "skip"]) await expect(page.getByTestId(`pick-${c}`)).toHaveAttribute("aria-checked", "false");
  await expect(page.getByTestId("practice-commit")).toBeDisabled();
  await page.keyboard.press("Enter");                     // leaves the field, no more
  await page.keyboard.press("l");
  await expect(page.getByTestId("pick-long")).toHaveAttribute("aria-checked", "true");
  await expect(page.getByTestId("practice-commit")).toHaveText("Go long");
  expect((await setOf(id)).rounds).toHaveLength(0);
  await page.reload();
  await expect(say).toHaveValue("long lows, sell x");      // the reason typed so far is still there, the choice is not
  await expect(page.getByTestId("pick-long")).toHaveAttribute("aria-checked", "false");
});

test("a decision opens the day bar by bar, and its end is told only when its bar is there", async ({ page }) => {
  await waiting(page);
  await page.getByTestId("practice-thesis").fill("long lows, sell x");
  await page.keyboard.press("Enter");
  await page.keyboard.press("l");
  await page.getByTestId("pick-short").focus();
  await page.keyboard.press("Enter");                     // Enter on the other side chooses it, and never commits the one chosen before
  await expect(page.getByTestId("pick-short")).toHaveAttribute("aria-checked", "true");
  await expect(page.getByTestId("practice-decide")).toBeVisible();
  await page.getByTestId("sure-4").click();
  await page.getByTestId("practice-commit").click();
  await expect(page.getByTestId("practice-watch")).toBeVisible();
  await expect(page).toHaveURL(new RegExp(`/practice/${id}/1\\?at=0$`));
  const r = await roundOf(id, 1);
  expect(r.decision).toMatchObject({ choice: "short", confidence: 4, thesis: "long lows, sell x" });
  await expect(page.getByTestId("practice-outcome")).toHaveCount(0);
  expect(await page.locator(".prac").innerText()).not.toMatch(DAY);
  await expect(page.getByTestId("pr-read")).toContainText("09:34");
  const end = r.bars.filter((b: number[]) => b[0] >= 0 && b[0] <= r.trade.decisive.minute).length;
  for (let k = 1; k < end; k++) {
    await page.keyboard.press("ArrowRight");
    if (k < 4) await expect(page.getByTestId("practice-outcome")).toHaveCount(0);
  }
  if (end > 1) await expect(page.getByTestId("practice-outcome")).toHaveCount(0);
  await page.keyboard.press("ArrowRight");
  await expect(page.getByTestId("practice-outcome")).toBeVisible();
  const net = Math.abs(r.trade.net).toLocaleString("en-US", { minimumFractionDigits: 2 });
  await expect(page.getByTestId("practice-outcome")).toContainText(`${r.trade.net < 0 ? "-" : "+"}$${net}`);
  await expect(page.getByTestId("practice-date")).toContainText(r.weekday);
  // no second answer: the same round refuses another choice
  const again = await fetch(at(`/api/practice/sets/${id}/rounds/1/decision`), { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ choice: "long", request_id: "another" }) });
  expect(again.status).toBe(409);
});

test("the server is stopped in the middle of a day and of a set: both go on where they were", async ({ page }) => {
  await waiting(page);
  await expect(page.getByTestId("practice-round")).toHaveAttribute("data-round", "2");
  await page.keyboard.press("l");
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("practice-watch")).toBeVisible();
  await expect(page).toHaveURL(/\/2\?at=0$/);
  const before = await roundOf(id, 2);
  const third = await (await fetch(at(`/api/practice/sets/${id}/rounds/3`))).text();
  await stop();
  await start();
  await page.goto(at(`/practice/${id}/2?at=0`));
  await expect(page.getByTestId("practice-watch")).toBeVisible();
  await expect(page.getByTestId("practice-outcome")).toHaveCount(0);
  expect(await roundOf(id, 2)).toEqual(before);
  expect(await (await fetch(at(`/api/practice/sets/${id}/rounds/3`))).text()).toBe(third);   // the open day is the same day, to the letter
  await page.getByTestId("practice-jump").click();
  await expect(page.getByTestId("practice-outcome")).toBeVisible();
  await page.goto(at("/practice"));
  await expect(page.getByTestId("practice-unfinished")).toContainText("2 of 5 decided");
  await page.getByTestId("practice-resume").click();
  await expect(page.getByTestId("practice-round")).toHaveAttribute("data-round", "3");
});

test("a skipped day counts as nothing and is shown all the same; then the set answers its three questions", async ({ page }) => {
  await waiting(page);
  await page.keyboard.press("x");
  await expect(page.getByTestId("practice-say")).toContainText("counts as $0");
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("practice-watch")).toBeVisible();
  await page.keyboard.press("j");
  await expect(page.getByTestId("practice-outcome")).toContainText("Skipped, $0");
  await expect(page.getByTestId("practice-told")).toContainText(/Long would have .* short would have/);
  for (const [n, key] of [[4, "l"], [5, "s"]] as const) {
    await page.keyboard.press("n");
    await expect(page.getByTestId("practice-round")).toHaveAttribute("data-round", String(n));
    await expect(page.getByTestId("practice-decide")).toBeVisible();
    await page.keyboard.press(key);
    await page.keyboard.press("Enter");
    await expect(page.getByTestId("practice-watch")).toBeVisible();
    await page.keyboard.press("j");
    await expect(page.getByTestId("practice-outcome")).toBeVisible();
  }
  await page.getByTestId("practice-next").click();
  const r = await (await fetch(at(`/api/practice/sets/${id}/review`))).json();
  await expect(page.getByTestId("review-lead")).toHaveText(r.direction.lead);
  await expect(page.getByTestId("review-limits")).toContainText("cannot show skill");
  // the coin's average over the traded days, worked out here from the days themselves
  const rounds = await Promise.all([1, 2, 4, 5].map((n) => roundOf(id, n)));
  const mean = rounds.reduce((s, x) => s + (x.long.net + x.short.net) / 2, 0), yours = rounds.reduce((s, x) => s + x.trade.net, 0);
  expect(r.direction.totals.coin).toBeCloseTo(mean, 2);
  expect(r.direction.totals.yours).toBeCloseTo(yours, 2);
  await expect(page.getByTestId("coin-chart")).toContainText("10,000");
  await expect(page.getByTestId("review-skipping")).toContainText(r.skipping.lead);
  await expect(page.getByTestId("review-day")).toHaveCount(5);
  await page.getByTestId("practice-account-run").click();
  await expect(page.getByTestId("practice-account-answer")).toContainText("stand alone");
});

test("the set is found again, any day of it opens, and the next five are one press away", async ({ page }) => {
  await page.goto(at("/practice"));
  await expect(page.getByTestId("practice-unfinished")).toHaveCount(0);
  await page.getByTestId("practice-set").first().getByRole("link").click();
  await expect(page.getByTestId("practice-review")).toBeVisible();
  await page.getByTestId("review-day").nth(2).getByRole("link").click();
  await expect(page.getByTestId("practice-round")).toHaveAttribute("data-round", "3");
  await expect(page.getByTestId("practice-outcome")).toContainText("Skipped");
  await page.goBack();
  const seen = (await setOf(id)).rounds.map((x: { date: string }) => x.date);
  await page.getByTestId("practice-again").dblclick();
  await expect(page.getByTestId("practice-decide")).toBeVisible();
  const next = idOf(page);
  expect(next).not.toBe(id);
  expect(await sets()).toHaveLength(2);
  await page.keyboard.press("l");
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("practice-watch")).toBeVisible();
  expect(seen).not.toContain((await roundOf(next, 1)).date);     // a day once decided is not drawn again
});

test("two sets that are not finished are both shown, and each can be ended on its own", async ({ page }) => {
  const begun = (await sets()).find((s) => s.state === "in_progress")!;
  const other = await (await fetch(at("/api/practice/sets"), { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ settings: {}, count: 5, order: "random", allow_repeats: false }) })).json();
  await page.goto(at("/practice"));
  const open = page.getByTestId("practice-unfinished"), first = open.filter({ hasText: "1 of 5 decided" });
  await expect(open).toHaveCount(2);
  await first.getByTestId("practice-end").click();
  await expect(first.getByTestId("practice-end-ask")).toContainText("Your 1 decision stays. The other 4 days stay hidden");
  await first.getByTestId("practice-end-yes").click();
  await expect(open).toHaveCount(1);
  await expect(open).toContainText("0 of 5 decided");
  expect((await sets()).filter((s) => [begun.id, other.id].includes(s.id)).map((s) => [s.id, s.state, s.decided]).sort()).toEqual([[begun.id, "stopped", 1], [other.id, "in_progress", 0]].sort());
});

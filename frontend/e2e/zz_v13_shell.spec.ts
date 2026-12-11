/* End-to-end for the V13 shell, on the seeded server of playwright.config.ts (never the owner's site or data): the first page's
   "What can I ask?", the three V13 pages in the Tools menu, the palette and the quiet chrome, and the V13 `stale` field on a
   library row and a result page.

   The server does not send `stale` yet (the result store adds it), so those two tests pass the real answers through page.route
   and add a SYNTHETIC `stale` value to them: they check that the pages draw the contract, not that the server works it out.
   Run on a build outside frontend/dist with:
     pnpm exec vite build --outDir <scratch>; E2E_DIST=<scratch> E2E_PORT=<port> pnpm exec playwright test e2e/zz_v13_shell.spec.ts */
import { expect, test, type APIRequestContext } from "@playwright/test";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const DIR = process.env.E2E_DATA_DIR!;
const backend = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../backend");
const venv = path.join(backend, ".venv/bin/python");
const python = process.env.STRATA_PYTHON || (fs.existsSync(venv) ? venv : "python");

const STALE = { engine: "7.1.0", current: "7.2.0", reasons: ["(synthetic) The engine now prices a late exit differently"], can_rerun: true };

async function savedResult(request: APIRequestContext): Promise<string | null> {
  const r = await request.get("/api/lib/entries?q=XYZ&limit=50");
  if (!r.ok()) return null;
  const e = ((await r.json()).entries as any[]).find((x) => x.ref.startsWith("result:"));
  return e ? e.ref.slice(7) : null;
}

let rid: string | null = null;
test.beforeAll(async ({ request }) => {
  test.setTimeout(300_000);
  rid = await savedResult(request);
  if (!rid) {
    // run alone (without zz_v12 before it): store the seeded V12 results first
    execFileSync(python, ["-m", "tests.e2e_seed", "--v12", DIR], { cwd: backend, stdio: "pipe", timeout: 280_000 });
    rid = await savedResult(request);
  }
});

test("the first page says what Strata can do, and a starting question goes into the box without being sent", async ({ page, request }) => {
  let asked = 0;
  await page.route("**/api/ask", (r) => { asked++; return r.abort(); });
  await page.route("**/api/ai/sessions**", (r) => { if (r.request().method() === "POST") asked++; return r.continue(); });
  // w4-shell (r1 triage B4): the futures line is offered only when the futures sample is stored (a first launch promised futures
  // it did not have), and a "long run" line was added. The seeded fixture store holds no futures, so in CI: five lines, the
  // third the calendar-year question, two page links; with the sample stored: six lines and three links
  const futures = (await (await request.get("/api/futures/overview")).json()).loaded === true;
  await page.goto("/");
  const can = page.getByTestId("can");
  await expect(can.getByRole("heading", { name: "What can I ask?" })).toBeVisible();
  await expect(can.getByTestId("can-row")).toHaveCount(futures ? 6 : 5);
  for (const w of ["price behaved", "options strategy", "long run", "account rules", "research lab"]) await expect(can).toContainText(w);
  if (futures) await expect(can).toContainText("futures strategy");
  else await expect(can).not.toContainText("futures strategy");
  const q = can.getByTestId("can-question").nth(2);
  const text = (await q.innerText()).trim();
  expect(text).toContain("calendar year");
  await q.click();
  await expect(page.getByTestId("home-ask")).toHaveValue(text);
  await expect(page.getByTestId("home-ask")).toBeFocused();
  expect(asked, "a click only fills the box").toBe(0);
  await expect(can.getByTestId("can-page")).toHaveCount(futures ? 3 : 2);
  await can.getByRole("link", { name: "Account rules page" }).click();
  await expect(page).toHaveURL(/\/account$/);
});

test("the three V13 pages are in the Tools menu and the palette, with the quiet chrome", async ({ page }) => {
  await page.goto("/library");
  await page.getByTestId("all-tools").click();
  const menu = page.getByTestId("tools-research");
  await expect(menu.getByRole("link")).toHaveCount(3);
  await menu.getByTestId("tools-futures").click();
  await expect(page).toHaveURL(/\/futures$/);
  await expect(page.getByTestId("wordmark")).toBeVisible();                       // the quiet header, not the tool rail
  await expect(page.locator('nav[aria-label="Workflows"]')).toHaveCount(0);
  // V13 shell (w5-shell, users r1 #342-#348): one top bar on every page, with Discover, Futures and Account rules one click
  // away in it, so at /futures the current page is the Futures link, not the Tools menu; the bar has eight items now: Ask,
  // Library, Discover, Futures, Account rules, Tools, Data, Settings (before: Ask, Library, Tools, Data, Settings)
  await expect(page.getByTestId("nav-futures")).toHaveAttribute("aria-current", "page");
  await expect(page.getByTestId("all-tools")).not.toHaveAttribute("aria-current", "page");
  await expect(page.getByRole("navigation", { name: "Main" }).locator("a, button")).toHaveCount(8);

  await page.keyboard.press("Meta+k");
  // V13 final walk (D5): the palette searches the Library's saved results too, and its placeholder says so
  const input = page.getByPlaceholder("Search saved results, research, runs and strategies, or jump to a page…");
  await input.click();
  await input.fill("account rules");
  await expect(page.locator("[cmdk-item]").first()).toContainText("Account rules");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/account$/);
  await page.goto("/library");
  await page.keyboard.press("g");
  await page.keyboard.press("v");
  await expect(page).toHaveURL(/\/discover$/);
});

// V13 final walk (D4): the Tools menu opened with the focus on "Simple" and its tooltip, and the first Escape only closed the tooltip
test("the Tools menu opens on its first item and one Escape closes it, giving the focus back to Tools", async ({ page }) => {
  await page.goto("/library");
  await page.getByTestId("all-tools").click();
  await expect(page.getByTestId("tools-research").getByRole("link").first()).toBeFocused();
  await expect(page.getByRole("tooltip")).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("tools-research")).toHaveCount(0);
  await expect(page.getByTestId("all-tools")).toBeFocused();
});

// V13 final walk (D5): a word of a saved result's title finds it in the palette, under its own heading (the seeded library)
test("the palette finds a saved result by a word of its title, under Library", async ({ page }) => {
  await page.goto("/library");
  const first = await page.evaluate(async () => (await (await fetch("/api/lib/entries?limit=50")).json()).entries.find((e: any) => e.href?.startsWith("/r/")));
  test.skip(!first, "the seeded library holds no saved result");
  const word = String(first.title).split(/\s+/).filter((w: string) => /^[A-Za-z]{5,}$/.test(w))[0];
  test.skip(!word, "no plain word in the first title");
  await page.keyboard.press("Meta+k");
  await page.locator("[cmdk-input]").fill(word);
  const group = page.getByTestId("palette-library");
  await expect(group).toBeVisible();
  await expect(group.locator("[cmdk-item]").filter({ hasText: first.title }).first()).toBeVisible();
});

test("an out-of-date record says so quietly on its library row and in one sentence on its page (synthetic stale field)", async ({ page }) => {
  expect(rid, "the seed holds a saved result").toBeTruthy();
  await page.route("**/api/lib/entries**", async (r) => {
    const res = await r.fetch();
    const j = await res.json();
    j.entries = j.entries.map((e: any) => ({ ...e, stale: e.ref === `result:${rid}` ? STALE : null }));
    await r.fulfill({ response: res, json: j });
  });
  await page.route(`**/api/lib/results/${rid}`, async (r) => {
    const res = await r.fetch();
    await r.fulfill({ response: res, json: { ...(await res.json()), stale: STALE } });
  });
  await page.goto("/library");
  await expect(page.getByTestId("entry-stale")).toHaveCount(1);
  await expect(page.getByTestId("entry-stale")).toHaveAttribute("title", /engine 7\.1\.0; the engine is now 7\.2\.0/);
  await page.goto(`/r/${rid}`);
  const note = page.getByTestId("stale-note");
  await expect(note).toContainText("This result may be out of date.");
  await expect(note).toContainText("(synthetic) The engine now prices a late exit differently.");
  await expect(note.getByTestId("stale-run-again")).toBeVisible();
});

test("without the stale field nothing is said and nothing breaks", async ({ page }) => {
  expect(rid).toBeTruthy();
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto("/library");
  await expect(page.getByTestId("entry").first()).toBeVisible();
  await expect(page.getByTestId("entry-stale")).toHaveCount(0);
  await page.goto(`/r/${rid}`);
  await expect(page.getByTestId("result")).toBeVisible();
  await expect(page.getByTestId("stale-note")).toHaveCount(0);
  expect(errors).toEqual([]);
});

// recheck H: the palette asked /api/runs/search with no kind, which lists only backtest, study, discovery and portfolio runs, so an
// optimization or ML run could never be found although the palette knows its page. The stand-in route answers as the server does:
// only the kinds asked for (SYNTHETIC runs).
test("the palette asks for optimization and ML runs too, and Enter opens an optimization on its own page", async ({ page }) => {
  const asked: string[] = [];
  await page.route("**/api/runs/search?*", async (r) => {
    const kinds = (new URL(r.request().url()).searchParams.get("kind") || "backtest,study,discovery,portfolio").split(",");
    asked.push(kinds.join(","));
    const all = [{ id: "e2ew11opt001", kind: "optimization", name: "SYNTHETIC zqxwopt grid search", status: "done", created_at: "2026-12-11T10:00:00Z" },
      { id: "e2ew11ml0001", kind: "ml", name: "SYNTHETIC zqxwml model fit", status: "done", created_at: "2026-12-11T10:00:00Z" }];
    await r.fulfill({ json: all.filter((x) => kinds.includes(x.kind)) });
  });
  await page.goto("/library");
  await page.keyboard.press("Meta+k");
  await page.locator("[cmdk-input]").fill("zqxwml");
  await expect(page.locator("[cmdk-item]").filter({ hasText: "SYNTHETIC zqxwml model fit" })).toBeVisible();
  await page.locator("[cmdk-input]").fill("zqxwopt");
  await expect(page.locator("[cmdk-item]").filter({ hasText: "SYNTHETIC zqxwopt grid search" })).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/optimize\/e2ew11opt001$/);
  expect(asked.some((k) => k.includes("optimization") && k.includes("ml"))).toBe(true);
});

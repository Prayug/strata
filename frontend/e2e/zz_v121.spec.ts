/* End-to-end for V12.1 on the seeded server of playwright.config.ts (never the owner's site or data): the Status page, the
   "strata:navigate" event the Mac application sends, signing in to Claude Code again, and the two Claude Code fields of
   Settings.

   Claude Code itself is never run. Before anything else the throw-away server is told that the Claude Code program is a
   file that is no longer there (setting claude_code.path), so the server cannot start any program of that name. V13
   (ai-bridge-4, backend/strata/api/app.py _check_claude_code_setting) accepts the setting only for an executable file called
   claude, so a path to a file that never existed is refused now: a harmless executable called claude (it only exits) is
   made in a folder of the throw-away data directory, set as the path, and removed at once, "the configured program has
   gone", the state the server is in when a program it was given is uninstalled. And every page
   of this file gets its Claude Code status (GET /api/ask/status) and its sign-in (POST /api/ask/sign-in) from stand-ins
   (page.route): the sign-in route of the server, which opens a window on the computer, is never reached. Every setting a
   test changes (app.when_closed, claude_code.max_minutes) is put back at the end of that test, and claude_code.path, set
   before all of them, is put back after all of them. Other answers some tests need (a saved access report, a server on
   standby, keys kept in each place, a copy that no Mac application started) are stand-ins too, so nothing is stored for them. */
import { expect, test, type APIRequestContext, type Page, type Route } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const DIR = process.env.E2E_DATA_DIR!;
// the configured Claude Code program, removed right after it was set (see the top of this file): an executable called claude
const NO_PROGRAM = path.join(DIR, "claude-program-gone", "claude");

/** a harmless executable called claude at `file` (it only exits), which the server accepts as the Claude Code program */
const makeProgram = (file: string) => {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, "#!/bin/sh\nexit 1\n", { mode: 0o755 });
};
/** set claude_code.path to NO_PROGRAM and then remove the program: the configured program has gone */
async function setGoneProgram(request: APIRequestContext) {
  makeProgram(NO_PROGRAM);
  try {
    const r = await request.put("/api/settings", { data: { settings: { "claude_code.path": NO_PROGRAM } } });
    expect(r.ok(), `the throw-away server accepts the setting claude_code.path: ${await r.text()}`).toBeTruthy();
  } finally {
    fs.rmSync(NO_PROGRAM, { force: true });
  }
}

const json = (route: Route, body: any, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

const READY = { engine: "auto", chosen: false, sign_in_here: false,
  claude_code: { found: true, version: "0.0.0 (Claude Code)", signed_in: true, ready: true, problem: null, what_to_do: null } };
const notSignedIn = (here: boolean) => ({ engine: "claude_code", chosen: true, sign_in_here: here,
  claude_code: { found: true, version: "0.0.0 (Claude Code)", signed_in: false, ready: false,
    problem: "Claude Code is not signed in on this computer.", what_to_do: "Sign in to Claude Code, then ask again." } });
const SIGNED_IN_NOW = { ...READY, engine: "claude_code", chosen: true };

/** Stand-ins for the Claude Code routes of one page; `status` may change during a test. Counts what the page asked. */
/** A stand-in for GET `pattern` that is the server's own answer, changed by `change` (for a state the fixture server is not in). */
async function changed(page: Page, pattern: RegExp, change: (body: any) => void) {
  await page.route(pattern, async (route) => {
    if (route.request().method() !== "GET") return route.fallback();
    let res, body;
    try {
      res = await route.fetch();
      body = await res.json();
    } catch {
      // the page was reloaded (or closed) while this request was on its way, so the response was disposed: there is nobody to
      // answer (seen as "apiResponse.json: Response has been disposed" after a reload in the last test of this file)
      return;
    }
    change(body);
    return json(route, body, res.status()).catch(() => {});
  });
}
const DESKTOP = /\/api\/desktop(\?|$)/;

async function standIns(page: Page, status: () => any, signIn: any = { opened: false, message: "Stand-in: no sign-in window." }) {
  const seen = { status: 0, fresh: 0, signIn: 0 };
  await page.route(/\/api\/ask\/(status|sign-in)(\?|$)/, (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === "/api/ask/sign-in") {
      seen.signIn++;
      return json(route, signIn);
    }
    seen.status++;
    if (url.searchParams.get("fresh") === "1") seen.fresh++;
    return json(route, status());
  });
  return seen;
}

let pathBefore: string | null = null;
test.beforeAll(async ({ request }) => {
  pathBefore = (await (await request.get("/api/settings")).json()).settings["claude_code.path"] ?? "";
  await setGoneProgram(request);
});
test.afterAll(async ({ request }) => {
  // the server is shared with the other files (and with a retry of this one): the setting is put back as it was found
  if (pathBefore === null) return;
  const r = await request.put("/api/settings", { data: { settings: { "claude_code.path": pathBefore } } });
  expect(r.ok()).toBeTruthy();
});

test("status page shows the connections and the historical data of the running server, with no error", async ({ page, request }) => {
  await standIns(page, () => READY);
  const health = await (await request.get("/api/health")).json();
  const collector = await (await request.get("/api/collector")).json();
  const settings = await (await request.get("/api/settings")).json();
  // what the server says of itself depends on where it runs (a Mac, or Linux in CI): the page must show what it sent
  const desktop = await (await request.get("/api/desktop")).json();
  await page.goto("/status");
  await expect(page.getByRole("heading", { level: 1, name: "Status" })).toBeVisible();

  const conn = page.getByTestId("status-connections");
  await expect(conn.getByRole("heading", { name: "Connections" })).toBeVisible();
  await expect(conn.getByTestId("status-engine")).toContainText(`version ${health.engine_version}`);
  await expect(conn.getByTestId("status-engine")).toContainText(desktop.when_closed.applies === false ? "It runs as a server (strata serve)."
    : desktop.desktop ? "The Mac application started it." : "started from a terminal");
  await expect(conn.getByTestId("status-claude-code")).toContainText("version 0.0.0");
  await expect(conn.getByTestId("status-claude-code")).toContainText("Signed in.");
  await expect(conn.getByTestId("choose-claude-code")).toHaveText("Answer with Claude Code");
  await expect(conn.getByTestId("claude-code-offer")).toContainText("use your own login and count toward your Claude plan");
  const alpaca = ["ALPACA_API_KEY", "ALPACA_API_SECRET"].some((k) => settings.secrets[k]?.set);
  if (alpaca) await expect(conn.getByTestId("no-alpaca-key")).toHaveCount(0);
  else await expect(conn.getByTestId("no-alpaca-key")).toContainText("No Alpaca key is set");
  await expect(conn.getByTestId("status-settings-link")).toHaveAttribute("href", "/settings#data-keys");
  await expect(conn.getByTestId("check-data-access")).toHaveAttribute("href", "/data?tab=alpaca");
  await expect(conn.getByTestId("status-access")).toContainText("Last saved report:");

  const data = page.getByTestId("status-data");
  await expect(data.getByRole("heading", { name: "Historical data" })).toBeVisible();
  await expect(data.getByTestId("status-collector")).toContainText(`The collector is ${collector.config.enabled ? "on" : "off"}`);
  await expect(data.getByTestId("status-collector")).toContainText(collector.last ? "Last cycle:" : "No cycle has run yet.");
  await expect(data.getByTestId("status-collector-link")).toHaveAttribute("href", "/data?tab=collector");
  await expect(data.getByTestId("status-storage-line")).toContainText(/Market data: .+ Saved results: .+ Download cache: /);
  await expect(data.getByTestId("status-coverage-link")).toHaveAttribute("href", "/data?tab=coverage");
  await expect(data.getByTestId("when-closed-collecting")).not.toBeEmpty();
  await expect(data.getByTestId("when-closed-engine")).toHaveText(desktop.when_closed.engine);
  await expect(data.getByTestId("when-closed-collecting")).toHaveText(desktop.when_closed.collecting);
  await expect(data.getByTestId("when-closed-choice")).toHaveCount(desktop.when_closed.applies === false ? 0 : 1);

  // no error anywhere on the page, and no part of a stored key (the hint the settings route gives) is shown
  await expect(page.getByTestId("problem")).toHaveCount(0);
  const text = await page.getByTestId("status").innerText();
  for (const s of Object.values<any>(settings.secrets)) if (s.hint) expect(text).not.toContain(s.hint);
});

test("the when-closed choice is saved at once, survives a reload, and is put back", async ({ page, request }) => {
  await standIns(page, () => READY);
  // the choice is offered where it applies; this test is about saving it, whoever started the fixture server
  await changed(page, DESKTOP, (d) => { d.when_closed.applies = true; });
  const before = (await (await request.get("/api/settings")).json()).settings["app.when_closed"];
  const target = before === "keep" ? "stop" : "keep";
  try {
    await page.goto("/status#data");
    const box = page.getByTestId("when-closed");
    const choice = box.getByTestId("when-closed-choice");
    await expect(choice.getByRole("radio")).toHaveCount(2);
    if (!before) {
      await expect(box).toContainText("Nothing has been chosen yet, so the engine stops with the application.");
      for (const r of await choice.getByRole("radio").all()) await expect(r).not.toBeChecked();
    }
    const put = page.waitForRequest((r) => new URL(r.url()).pathname === "/api/settings" && r.method() === "PUT");
    const reread = page.waitForResponse((r) => new URL(r.url()).pathname === "/api/desktop" && r.request().method() === "GET");
    await choice.getByTestId(`when-closed-${target}`).check();
    expect((await put).postDataJSON()).toEqual({ settings: { "app.when_closed": target } });
    await reread;
    await expect(choice.getByTestId(`when-closed-${target}`)).toBeChecked();
    await expect(box).not.toContainText("Nothing has been chosen yet");
    expect((await (await request.get("/api/settings")).json()).settings["app.when_closed"]).toBe(target);

    await page.reload();
    await expect(page.getByTestId("when-closed-choice").getByTestId(`when-closed-${target}`)).toBeChecked();
  } finally {
    const r = await request.put("/api/settings", { data: { settings: { "app.when_closed": before ?? "" } } });
    expect(r.ok()).toBeTruthy();
  }
  expect((await (await request.get("/api/settings")).json()).settings["app.when_closed"]).toBe(before);
});

test("the strata:navigate event opens a page without reloading and ignores a detail that is not a path", async ({ page }) => {
  await standIns(page, () => READY);
  await page.goto("/");
  await expect(page.getByTestId("home")).toBeVisible();
  await page.evaluate(() => { (window as any).__notReloaded = "still here"; });

  for (const detail of ["https://example.com/status", "status", "//example.com/status", "/\\example.com", "/\texample.com", 42, null]) {
    await page.evaluate((d) => window.dispatchEvent(new CustomEvent("strata:navigate", { detail: d })), detail);
  }
  await page.waitForTimeout(300);
  expect(new URL(page.url()).pathname).toBe("/");
  await expect(page.getByTestId("home")).toBeVisible();
  // the sender is told at once whether the page took the path: dispatchEvent answers false for a cancelled event
  const taken = (d: unknown) => page.evaluate((x) => !window.dispatchEvent(new CustomEvent("strata:navigate", { detail: x, cancelable: true })), d);
  expect(await taken("//example.com/status")).toBe(false);
  expect(await taken(42)).toBe(false);
  expect(await taken("/\\example.com")).toBe(false);
  expect(new URL(page.url()).pathname).toBe("/");
  expect(await taken("/settings")).toBe(true);
  await expect(page).toHaveURL(/\/settings$/);

  await page.evaluate(() => window.dispatchEvent(new CustomEvent("strata:navigate", { detail: "/status#data" })));
  await expect(page).toHaveURL(/\/status#data$/);
  await expect(page.getByTestId("status-data")).toBeVisible();
  await expect(page.getByTestId("status-storage-line")).toBeVisible();
  await expect(page.getByTestId("status-data")).toBeInViewport();
  expect(await page.evaluate(() => (window as any).__notReloaded)).toBe("still here");
});

test("not signed in: the home page offers the sign-in, which is sent and answered; checking again reads the status fresh", async ({ page }) => {
  let status: any = notSignedIn(true);
  const message = "Stand-in: the sign-in window would be open now.";
  const seen = await standIns(page, () => status, { opened: true, message });
  await page.goto("/");
  const problem = page.getByTestId("ask-problem");
  await expect(problem).toContainText("Claude Code is not signed in on this computer.");
  const button = problem.getByTestId("sign-in-claude");
  await expect(button).toHaveText("Sign in to Claude");

  const sent = page.waitForRequest((r) => new URL(r.url()).pathname === "/api/ask/sign-in" && r.method() === "POST");
  await button.click();
  await sent;
  await expect(page.getByText(message)).toBeVisible();
  expect(seen.signIn).toBe(1);

  // the window getting the focus back reads the status again, fresh
  const fresh = seen.fresh;
  const reread = page.waitForResponse((r) => new URL(r.url()).pathname === "/api/ask/status" && r.url().includes("fresh=1"));
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await (await reread).finished();
  expect(seen.fresh).toBeGreaterThan(fresh);

  // "Check again" after signing in: the page corrects itself. (A press while the re-read above is still being taken in
  // by the page is answered by that re-read, with the old state; the press is then simply made again.)
  status = SIGNED_IN_NOW;
  const freshBefore = seen.fresh;
  await expect(async () => {
    if (!(await page.getByTestId("answered-by").isVisible())) await problem.getByTestId("check-claude-again").click({ timeout: 2_000 });
    await expect(page.getByTestId("answered-by")).toBeVisible({ timeout: 3_000 });
  }).toPass({ timeout: 30_000 });
  // the press that brought the new state had to ask anew (the re-read above had ended), and it asked fresh
  expect(seen.fresh).toBeGreaterThan(freshBefore);
  await expect(page.getByTestId("ask-problem")).toHaveCount(0);
  expect(seen.signIn).toBe(1);
});

test("not signed in, where the sign-in cannot be opened here: no sign-in button", async ({ page }) => {
  const seen = await standIns(page, () => notSignedIn(false));
  await page.goto("/");
  await expect(page.getByTestId("ask-problem")).toContainText("Claude Code is not signed in on this computer.");
  await expect(page.getByTestId("sign-in-claude")).toHaveCount(0);
  await expect(page.getByTestId("check-claude-again")).toHaveCount(0);
  expect(seen.signIn).toBe(0);
});

test("settings shows the Claude Code program and time limit, and the time limit is saved and kept", async ({ page, request }) => {
  await standIns(page, () => READY);
  const before = (await (await request.get("/api/settings")).json()).settings["claude_code.max_minutes"];
  const target = Number(before) === 45 ? 50 : 45;
  try {
    await page.goto("/settings#claude-code");
    await expect(page.getByTestId("settings-status-link")).toHaveText("Connections, versions and the data folder");
    await expect(page.getByTestId("settings-status-link")).toHaveAttribute("href", "/status");
    const pathField = page.getByTestId("claude-code-path");
    const field = page.getByTestId("claude-code-max-minutes");
    // each field is named by its label
    await expect(page.getByLabel("Claude Code program")).toHaveAttribute("data-testid", "claude-code-path");
    await expect(pathField).toHaveValue(NO_PROGRAM); // the setting as stored, though the program has gone since
    await expect(page.getByLabel("Time limit for one answer")).toHaveAttribute("data-testid", "claude-code-max-minutes");
    await expect(field).toHaveValue(String(before ?? 30));

    await field.fill(String(target));
    const put = page.waitForRequest((r) => new URL(r.url()).pathname === "/api/settings" && r.method() === "PUT");
    await page.getByRole("button", { name: "Save changes" }).click();
    expect((await put).postDataJSON().settings["claude_code.max_minutes"]).toBe(target);
    await expect(page.getByText("Settings saved")).toBeVisible();

    await page.reload();
    await expect(page.getByTestId("claude-code-max-minutes")).toHaveValue(String(target));
  } finally {
    const r = await request.put("/api/settings", { data: { settings: { "claude_code.max_minutes": before ?? 30 } } });
    expect(r.ok()).toBeTruthy();
  }
});

test("strata:navigate to /status#data scrolls the section to the top once everything above it has arrived", async ({ page }) => {
  await standIns(page, () => READY);
  // short enough that Historical data starts below the fold
  await page.setViewportSize({ width: 1480, height: 380 });
  // the access report above the section answers late: the scroll must wait for it
  await page.route(/\/api\/data\/access\/alpaca(\?|$)/, async (route) => {
    if (route.request().method() !== "GET") return route.fallback();
    await new Promise((r) => setTimeout(r, 1500));
    return route.continue();
  });
  await page.goto("/");
  await expect(page.getByTestId("home")).toBeVisible();
  // Chromium keeps a scrolled-to element in place when content is added above it (scroll anchoring); the application's web
  // view may not, so it is switched off here and a line added above the section after the scroll would show
  await page.addStyleTag({ content: "* { overflow-anchor: none !important; }" });

  await page.evaluate(() => window.dispatchEvent(new CustomEvent("strata:navigate", { detail: "/status#data" })));
  await expect(page).toHaveURL(/\/status#data$/);
  await expect(page.getByTestId("status-access")).toContainText("Last saved report:");
  await expect(page.getByTestId("status-storage-line")).toBeVisible();
  await page.waitForTimeout(300);
  // where the section's top edge is, measured from the top of the box that scrolls (the window, or the page's own scroller)
  const at = await page.evaluate(() => {
    const el = document.getElementById("data")!;
    let p: HTMLElement | null = el.parentElement;
    while (p && !(/(auto|scroll)/.test(getComputedStyle(p).overflowY) && p.scrollHeight > p.clientHeight)) p = p.parentElement;
    const top = p ? p.getBoundingClientRect().top + (parseFloat(getComputedStyle(p).borderTopWidth) || 0) : 0;
    return { offset: el.getBoundingClientRect().top - top, scrolled: p ? p.scrollTop : window.scrollY };
  });
  expect(at.scrolled, "the page was scrolled").toBeGreaterThan(0);
  // at the top, with the little air the page leaves above a section it scrolls to
  expect(at.offset, `the section's top edge is ${at.offset}px from the top`).toBeGreaterThanOrEqual(-2);
  expect(at.offset).toBeLessThanOrEqual(24);
});

test("a saved access report made before the key was entered is not repeated as 'no key is stored'", async ({ page }) => {
  await standIns(page, () => READY);
  let report: any = { provider: "alpaca", symbol: "SPY", status: "blocked", verified: false, run_at: "2026-12-01T15:00:00Z",
    summary: ["BLOCKED: no Alpaca key is stored."], key_stored: true, stale: true };
  await page.route(/\/api\/data\/access\/alpaca(\?|$)/, (route) => (route.request().method() === "GET" ? json(route, report) : route.fallback()));
  await page.goto("/status");
  const access = page.getByTestId("status-access");
  await expect(access.getByTestId("access-outdated")).toContainText("made before the Alpaca key was entered");
  await expect(access.getByTestId("access-outdated")).toContainText("Run the check again");
  await expect(access).not.toContainText("no key is stored");

  // with no key stored the report is still read as it was saved
  report = { ...report, key_stored: false, stale: false };
  await page.reload();
  await expect(page.getByTestId("status-access")).toContainText("Last saved report: blocked: no key is stored");
  await expect(page.getByTestId("access-outdated")).toHaveCount(0);
});

test("a copy on standby shows the standby page on /status, never 'Running'", async ({ page }) => {
  // the shell replaces every page while another copy holds the data folder, so the engine line cannot say "Running" then
  await standIns(page, () => READY);
  const holder = { where: "another copy on this computer", engine_version: "0.0.0" };
  await page.route(/\/api\/health(\?|$)/, (route) => json(route, { ok: true, engine_version: "0.0.0", standby: { standby: true, holder, checking: false,
    message: "This data directory is in use by another copy of Strata" }, pid: 1, started: null, desktop: false }));
  await page.goto("/status");
  await expect(page.getByTestId("standby")).toBeVisible();
  await expect(page.getByTestId("standby-holder")).toHaveText(holder.where);
  await expect(page.getByTestId("status-engine")).toHaveCount(0);
  await expect(page.getByText("Running:")).toHaveCount(0);
});

test("each place a key can be kept in reads as a sentence", async ({ page }) => {
  await standIns(page, () => READY);
  const places: Record<string, [string, string]> = {
    ALPACA_API_KEY: ["macOS Keychain", "kept in the macOS Keychain."],
    ALPACA_API_SECRET: ["system keyring", "kept in the system keyring."],
    POLYGON_API_KEY: ["protected file (owner-only)", "kept in a protected file (owner-only)."],
    DATABENTO_API_KEY: ["the database of an older version", "kept in the database of an older version."],
    ORATS_API_KEY: ["environment variable", "set by an environment variable."],
  };
  const labels: Record<string, string> = {};
  await changed(page, /\/api\/settings(\?|$)/, (d) => {
    for (const [k, [source]] of Object.entries(places)) {
      labels[k] = d.secrets?.[k]?.label || k;
      d.secrets = { ...d.secrets, [k]: { label: labels[k], set: true, source, hint: null } };
    }
  });
  await page.goto("/status");
  const keys = page.getByTestId("status-keys");
  // the labels come from the page's own request for the settings, which may be answered after the page has loaded
  await expect.poll(() => Object.keys(labels).length).toBe(Object.keys(places).length);
  for (const [k, [, sentence]] of Object.entries(places)) await expect(keys.getByTestId(`key-${k}`)).toHaveText(`${labels[k]}: ${sentence}`);
  await expect(keys).not.toContainText("the the");
  await expect(keys).not.toContainText("kept in the environment");
});

test("the when-closed choice is offered only where it applies; the sentences are always shown", async ({ page }) => {
  await standIns(page, () => READY);
  let applies: boolean | undefined = false;
  let desktop = false;
  await changed(page, DESKTOP, (d) => {
    d.desktop = desktop;
    if (applies === undefined) delete d.when_closed.applies;
    else d.when_closed.applies = applies;
  });
  await page.goto("/status#data");
  const box = page.getByTestId("when-closed");
  await expect(box.getByTestId("when-closed-engine")).not.toBeEmpty();
  await expect(box.getByTestId("when-closed-collecting")).not.toBeEmpty();
  await expect(box.getByTestId("when-closed-choice")).toHaveCount(0);
  await expect(box.getByRole("radio")).toHaveCount(0);
  await expect(box).not.toContainText("Nothing has been chosen yet");

  // a server that does not say yet: offered to the Mac application's own engine only
  applies = undefined;
  await page.reload();
  await expect(page.getByTestId("when-closed-engine")).not.toBeEmpty();
  await expect(page.getByTestId("when-closed-choice")).toHaveCount(0);
  desktop = true;
  await page.reload();
  await expect(page.getByTestId("when-closed-choice").getByRole("radio")).toHaveCount(2);

  applies = true;
  desktop = false;
  await page.reload();
  await expect(page.getByTestId("when-closed-choice").getByRole("radio")).toHaveCount(2);
});

test("the time limit can be emptied and typed digit by digit; a value out of range is put back with a note", async ({ page, request }) => {
  await standIns(page, () => READY);
  const before = (await (await request.get("/api/settings")).json()).settings["claude_code.max_minutes"];
  const typed = Number(before) === 45 ? "50" : "45";
  await page.goto("/settings#claude-code");
  const field = page.getByTestId("claude-code-max-minutes");
  await expect(field).toHaveValue(String(before ?? 30));
  await field.fill("");
  await expect(field).toHaveValue("");
  await field.pressSequentially(typed);
  await expect(field).toHaveValue(typed);
  await expect(page.getByTestId("max-minutes-note")).toHaveCount(0);

  // left with a valid value, it is kept in the field (not saved)
  await field.blur();
  await expect(field).toHaveValue(typed);

  // left with anything else, the field is put back to the value loaded from the server, not to one typed before
  for (const bad of ["0", "601", "2.5", "abc", ""]) {
    await field.fill(bad);
    await expect(field).toHaveValue(bad);
    await field.blur();
    await expect(field).toHaveValue(String(before ?? 30));
    await expect(page.getByTestId("max-minutes-note")).toContainText(`Whole minutes from 1 to 600 only: the field was put back to ${before ?? 30}.`);
  }
  // typing again takes the note away; nothing was saved
  await field.fill("12");
  await expect(page.getByTestId("max-minutes-note")).toHaveCount(0);
  expect((await (await request.get("/api/settings")).json()).settings["claude_code.max_minutes"]).toBe(before);
});

test("Save sends only what was changed on the page, so a choice made elsewhere meanwhile is kept", async ({ page, request }) => {
  await standIns(page, () => READY);
  const loaded = (await (await request.get("/api/settings")).json()).settings;
  const closedBefore = loaded["app.when_closed"];
  const minutesBefore = loaded["claude_code.max_minutes"];
  const elsewhere = closedBefore === "keep" ? "stop" : "keep";
  const target = Number(minutesBefore) === 45 ? 50 : 45;
  try {
    await page.goto("/settings#claude-code");
    const field = page.getByTestId("claude-code-max-minutes");
    await expect(field).toHaveValue(String(minutesBefore ?? 30));

    // chosen elsewhere (the Status page, the Mac application's Quit question) after this page was loaded
    expect((await request.put("/api/settings", { data: { settings: { "app.when_closed": elsewhere } } })).ok()).toBeTruthy();

    await field.fill(String(target));
    const put = page.waitForRequest((r) => new URL(r.url()).pathname === "/api/settings" && r.method() === "PUT");
    await page.getByRole("button", { name: "Save changes" }).click();
    const sent = (await put).postDataJSON();
    expect(sent.settings).toEqual({ "claude_code.max_minutes": target });
    expect(sent.secrets).toEqual({});
    await expect(page.getByText("Settings saved")).toBeVisible();

    const now = (await (await request.get("/api/settings")).json()).settings;
    expect(now["app.when_closed"]).toBe(elsewhere);
    expect(now["claude_code.max_minutes"]).toBe(target);
  } finally {
    const r = await request.put("/api/settings", { data: { settings: { "app.when_closed": closedBefore ?? "", "claude_code.max_minutes": minutesBefore ?? 30 } } });
    expect(r.ok()).toBeTruthy();
  }
});

test("a time limit out of range typed over the value and saved at once saves nothing; a valid one is saved", async ({ page, request }) => {
  await standIns(page, () => READY);
  const before = (await (await request.get("/api/settings")).json()).settings["claude_code.max_minutes"];
  const shown = String(before ?? 30);
  const target = Number(before) === 45 ? 50 : 45;
  // V13 (ai-bridge-4): the server takes only an executable file called claude, so the other path is one, made for this test
  const otherPath = path.join(DIR, "claude-program-other", "claude");
  makeProgram(otherPath);
  let puts = 0;
  page.on("request", (r) => { if (new URL(r.url()).pathname === "/api/settings" && r.method() === "PUT") puts++; });
  try {
    await page.goto("/settings#claude-code");
    const field = page.getByTestId("claude-code-max-minutes");
    const save = page.getByRole("button", { name: "Save changes" });
    await expect(field).toHaveValue(shown);
    // another change waits to be saved, so that the press would have something to send
    await page.getByTestId("claude-code-path").fill(otherPath);

    // the field is selected and 700 typed over it; Save is pressed without leaving the field first
    await field.selectText();
    await field.pressSequentially("700");
    await expect(field).toHaveValue("700");
    await save.click();
    await expect(page.getByTestId("max-minutes-note")).toContainText(`Whole minutes from 1 to 600 only: the field was put back to ${shown}.`);
    await expect(field).toHaveValue(shown);
    await page.waitForTimeout(500);
    expect(puts, "that press of Save sent nothing").toBe(0);
    await expect(page.getByText("Settings saved")).toHaveCount(0);
    const now = (await (await request.get("/api/settings")).json()).settings;
    expect(now["claude_code.max_minutes"]).toBe(before);
    expect(now["claude_code.path"]).toBe(NO_PROGRAM);
    // the note stays until the field is edited again
    await page.waitForTimeout(300);
    await expect(page.getByTestId("max-minutes-note")).toBeVisible();

    // a valid value typed over it is saved by the press, with the change that waited
    await field.selectText();
    await field.pressSequentially(String(target));
    await expect(page.getByTestId("max-minutes-note")).toHaveCount(0);
    const put = page.waitForRequest((r) => new URL(r.url()).pathname === "/api/settings" && r.method() === "PUT");
    await save.click();
    expect((await put).postDataJSON().settings).toEqual({ "claude_code.path": otherPath, "claude_code.max_minutes": target });
    await expect(page.getByText("Settings saved")).toBeVisible();
    expect(puts).toBe(1);
    expect((await (await request.get("/api/settings")).json()).settings["claude_code.max_minutes"]).toBe(target);
    await expect(field).toHaveValue(String(target));
  } finally {
    const r = await request.put("/api/settings", { data: { settings: { "claude_code.max_minutes": before ?? 30 } } });
    expect(r.ok()).toBeTruthy();
    // the path is put back the way it was set before all the tests: to a program that has gone (the server refuses a missing one)
    await setGoneProgram(request);
    fs.rmSync(otherPath, { force: true });
  }
});

test("a server that no Mac application concerns: the engine topic names neither the Mac application nor a terminal", async ({ page }) => {
  await standIns(page, () => READY);
  let applies = false;
  await changed(page, DESKTOP, (d) => { d.desktop = false; d.when_closed.applies = applies; });
  await page.goto("/status");
  const engine = page.getByTestId("status-engine");
  await expect(engine).toContainText("Running: version");
  await expect(engine).toContainText("It runs as a server (strata serve).");
  await expect(engine).not.toContainText("Mac application");
  await expect(engine).not.toContainText("terminal");

  // where the choice applies, the sentence stays as it was
  applies = true;
  await page.reload();
  await expect(page.getByTestId("status-engine")).toContainText("It was started from a terminal (strata serve), not by the Mac application.");
});

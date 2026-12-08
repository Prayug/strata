/* The real thing, on purpose and by hand: the website asks the Claude Code program installed on this computer.

   This is NOT part of `pnpm e2e` and never runs in CI. It uses your own Claude sign-in and your plan's allowance, and it
   takes minutes. It refuses to run on the application's own data folder, or inside it: give it a COPY.

     STRATA_REAL_DATA=/path/to/a/copy/of/data PW_CHANNEL=chrome pnpm exec playwright test -c e2e-real/real.config.ts

   The folders refused are the repository's data/ and the folder the application itself would use (its STRATA_DATA_DIR
   when its .env sets one), learned by asking the backend once; if that question fails, only data/ is refused. They are
   compared by device and inode, the given folder and each folder above it, so that another spelling of the same folder
   (another letter case on a case-insensitive volume, a link) is refused too.

   The server it starts gets this shell's environment WITHOUT any variable whose name looks like a credential (KEY, TOKEN,
   SECRET, PASSWORD, PASSWD, CREDENTIAL or AUTH, in any letter case), so a provider key exported in the shell does not
   reach it. It reads no .env file (no provider key is needed: the questions use the prices already stored), never runs
   the background collector, and is not in offline mode (STRATA_OFFLINE=0 is set explicitly), because the Claude Code
   program must be allowed to run. `pnpm build` first.

   One test needs more and is skipped without it: fetching the recorded prices a withheld backtest is missing. Give it the
   result's id (REAL_WITHHELD=<id>, a result in the COPY) and let the server find the data provider's key where the
   application keeps it:
   - REAL_DOTENV=1 when it is in the application's own .env. The server then loads that WHOLE .env, every line this file
     does not set itself (other STRATA_ settings too); the data folder, the collector and STRATA_OFFLINE=0 stay as set here.
   - REAL_KEYCHAIN=1 when it was entered in Settings and is in the operating system's credential store: the server then
     uses that store as the application does. At start-up the server moves any key still kept in the database's settings
     table (rows named 'secret.%', from older versions) into the credential store, which would overwrite the owner's
     entries there; so with REAL_KEYCHAIN=1 it refuses to start while the copy's database holds such rows (they are
     counted, never read). Without REAL_KEYCHAIN the server is held to a file in the copy, which has no key.
   It downloads only those contract-days, into the copy. */
import { defineConfig } from "@playwright/test";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repo = path.resolve(__dirname, "../..");
const backend = path.join(repo, "backend");
const venv = path.join(backend, ".venv/bin/python");
const python = process.env.STRATA_PYTHON || (fs.existsSync(venv) ? venv : "python");
const PORT = Number(process.env.REAL_PORT || 8791);

const given = process.env.STRATA_REAL_DATA || "";
if (!given) throw new Error("Set STRATA_REAL_DATA to a COPY of the data folder (see the note at the top of this file).");
// realpathSync.native gives the folder's own spelling (the JavaScript version keeps the letter case it was given)
const dataDir = fs.realpathSync.native(path.resolve(given));

/** The data folder the application itself would use, asked of the backend (it reads its own .env; this file reads none),
    or "" when the question fails. */
function appDataDir(): string {
  const env: Record<string, string> = {};
  for (const [k, v] of Object.entries(process.env)) if (v !== undefined && k !== "STRATA_DATA_DIR" && k !== "STRATA_NO_DOTENV") env[k] = v;
  const r = spawnSync(python, ["-c", "from strata.config import get_settings; print(get_settings().data_dir)"],
    { cwd: backend, env, encoding: "utf8", timeout: 60_000 });
  const line = r.status === 0 ? (r.stdout || "").trim().split("\n").pop() || "" : "";
  return line && path.isAbsolute(line) ? line : "";
}

/** True when `dir` is the folder `guarded`, or inside it: the device and inode of `dir` and of each folder above it are
    compared with those of `guarded`. A folder that does not exist guards nothing. */
function within(dir: string, guarded: string): boolean {
  let g: fs.Stats;
  try { g = fs.statSync(guarded); } catch { return false; }
  for (let cur = dir; ; cur = path.dirname(cur)) {
    const s = fs.statSync(cur);
    if (s.dev === g.dev && s.ino === g.ino) return true;
    if (path.dirname(cur) === cur) return false;
  }
}

const appDir = appDataDir();
if (!appDir) console.warn("The application's own data folder could not be learned from the backend; only the repository's data/ is refused.");
for (const guarded of [path.join(repo, "data"), appDir].filter(Boolean)) {
  if (within(dataDir, guarded)) {
    throw new Error("STRATA_REAL_DATA is the application's own data folder, or inside it. This test writes conversations and results: give it a copy.");
  }
}

// With the operating system's credential store, the server would move every 'secret.%' row of the copy's settings table
// into it at start-up, overwriting the owner's entries there. The rows are counted, never read.
if (process.env.REAL_KEYCHAIN === "1") {
  const count = spawnSync(python, ["-c", [
    "import pathlib, sqlite3, sys",
    "p = pathlib.Path(sys.argv[1])",
    "n = 0",
    "if p.is_file():",
    "    con = sqlite3.connect(p.as_uri() + '?mode=ro', uri=True)",
    "    has = con.execute(\"SELECT count(*) FROM sqlite_master WHERE type='table' AND name='settings'\").fetchone()[0]",
    "    n = con.execute(\"SELECT count(*) FROM settings WHERE key LIKE 'secret.%'\").fetchone()[0] if has else 0",
    "print(n)",
  ].join("\n"), path.join(dataDir, "app.db")], { cwd: backend, encoding: "utf8", timeout: 60_000 });
  const said = count.status === 0 ? (count.stdout || "").trim() : "";
  const n = /^\d+$/.test(said) ? Number(said) : NaN;
  if (Number.isNaN(n)) {
    throw new Error("REAL_KEYCHAIN=1: the copy's database could not be checked for keys kept in its settings table, so the test does not start.");
  }
  if (n > 0) {
    throw new Error(`REAL_KEYCHAIN=1: the copy's database still holds ${n} key${n === 1 ? "" : "s"} in its settings table (rows named 'secret.%'). `
      + "At start-up the server would move them into the operating system's credential store, overwriting the entries there. "
      + "Remove those rows from the copy, or run without REAL_KEYCHAIN.");
  }
}

// the server's environment: this shell's, without anything whose name looks like a credential
const CREDENTIAL = /KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|AUTH/i;
const shellEnv: Record<string, string> = {};
for (const [k, v] of Object.entries(process.env)) if (v !== undefined && !CREDENTIAL.test(k)) shellEnv[k] = v;
const out = process.env.REAL_OUT || path.join(dataDir, "..", "real-e2e-out");
process.env.REAL_OUT = out;
process.env.REAL_DATA_DIR = dataDir;

export default defineConfig({
  testDir: ".",
  testMatch: "real.spec.ts",
  outputDir: path.join(out, "playwright"),
  timeout: 25 * 60_000,
  expect: { timeout: 30_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: "list",
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    viewport: { width: 1280, height: 900 },
    actionTimeout: 60_000,   // no single click or read may wait out the whole test
    channel: process.env.PW_CHANNEL || undefined,
    trace: "off",
    screenshot: "off",
  },
  webServer: {
    command: `"${python}" -m strata.cli serve --port ${PORT}`,
    cwd: backend,
    url: `http://127.0.0.1:${PORT}/api/health`,
    timeout: 120_000,
    reuseExistingServer: false,
    env: { ...shellEnv, STRATA_DATA_DIR: dataDir, STRATA_COLLECTOR: "0", STRATA_OFFLINE: "0",
      ...(process.env.REAL_KEYCHAIN === "1" ? {} : { STRATA_SECRET_STORE: "file" }),
      ...(process.env.REAL_DOTENV === "1" ? {} : { STRATA_NO_DOTENV: "1" }),
      STRATA_FRONTEND_DIST: path.resolve(__dirname, "../dist") } as Record<string, string>,
  },
});

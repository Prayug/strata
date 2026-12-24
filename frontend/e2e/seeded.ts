/* The stored results several of these files look at: one study and three backtests of the made-up symbol XYZ over ten days (backend/tests/
   e2e_seed.py --v12), calculated by the project's own command line into the running server's throw-away folder. Storing them a second time
   changes nothing, so a file can run on its own or after the others. */
import { expect, type APIRequestContext } from "@playwright/test";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const DIR = process.env.E2E_DATA_DIR!;
export const backend = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../backend");
const venv = path.join(backend, ".venv/bin/python");
export const python = process.env.STRATA_PYTHON || (fs.existsSync(venv) ? venv : "python");

/** the ids: how often the close is above the open; a call every day; a call only after an up day; a put every day */
export interface Seeded { study: string; call: string; afterRise: string; put: string }

export async function seeded(request: APIRequestContext): Promise<Seeded> {
  execFileSync(python, ["-m", "tests.e2e_seed", "--v12", DIR], { cwd: backend, stdio: "pipe", timeout: 280_000 });
  const r = await request.get("/api/lib/entries?q=XYZ&limit=100");
  expect(r.ok()).toBeTruthy();
  const refs: string[] = (await r.json()).entries.map((e: any) => e.ref).filter((x: string) => x.startsWith("result:"));
  const all: any[] = await Promise.all(refs.map(async (x) => (await request.get(`/api/lib/results/${x.slice(7)}`)).json()));
  // results of other tests over the same symbol have a period of their own; the seeded ones run over every stored day
  const own = all.filter((h) => !h.plan?.period?.start && !h.plan?.period?.end);
  const tests = own.filter((h) => h.kind === "backtest"), afterRise = tests.find((h) => (h.plan?.entry?.where ?? []).length > 0)?.id;
  const right = (x: string) => tests.find((h) => h.id !== afterRise && JSON.stringify(h.plan).includes(`"right":"${x}"`))?.id;
  const found = { study: own.find((h) => h.kind === "study")?.id, call: right("call"), afterRise, put: right("put") };
  expect(Object.values(found).every(Boolean), "the seed holds the study and the three backtests").toBeTruthy();
  return found as Seeded;
}

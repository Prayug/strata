/* `pnpm unit`: the quick tests of what the pages work out by themselves (formats, plan edits, addresses, lists, clocks), without a browser
   and without an extra test library. Vite, which also builds the application, bundles every file named *.test.ts under src into a temporary folder, and
   Node's own test runner runs them there. Name a part of a path to run only the files that hold it: `pnpm unit futures`. */
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { build } from "vite";

const root = path.dirname(fileURLToPath(import.meta.url)), src = path.join(root, "src"), only = process.argv.slice(2);
const files = fs.readdirSync(src, { recursive: true }).map(String).filter((f) => f.endsWith(".test.ts") && (!only.length || only.some((o) => f.includes(o))));
if (!files.length) { console.error("No test file was found."); process.exit(1); }
const out = fs.mkdtempSync(path.join(os.tmpdir(), "strata-unit-"));
let code = 1;
try {
  await build({
    configFile: false, root, logLevel: "error", resolve: { alias: { "@": src } }, ssr: { noExternal: true },
    build: { ssr: true, outDir: out, emptyOutDir: true, minify: false, sourcemap: "inline", rollupOptions: { input: Object.fromEntries(files.map((f) => [f.replace(/\.ts$/, "").replaceAll(path.sep, "-"), path.join(src, f)])), output: { entryFileNames: "[name].mjs", chunkFileNames: "shared-[hash].mjs" } } },
  });
  // a zone of its own, so that a test reads the same on every computer: Los Angeles changes its clocks on other days than London
  code = spawnSync(process.execPath, ["--enable-source-maps", "--test", ...files.map((f) => path.join(out, `${f.replace(/\.ts$/, "").replaceAll(path.sep, "-")}.mjs`))], { stdio: "inherit", env: { ...process.env, TZ: "America/Los_Angeles" } }).status ?? 1;
} finally { fs.rmSync(out, { recursive: true, force: true }); }
process.exit(code);

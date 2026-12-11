import { createRequire } from "node:module";
const require = createRequire("<repo>/frontend/package.json");
const { chromium } = require("@playwright/test");
const [base, path, sel] = process.argv.slice(2);
const browser = await chromium.launch({ channel: "chrome" });
const ctx = await browser.newContext({ viewport: { width: 1480, height: 920 } });
const page = await ctx.newPage();
for (let round = 0; round < 2; round++) {
  const reqs = new Map(); let t0 = 0;
  const onReq = (r) => reqs.set(r, { url: r.url().replace(base, ""), s: performance.now() - t0, type: r.resourceType() });
  const onEnd = (r) => { const x = reqs.get(r); if (x) x.e = performance.now() - t0; };
  page.on("request", onReq); page.on("requestfinished", onEnd); page.on("requestfailed", onEnd);
  t0 = performance.now();
  const loadP = page.goto(base + path, { waitUntil: "load" }).then(() => performance.now() - t0);
  const selT = await page.waitForSelector(sel, { state: "visible", timeout: 30000 }).then(() => performance.now() - t0);
  const loadT = await loadP;
  await page.waitForTimeout(700);
  const nav = await page.evaluate(() => { const n = performance.getEntriesByType("navigation")[0]; return { dcl: n.domContentLoadedEventEnd, load: n.loadEventEnd }; });
  console.log(`== round ${round} (${round ? "files cached" : "empty cache"}): selector visible at ${selT.toFixed(0)} ms; goto(load) resolved at ${loadT.toFixed(0)} ms; browser: DOMContentLoaded ${nav.dcl.toFixed(0)}, load ${nav.load.toFixed(0)}`);
  const rows = [...reqs.values()].sort((a, b) => a.s - b.s);
  for (const r of rows) console.log(`  ${r.s.toFixed(0).padStart(5)} -> ${(r.e ?? -1).toFixed(0).padStart(5)}  ${r.type.padEnd(10)} ${r.url.slice(0, 90)}`);
  page.off("request", onReq); page.off("requestfinished", onEnd); page.off("requestfailed", onEnd);
}
await browser.close();

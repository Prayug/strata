/* The older notebook (/ask/:sid). The first page hands no question to it unless its reader chooses so, so a test of the notebook opens one
   the way that choice does: a session of its own, with the question waiting for the page. */
import type { Page } from "@playwright/test";

export async function openNotebook(page: Page, text: string): Promise<void> {
  await page.goto("/library");
  await page.goto(await page.evaluate(async (t) => {
    const s = await (await fetch("/api/ai/sessions", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ title: t.slice(0, 70) }) })).json();
    sessionStorage.setItem(`v8-first-${s.id}`, t);
    return `/ask/${s.id}`;
  }, text));
}

import type { Page } from "@playwright/test";

/** Opens the parts of a page that open in place, by their test ids, and waits until each is drawn. */
export async function open(page: Page, ...ids: string[]) {
  for (const id of ids) {
    const part = page.getByTestId(id);
    await part.waitFor();
    if (!(await part.evaluate((d) => (d as HTMLDetailsElement).open))) await part.locator("summary").first().click();
  }
}

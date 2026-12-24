/* The frame around every page. */
import { expect, test } from "@playwright/test";

test("one live stream for the window, however many parts of the page follow the library", async ({ page }) => {
  let opened = 0;
  page.on("request", (r) => { if (r.url().endsWith("/api/lib/stream")) opened += 1; });
  await page.goto("/");
  await expect(page.getByTestId("home")).toBeVisible();
  await page.getByTestId("nav-library").click();
  await expect(page.getByTestId("library")).toBeVisible();
  await page.getByTestId("nav-ask").click();
  await expect(page.getByTestId("home")).toBeVisible();
  expect(opened).toBe(1);
});

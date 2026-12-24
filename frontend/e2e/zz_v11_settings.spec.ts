/* V11: Settings says how much of the hosted-model spending limit is used (data-testid="spend-used"), from the server's own
   figures (GET /api/settings: llm.spend). The line is checked against those figures, then the limit is changed and saved in
   the page and the line is checked again. V14: the line sits in the part "Other AI models", which the address #models opens. No hosted provider is selected and no model is called; the seeded store records no
   hosted usage, so the amount used is whatever the server reports (zero there). The limit is set back to what it was. */
import { expect, test } from "@playwright/test";

const money = (v: number) => `$${v.toFixed(2)}`;
let original: number | null = null;

test.afterAll(async ({ request }) => {
  if (original !== null) await request.put("/api/settings", { data: { settings: { "llm.spend_limit_usd": original } } });
});

test("the spending line shows the server's figures and follows the limit after saving", async ({ page, request }) => {
  const before = await (await request.get("/api/settings")).json();
  original = Number(before.settings["llm.spend_limit_usd"] ?? 0);
  const spend = before.llm.spend;
  expect(spend.days).toBe(30);

  await page.goto("/settings#models");
  const line = page.getByTestId("spend-used");
  const field = page.getByTestId("spend-limit");
  const save = page.getByRole("button", { name: "Save changes" });
  const saved = async (v: string) => {
    await field.fill(v);
    const put = page.waitForResponse((r) => r.url().endsWith("/api/settings") && r.request().method() === "PUT");
    await save.click();
    const body = await (await put).json();
    expect(Number(body.settings["llm.spend_limit_usd"])).toBe(Number(v));
    return body.llm.spend;
  };

  // as found
  await expect(line).toBeVisible();
  if (spend.limit > 0) await expect(line).toContainText(`About ${money(spend.usd)} of ${money(spend.limit)} used in the last 30 days (estimated from the token counts the providers reported).`);
  else await expect(line).toContainText("No limit is set, so hosted models are not called.");

  // a limit of 12.50 (the save button only acts on a change, so a different value if that is the limit already)
  const v1 = original === 12.5 ? 13.25 : 12.5;
  const s1 = await saved(String(v1));
  expect(s1.limit).toBe(v1);
  await expect(line).toContainText(`About ${money(s1.usd)} of ${money(v1)} used in the last 30 days (estimated from the token counts the providers reported).`);
  await expect(line).not.toContainText("No limit is set");

  // no limit
  const s0 = await saved("0");
  expect(s0.limit).toBe(0);
  await expect(line).toContainText("No limit is set, so hosted models are not called.");
  await expect(line).not.toContainText(`of ${money(v1)}`);

  // the unpriced-model sentence appears exactly when the server names such models
  if (s0.unpriced_models.length) await expect(line).toContainText("without a usable price");
  else await expect(line).not.toContainText("without a usable price");

  // V14: what is no amount in whole cents is said under the box and changes nothing, typed key by key as well ("4", ",", "5", "0" used to
  // become 450): the box shows the limit in force again when it is left
  for (const [refused, why] of [["4,50", "4,50 has a comma where a point belongs. Write 4.50."], ["1e3", "1e3 is not a number."], ["abc", "abc is not a number."], ["4.005", "whole cents, not 4.005"]]) {
    await field.fill("");
    await field.pressSequentially(refused);
    await expect(save).toBeDisabled(); // nothing changed, so there is nothing to save
    await field.blur();
    await expect(page.locator(".fld", { has: field })).toContainText(why);
    await expect(field).toHaveValue("0");
  }
  await field.fill(" $4.50 ");
  const put = page.waitForResponse((r) => r.url().endsWith("/api/settings") && r.request().method() === "PUT");
  await save.click();
  const s45 = (await (await put).json()).llm.spend;
  expect(s45.limit).toBe(4.5);
  await expect(line).toContainText(`of ${money(4.5)} used in the last 30 days`);

  // back to what it was, through the API only (V11, after the evaluation): the field keeps two decimals, so an original with more
  // (4.005, saved through the API) could not be typed back exactly. The line then shows the limit the server sends, in cents.
  const back = await request.put("/api/settings", { data: { settings: { "llm.spend_limit_usd": original } } });
  expect(back.ok()).toBeTruthy();
  expect(Number((await back.json()).settings["llm.spend_limit_usd"])).toBe(original);
  const after = (await (await request.get("/api/settings")).json()).llm.spend;
  await page.reload();
  if (after.limit > 0) await expect(line).toContainText(`of ${money(after.limit)} used in the last 30 days`);
  else await expect(line).toContainText("No limit is set");
  original = null;
});

/* The seeded store has no hosted usage, so the "used up", "just under" and "without a usable price" sentences cannot come from
   real figures here. This test lets the real GET /api/settings answer and replaces only its llm.spend part with fixed figures,
   then checks how the page words them. It checks the page's wording only, not the server's arithmetic (that is
   backend/tests/test_v11_spend.py). Nothing is saved. */
test("the spending line words a used-up limit, a near-limit amount and unpriced models", async ({ page }) => {
  let spend: any = null;
  await page.route((u) => new URL(u).pathname === "/api/settings", async (route) => {
    if (route.request().method() !== "GET" || !spend) return route.continue();
    const res = await route.fetch();
    const body = await res.json();
    body.llm.spend = spend;
    await route.fulfill({ response: res, json: body });
  });
  const line = page.getByTestId("spend-used");
  const show = async (s: any) => { spend = s; await page.goto("/settings#models"); await page.reload(); await expect(line).toBeVisible(); };

  await show({ usd: 6, days: 30, limit: 4, unpriced_models: ["openai:gpt-x"] });
  await expect(line).toContainText("About $6.00 of $4.00 used in the last 30 days (estimated from the token counts the providers reported).");
  await expect(line).toContainText("The limit is used up: hosted models are not called until it is raised or earlier use falls outside the last 30 days.");
  await expect(line).toContainText("1 model without a usable price is costed on the high side: openai:gpt-x.");

  await show({ usd: 4, days: 30, limit: 4, unpriced_models: [] });
  await expect(line).toContainText("About $4.00 of $4.00 used");
  await expect(line).toContainText("The limit is used up");
  await expect(line).not.toContainText("without a usable price");

  await show({ usd: 3.996, days: 30, limit: 4, unpriced_models: ["anthropic:m-a", "openai:m-b"] });
  await expect(line).toContainText("Just under $4.00 of $4.00 used in the last 30 days");
  await expect(line).not.toContainText("used up");
  await expect(line).toContainText("2 models without a usable price are costed on the high side: anthropic:m-a, openai:m-b.");

  await show({ usd: 2.5, days: 30, limit: 0, unpriced_models: [] });
  await expect(line).toContainText("No limit is set, so hosted models are not called. About $2.50 was used in the last 30 days");
  await expect(line).not.toContainText("used up");

  // V11, after the evaluation: the server's record of use could not be read (usd null); its guard then refuses hosted calls
  await show({ usd: null, days: 30, limit: 4, unpriced_models: [], error: "the record of hosted-model use could not be read" });
  await expect(line).toContainText("The amount used in the last 30 days could not be read, so hosted models are not called until it can be.");
  await expect(line).not.toContainText("$0.00");

  // V11, after the evaluation: a limit that is not a finite number above zero is no limit, as the guard counts it (the server sends
  // 0 for one; null is what an infinite limit became in JSON), and a negative amount used is shown as unknown, as the guard refuses it
  await show({ usd: 2.5, days: 30, limit: null, unpriced_models: [] });
  await expect(line).toContainText("No limit is set, so hosted models are not called. About $2.50 was used in the last 30 days");
  await show({ usd: -8, days: 30, limit: 4, unpriced_models: [] });
  await expect(line).toContainText("The amount used in the last 30 days could not be read, so hosted models are not called until it can be.");
  await expect(line).not.toContainText("$-8.00");
});

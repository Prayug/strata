/* V13, a study's page (pages/v12/StudyView.tsx, SessionSheet.tsx) after the simulated users of round r1 (triage A9, B2):
   - a study with groups shows each measure's own figure per group with its 95% range, how that range was worked out, and the
     difference between the groups with its chance figure or the reason none is given (MeasureView.groups / .difference);
   - without those fields (a server that does not send them yet) a further measure's pooled figure is labelled as every
     session ("All sessions"), and the server's own per-group headline is shown, never the pooled range alone;
   - a statistics measure shows every stored figure of its spread, and the method of its range;
   - years and weekdays of a handful of sessions say how many they hold, and no lowest-to-highest year is quoted from them;
   - a chance figure carries a plain reading; a page that compares groups never says "the study had no conditions";
   - a session with no one-minute bars shows its daily record when the server sends it.
   Every view here is a SYNTHETIC fixture served with page.route (made-up numbers, symbol XYZ); no engine run is needed. */
import { expect, test, type Page } from "@playwright/test";

const METHOD_A = "whole 3-week blocks taken as the independent draws, 40 of them, with a cluster-robust standard error (synthetic)";
const METHOD_B = "whole 3-week blocks taken as the independent draws, 300 of them, with a cluster-robust standard error (synthetic)";

function statsFigure(n: number, mean: number, lo: number, hi: number, method: string) {
  return { type: "statistics", n, mean, median: mean - 0.1, std: 2.5, min: -9.5, max: 8.25, percentiles: { 10: -2.5, 25: -1, 75: 1.5, 90: 2.75 },
    share_positive: 0.6, share_negative: 0.39, share_zero: 0.01, no_value: 2, mean_interval_95: [lo, hi], interval_method: method };
}
function freqFigure(k: number, n: number, percent: number, ci: [number, number], method: string) {
  return { type: "frequency", k, n, percent, interval_95: ci, interval_method: method };
}

/** A SYNTHETIC grouped study view: a statistics measure and a frequency measure, two groups. `withGroups` false drops the
    per-measure groups (the shape a server without them sends). */
function groupedView(id: string, withGroups: boolean) {
  const m0: any = { index: 0, label: "the average of the percent change to the close five sessions later", type: "statistics", status: "confirmed",
    headline: "XYZ. down days: average +0.80% (100 sessions); other days: average +0.17% (900 sessions).",
    figure: statsFigure(1000, 0.23, 0.05, 0.41, METHOD_B), by_year: null, by_weekday: null, values: null, value_kind: "percent" };
  const m1: any = { index: 1, label: "how often the close five sessions later is above this session's close", type: "frequency", status: "confirmed",
    headline: "XYZ. down days: 61.0% (61 of 100); other days: 57.0% (513 of 900). The difference is 4.0 percentage points.",
    figure: freqFigure(574, 1000, 57.4, [54.1, 60.7], METHOD_B), by_year: [{ year: 2020, k: 300, n: 500, percent: 60 }, { year: 2021, k: 274, n: 500, percent: 54.8 }],
    by_weekday: null, values: null, value_kind: null };
  if (withGroups) {
    m0.groups = [{ label: "down days", figure: statsFigure(100, 0.8, 0.31, 1.29, METHOD_A) },
      { label: "other days", figure: statsFigure(900, 0.17, 0.07, 0.26, METHOD_B) }];
    m0.difference = { between: ["down days", "other days"], difference_of_means: 0.63, p_value: null, p_value_withheld: "the outcome spans 5 sessions (synthetic)" };
    m1.groups = [{ label: "down days", figure: freqFigure(61, 100, 61, [51.2, 70.1], METHOD_A) },
      { label: "other days", figure: freqFigure(513, 900, 57, [53.6, 60.3], METHOD_B) }];
    m1.difference = { between: ["down days", "other days"], difference_points: 4.0, p_value: 0.42 };
  }
  return {
    id, kind: "study", question: "SYNTHETIC: after a down day, is XYZ higher five sessions later?", symbol: "XYZ", status: "confirmed",
    created: "2026-12-11T00:00:00Z", engine_version: "7.2.1", headline: "synthetic", reading: "synthetic", parts: [], assumptions: [], conventions: [],
    notes: [], check: null, answer: { short: ["down days: an average of +0.80% (100 sessions). other days: an average of +0.17% (900 sessions)."] },
    plan: { symbol: "XYZ", groups: [{ label: "down days" }, { label: "other days" }] }, stale: null, neighbours: [], unconfirmed: null, backtest: null,
    study: {
      sessions: { in_period: 1000 }, conditions: [], selected: 1000, not_evaluable: 0, measures: [m0, m1],
      insight: { findings: [], groups: [
        { label: "down days", definition: "sessions that closed lower", type: "statistics", k: null, n: 100, percent: null, interval_95: null, value: "+0.80%", small: false },
        { label: "other days", definition: "every other session", type: "statistics", k: null, n: 900, percent: null, interval_95: null, value: "+0.17%", small: false },
      ] },
    },
  };
}

/** A SYNTHETIC one-measure frequency study with thin years and weekdays and a chance figure. */
function thinView(id: string) {
  return {
    id, kind: "study", question: "SYNTHETIC: how often does XYZ recover within a week?", symbol: "XYZ", status: "confirmed",
    created: "2026-12-11T00:00:00Z", engine_version: "7.2.1", headline: "synthetic", reading: "synthetic", parts: [], assumptions: [], conventions: [],
    notes: [], check: null, answer: { short: [] }, plan: { symbol: "XYZ" }, stale: null, neighbours: [], unconfirmed: null, backtest: null,
    study: {
      sessions: { in_period: 2001 }, conditions: [{ text: "a 5% swing", true: 140, false: 1860, unknown: 0 }], selected: 140, not_evaluable: 1,
      measures: [{ index: 0, label: "how often the close a week later is above", type: "frequency", status: "confirmed", headline: "synthetic",
        figure: { type: "frequency", k: 63, n: 140, percent: 45, against_other_sessions: { other_k: 930, other_n: 1860, other_percent: 50, difference_points: -5, p_value: 0.31 } },
        by_year: [{ year: 2001, k: 1, n: 1, percent: 100 }, { year: 2002, k: 0, n: 2, percent: 0 }, { year: 2003, k: 30, n: 70, percent: 42.9 }, { year: 2004, k: 32, n: 67, percent: 47.8 }],
        by_weekday: [{ weekday: "Mon", k: 20, n: 40, percent: 50 }, { weekday: "Tue", k: 0, n: 1, percent: 0 }, { weekday: "Wed", k: 43, n: 99, percent: 43.4 }],
        values: null, value_kind: null }],
      insight: { findings: [], groups: [] },
    },
  };
}

async function serve(page: Page, views: Record<string, unknown>, bars?: unknown) {
  await page.route(/\/api\/lib\/results\/synthetic-[^/?]+(\/.*)?(\?.*)?$/, async (route) => {
    const url = new URL(route.request().url());
    const m = /\/api\/lib\/results\/(synthetic-[^/]+)(\/(.*))?$/.exec(url.pathname)!;
    if (!m[3]) return route.fulfill({ json: views[m[1]] });
    if (m[3] === "sessions") return route.fulfill({ json: { total: 1, rows: [{ date: "1993-02-18", outcome: "hit", value: null }] } });
    return route.fulfill({ status: 404, json: { detail: "synthetic fixture: not served" } });
  });
  if (bars) await page.route(/\/api\/lib\/bars\?/, (route) => route.fulfill({ json: bars }));
}

test("v13 study page: a grouped study shows each measure per group, its range, the method and the difference", async ({ page }) => {
  await serve(page, { "synthetic-grouped": groupedView("synthetic-grouped", true) });
  await page.goto("/r/synthetic-grouped");
  const groups = page.getByTestId("groups");
  await expect(groups.getByTestId("by-group")).toBeVisible();
  // the first measure: each group's average with its 95% range, as stored
  await expect(groups).toContainText("0.31% to 1.29%");
  await expect(groups).toContainText("0.07% to 0.26%");
  await expect(groups.getByTestId("group-difference")).toContainText("0.63 percentage points higher");
  await expect(groups.getByTestId("group-difference")).toContainText("No chance figure is given: the outcome spans 5 sessions (synthetic).");
  // the methods differ (40 against 300 blocks): one line each, behind a disclosure that names them
  await groups.getByRole("button", { name: "How each 95% range was worked out" }).click();
  await expect(groups).toContainText(METHOD_A);
  // the further measure: per-group shares with ranges, the difference and its chance figure in words
  const more = page.getByTestId("more-measure");
  await expect(more.getByTestId("by-group")).toContainText("61 of 100");
  await expect(more.getByTestId("by-group")).toContainText("51.2% to 70.1%");
  await expect(more.getByTestId("group-difference")).toContainText("the share was 4.0 points higher");
  await expect(more.getByTestId("group-difference")).toContainText("about 42 times in 100 by chance if both had the same underlying rate. So a gap this size could easily be luck.");
  // its pooled figure is a row of the table named "All sessions", never left to read as a group's (V13 w5, triage rank 8)
  await expect(more.getByTestId("by-group").getByRole("row").filter({ hasText: "All sessions" })).toContainText("57.4% (574 of 1,000)");
  await expect(more.getByTestId("by-group").getByRole("row").filter({ hasText: "All sessions" })).toContainText("54.1% to 60.7%");
  await expect(more.getByTestId("more-range")).toHaveCount(0);
  await expect(more.getByRole("button", { name: "By year, all sessions (the groups together)" })).toBeVisible();
  // a page that compares groups does not say the study had no conditions
  await expect(page.getByTestId("left-out")).toContainText("Beyond the groups' own definitions");
  await expect(page.getByTestId("left-out")).not.toContainText("The study had no conditions");
});

test("v13 study page: without per-group fields a further measure shows the server's group headline and a labelled pooled range", async ({ page }) => {
  await serve(page, { "synthetic-pooled": groupedView("synthetic-pooled", false) });
  await page.goto("/r/synthetic-pooled");
  const more = page.getByTestId("more-measure");
  await expect(more.getByTestId("more-group-headline")).toHaveText("XYZ. down days: 61.0% (61 of 100); other days: 57.0% (513 of 900). The difference is 4.0 percentage points.");
  await expect(more.getByTestId("more-range")).toContainText("All sessions, the groups together: its share was 57.4%");
  await expect(more.getByTestId("more-range")).toContainText(`How the 95% range was worked out: ${METHOD_B}.`);
  await expect(more).not.toContainText("Its 95% range is");
});

test("v13 study page: a statistics measure shows every stored figure of its spread and its method", async ({ page }) => {
  const v: any = groupedView("synthetic-stats", false);
  v.study.insight.groups = [];
  v.plan = { symbol: "XYZ" };
  v.study.measures = [v.study.measures[0]];
  await serve(page, { "synthetic-stats": v });
  await page.goto("/r/synthetic-stats");
  const figs = page.getByTestId("statistics-figures");
  for (const t of ["Standard deviation", "2.50%", "10th percentile", "-2.50%", "90th percentile", "2.75%", "Above zero", "60.0%",
    "95% range of the average", "0.05% to 0.41%", "Sessions with no value (left out)"]) await expect(figs).toContainText(t);
  await expect(figs).toContainText(`How the 95% range was worked out: ${METHOD_B}.`);
});

test("v13 study page: thin years and weekdays say their counts; a chance figure has a plain reading", async ({ page }) => {
  await serve(page, { "synthetic-thin": thinView("synthetic-thin") });
  await page.goto("/r/synthetic-thin");
  const year = page.getByTestId("by-year");
  await expect(year).toContainText("2 of the 4 years hold fewer than 20");
  // the lowest and highest year are quoted only from years of 20 or more sessions, with their counts
  await expect(year).toContainText("Among the years with 20 or more sessions it ran from 42.9% in 2003 (30 of 70) to 47.8% in 2004 (32 of 67).");
  await expect(year).not.toContainText("100.0% in 2001");
  const wd = page.getByTestId("by-weekday");
  await expect(wd).toContainText("1 of the days has fewer than 20 sessions");
  // one session left out takes a singular verb (users r1 #311)
  await expect(page.getByTestId("not-evaluable")).toContainText("1 session of the 2,001 in the period could not be judged and is left out.");
  await expect(page.getByTestId("baseline-sentence")).toContainText("about 31 times in 100 by chance if both had the same underlying rate. So a gap this size could easily be luck.");
});

test("v13 study page: a measure that lists sessions shows its rows with their own columns", async ({ page }) => {
  const v: any = thinView("synthetic-rows");
  v.study.measures.push({ index: 1, label: "the sessions themselves, with the calendar-year change", type: "rows", status: "confirmed",
    headline: "XYZ. 3 sessions meet the conditions.", by_year: null, by_weekday: null, values: null, value_kind: null,
    figure: { type: "rows", total: 3, columns: ["calendar-year change %", "year"],   // SYNTHETIC rows
      rows: [{ date: "2008-12-31", values: [-38.28055, 2008] }, { date: "2002-12-31", values: [-22.8084, 2002] }, { date: "2019-12-31", values: [28.88, 2019] }] } });
  await serve(page, { "synthetic-rows": v });
  await page.goto("/r/synthetic-rows");
  const t = page.getByTestId("more-measure").getByTestId("rows-table");
  await expect(t).toContainText("calendar-year change %");
  await expect(t).toContainText("-38.28%");
  await expect(t).toContainText("2008");
  await expect(t).toContainText("28.88%");
  await expect(page.getByTestId("more-measure")).not.toContainText("3 sessions meet the conditions");
});

test("v13 session sheet: a session with no one-minute bars shows its daily record when the server sends it", async ({ page }) => {
  // SYNTHETIC daily record
  await serve(page, { "synthetic-thin": thinView("synthetic-thin") },
    { symbol: "XYZ", date: "1993-02-18", bars: [], previous_close: 40, day: { open: 41, high: 42.5, low: 39.5, close: 42 } });
  await page.goto("/r/synthetic-thin");
  await page.getByTestId("session-row").first().click();
  const sheet = page.getByTestId("session-sheet");
  // round r2 A12/D11 (w7-studypage): the day line names its kind of price ("Daily record", "official close") and the change is the official
  // close against the previous official close, so the shown prices reproduce the change; the figures are the fixture's, unchanged
  await expect(sheet.getByTestId("session-day")).toContainText("Daily record: open $41.00, high $42.50, low $39.50, official close $42.00");
  await expect(sheet.getByTestId("session-day")).toContainText("from the previous official close of $40.00");
  await expect(sheet).toContainText("the line above is its daily record");
});

/* The details of a study's page (src/app/result/StudyBody.tsx and the parts of pages/v12/StudyView.tsx it opens in place), kept from the versions
   before: a study that compares groups gives each measure's own figure for each group with its range, how the range was worked out, and the
   difference with its chance figure or the reason none is given; the groups together are always labelled as that; years and weekdays of a
   handful of days say how few they are; a day without one-minute bars shows its daily record. Every view is a made-up record served by
   page.route (symbol XYZ), so these check what the page does with what the server sends. */
import { expect, test, type Page } from "@playwright/test";
import { open } from "./open";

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

test("a grouped study shows each measure per group, its range, the method and the difference", async ({ page }) => {
  await serve(page, { "synthetic-grouped": groupedView("synthetic-grouped", true) });
  await page.goto("/r/synthetic-grouped");
  const groups = page.getByTestId("study-view");
  await expect(groups.getByTestId("by-group")).toBeVisible();   // an amount by group is the first thing on the page
  // the first measure: each group's average with its 95% range, as stored
  await expect(groups).toContainText("0.31% to 1.29%");
  await expect(groups).toContainText("0.07% to 0.26%");
  await expect(groups.getByTestId("group-difference")).toContainText("0.63 percentage points higher");
  await expect(groups.getByTestId("group-difference")).toContainText("No chance figure is given: the outcome spans 5 sessions (synthetic).");
  // the methods differ (40 against 300 blocks): one line each, behind a disclosure that names them
  await groups.getByRole("button", { name: "How each 95% range was worked out" }).click();
  await expect(groups).toContainText(METHOD_A);
  // the further measure: per-group shares with ranges, the difference and its chance figure in words
  await open(page, "more-measures", "left-out-fold");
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

test("without per-group fields a further measure shows the server's group headline and a labelled pooled range", async ({ page }) => {
  await serve(page, { "synthetic-pooled": groupedView("synthetic-pooled", false) });
  await page.goto("/r/synthetic-pooled");
  await open(page, "more-measures");
  const more = page.getByTestId("more-measure");
  await expect(more.getByTestId("more-group-headline")).toHaveText("XYZ. down days: 61.0% (61 of 100); other days: 57.0% (513 of 900). The difference is 4.0 percentage points.");
  await expect(more.getByTestId("more-range")).toContainText("All sessions, the groups together: its share was 57.4%");
  await expect(more.getByTestId("more-range")).toContainText(`How the 95% range was worked out: ${METHOD_B}.`);
  await expect(more).not.toContainText("Its 95% range is");
});

test("a statistics measure shows every stored figure of its spread and its method", async ({ page }) => {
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

test("years and weekdays of a handful of days say so", async ({ page }) => {
  await serve(page, { "synthetic-thin": thinView("synthetic-thin") });
  await page.goto("/r/synthetic-thin");
  // the years are drawn, not put into a sentence: nothing on the page quotes the year of one day as the best
  await expect(page.getByTestId("study-view")).toContainText("A year with few days says little.");
  await expect(page.getByTestId("result")).not.toContainText("100.0% in 2001");
  await expect(page.getByTestId("rate-compare")).toContainText("On all the other days");
  await open(page, "by-weekday-fold", "left-out-fold");
  const wd = page.getByTestId("by-weekday");
  await expect(wd).toContainText("1 of the days has fewer than 20 sessions");
  // one session left out takes a singular verb (users r1 #311)
  await expect(page.getByTestId("not-evaluable")).toContainText("1 session of the 2,001 in the period could not be judged and is left out.");
});

test("a measure that lists sessions shows its rows with their own columns", async ({ page }) => {
  const v: any = thinView("synthetic-rows");
  v.study.measures.push({ index: 1, label: "the sessions themselves, with the calendar-year change", type: "rows", status: "confirmed",
    headline: "XYZ. 3 sessions meet the conditions.", by_year: null, by_weekday: null, values: null, value_kind: null,
    figure: { type: "rows", total: 3, columns: ["calendar-year change %", "year"],   // SYNTHETIC rows
      rows: [{ date: "2008-12-31", values: [-38.28055, 2008] }, { date: "2002-12-31", values: [-22.8084, 2002] }, { date: "2019-12-31", values: [28.88, 2019] }] } });
  await serve(page, { "synthetic-rows": v });
  await page.goto("/r/synthetic-rows");
  await open(page, "more-measures");
  const t = page.getByTestId("more-measure").getByTestId("rows-table");
  await expect(t).toContainText("calendar-year change %");
  await expect(t).toContainText("-38.28%");
  await expect(t).toContainText("2008");
  await expect(t).toContainText("28.88%");
  await expect(page.getByTestId("more-measure")).not.toContainText("3 sessions meet the conditions");
});

test("a session with no one-minute bars shows its daily record when the server sends it", async ({ page }) => {
  // SYNTHETIC daily record
  await serve(page, { "synthetic-thin": thinView("synthetic-thin") },
    { symbol: "XYZ", date: "1993-02-18", bars: [], previous_close: 40, day: { open: 41, high: 42.5, low: 39.5, close: 42 } });
  await page.goto("/r/synthetic-thin");
  const day = page.getByTestId("open-day");   // the first day of the list is open
  // round r2 A12/D11 (w7-studypage): the day line names its kind of price ("Daily record", "official close") and the change is the official
  // close against the previous official close, so the shown prices reproduce the change; the figures are the fixture's, unchanged
  await expect(day.getByTestId("session-day")).toContainText("Open $41.00, high $42.50, low $39.50, close $42.00: 5.00% above the previous close.");
  await expect(day).toContainText("No one-minute prices are stored for this day.");
});

const BASIS_SHARE = "Wilson score interval, sessions taken as independent (synthetic)";
const BASIS_MEAN = "Student t interval of the mean, sessions taken as independent (synthetic)";

function share(k: number, n: number, percent: number, ci: [number, number]) {
  return { type: "frequency", k, n, percent, interval_95: ci, interval_basis: BASIS_SHARE };
}
function amount(n: number, mean: number, lo: number, hi: number) {
  return { type: "statistics", n, mean, median: mean, std: 1, min: -3, max: 3, percentiles: {}, share_positive: 0.55, share_negative: 0.45,
    share_zero: 0, no_value: 0, mean_interval_95: [lo, hi], interval_basis: BASIS_MEAN };
}

function compared(id: string, measures: unknown[], groups: unknown[], findings: unknown[] = []) {
  return {
    id, kind: "study", question: "SYNTHETIC: red opens against the other days", symbol: "XYZ", status: "confirmed",
    created: "2026-12-11T00:00:00Z", engine_version: "7.2.2", headline: "synthetic", reading: "synthetic", parts: [], assumptions: [], conventions: [],
    notes: [], check: null, answer: { short: ["synthetic"] },
    plan: { symbol: "XYZ", groups: [{ label: "red open" }, { label: "other days" }] }, stale: null, neighbours: [], unconfirmed: null, backtest: null,
    study: { sessions: { in_period: 700 }, conditions: [], selected: 700, not_evaluable: 0, measures, insight: { findings, groups } },
  };
}

const insightGroups = [
  { label: "red open", definition: "sessions where the open is below the previous close", type: "frequency", k: 150, n: 300, percent: 50,
    interval_95: [44.4, 55.6], value: null, small: false },
  { label: "other days", definition: "every other session", type: "frequency", k: 240, n: 400, percent: 60, interval_95: [55.1, 64.7], value: null, small: false },
];

/** The view a server sends when each MeasureView carries its groups and their difference (the insight patch of w4). */
function fullView(id: string) {
  const m0 = { index: 0, label: "how often the close is above the open", type: "frequency", status: "confirmed", headline: "synthetic",
    figure: share(390, 700, 55.7, [52.0, 59.3]), by_year: null, by_weekday: null, values: null, value_kind: null,
    groups: [{ label: "red open", figure: share(150, 300, 50, [44.4, 55.6]) }, { label: "other days", figure: share(240, 400, 60, [55.1, 64.7]) }],
    difference: { between: ["red open", "other days"], difference_points: -10, p_value: 0.008, method: "z" } };
  const m1 = { index: 1, label: "the percent change from the open to the close", type: "statistics", status: "confirmed", headline: "synthetic",
    figure: amount(700, 0.02, -0.05, 0.09), by_year: null, by_weekday: null, values: null, value_kind: "percent",
    groups: [{ label: "red open", figure: amount(300, 0.05, -0.06, 0.16) }, { label: "other days", figure: amount(400, 0.0, -0.08, 0.08) }],
    difference: { between: ["red open", "other days"], difference_of_means: 0.05, p_value: 0.47, method: "welch" } };
  return compared(id, [m0, m1], insightGroups);
}

/** The view today's server sends: no groups on a MeasureView, the groups of the first measure in insight.groups and the
    server's "Group by group" finding with its chance figure. */
function insightOnlyView(id: string) {
  const m0 = { index: 0, label: "how often the close is above the open", type: "frequency", status: "confirmed", headline: "synthetic",
    figure: share(390, 700, 55.7, [52.0, 59.3]), by_year: null, by_weekday: null, values: null, value_kind: null };
  const finding = { id: "groups", tone: "plain", title: "Group by group",
    text: "It was lowest in red open (150 of 300) and highest in other days (240 of 400). If both groups had one underlying rate, a "
      + "difference of 10.0 points or more would come up less than once in 100 by chance. (synthetic)" };
  return compared(id, [m0], insightGroups, [finding]);
}

test("each measure has a table by group with the difference, the named test and an All sessions row", async ({ page }) => {
  await serve(page, { "synthetic-w5full": fullView("synthetic-w5full") });
  await page.goto("/r/synthetic-w5full");
  await open(page, "groups");
  const g = page.getByTestId("groups").getByTestId("by-group");
  await expect(g.getByRole("columnheader")).toHaveText(["Group", "Sessions", "Share", "95% range", "Difference"]);
  await expect(g.getByRole("row").filter({ hasText: "red open" })).toContainText("50.0% (150 of 300)");
  await expect(g.getByRole("row").filter({ hasText: "red open" })).toContainText("44.4% to 55.6%");
  await expect(g.getByRole("row").filter({ hasText: "red open" })).toContainText("10.0 points lower than other days");
  await expect(g.getByRole("row").filter({ has: page.getByRole("cell", { name: "other days", exact: true }) })).toContainText("the comparison");
  await expect(g.getByRole("row").filter({ hasText: "All sessions" })).toContainText("55.7% (390 of 700)");
  await expect(g.getByRole("row").filter({ hasText: "All sessions" })).toContainText("52.0% to 59.3%");
  await expect(g.getByTestId("group-difference")).toContainText("(two-proportion z-test)");
  await expect(g.getByTestId("group-pooled")).toContainText("\"All sessions\" is this measure over every session the study counted");
  await expect(g.getByTestId("group-method")).toHaveText(`How each 95% range was worked out: ${BASIS_SHARE}.`);
  // the further statistics measure: its own table by group, the difference in the average and Welch's test named
  await open(page, "more-measures");
  const more = page.getByTestId("more-measure").getByTestId("by-group");
  await expect(more.getByRole("row").filter({ hasText: "red open" })).toContainText("0.05 percentage points higher than other days");
  await expect(more.getByRole("row").filter({ hasText: "All sessions" })).toContainText("-0.05% to 0.09%");
  await expect(more.getByTestId("group-difference")).toContainText("(Welch's t-test)");
  await expect(more.getByTestId("group-method")).toHaveText(`How each 95% range was worked out: ${BASIS_MEAN}.`);
  // no unlabelled pooled range is left on the page
  await expect(page.getByTestId("more-measure")).not.toContainText("Its 95% range is");
});

test("without per-measure groups the table comes from insight.groups with All sessions and the server's sentence", async ({ page }) => {
  await serve(page, { "synthetic-w5ins": insightOnlyView("synthetic-w5ins") });
  await page.goto("/r/synthetic-w5ins");
  await open(page, "groups");
  const g = page.getByTestId("groups").getByTestId("by-group");
  await expect(g.getByRole("row").filter({ hasText: "red open" })).toContainText("44.4% to 55.6%");
  await expect(g.getByRole("row").filter({ hasText: "All sessions" })).toContainText("55.7% (390 of 700)");
  await expect(g.getByRole("row").filter({ hasText: "All sessions" })).toContainText("52.0% to 59.3%");
  await expect(g.getByTestId("group-difference")).toContainText("would come up less than once in 100 by chance. (synthetic)");
  await expect(g.getByTestId("group-pooled")).toContainText(`Its 95% range: ${BASIS_SHARE}.`);
});

/** The stored record of the insight-only view (what GET /api/plan/results/{id} returns, cut to the fields the page reads):
    each group's figure of the plan's measure and the comparison between the two groups. SYNTHETIC. */
function storedRecord(n = 700) {
  return {
    result_id: "synthetic-w5rec", kind: "study", status: "confirmed",
    figures: {
      measure: share(390, n, 55.7, [52.0, 59.3]),
      groups: [{ label: "red open", measure: share(150, 300, 50, [44.4, 55.6]) }, { label: "other days", measure: share(240, 400, 60, [55.1, 64.7]) }],
      difference: { between: ["red open", "other days"], difference_points: -10, p_value: null, p_value_withheld: "the outcome spans 5 sessions (synthetic)" },
    },
    more: [],
  };
}

test("a view without group figures takes them from the stored record when its figure is the one shown", async ({ page }) => {
  await serve(page, { "synthetic-w5rec": insightOnlyView("synthetic-w5rec"), "synthetic-w5bad": insightOnlyView("synthetic-w5bad") });
  await page.route(/\/api\/plan\/results\/synthetic-w5rec$/, (route) => route.fulfill({ json: storedRecord() }));
  // a record whose own figure is not the one the view shows (another n): nothing is taken from it
  await page.route(/\/api\/plan\/results\/synthetic-w5bad$/, (route) => route.fulfill({ json: storedRecord(701) }));
  await page.goto("/r/synthetic-w5rec");
  await open(page, "groups");
  const g = page.getByTestId("groups").getByTestId("by-group");
  await expect(g.getByRole("columnheader")).toHaveText(["Group", "Sessions", "Share", "95% range", "Difference"]);
  await expect(g.getByRole("row").filter({ hasText: "red open" })).toContainText("10.0 points lower than other days");
  await expect(g.getByTestId("group-difference")).toContainText("No chance figure is given: the outcome spans 5 sessions (synthetic).");
  await page.goto("/r/synthetic-w5bad");
  await open(page, "groups");
  const b = page.getByTestId("groups").getByTestId("by-group");
  await expect(b.getByTestId("group-difference")).toContainText("less than once in 100 by chance. (synthetic)");
  await expect(b.getByRole("columnheader")).toHaveText(["Group", "Sessions", "Share", "95% range"]);
});

test("a day whose prices cannot be read says so and shows no other day's chart or prices; trying again draws it", async ({ page }) => {
  await serve(page, { "synthetic-w5grp": insightOnlyView("synthetic-w5grp") });
  await page.route(/\/api\/lib\/results\/synthetic-w5grp\/moves/, (route) => route.fulfill({ json: { columns: ["Open to close"], why: null,
    rows: { "2020-02-18": [0.4], "2020-02-19": [-0.7] },
    groups: [{ label: "red open", hit: ["2020-02-18", "2020-02-19"], miss: [] }] } }));
  let broken = true;
  const at = (day: string, h: number, m: number) => Date.parse(`${day}T${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:00-05:00`) / 1000;
  await page.route(/\/api\/lib\/bars\?/, (route) => {
    const day = new URL(route.request().url()).searchParams.get("date")!, p = day === "2020-02-19" ? 100 : 200;
    if (day === "2020-02-18" && broken) return route.fulfill({ status: 500, json: { detail: "The file with this day's prices cannot be opened." } });
    return route.fulfill({ json: { symbol: "XYZ", date: day, previous_close: p - 1, day: { open: p, high: p + 2, low: p - 2, close: p + 1 },
      bars: Array.from({ length: 30 }, (_, i) => [at(day, 9, 30 + i), p, p + 0.5, p - 0.5, p + 0.1, 1000]) } });
  });
  await page.goto("/r/synthetic-w5grp");
  const day = page.getByTestId("open-day");
  await expect(day).toHaveAttribute("data-day", "2020-02-19");
  await expect(day.getByTestId("session-day")).toContainText("Open $100.00");
  await page.getByTestId("session-row").nth(1).click();
  await expect(day).toHaveAttribute("data-day", "2020-02-18");
  await expect(day.getByTestId("day-unread")).toContainText("The prices of this day could not be read: The file with this day's prices cannot be opened.");
  // nothing of the other day is left under this date
  await expect(day.getByTestId("session-candles")).toHaveCount(0);
  await expect(day.getByTestId("session-day")).toHaveCount(0);
  broken = false;
  await day.getByRole("button", { name: "Try again" }).click();
  await expect(day.getByTestId("session-day")).toContainText("Open $200.00");
  await expect(day.getByTestId("session-candles")).toBeVisible();
  // a day the study never counted: said, and another one is open
  await page.goto("/r/synthetic-w5grp?day=2020-03-02");
  await expect(page.getByTestId("day-not-here")).toHaveText("2 Mar 2020 is not among the days this counted, so another day is open.");
});

test("a study of groups is read one group at a time, and an open day says what it was in each, in the words of the question", async ({ page }) => {
  await serve(page, { "synthetic-w5grp": insightOnlyView("synthetic-w5grp") });
  // routes added later take precedence: what the server says of each day, group by group
  await page.route(/\/api\/lib\/results\/synthetic-w5grp\/moves/, (route) => route.fulfill({ json: { columns: ["Open to close"], why: null,
    rows: { "2020-02-18": [0.4], "2020-02-19": [-0.7] },
    groups: [{ label: "red open", hit: ["2020-02-18"], miss: [] }, { label: "other days", hit: [], miss: ["2020-02-19"] }] } }));
  await page.goto("/r/synthetic-w5grp");
  const list = page.getByTestId("session-list");
  await expect(list.getByTestId("session-row")).toHaveCount(1);
  await expect(list).toContainText("Tue 18 Feb 2020Yes+0.40%");
  await expect(page.getByTestId("open-facts")).toContainText("Red openyes");
  await page.getByTestId("days-group").selectOption("other days");
  await expect(list).toContainText("Wed 19 Feb 2020No-0.70%");
  // a yes or no question: a day it did not happen is a "no", not a rule that was wrong
  await expect(page.getByTestId("open-facts")).toContainText("Other daysno");
  await expect(page.getByTestId("sessions")).not.toContainText(/wrong/i);
});

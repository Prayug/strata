/* V13 (fix round w5), a study that compares groups (pages/v12/StudyView.tsx, triage rank 8) and the trade histogram
   (pages/v12/charts/Histogram.tsx, users r1 #252, #277):
   - each measure has a table by group: sessions, the value, its 95% range, the difference from the comparison group, then the
     chance figure with the test the server names, or the server's reason why none is given; the method of every range named;
   - the measure over all sessions is a row named "All sessions", never an unlabelled range;
   - a view that does not carry the groups' own figures still gets a table from insight.groups, the pooled row labelled, and
     the server's own "Group by group" sentence (its chance figure);
   - a histogram bar that spans $0 says what it holds, and what the colours mean.
   Every view here is a SYNTHETIC fixture served with page.route (made-up numbers, symbol XYZ); no engine run is needed. */
import { expect, test, type Page } from "@playwright/test";

const BASIS_SHARE = "Wilson score interval, sessions taken as independent (synthetic)";
const BASIS_MEAN = "Student t interval of the mean, sessions taken as independent (synthetic)";

function freqFigure(k: number, n: number, percent: number, ci: [number, number]) {
  return { type: "frequency", k, n, percent, interval_95: ci, interval_basis: BASIS_SHARE };
}
function statsFigure(n: number, mean: number, lo: number, hi: number) {
  return { type: "statistics", n, mean, median: mean, std: 1, min: -3, max: 3, percentiles: {}, share_positive: 0.55, share_negative: 0.45,
    share_zero: 0, no_value: 0, mean_interval_95: [lo, hi], interval_basis: BASIS_MEAN };
}

function base(id: string, measures: unknown[], groups: unknown[], findings: unknown[] = []) {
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
    figure: freqFigure(390, 700, 55.7, [52.0, 59.3]), by_year: null, by_weekday: null, values: null, value_kind: null,
    groups: [{ label: "red open", figure: freqFigure(150, 300, 50, [44.4, 55.6]) }, { label: "other days", figure: freqFigure(240, 400, 60, [55.1, 64.7]) }],
    difference: { between: ["red open", "other days"], difference_points: -10, p_value: 0.008, method: "z" } };
  const m1 = { index: 1, label: "the percent change from the open to the close", type: "statistics", status: "confirmed", headline: "synthetic",
    figure: statsFigure(700, 0.02, -0.05, 0.09), by_year: null, by_weekday: null, values: null, value_kind: "percent",
    groups: [{ label: "red open", figure: statsFigure(300, 0.05, -0.06, 0.16) }, { label: "other days", figure: statsFigure(400, 0.0, -0.08, 0.08) }],
    difference: { between: ["red open", "other days"], difference_of_means: 0.05, p_value: 0.47, method: "welch" } };
  return base(id, [m0, m1], insightGroups);
}

/** The view today's server sends: no groups on a MeasureView, the groups of the first measure in insight.groups and the
    server's "Group by group" finding with its chance figure. */
function insightOnlyView(id: string) {
  const m0 = { index: 0, label: "how often the close is above the open", type: "frequency", status: "confirmed", headline: "synthetic",
    figure: freqFigure(390, 700, 55.7, [52.0, 59.3]), by_year: null, by_weekday: null, values: null, value_kind: null };
  const finding = { id: "groups", tone: "plain", title: "Group by group",
    text: "It was lowest in red open (150 of 300) and highest in other days (240 of 400). If both groups had one underlying rate, a "
      + "difference of 10.0 points or more would come up less than once in 100 by chance. (synthetic)" };
  return base(id, [m0], insightGroups, [finding]);
}

async function serve(page: Page, views: Record<string, unknown>) {
  await page.route(/\/api\/lib\/results\/synthetic-[^/?]+(\/.*)?(\?.*)?$/, async (route) => {
    const url = new URL(route.request().url());
    const m = /\/api\/lib\/results\/(synthetic-[^/]+)(\/(.*))?$/.exec(url.pathname)!;
    if (!m[3]) return route.fulfill({ json: views[m[1]] });
    if (m[3] === "sessions") return route.fulfill({ json: { total: 1, rows: [{ date: "2020-02-18", outcome: "hit", value: null }] } });
    return route.fulfill({ status: 404, json: { detail: "synthetic fixture: not served" } });
  });
}

test("v13 w5 study page: each measure has a table by group with the difference, the named test and an All sessions row", async ({ page }) => {
  await serve(page, { "synthetic-w5full": fullView("synthetic-w5full") });
  await page.goto("/r/synthetic-w5full");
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
  const more = page.getByTestId("more-measure").getByTestId("by-group");
  await expect(more.getByRole("row").filter({ hasText: "red open" })).toContainText("0.05 percentage points higher than other days");
  await expect(more.getByRole("row").filter({ hasText: "All sessions" })).toContainText("-0.05% to 0.09%");
  await expect(more.getByTestId("group-difference")).toContainText("(Welch's t-test)");
  await expect(more.getByTestId("group-method")).toHaveText(`How each 95% range was worked out: ${BASIS_MEAN}.`);
  // no unlabelled pooled range is left on the page
  await expect(page.getByTestId("more-measure")).not.toContainText("Its 95% range is");
});

test("v13 w5 study page: without per-measure groups the table comes from insight.groups with All sessions and the server's sentence", async ({ page }) => {
  await serve(page, { "synthetic-w5ins": insightOnlyView("synthetic-w5ins") });
  await page.goto("/r/synthetic-w5ins");
  const g = page.getByTestId("groups").getByTestId("by-group");
  await expect(g.getByRole("row").filter({ hasText: "red open" })).toContainText("44.4% to 55.6%");
  await expect(g.getByRole("row").filter({ hasText: "All sessions" })).toContainText("55.7% (390 of 700)");
  await expect(g.getByRole("row").filter({ hasText: "All sessions" })).toContainText("52.0% to 59.3%");
  await expect(g.getByTestId("group-difference")).toContainText("would come up less than once in 100 by chance. (synthetic)");
  await expect(g.getByTestId("group-pooled")).toContainText(`Its 95% range: ${BASIS_SHARE}.`);
});

/** A SYNTHETIC confirmed backtest view, the least the backtest page draws, with a histogram whose second bin spans $0. */
function backtestView(id: string) {
  return {
    id, kind: "backtest", question: "SYNTHETIC: a call bought at the open", symbol: "XYZ", status: "confirmed", created: "2026-12-11T00:00:00Z",
    engine_version: "7.2.2", headline: "synthetic", reading: "synthetic", parts: [], assumptions: [], conventions: [], notes: [], check: null,
    answer: { lead: "SYNTHETIC: over 36 trades this made $1,000.00.", points: [] }, plan: { kind: "backtest", symbol: "XYZ", legs: [] },
    stale: null, neighbours: [], unconfirmed: null, study: null,
    backtest: {
      figures: { trades: 36, winners: 18, losers: 18, win_rate_percent: 50, net_pnl: 1000, average_pnl: 27.8, median_pnl: -14, best_pnl: 900, worst_pnl: -600 },
      period: { asked: { start: null, end: null }, tested: { start: "2024-01-02", end: "2024-12-31", sessions: 250 }, note: null },
      prices: { used: "intraday", why: "synthetic" }, entries: { sessions_in_period: 250, sessions_meeting_conditions: 36, not_evaluable: 0, moments: 36, trades: 36, skipped: [] },
      account: { start: 100000, end: 101000 }, costs: { before_costs: 1000, slippage: 0, commissions: 0, net: 1000, profitable_before_costs: true, profitable_after_costs: true },
      equity: [["2024-01-02", 100000], ["2024-12-31", 101000]], drawdown: [["2024-01-02", 0], ["2024-12-31", 0]],
      histogram: { edges: [-600, -100, 400, 900], counts: [5, 25, 6] },
      monthly: [], yearly: [], positions: [], exit_kinds: [], exit_reasons: [], coverage: null, early_closes: null, unresolved: [],
      insight: { findings: [] }, recost: null,
    },
  };
}

test("v13 w5 histogram: a bar that spans $0 says its range, its count and that it holds losing and winning trades", async ({ page }) => {
  await serve(page, { "synthetic-w5bt": backtestView("synthetic-w5bt") });
  await page.route(/\/api\/lib\/results\/synthetic-w5bt\/trades/, (route) => route.fulfill({ json: { total: 0, rows: [] } }));
  await page.goto("/r/synthetic-w5bt");
  const note = page.getByTestId("histogram").getByTestId("histogram-straddle");
  await expect(note).toContainText("The grey bar spans $0.00 (from -$100.00 to $400.00, 25 trades)");
  await expect(note).toContainText("it holds trades on both sides of $0.00, so it is not a count of losing or of winning trades");
  await expect(note).toContainText("Red bars lie wholly below $0.00 and green bars wholly at or above it.");
});

/** The stored record of the insight-only view (what GET /api/plan/results/{id} returns, cut to the fields the page reads):
    each group's figure of the plan's measure and the comparison between the two groups. SYNTHETIC. */
function storedRecord(n = 700) {
  return {
    result_id: "synthetic-w5rec", kind: "study", status: "confirmed",
    figures: {
      measure: freqFigure(390, n, 55.7, [52.0, 59.3]),
      groups: [{ label: "red open", measure: freqFigure(150, 300, 50, [44.4, 55.6]) }, { label: "other days", measure: freqFigure(240, 400, 60, [55.1, 64.7]) }],
      difference: { between: ["red open", "other days"], difference_points: -10, p_value: null, p_value_withheld: "the outcome spans 5 sessions (synthetic)" },
    },
    more: [],
  };
}

test("v13 w5 study page: a view without group figures takes them from the stored record when its figure is the one shown", async ({ page }) => {
  await serve(page, { "synthetic-w5rec": insightOnlyView("synthetic-w5rec"), "synthetic-w5bad": insightOnlyView("synthetic-w5bad") });
  await page.route(/\/api\/plan\/results\/synthetic-w5rec$/, (route) => route.fulfill({ json: storedRecord() }));
  // a record whose own figure is not the one the view shows (another n): nothing is taken from it
  await page.route(/\/api\/plan\/results\/synthetic-w5bad$/, (route) => route.fulfill({ json: storedRecord(701) }));
  await page.goto("/r/synthetic-w5rec");
  const g = page.getByTestId("groups").getByTestId("by-group");
  await expect(g.getByRole("columnheader")).toHaveText(["Group", "Sessions", "Share", "95% range", "Difference"]);
  await expect(g.getByRole("row").filter({ hasText: "red open" })).toContainText("10.0 points lower than other days");
  await expect(g.getByTestId("group-difference")).toContainText("No chance figure is given: the outcome spans 5 sessions (synthetic).");
  await page.goto("/r/synthetic-w5bad");
  const b = page.getByTestId("groups").getByTestId("by-group");
  await expect(b.getByTestId("group-difference")).toContainText("less than once in 100 by chance. (synthetic)");
  await expect(b.getByRole("columnheader")).toHaveText(["Group", "Sessions", "Share", "95% range"]);
});

test("v13 w5 study page: the sessions list names each session's group when the server sends it", async ({ page }) => {
  await serve(page, { "synthetic-w5grp": insightOnlyView("synthetic-w5grp") });
  // routes added later take precedence: this sessions list carries each row's groups (a SYNTHETIC server field `groups`)
  await page.route(/\/api\/lib\/results\/synthetic-w5grp\/sessions/, (route) => route.fulfill({ json: { total: 2, rows: [
    { date: "2020-02-18", outcome: "hit", value: null, groups: ["red open"] },
    { date: "2020-02-19", outcome: "miss", value: null, groups: ["other days"] },
  ] } }));
  await page.goto("/r/synthetic-w5grp");
  const list = page.getByTestId("session-list");
  await expect(list).toContainText("Group");
  await expect(list.getByTestId("session-group")).toHaveText(["red open", "other days"]);
});

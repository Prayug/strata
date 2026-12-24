/* The body of a study's page under its answer (props are fixed: {view}). The answer itself (the figure, the short
   sentences and the exact wording counted) is drawn by Result.tsx from `view.answer`; nothing here repeats it.
   First measure, by type:
     frequency   its rate beside what it is compared with (each further measure, and every session without the conditions
                 when enough sessions were left out to compare with), short names on the bars and the exact wording on
                 hover, the 95% range drawn on the first bar; one sentence on the difference to the sessions left out
                 (never a conclusion from fewer than 100 of them, nothing at all with fewer than 30); then by year and by
                 weekday.
     statistics  how the values spread (the average, median, lowest and highest are in the answer above).
     other       the stored headline and the figure's own fields as a small table (never a blank page).
   A study with groups (or split into bands): the groups side by side instead, each bar named by the owner's own label,
   its definition on hover.
   Then each further measure in a compact block, the sessions behind the first measure (a scrolling list of every session,
   filtered by outcome; a click opens the session's candles with the plan's times of day marked), and what was left out.
   Nothing here calculates a result figure: every number comes from the stored record through the server. The only
   arithmetic is writing a stored difference in words (points between two stored percentages, a p-value as "N in 100"). */
import { ChevronDown, ChevronRight } from "lucide-react";
import { useState, type ReactNode } from "react";
import { type StoredGroupFigures, type FrequencyFigure, type MeasureView, type MeasureViewGrouped, type ResultView, type StudyGroup, unitLabelOf } from "./api";
import { Bars } from "./charts/Bars";
import { date as fmtDate, int, measureValue, num, pct, plural, points, share } from "./format";
import "./study.css";
import { seriesColor, T } from "./theme";
import { Empty, Section, Table } from "./ui";

/* ------------------------------------------------------------------------------------------------ small pieces */

const ok = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);
const cap = (s: string) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
const stop = (s: string) => (/[.!?]$/.test(s.trim()) ? s.trim() : `${s.trim()}.`);
const colorOf = (m: MeasureView) => seriesColor(m.index) ?? T.neutral;
/** Short names for the measures of one study (the exact wording is on hover and under "What was counted"). */
const MEASURE_NAME = ["This measure", "Second measure", "Third measure", "Fourth measure"];
const measureName = (i: number) => MEASURE_NAME[i] ?? `Measure ${i + 1}`;
/** A measure's own wording cut to a bar label (whole words, at most about 64 characters); the full wording is on hover. A bar
    named only "Second measure" told nobody what it counted (users r1 #195). */
export function shortWording(label: string, max = 64): string {
  const t = cap(label.trim().replace(/^how often /i, ""));
  if (t.length <= max) return t;
  const cut = t.slice(0, max);
  const sp = cut.lastIndexOf(" ");
  return `${(sp > 24 ? cut.slice(0, sp) : cut).replace(/[,;:]$/, "")}…`;
}
const lower = (s: string) => (s ? s.charAt(0).toLowerCase() + s.slice(1) : s);

/** A year or weekday holding fewer sessions than this: its share says little, and the page says how many it holds. */
const THIN = 20;
/** Fewer sessions than this in the group compared with: no comparison is made at all. */
export const TOO_FEW = 30;
/** A quiet disclosure, closed by default; its content is only drawn once opened (charts measure their width then). */
export function Disclosure({ label, children, testid, initial = false }: {
  label: ReactNode; children: ReactNode; testid?: string; initial?: boolean;
}) {
  const [open, setOpen] = useState(initial);
  return (
    <div className="v12r-disc" data-testid={testid}>
      <button className="v12-quiet v12r-disc-btn" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
        <span>{label}</span>
      </button>
      {open && <div className="v12r-disc-body">{children}</div>}
    </div>
  );
}

/** A stored p-value in words: how often a difference that large would come up by chance. */
export function chanceWords(p: number): string {
  if (!ok(p)) return "";
  if (p < 0.001) return "fewer than 1 time in 1,000";
  if (p < 0.01) return "fewer than 1 time in 100";
  const n = Math.round(p * 100);
  return n >= 100 ? "almost every time" : `about ${n} time${n === 1 ? "" : "s"} in 100`;
}

/** The stored p-value's plain reading for someone who does not read p-values (users r1 #245, triage B2): luck could easily
    give the difference, now and then, or rarely. It never says the conditions caused anything. "" without a p-value. */
export function chanceVerdict(p: number): string {
  if (!ok(p)) return "";
  if (p >= 0.05) return " So a gap this size could easily be luck.";
  if (p >= 0.01) return " Luck gives a gap this size now and then, so it is a hint at most.";
  return " Luck alone would rarely give a gap this size, though that does not show that the conditions caused it.";
}

/** One session's value of a statistics measure in its unit (MeasureView.value_kind, and unit_label for a scaled percent
    change: contract C-1, users r2 A1). "%" only for a percent. */
export function valueIn(kind: string | null | undefined, x: number | null | undefined, unit?: string | null): string {
  return measureValue(kind, unit)(x);
}

export const isFrequency = (f: any): f is FrequencyFigure => f && f.type === "frequency" && ok(f.percent);

/** How a stored 95% range was worked out, in the server's own words (figure.interval_method), as a sentence; "" when the
    record names no method. Without it a reader could not tell a range that allows for overlapping outcomes from one that
    takes every session as independent (users r1 #209, #241). */
export function methodSentence(f: any): string {
  const m = methodOf(f);
  return m ? `How the 95% range was worked out: ${stop(m)}` : "";
}

/** The method behind a stored range: `interval_method` (whole blocks of sessions, for an outcome neighbouring sessions share)
    or, where that does not apply, `interval_basis` (Wilson score / Student t, sessions taken as independent), which the server
    names on every range since V13 (users r1 #209, #241). "" when the record names neither (stored before then). */
export function methodOf(f: any): string {
  for (const k of ["interval_method", "interval_basis"]) if (typeof f?.[k] === "string" && f[k].trim()) return f[k].trim();
  return "";
}

/** The test behind a stored chance figure, by the name the server stores beside it (`method` of a difference: z, fisher_exact,
    welch, chi_square), in words; a `test` already in words is used as it is. "" when neither is stored. */
const TEST_NAMES: Record<string, string> = {
  z: "two-proportion z-test", fisher_exact: "Fisher's exact test", welch: "Welch's t-test", chi_square: "chi-square test",
};
export function testName(d: Record<string, any> | null | undefined): string {
  if (typeof d?.test === "string" && d.test.trim()) return d.test.trim();
  const m = typeof d?.method === "string" ? d.method : "";
  return TEST_NAMES[m] ?? "";
}

/** The MeasureViews with each one's group figures and stored comparison taken from the stored record (figures for the plan's
    measure, more[i - 1].figures for measure i), only where the record's own figure of that measure is the one the view shows
    (the same n, and the same k for a share): a record that does not line up adds nothing. The page works out nothing here. */
export function withStoredGroups(ms: MeasureView[], rec: StoredGroupFigures | undefined): MeasureView[] {
  if (!rec) return ms;
  return ms.map((m, i) => {
    const fig = i === 0 ? rec.figures : rec.more?.[i - 1]?.figures;
    const own = (fig?.measure ?? {}) as Record<string, any>;
    const shown = (m.figure ?? {}) as Record<string, any>;
    const same = ok(own.n) && own.n === shown.n && (m.type !== "frequency" || own.k === shown.k);
    const gs = (fig?.groups ?? []).filter((g) => g && typeof g.label === "string" && g.measure && typeof g.measure === "object");
    // a group that counts a measure of another kind than this one (a group with a measure of its own) is not drawn under it
    const sameKind = gs.every((g) => g.measure!.type === m.type);
    if (!same || !sameKind || !gs.length || (m as MeasureViewGrouped).groups?.length) return m;
    return { ...m, groups: gs.map((g) => ({ label: g.label, figure: g.measure! })), difference: fig?.difference ?? null } as MeasureViewGrouped;
  });
}

/* ------------------------------------------------------------------------------------------------ the view */

/* ------------------------------------------------------------------------------------------------ the first measure */

/* ------------------------------------------------------------------------------------------------ groups */

/** The groups side by side. No bar for "every session": over every session the measure can include sessions on which the
    outcome cannot happen (a flat first candle), and the groups are the answer. */
/** The one chance figure for three or more groups (the groups finding's numbers.spread, worked out by insight.study): its
    sentence, or the sentence saying why none is given. Null when the study has fewer than three groups. */
export function spreadSentence(ins: { findings?: { id: string; numbers?: Record<string, any> }[] } | null | undefined): string | null {
  const sp = ins?.findings?.find((f) => f.id === "groups")?.numbers?.spread;
  return sp && typeof sp.sentence === "string" ? sp.sentence : null;
}

/** One measure's own figure in each group, its 95% range and how that range was worked out, and the comparison between the
    groups, exactly as the server stored them (MeasureView.groups and .difference); then the same measure over all sessions,
    labelled so, never left to read as a group's. Null when the server sent no group figures. Before this a grouped study
    showed only the pooled range of a further measure, which read as a group's (users r1 #191, #207, #208, #234, #236;
    triage rank 8). The page works out no figure: the difference, its chance figure and the test are the server's. */
export function ByGroup({ m, word = "group", pooled = true }: { m: MeasureView; word?: string; pooled?: boolean }) {
  const gm = m as MeasureViewGrouped;
  const gs = (gm.groups ?? []).filter((g) => g && g.figure && typeof g.figure === "object");
  if (!gs.length) return null;
  const freq = m.type === "frequency";
  const kind = m.value_kind;
  const unit = unitLabelOf(m);
  const d = gm.difference && typeof gm.difference === "object" ? gm.difference : null;
  const between = Array.isArray(d?.between) && d!.between.length === 2 ? (d!.between as string[]) : null;
  const dv: number | null = d && between ? (freq ? d.difference_points : d.difference_of_means) : null;
  // a difference is said in the measure's own unit: "percentage points" only between two percents (C-1, users r2 A1)
  const size = (x: number) => (freq ? points(x) : kind === "percent" ? `${Math.abs(x).toFixed(2)} percentage points` : valueIn(kind, Math.abs(x), unit));
  const way = (x: number) => (x > 0 ? "higher" : x < 0 ? "lower" : "different");
  type Row = { key: string; label: string; f: Record<string, any>; pooled?: boolean };
  const rows: Row[] = gs.map((g, i) => ({ key: `g${i}`, label: g.label, f: g.figure }));
  // the measure over all sessions (the record's own figure), as the last row and named so
  const pf = (m.figure ?? {}) as Record<string, any>;
  if (pooled && ((freq && ok(pf.percent)) || (!freq && ok(pf.mean)))) rows.push({ key: "all", label: "All sessions", f: pf, pooled: true });
  const rng = (r: [number, number] | null | undefined, w: (x: number) => string) =>
    Array.isArray(r) && ok(r[0]) && ok(r[1]) ? `${w(r[0])} to ${w(r[1])}` : "—";
  const diffCell = (r: Row) => {
    if (r.pooled || !between || !ok(dv)) return "—";
    if (r.label === between[0]) return `${size(dv!)} ${way(dv!)} than ${between[1]}`;
    if (r.label === between[1]) return "the comparison";
    return "—";
  };
  const label = { key: "label", label: cap(word), render: (r: Row) => <span className="v12r-wrap">{r.pooled ? <b>{r.label}</b> : r.label}</span> };
  const columns = freq
    ? [
        label,
        { key: "n", label: "Sessions", right: true, render: (r: Row) => int(r.f.n) },
        { key: "share", label: "Share", right: true, render: (r: Row) => `${pct(r.f.percent)} (${int(r.f.k)} of ${int(r.f.n)})` },
        { key: "ci", label: "95% range", right: true, render: (r: Row) => rng(r.f.interval_95, (x) => pct(x)) },
        { key: "d", label: "Difference", right: true, render: diffCell },
      ]
    : [
        label,
        { key: "n", label: "Sessions", right: true, render: (r: Row) => int(r.f.n) },
        { key: "mean", label: "Average", right: true, render: (r: Row) => valueIn(kind, r.f.mean, unit) },
        { key: "ci", label: "95% range of the average", right: true, render: (r: Row) => rng(r.f.mean_interval_95, (x) => valueIn(kind, x, unit)) },
        { key: "median", label: "Median", right: true, render: (r: Row) => valueIn(kind, r.f.median, unit) },
        { key: "up", label: "Above zero", right: true, render: (r: Row) => share(r.f.share_positive) },
        { key: "d", label: "Difference in average", right: true, render: diffCell },
      ];
  // how each range was worked out: one sentence when the rows share a method, else one line per row
  const methods = rows.map((r) => methodOf(r.f));
  const named = methods.filter(Boolean);
  const same = named.length === rows.length && named.every((x) => x === named[0]);
  let diff = "";
  if (d && between && ok(dv)) {
    const test = testName(d);
    diff = `${cap(between[0])} against ${between[1]}: ${freq ? "the share" : "the average"} was ${size(dv!)} ${way(dv!)}.`;
    if (typeof d.p_value_withheld === "string" && d.p_value_withheld.trim()) diff += ` No chance figure is given: ${stop(d.p_value_withheld)}`;
    else if (ok(d.p_value)) diff += ` A difference that large would come up ${chanceWords(d.p_value)} by chance if both had the same underlying `
      + `${freq ? "rate" : "average"}${test ? ` (${test})` : ""}.${chanceVerdict(d.p_value)}`;
    else diff += " The record gives no chance figure for it.";
  } else {
    diff = gs.length > 2
      ? `No difference between two ${word}s is stored for ${gs.length} ${word}s; the record holds no chance figure comparing them on this measure.`
      : `The record holds no comparison between the ${word}s on this measure.`;
  }
  return (
    <div data-testid="by-group">
      <Table columns={columns as any} rows={rows} rowKey={(r: Row) => r.key} maxHeight={null} />
      <p className="v12r-said" data-testid="group-difference">{diff}</p>
      {rows.some((r) => r.pooled) && (
        <p className="v12r-note" data-testid="group-pooled">
          "All sessions" is this measure over every session the study counted, the {word}s together: it is not a {word} of its own.
        </p>
      )}
      {named.length > 0 ? (same
        ? <p className="v12r-note" data-testid="group-method">How each 95% range was worked out: {stop(named[0])}</p>
        : (
          <Disclosure label="How each 95% range was worked out" testid="group-method">
            {rows.map((r, i) => (methods[i] ? <p key={i} className="v12r-note">{r.label}: {stop(methods[i])}</p> : null))}
          </Disclosure>
        )) : <p className="v12r-note" data-testid="group-method">The record does not name how these 95% ranges were worked out.</p>}
    </div>
  );
}

/** The groups of the first measure from what every view carries (insight.groups: sessions, share with k of n or the average
    in words, the 95% range of a share), the measure over all sessions labelled so, and the server's own "Group by group"
    finding, which holds the chance figure between two groups or the reason none is given. For a server whose MeasureView
    does not carry the groups' own figures (then ByGroup has nothing to draw). */
export function GroupTableFromInsight({ groups, bands, first, finding }: {
  groups: StudyGroup[]; bands: boolean; first?: MeasureView; finding?: string | null;
}) {
  const word = bands ? "band" : "group";
  const pf = (first?.figure ?? {}) as Record<string, any>;
  const ownMeasures = groups.some((g) => !!g.definition && g.definition.includes("; counted:"));
  type Row = { key: string; label: string; n: number | null; value: string; ci: string; pooled?: boolean };
  const rows: Row[] = groups.map((g, i) => ({
    key: `g${i}`, label: g.label, n: g.n,
    value: g.type === "frequency" && ok(g.percent) ? `${pct(g.percent)} (${int(g.k)} of ${int(g.n)})` : g.value ?? "—",
    ci: Array.isArray(g.interval_95) ? `${pct(g.interval_95[0])} to ${pct(g.interval_95[1])}` : "—",
  }));
  // the measure over all sessions, unless the groups count something else of their own
  if (!ownMeasures && first) {
    if (first.type === "frequency" && ok(pf.percent)) rows.push({ key: "all", label: "All sessions", n: pf.n, pooled: true,
      value: `${pct(pf.percent)} (${int(pf.k)} of ${int(pf.n)})`,
      ci: Array.isArray(pf.interval_95) ? `${pct(pf.interval_95[0])} to ${pct(pf.interval_95[1])}` : "—" });
    else if (first.type === "statistics" && ok(pf.mean)) rows.push({ key: "all", label: "All sessions", n: pf.n, pooled: true,
      value: valueIn(first.value_kind, pf.mean, unitLabelOf(first)),
      ci: Array.isArray(pf.mean_interval_95)
        ? `${valueIn(first.value_kind, pf.mean_interval_95[0], unitLabelOf(first))} to ${valueIn(first.value_kind, pf.mean_interval_95[1], unitLabelOf(first))}` : "—" });
  }
  const freq = groups.some((g) => g.type === "frequency");
  const method = methodOf(pf);
  return (
    <div data-testid="by-group">
      <Table columns={[
        { key: "label", label: cap(word), render: (r: Row) => <span className="v12r-wrap">{r.pooled ? <b>{r.label}</b> : r.label}</span> },
        { key: "n", label: "Sessions", right: true, render: (r: Row) => int(r.n) },
        { key: "value", label: freq ? "Share" : "Average", right: true, render: (r: Row) => r.value },
        { key: "ci", label: freq ? "95% range" : "95% range of the average", right: true, render: (r: Row) => r.ci },
      ]} rows={rows} rowKey={(r: Row) => r.key} maxHeight={null} />
      {finding
        ? <p className="v12r-said" data-testid="group-difference">{finding}</p>
        : <p className="v12r-said" data-testid="group-difference">No chance figure for the difference between the {word}s is given for this measure.</p>}
      {rows.some((r) => !r.pooled && r.ci === "—") && (
        <p className="v12r-note" data-testid="group-no-range">A dash: no 95% range of that {word}'s {freq ? "share" : "average"} is given here.</p>
      )}
      {rows.some((r) => r.pooled) && (
        <p className="v12r-note" data-testid="group-pooled">
          "All sessions" is this measure over every session the study counted, the {word}s together: it is not a {word} of its own.
          {method ? ` Its 95% range: ${stop(method)}` : ""}
        </p>
      )}
    </div>
  );
}

function YearBars({ m, f, testid }: { m: MeasureView; f: FrequencyFigure; testid?: string }) {
  const ys = m.by_year ?? [];
  if (!ys.length) return <Empty>No year-by-year split was stored for this measure.</Empty>;
  // with years of a handful of sessions each bar names how many it holds: a 100% from one session looked as solid as a
  // share of 250 (users r1 #184)
  const thin = ys.some((y) => ok(y.n) && y.n < THIN);
  return (
    <Bars orientation="vertical" min={0} max={100} valueLabel="Share" testid={testid}
      reference={{ value: f.percent, label: `All years ${pct(f.percent)}` }}
      items={ys.map((y) => ({ key: String(y.year), label: thin ? `${y.year}\n${int(y.n)}` : String(y.year),
        value: ok(y.percent) ? y.percent : null, color: colorOf(m), note: `${int(y.k)} of ${plural(y.n, "session")}` }))} />
  );
}

export function ByWeekday({ m, f, scope }: { m: MeasureView; f: FrequencyFigure; scope?: string }) {
  const ws = m.by_weekday ?? [];
  if (!ws.length) return null;
  // a weekday of three sessions drew a 100% bar as solid as one of 1,700 (users r1 #185): with thin days each bar says its count
  const thin = ws.filter((w) => ok(w.n) && w.n < THIN);
  return (
    <Section q="Was it the same on every day of the week?" testid="by-weekday"
      lede={`${scope ? `${scope} ` : ""}The share on each day of the week; the line is the share over all sessions.`
        + (thin.length ? ` Beside each day is how many of its sessions it happened on; ${thin.length === ws.length ? "every day has"
          : `${thin.length} of the days ${thin.length === 1 ? "has" : "have"}`} fewer than ${THIN} sessions, and a share from so few says little.` : "")}>
      <Bars orientation="horizontal" min={0} max={100} valueLabel="Share"
        reference={{ value: f.percent, label: `All days ${pct(f.percent)}` }}
        items={ws.map((w) => ({ key: w.weekday, label: thin.length ? `${w.weekday} (${int(w.k)} of ${int(w.n)})` : w.weekday,
          value: ok(w.percent) ? w.percent : null, color: colorOf(m), note: `${int(w.k)} of ${plural(w.n, "session")}` }))} />
    </Section>
  );
}

/** The figures a statistics measure stored beyond the answer's average and median: the spread, the percentiles, how often
    the value was above, below and at zero, and the 95% range of the average with its method. The plan asked for them and
    the page never showed them (users r1 #254, #323). Rows the record does not hold are left out. */
export function StatisticsFigures({ m }: { m: MeasureView }) {
  const f = (m.figure ?? {}) as Record<string, any>;
  const v = (x: unknown) => valueIn(m.value_kind, ok(x) ? x : null, unitLabelOf(m));
  const pcts = f.percentiles && typeof f.percentiles === "object" ? f.percentiles as Record<string, number> : {};
  const rows: { k: string; v: string }[] = [];
  const add = (k: string, x: string | null) => { if (x !== null) rows.push({ k, v: x }); };
  add("Sessions with a value", ok(f.n) ? int(f.n) : null);
  add("Average", ok(f.mean) ? v(f.mean) : null);
  add("95% range of the average", Array.isArray(f.mean_interval_95) && ok(f.mean_interval_95[0]) && ok(f.mean_interval_95[1])
    ? `${v(f.mean_interval_95[0])} to ${v(f.mean_interval_95[1])}` : null);
  add("Median", ok(f.median) ? v(f.median) : null);
  add("Standard deviation", ok(f.std) ? v(f.std) : null);
  add("Lowest", ok(f.min) ? v(f.min) : null);
  for (const q of ["10", "25", "75", "90"]) add(`${q}th percentile`, ok(pcts[q]) ? v(pcts[q]) : null);
  add("Highest", ok(f.max) ? v(f.max) : null);
  add("Above zero", ok(f.share_positive) ? share(f.share_positive) : null);
  add("Below zero", ok(f.share_negative) ? share(f.share_negative) : null);
  add("Exactly zero", ok(f.share_zero) ? share(f.share_zero) : null);
  add("Sessions with no value (left out)", ok(f.no_value) && f.no_value > 0 ? int(f.no_value) : null);
  // the same measure over every session with a value, the qualifying ones too (figure.baseline, the server's): the
  // ordinary-day figure existed only in the tool's output for a further measure (users r2 A3)
  const b = f.baseline && typeof f.baseline === "object" ? f.baseline as Record<string, any> : null;
  if (b && ok(b.n) && b.n !== f.n) {
    add(`Average on every session with a value, these included (${int(b.n)})`, ok(b.mean) ? v(b.mean) : null);
    add(`Median on every session with a value, these included (${int(b.n)})`, ok(b.median) ? v(b.median) : null);
  }
  if (rows.length < 2) return null;
  const method = methodSentence(f);
  return (
    <div data-testid="statistics-figures">
      <Table columns={[{ key: "k", label: "" }, { key: "v", label: "Over every session counted", right: true }]}
        rows={rows} rowKey={(r) => r.k} maxHeight={null} />
      {method && <p className="v12r-note">{method}</p>}
    </div>
  );
}

/** The server's own sentence of a measure (MeasureView.headline: its average, median, range and share above zero), less the
    symbol it starts with; "" when it has none. */
export function measureSentence(m: MeasureView): string {
  const h = typeof m.headline === "string" ? m.headline.trim() : "";
  return h.replace(/^[A-Z]{1,6}\.\s+/, "");
}

/** "Values are in bp." for a measure whose values are not percents (C-1); "" otherwise. */
const unitSentence = (m: MeasureView) => (unitLabelOf(m) ? ` Values are in ${unitLabelOf(m)}.` : "");

/** The stored figure's own fields, for a measure type this page does not draw. */
function FigureFields({ f }: { f: Record<string, any> }) {
  const rows = Object.entries(f || {})
    .filter(([k, v]) => k !== "type" && v !== null && v !== undefined && !(Array.isArray(v) && v.length > 50))
    .map(([k, v]) => ({ k, v: typeof v === "number" ? num(v, 4) : typeof v === "string" ? v : JSON.stringify(v).slice(0, 200) }));
  if (!rows.length) return <Empty>The figure of this measure holds no fields to show.</Empty>;
  return (
    <Table columns={[{ key: "k", label: "Field" },
      { key: "v", label: "Stored value", render: (r) => <span className="v12r-wrap">{r.v}</span> }]}
      rows={rows} rowKey={(r) => r.k} maxHeight={null} />
  );
}

/** A measure that lists sessions (type "rows": {total, columns, rows: [{date, values}]}) as the table the plan asked for, every
    stored row with its own columns. Before, the page showed only "33 sessions meet the conditions" under a promise of a
    table, so the year-by-year changes the answer quoted were nowhere on the page (users r1 #202, #213). */
const isRows = (f: any) => f && f.type === "rows" && Array.isArray(f.rows) && Array.isArray(f.columns);
export function RowsTable({ f }: { f: Record<string, any> }) {
  const cols: string[] = f.columns.map((c: unknown) => String(c));
  const cell = (c: string, x: unknown) => {
    if (typeof x !== "number" || !Number.isFinite(x)) return x === null || x === undefined ? "—" : String(x);
    if (/%/.test(c)) return `${x.toFixed(2)}%`;
    if (/^year$/i.test(c)) return String(Math.round(x));
    return num(x, 4);
  };
  type Row = { key: string; date: string; values: unknown[] };
  const rows: Row[] = f.rows.map((r: any, i: number) => ({ key: `${r?.date ?? ""}-${i}`, date: String(r?.date ?? ""), values: Array.isArray(r?.values) ? r.values : [] }));
  return (
    <div data-testid="rows-table">
      <Table columns={[
        { key: "date", label: "Date", render: (r: Row) => (r.date ? fmtDate(r.date) : "—") },
        ...cols.map((c, j) => ({ key: `c${j}`, label: c, right: true, render: (r: Row) => cell(c, r.values[j]) })),
      ]} rows={rows} rowKey={(r: Row) => r.key} maxHeight={440} />
      {ok(f.total) && f.total > rows.length && <p className="v12r-note">The record keeps {int(rows.length)} of these {int(f.total)} rows, in the order shown.</p>}
    </div>
  );
}

export function OtherMeasure({ m }: { m: MeasureView }) {
  return (
    <Section q="What did the study find?" testid="first-measure">
      {isRows(m.figure) ? <RowsTable f={m.figure as Record<string, any>} /> : <FigureFields f={m.figure as Record<string, any>} />}
    </Section>
  );
}

/* ------------------------------------------------------------------------------------------------ further measures */

/** A further measure: its short name, its exact wording once, and what the answer above does not already say (the
    share itself is in the answer: here only its range and its years). */
export function MoreMeasure({ m, grouped = false }: { m: MeasureView; grouped?: boolean }) {
  const f = m.figure as any;
  const freq = m.type === "frequency" && isFrequency(f);
  const stats = m.type === "statistics" && ok(f?.mean);
  const perGroup = grouped && !!(m as MeasureViewGrouped).groups?.length;
  // in a study with groups the measure's own figure is over every session, the groups together: said so, never left to
  // read as one group's (users r1 #191, #208, #236). The server's per-group figures come first when it sends them; else its
  // own headline, which names each group's figure.
  const pooled = grouped ? "All sessions, the groups together: " : "";
  const method = methodSentence(f);
  return (
    <div className="v12r-more-one" data-testid="more-measure">
      <h3><span className="v12-key sq" style={{ background: colorOf(m) }} />{measureName(m.index)}</h3>
      <p className="v12r-note" style={{ marginTop: 0 }}>{stop(cap(m.label))}</p>
      {perGroup && <ByGroup m={m} />}
      {grouped && !perGroup && m.headline && <p className="v12r-said" data-testid="more-group-headline">{m.headline}</p>}
      {freq && f.interval_95 && !perGroup && (
        <p className="v12r-said" style={{ marginTop: 10 }} data-testid="more-range">
          {grouped
            ? <>{pooled}its share was {pct(f.percent)} ({int(f.k)} of {int(f.n)}) and its 95% range {pct(f.interval_95[0])} to {pct(f.interval_95[1])}.</>
            : <>Its 95% range is {pct(f.interval_95[0])} to {pct(f.interval_95[1])}.</>}
          {method ? ` ${method}` : ""}
        </p>
      )}
      {stats && !perGroup && (
        <p className="v12r-said" style={{ marginTop: 10 }} data-testid="more-average">
          {grouped ? `${pooled}the average was` : "The average was"} {valueIn(m.value_kind, f.mean, unitLabelOf(m))}
          {ok(f.median) ? ` and the median ${valueIn(m.value_kind, f.median, unitLabelOf(m))}` : ""}{ok(f.n) ? `, over ${plural(f.n, "session")}` : ""}.
          {unitSentence(m)}
        </p>
      )}
      {/* every statistics measure shows the server's sentence and its stored figures (spread, percentiles, share above and
          below zero, every session's average), not only the first: the description promised them (users r2 A3, C-2) */}
      {stats && !grouped && measureSentence(m) && <p className="v12r-said" data-testid="more-headline">{cap(measureSentence(m))}</p>}
      {stats && !perGroup && <div style={{ marginTop: 10 }}><StatisticsFigures m={m} /></div>}
      {isRows(f) && <RowsTable f={f} />}
      {!freq && !stats && !grouped && !isRows(f) && (m.headline ? <p className="v12r-said">{m.headline}</p> : <FigureFields f={f} />)}
      {freq && m.by_year?.length ? (
        <Disclosure label={grouped ? "By year, all sessions (the groups together)" : "By year"} testid="more-by-year">
          <YearBars m={m} f={f} />
        </Disclosure>
      ) : null}
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------ the sessions */

const WEEKDAY = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const weekday = (d: string) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(d);
  return m ? WEEKDAY[new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])).getUTCDay()] : "";
};
/** The times of day the plan names in New York time (minutes after midnight): "open + 5 minutes", "10:30". At most three.
    `prices`: the moments at which the plan reads a price ({"type": "price", "at": ...}), the close of the bar that ended then. */
export function planMoments(plan: unknown, prices?: Set<number>): number[] {
  const out = new Set<number>();
  const walk = (x: unknown) => {
    if (!x || typeof x !== "object") return;
    if (Array.isArray(x)) { x.forEach(walk); return; }
    const o = x as Record<string, any>;
    const at = o.at;
    const add = (mi: number) => { out.add(mi); if (o.type === "price") prices?.add(mi); };
    if (at && typeof at === "object" && !Array.isArray(at)) {
      if (at.anchor === "open" && ok(at.minutes) && at.minutes > 0) add(570 + at.minutes);
      const ny = !at.zone || at.zone === "America/New_York";
      if (typeof at.clock === "string" && ny && /^\d{1,2}:\d{2}$/.test(at.clock)) {
        const [h, mi] = at.clock.split(":").map(Number);
        add(h * 60 + mi);
      }
    } else if (typeof at === "string" && /^\d{1,2}:\d{2}$/.test(at)) {
      const [h, mi] = at.split(":").map(Number);
      add(h * 60 + mi);
    }
    Object.values(o).forEach(walk);
  };
  walk(plan);
  return [...out].filter((m) => m > 570 && m < 960).sort((a, b) => a - b).slice(0, 3);
}

/** The furthest later session the plan's measure reads (the largest "day" in it: 5 for "the close five sessions later"), 0
    when it reads only the session itself. Read off the plan as written; nothing is worked out from prices. */
export function laterSessions(measure: unknown): number {
  let most = 0;
  const walk = (x: unknown) => {
    if (!x || typeof x !== "object") return;
    if (Array.isArray(x)) { x.forEach(walk); return; }
    const o = x as Record<string, unknown>;
    if (typeof o.day === "number" && Number.isFinite(o.day) && o.day > most) most = o.day;
    Object.values(o).forEach(walk);
  };
  walk(measure);
  return most;
}

const NY_HM = new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });

/** A New York clock time on a date as unix seconds (daylight saving included). */
export function nyUnix(day: string, minutes: number): number | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(day);
  if (!m) return null;
  const want = `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
  for (const off of [4, 5]) {
    const t = Date.UTC(+m[1], +m[2] - 1, +m[3], Math.floor(minutes / 60) + off, minutes % 60) / 1000;
    if (NY_HM.format(new Date(t * 1000)) === want) return t;
  }
  return null;
}

/* ------------------------------------------------------------------------------------------------ what was left out */

/** The reason of a note such as "5,775 sessions could not be evaluated and are left out: <why>." */
function whyNotJudged(notes: string[]): string | null {
  const n = notes.find((x) => /could not be (evaluated|judged)/i.test(x));
  if (!n) return null;
  const i = n.indexOf(":");
  return i >= 0 ? stop(cap(n.slice(i + 1).trim())) : null;
}

export function LeftOut({ view, grouped = false }: { view: ResultView; grouped?: boolean }) {
  const s = view.study!;
  const notes = view.notes ?? [];
  const why = whyNotJudged(notes);
  const ne = ok(s.not_evaluable) ? s.not_evaluable : null;
  const inPeriod = ok(s.sessions?.in_period) ? s.sessions.in_period : null;
  const rest = notes.filter((x) => !/could not be (evaluated|judged)/i.test(x));
  const conds = s.conditions ?? [];
  return (
    <Section q="What was left out?" testid="left-out">
      <div className="v12r-left v12-prose">
        {ne !== null && (
          <p data-testid="not-evaluable">
            {ne === 0
              ? "Every session in the period could be judged."
              : `${plural(ne, "session")}${inPeriod !== null ? ` of the ${int(inPeriod)} in the period` : ""} `
                + `could not be judged and ${ne === 1 ? "is" : "are"} left out.`}
            {ne > 0 && why ? ` ${why}` : ""}
          </p>
        )}
        {conds.map((c, i) => (
          <p key={i} data-testid="condition">
            {cap(c.text)}: true on {plural(c.true, "session")}, not on {int(c.false)}
            {ok(c.unknown) && c.unknown > 0 ? `, and it could not be told on ${int(c.unknown)}` : ""}.
            {conds.length > 1 && ok(c.cumulative_true)
              ? ` ${plural(c.cumulative_true, "session")} met this and every condition before it.` : ""}
          </p>
        ))}
        {/* a study that compares groups has conditions: its groups' definitions (users r1 #299) */}
        {conds.length === 0 && (grouped
          ? <p>Beyond the groups' own definitions the study had no conditions: every session that could be judged was counted in the group it belongs to.</p>
          : <p>The study had no conditions: every session that could be judged was counted.</p>)}
        {rest.map((x, i) => <p key={`n${i}`} className="mute">{x}</p>)}
      </div>
    </Section>
  );
}

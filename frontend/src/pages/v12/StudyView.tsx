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
import { useVirtualizer } from "@tanstack/react-virtual";
import { ChevronDown, ChevronRight } from "lucide-react";
import { useMemo, useRef, useState, type ReactNode } from "react";
import { useSessions, useStoredGroupFigures, type StoredGroupFigures, type FrequencyFigure, type MeasureView, type MeasureViewGrouped, type Outcome, type ResultView, type StudyGroup, unitLabelOf } from "./api";
import { Bars } from "./charts/Bars";
import type { CandleMark } from "./charts/Candles";
import { Histogram } from "./charts/Histogram";
import { date as fmtDate, int, measureValue, num, pct, plural, points, share } from "./format";
import SessionSheet from "./SessionSheet";
import "./study.css";
import { seriesColor, T } from "./theme";
import { Empty, Loading, Problem, Section, StaleNote, Table, TableToggle } from "./ui";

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
/** A statistics measure's wording as a column name: what is measured, without "the average and median of" and the list of
    figures the plan asked for (those are the measure's, not each session's value). */
export function valueWording(label: string, max = 44): string {
  return shortWording(label.trim().replace(/^the average and median of /i, "").replace(/,? with its standard deviation[\s\S]*$/i, ""), max);
}
const lower = (s: string) => (s ? s.charAt(0).toLowerCase() + s.slice(1) : s);

/** A year or weekday holding fewer sessions than this: its share says little, and the page says how many it holds. */
const THIN = 20;
/** Fewer sessions than this in the group compared with: no comparison is made at all. */
export const TOO_FEW = 30;
/** Fewer sessions than this in the group compared with: the group is called small and no conclusion is drawn. */
const ENOUGH = 100;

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

export default function StudyView({ view }: { view: ResultView }) {
  const s = view.study;
  // a study with groups whose view carries no group figures per measure: they are read from the stored record (the same
  // figures the assistant quotes), so every measure gets its table by group (triage rank 8). Before any return: a hook.
  const needStored = !!s?.measures?.length && (s.insight?.groups ?? []).length > 0 && !(s.measures[0] as MeasureViewGrouped).groups?.length;
  const stored = useStoredGroupFigures(view.id, needStored);
  const measures = useMemo(() => withStoredGroups(s?.measures ?? [], needStored ? stored.data : undefined), [s?.measures, needStored, stored.data]);
  if (!s || !s.measures?.length) {
    return (
      <>
        <StaleNote stale={view.stale} />
        <Section q="What did the study find?" testid="study-view">
          <Empty>This study stored no measure to show.</Empty>
        </Section>
      </>
    );
  }
  const groups = s.insight?.groups ?? [];
  const [first, ...rest] = measures;
  // groups with a measure of their own: the plan's measure over every session is then about something else
  const ownMeasures = groups.some((g) => !!g.definition && g.definition.includes("; counted:"));
  const bands = groups.length > 0 && !(view.plan?.groups ?? []).length;
  return (
    <div data-testid="study-view">
      {/* V13: an out-of-date record says so first (the answer above is what was calculated then) */}
      <StaleNote stale={view.stale} />
      {groups.length > 0 ? (
        <>
          <GroupsSection groups={groups} bands={bands} spread={spreadSentence(s.insight)} first={first}
            finding={(s.insight?.findings ?? []).find((x: { id: string; text?: string }) => x.id === "groups")?.text ?? null} />
          {/* a statistics measure's stored spread over every session, the groups together, labelled so: its description
              promises these figures and a grouped page showed none of them (users r2 A3) */}
          {!ownMeasures && first.type === "statistics" && (
            <Section q="How were the values spread over all sessions?" testid="first-measure-spread"
              lede={`All sessions, the groups together: not a group of its own.${unitSentence(first)}`}>
              <StatisticsFigures m={first} />
            </Section>
          )}
          {!ownMeasures && isFrequency(first.figure) && (
            <>
              <ByYear m={first} f={first.figure} scope="All sessions, the groups together." />
              <ByWeekday m={first} f={first.figure} scope="All sessions, the groups together." />
            </>
          )}
        </>
      ) : (
        <FirstMeasure m={first} rest={rest} rangeSaid={(view.answer?.short ?? []).some((x) => x.includes("95% range"))}
          findings={s.insight?.findings ?? []} answered={answerText(view)} />
      )}
      {rest.length > 0 && (
        <Section q="What else was measured?" ruled testid="more-measures">
          <div className="v12r-more">
            {rest.map((m) => <MoreMeasure key={m.index} m={m} grouped={groups.length > 0} />)}
          </div>
        </Section>
      )}
      <SessionsSection view={view} m={first} grouped={groups.length > 0} ownMeasures={ownMeasures} />
      <LeftOut view={view} grouped={groups.length > 0 && !bands} />
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------ the first measure */

/** Every sentence of the answer drawn above (Result.tsx), to tell whether a measure's own sentence is already on the page. */
const answerText = (view: ResultView): string => {
  const a = (view.answer ?? {}) as { lead?: unknown; points?: unknown; short?: unknown };
  const list = (x: unknown) => (Array.isArray(x) ? x.filter((y) => typeof y === "string") : []);
  return [typeof a.lead === "string" ? a.lead : "", ...list(a.points), ...list(a.short)].join(" ");
};

type InsightFinding = { id: string; text?: string; numbers?: Record<string, any> | null };

function FirstMeasure({ m, rest, rangeSaid, findings, answered = "" }: {
  m: MeasureView; rest: MeasureView[]; rangeSaid: boolean; findings: InsightFinding[]; answered?: string;
}) {
  const f = m.figure as any;
  if (m.type === "frequency" && isFrequency(f)) return <FrequencyMeasure m={m} f={f} rest={rest} rangeSaid={rangeSaid} findings={findings} />;
  if (m.type === "statistics") return <StatisticsMeasure m={m} answered={answered} />;
  return <OtherMeasure m={m} />;
}

function FrequencyMeasure({ m, f, rest, rangeSaid, findings }: {
  m: MeasureView; f: FrequencyFigure; rest: MeasureView[]; rangeSaid: boolean; findings: InsightFinding[];
}) {
  // an outcome that spans several sessions has no chance figure (neighbouring sessions share it); the record says why. A record
  // stored before that rule carries a z-test p-value with no reason beside it: insight withholds it from the stored plan's
  // horizon, and the page takes its reason, so the two never disagree (statistics review, the duplicated chance gate)
  const fromInsight = (findings.find((x) => x.id === "baseline")?.numbers as any)?.p_value_withheld;
  const withheld: string | null = typeof (f.against_other_sessions as any)?.p_value_withheld === "string"
    ? (f.against_other_sessions as any).p_value_withheld : typeof fromInsight === "string" ? fromInsight : null;
  const ago = f.against_other_sessions && (ok(f.against_other_sessions.p_value) || withheld) ? f.against_other_sessions : null;
  // the sessions the conditions left out: too few of them (for example only the flat first candles, on which the outcome
  // cannot happen) make every comparison with them, and with every session, meaningless
  const leftOutTooFew = !!ago && ago.other_n < TOO_FEW;
  const base = f.baseline && ok(f.baseline.percent) && ok(f.baseline.n) ? f.baseline : null;
  const showBase = !!base && base.n !== f.n && !leftOutTooFew;   // the same sessions: the baseline is the rate itself
  const others = rest.filter((x) => isFrequency(x.figure));

  const rows: RateRow[] = [
    { key: `m${m.index}`, label: shortWording(m.label), full: cap(m.label), percent: f.percent, k: f.k, n: f.n, color: colorOf(m),
      interval: f.interval_95 ?? null },
    // "these included": the bar is every session, the qualifying ones too, unlike the sentence's sessions left out (users r1 #243)
    ...(showBase ? [{ key: "baseline", label: "Every session, these included",
      full: `Every session that could be judged, without the conditions: ${m.label}`,
      percent: base!.percent, k: base!.k, n: base!.n, color: T.neutral, interval: null }] : []),
    ...others.map((x) => {
      const g = x.figure as FrequencyFigure;
      return { key: `m${x.index}`, label: `${measureName(x.index)}: ${shortWording(x.label)}`, full: cap(x.label), percent: g.percent,
        k: g.k, n: g.n, color: colorOf(x), interval: null };
    }),
  ];

  const said: string[] = [];
  // a difference between two shown percentages is written from the figures as shown (one decimal each), so that 79.0% and
  // 40.9% never read as "38.0 points" (users r1 #304); the server's stored difference is not used here, so that one gap is
  // never "2.4 points" in the headline (insight._points) and "2.3 points" in this sentence (final walk, 6af032d47cd7)
  const shownDiff = (a: number, b: number) => Number(a.toFixed(1)) - Number(b.toFixed(1));
  if (showBase) {
    const d = shownDiff(f.percent, base!.percent);
    said.push(Math.abs(d).toFixed(1) === "0.0"
      ? "On every session that could be judged, without the conditions, it was the same to one decimal "
        + `(${pct(base!.percent)} of ${int(base!.n)}).`
      : `On every session that could be judged, without the conditions, it was ${pct(base!.percent)} of ${int(base!.n)}: `
        + `${points(d)} ${d > 0 ? "lower" : "higher"}.`);
  }
  if (ago && !leftOutTooFew) {
    const d = shownDiff(f.percent, ago.other_percent);
    const head = `On the ${plural(ago.other_n, "session")} the conditions left out it was ${pct(ago.other_percent)}`;
    const chance = `${head}; a difference of ${points(d)} or more would come up ${chanceWords(ago.p_value)} by chance if both had `
      + `the same underlying rate.${chanceVerdict(ago.p_value)}`;
    // both sides decide whether a chance figure means anything, as for two groups: a handful of qualifying sessions is
    // too few, however many other sessions there are
    said.push(f.n < TOO_FEW
      ? `${head}. Fewer than ${TOO_FEW} sessions met the conditions, too few to say whether the difference of ${points(d)} is more than chance.`
      : ago.other_n < ENOUGH
        ? `${head}. That group is small, so the difference of ${points(d)} says little.`
        : withheld
          ? `${head}, a difference of ${points(d)}. No chance figure is given: ${withheld}.`
          : f.n < ENOUGH
            ? `${chance} With fewer than ${ENOUGH} sessions meeting the conditions, take that with caution.`
            : chance);
  }
  if (!f.interval_95 && typeof (f as any).interval_withheld === "string") {
    said.push(`No 95% range is given: ${(f as any).interval_withheld}.`);
  }
  const method = methodSentence(f);
  if (method) said.push(method);
  // a range stored before V13 for an outcome neighbouring sessions share takes each session as independent (insight says so)
  const tooNarrow = !(f as any).interval_method && !!findings.find((x) => x.id === "sample")?.text?.includes("the real range is wider");
  const range = f.interval_95 && !rangeSaid
    ? `The thin line across the first bar is its 95% range: ${pct(f.interval_95[0])} to ${pct(f.interval_95[1])}`
      + (tooNarrow ? ", but it takes each session as independent although neighbouring sessions share the outcome, so the real range is wider." : ".")
    : "";

  return (
    <>
      {rows.length > 1 ? (
        <Section q="How does it compare?" testid="first-measure"
          lede={`Each bar is the share of sessions on which it happened. Hover a bar for its exact wording.${range ? ` ${range}` : ""}`}>
          <RateCompare rows={rows} />
          {said.length > 0 && <p className="v12r-said" data-testid="baseline-sentence">{said.join(" ")}</p>}
        </Section>
      ) : (range || said.length > 0) ? (
        <Section q="How sure is this figure?" testid="first-measure">
          <p className="v12r-said" data-testid="baseline-sentence">
            {range ? `The 95% range is ${pct(f.interval_95![0])} to ${pct(f.interval_95![1])}.` : ""}
            {range && said.length ? " " : ""}{said.join(" ")}
          </p>
        </Section>
      ) : null}
      <ByYear m={m} f={f} served={findings.find((x) => x.id === "years")?.text ?? null} />
      <ByWeekday m={m} f={f} />
    </>
  );
}

interface RateRow {
  key: string; label: string; full: string; percent: number; k: number; n: number; color: string; interval: [number, number] | null;
  note?: string;
}
const rangeOf = (r: RateRow) => (r.interval ? `95% range ${pct(r.interval[0])} to ${pct(r.interval[1])}` : "");

/** Rates on one 0-100% scale, one row each, a short name above its bar and the exact wording on hover, the 95% range as
    a thin line across a bar. Hand-drawn (DESIGN allows SVG/HTML bars): Bars cannot draw a range. */
function RateCompare({ rows }: { rows: RateRow[] }) {
  const chart = (
    <div className="v12r-rates" data-testid="rate-compare">
      {rows.map((r) => {
        const title = `${r.full}\n${pct(r.percent)}, ${int(r.k)} of ${int(r.n)} sessions${r.interval ? `; ${rangeOf(r)}` : ""}`;
        return (
          <div className="v12r-rate" key={r.key} title={title} data-testid="rate-row">
            <div className="lab">{r.label}</div>
            <div className="row">
              <div className="track">
                {[25, 50, 75].map((g) => <span key={g} className="grid" style={{ left: `${g}%` }} />)}
                <span className="bar" style={{ width: `${Math.max(0, Math.min(100, r.percent))}%`, background: r.color }} />
                {r.interval && (
                  <span className="ci" style={{
                    left: `${Math.max(0, r.interval[0])}%`,
                    width: `${Math.max(0.3, Math.min(100, r.interval[1]) - Math.max(0, r.interval[0]))}%`,
                  }} />
                )}
              </div>
              <span className="val">{pct(r.percent)}</span>
            </div>
            {r.note && <div className="sub">{r.note}</div>}
          </div>
        );
      })}
      <div className="v12r-rate axis" aria-hidden="true">
        <div className="row">
          <div className="track ticks">
            {[0, 25, 50, 75, 100].map((g) => <span key={g} style={{ left: `${g}%` }}>{g}%</span>)}
          </div>
          <span className="val" />
        </div>
      </div>
    </div>
  );
  return (
    <TableToggle chart={chart} table={
      <Table columns={[
        { key: "label", label: "", render: (r: RateRow) => <span className="v12r-wrap" title={r.full}>{r.label}</span> },
        { key: "percent", label: "Share", right: true, render: (r: RateRow) => pct(r.percent) },
        { key: "kn", label: "Sessions", right: true, render: (r: RateRow) => `${int(r.k)} of ${int(r.n)}` },
        { key: "ci", label: "95% range", right: true,
          render: (r: RateRow) => (r.interval ? `${pct(r.interval[0])} to ${pct(r.interval[1])}` : "—") },
      ]} rows={rows} rowKey={(r) => r.key} maxHeight={null} />
    } />
  );
}

/* ------------------------------------------------------------------------------------------------ groups */

/** The groups side by side. No bar for "every session": over every session the measure can include sessions on which the
    outcome cannot happen (a flat first candle), and the groups are the answer. */
/** The one chance figure for three or more groups (the groups finding's numbers.spread, worked out by insight.study): its
    sentence, or the sentence saying why none is given. Null when the study has fewer than three groups. */
export function spreadSentence(ins: { findings?: { id: string; numbers?: Record<string, any> }[] } | null | undefined): string | null {
  const sp = ins?.findings?.find((f) => f.id === "groups")?.numbers?.spread;
  return sp && typeof sp.sentence === "string" ? sp.sentence : null;
}

export function GroupsSection({ groups, bands, spread, first, finding }: {
  groups: StudyGroup[]; bands: boolean; spread?: string | null; first?: MeasureView; finding?: string | null;
}) {
  const freq = groups.filter((g) => g.type === "frequency" && ok(g.percent) && ok(g.n) && g.n > 0);
  const word = bands ? "band" : "group";
  // the server's per-group figures of the first measure (ranges, the difference, the method), when it sends them
  const own = first && (first as MeasureViewGrouped).groups?.length ? first : null;
  // without them, a table of what the view does carry (insight.groups) and the server's own "Group by group" finding, which
  // holds the chance figure between two groups or the reason none is given (users r1, triage rank 8)
  const fallback = own ? null : <GroupTableFromInsight groups={groups} bands={bands} first={first} finding={finding} />;
  if (!freq.length) {
    return (
      <Section q={`How did the ${word}s compare?`} testid="groups">
        {own ? <ByGroup m={own} word={word} pooled={!groups.some((g) => !!g.definition && g.definition.includes("; counted:"))} /> : fallback}
      </Section>
    );
  }
  const color = seriesColor(0) ?? T.neutral;
  const rows: RateRow[] = [
    ...freq.map((g, i) => ({
      key: `g${i}`, label: g.label, full: g.definition ? `${g.label}: ${g.definition}` : g.label,
      percent: g.percent!, k: g.k ?? 0, n: g.n!, color, interval: g.interval_95 ?? null,
      note: g.small ? `only ${plural(g.n!, "session")}: too few to say much` : undefined,
    })),
  ];
  return (
    <Section q={`How did the ${word}s compare?`} testid="groups"
      lede={`Each bar is the share of the ${word}'s sessions on which it happened`
        + `${freq.some((g) => g.interval_95) ? "; the thin line is its 95% range" : ""}.`
        + `${bands ? "" : " Hover a bar for the group's exact definition."}`
        + `${spread && !fallback ? ` ${spread}` : ""}`}>
      <RateCompare rows={rows} />
      {own ? <ByGroup m={own} word={word} pooled={!groups.some((g) => !!g.definition && g.definition.includes("; counted:"))} /> : fallback}
    </Section>
  );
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

function ByYear({ m, f, scope, served }: { m: MeasureView; f: FrequencyFigure; scope?: string; served?: string | null }) {
  if (!m.by_year?.length) return null;
  const ys = m.by_year.filter((y) => ok(y.percent));
  const lo = ys.reduce((a, y) => (y.percent < a.percent ? y : a), ys[0]);
  const hi = ys.reduce((a, y) => (y.percent > a.percent ? y : a), ys[0]);
  const pre = scope ? `${scope} ` : "";
  const thin = ys.filter((y) => ok(y.n) && y.n < THIN);
  const kn = (y: { k: number; n: number }) => `${int(y.k)} of ${int(y.n)}`;
  const thinSaid = thin.length
    ? ` The number under each year is how many sessions it holds; ${thin.length === ys.length ? "every year holds"
      : `${thin.length} of the ${ys.length} years ${thin.length === 1 ? "holds" : "hold"}`} fewer than ${THIN}, and a share from so few says little.`
    : "";
  // the lowest and highest year are quoted only from years that hold enough sessions to mean something
  const solid = ys.filter((y) => ok(y.n) && y.n >= THIN);
  const slo = solid.reduce((a, y) => (y.percent < a.percent ? y : a), solid[0]);
  const shi = solid.reduce((a, y) => (y.percent > a.percent ? y : a), solid[0]);
  // the lowest and highest year in the server's own words (insight's "years" finding, the sentence the tool and the short view
  // give), with the server's cutoff: the page worked out a range of its own over years of 20 sessions or more, so the page,
  // the tool and the short view named three different ranges (users r2 A3, C-2). Without that sentence, as before.
  const ranSaid = served
    ? ` ${stop(served)}`
    : !thin.length
    ? ` It ran from ${pct(lo.percent)} in ${lo.year} to ${pct(hi.percent)} in ${hi.year}.`
    : solid.length > 1
      ? ` Among the years with ${THIN} or more sessions it ran from ${pct(slo.percent)} in ${slo.year} (${kn(slo)}) to `
        + `${pct(shi.percent)} in ${shi.year} (${kn(shi)}).`
      : "";
  return (
    <Section q="Was it the same every year?" testid="by-year"
      lede={ys.length > 1
        ? `${pre}Each bar is the share in one calendar year; the line is the share over all years.${ranSaid}${thinSaid}`
        : `${pre}The share in each calendar year; the line is the share over all years.${thinSaid}`}>
      <YearBars m={m} f={f} />
    </Section>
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

export function StatisticsMeasure({ m, answered }: { m: MeasureView; answered: string }) {
  const h = m.values?.histogram;
  const hasHist = !!h && !!h.counts?.length;
  // the server's sentence for this measure, unless the answer above already says it (users r2 A3)
  const said = measureSentence(m);
  const sentence = said && !answered.includes(said.slice(0, 60)) ? said : "";
  return (
    <Section q="How were the values spread?" testid="first-measure"
      lede={`${hasHist ? "Each bar counts the sessions whose value fell in that range; the table under it gives the stored figures." : ""}${unitSentence(m)}`.trim() || undefined}>
      {sentence && <p className="v12r-said" data-testid="measure-headline">{cap(sentence)}</p>}
      {hasHist && <Histogram edges={h!.edges} counts={h!.counts} valueKind={m.value_kind} unitLabel={unitLabelOf(m)} one="session" many="sessions" signed={false} />}
      <StatisticsFigures m={m} />
    </Section>
  );
}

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
const OUTCOME_WORD: Record<string, string> = { hit: "yes", miss: "no", unknown: "not known" };
export const OUTCOME_SAID: Record<string, string> = {
  hit: "it happened on this session", miss: "it did not happen on this session", unknown: "whether it happened could not be told",
};
const hm = (mi: number) => `${String(Math.floor(mi / 60)).padStart(2, "0")}:${String(mi % 60).padStart(2, "0")}`;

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

/** The plan's measure of index i (0: plan.measure, i: plan.more_measures[i - 1]), as written; null when not found. */
export function measurePlan(plan: unknown, i: number): unknown {
  const p = (plan ?? {}) as Record<string, any>;
  if (i === 0) return p.measure ?? null;
  const more = Array.isArray(p.more_measures) ? p.more_measures : [];
  return more[i - 1] ?? null;
}

type Pick = "all" | "counted" | Outcome;

/** The further measures whose values the session list shows in columns of their own (at most three: a fixed number of
    requests). Only measures with a value per session (statistics). */
const MORE_COLUMNS = 3;
type SortKey = { col: string; up: boolean } | null;

function SessionsSection({ view, m, grouped, ownMeasures }: { view: ResultView; m: MeasureView; grouped: boolean; ownMeasures?: boolean }) {
  const frequency = m.type === "frequency";
  const unknownToo = frequency && ok((m.figure as any)?.outcome_unknown) && (m.figure as any).outcome_unknown > 0;
  const [outcome, setOutcome] = useState<Pick>(unknownToo ? "counted" : "all");
  const q = useSessions(view.id, { measure: m.index, outcome: frequency && outcome !== "counted" ? outcome : "all", limit: 20000 });
  // one labelled column per further measure value (users r2 B3): each measure's own list from the server, joined by date
  const valued = (view.study?.measures ?? []).filter((x) => x.index !== m.index && x.type === "statistics").slice(0, MORE_COLUMNS);
  const q1 = useSessions(valued[0] ? view.id : undefined, { measure: valued[0]?.index ?? 0, outcome: "all", limit: 20000 });
  const q2 = useSessions(valued[1] ? view.id : undefined, { measure: valued[1]?.index ?? 0, outcome: "all", limit: 20000 });
  const q3 = useSessions(valued[2] ? view.id : undefined, { measure: valued[2]?.index ?? 0, outcome: "all", limit: 20000 });
  const moreData = [q1.data, q2.data, q3.data];
  const extra: ExtraColumn[] = useMemo(() => valued.map((x, i) => {
    const byDate = new Map<string, number | null>();
    for (const r of moreData[i]?.rows ?? []) byDate.set(r.date, r.value ?? null);
    return { key: `m${x.index}`, label: `${measureName(x.index)}: ${valueWording(x.label)}`, full: cap(x.label), kind: x.value_kind,
      unit: unitLabelOf(x), byDate, ready: !!moreData[i] };
  }), [valued.map((x) => x.index).join(","), q1.data, q2.data, q3.data]); // eslint-disable-line react-hooks/exhaustive-deps
  const [sort, setSort] = useState<SortKey>(null);
  const all = q.data?.rows ?? [];
  // "counted": the sessions on which the outcome could be told (yes and no), read off the list itself; then the order chosen
  // by a column header (the server's order, by date, until one is chosen). "Next in list" follows the order shown.
  const rows = useMemo(() => {
    const base = outcome === "counted" ? all.filter((r) => r.outcome === "hit" || r.outcome === "miss") : all;
    if (!sort) return base;
    const valueOf = (r: SessionRow): number | string | null => {
      if (sort.col === "date") return r.date;
      if (sort.col === "value") return ok(r.value) ? r.value : null;
      if (sort.col === "outcome") return OUTCOME_WORD[r.outcome] ?? null;
      const c = extra.find((x) => x.key === sort.col);
      const v = c?.byDate.get(r.date);
      return ok(v) ? v : null;
    };
    // sessions without a value go last whichever way the column is sorted
    return [...base].sort((a, b) => {
      const x = valueOf(a), y = valueOf(b);
      if (x === null || y === null) return x === null ? (y === null ? 0 : 1) : -1;
      const c = x < y ? -1 : x > y ? 1 : 0;
      return sort.up ? c : -c;
    });
  }, [all, outcome, sort, extra]);
  const hasValue = rows.some((r) => r.value !== null && r.value !== undefined);
  const [open, setOpen] = useState<number | null>(null);
  const filters: { o: Pick; label: string }[] = unknownToo
    ? [{ o: "counted", label: "Counted" }, { o: "hit", label: "Yes" }, { o: "miss", label: "No" }, { o: "unknown", label: "Not known" }]
    : [{ o: "all", label: "All" }, { o: "hit", label: "Yes" }, { o: "miss", label: "No" }];
  const pick = (o: Pick) => { setOutcome(o); setOpen(null); };
  const sortBy = (col: string) => { setSort((s) => (s && s.col === col ? { col, up: !s.up } : { col, up: col === "date" })); setOpen(null); };
  const sel = open !== null ? rows[open] : null;
  const priceAt = useMemo(() => new Set<number>(), [view.plan]);
  const moments = useMemo(() => planMoments(view.plan, priceAt), [view.plan, priceAt]);
  // a price read at 15:30 is the close of the 15:29 bar (the last bar that ended by then): the mark sits on the bar whose
  // price was used and says so; before, it sat on the 15:30 bar, which the study never read (users r2 A12)
  const marks: CandleMark[] = sel
    ? moments.map((mi) => (priceAt.has(mi)
      ? { t: nyUnix(sel.date, mi - 1) ?? NaN, label: `${hm(mi)} price = close of the ${hm(mi - 1)} bar`, kind: "note" as const }
      : { t: nyUnix(sel.date, mi) ?? NaN, label: hm(mi), kind: "note" as const }))
      .filter((x) => Number.isFinite(x.t))
    : [];
  // the measure's later sessions: the candles are of the session itself only, and the sheet says so (users r2 A12)
  const later = useMemo(() => laterSessions(measurePlan(view.plan, m.index)), [view.plan, m.index]);
  const what = frequency ? shortWording(m.label, 90) : valueWording(m.label, 90);
  const shown = outcome === "counted" ? rows.length : q.data?.total;

  return (
    <Section q="Which sessions were these?" testid="sessions"
      lede={frequency && ownMeasures
        ? <>Every session with a value and whether, on it, {m.label.replace(/^how often /, "")}: the study's own measure. Each group
          above counts a measure of its own, which this list does not show. Choose one to see that session (its one-minute candles
          where they are stored).</>
        : frequency
        ? <>Every session the study counted{grouped ? ", the groups together," : ""} and whether it happened on it. Choose one to see
          that session: its one-minute candles where they are stored{moments.length ? ", with the plan's times of day marked" : ""}.</>
        : <>Every session the study counted, with its value. Choose one to see that session (its one-minute candles where they
          are stored).</>}>
      <div className="v12r-sess-bar">
        {frequency && (
          <div className="v12-toggles" role="group" aria-label="Which sessions">
            {filters.map((x) => (
              <button key={x.o} aria-pressed={outcome === x.o} onClick={() => pick(x.o)} data-testid={`sessions-${x.o}`}>{x.label}</button>
            ))}
          </div>
        )}
        {q.data && ok(shown) && <span className="v12r-count" data-testid="sessions-count">{plural(shown, "session")}</span>}
      </div>
      {q.isError && <Problem error={q.error} what="The sessions could not be read; the figures above are unaffected." />}
      <Loading loading={q.isLoading || (q.isFetching && q.isPlaceholderData)} text="Reading the sessions…">
        {q.data ? (
          <>
            {rows.length
              ? <SessionList rows={rows} hasValue={hasValue} frequency={frequency} selected={open} onPick={setOpen}
                valueKind={m.value_kind} unit={unitLabelOf(m)} valueLabel={valueWording(m.label)} valueFull={cap(m.label)}
                extra={extra} sort={sort} onSort={sortBy} />
              : <Empty>No session is in this list.</Empty>}
            {outcome !== "counted" && q.data.total > rows.length && (
              <p className="v12r-note">Showing {int(rows.length)} of {int(q.data.total)}.</p>
            )}
          </>
        ) : null}
      </Loading>
      {sel && view.symbol && (
        <SessionSheet symbol={view.symbol} date={sel.date} onClose={() => setOpen(null)} marks={marks}
          note={frequency
            ? (
              <span title={cap(m.label)}>
                Counted as <strong>{OUTCOME_WORD[sel.outcome] ?? sel.outcome}</strong>: {OUTCOME_SAID[sel.outcome] ?? ""} ({lower(what)}).
              </span>
            )
            : (sel.value !== null && sel.value !== undefined
              ? <>{what}: <strong>{valueIn(m.value_kind, sel.value, unitLabelOf(m))}</strong></>
              : <>No value on this session ({lower(what)}).</>)}
          detail={later > 0 ? (
            <p className="v12r-note" data-testid="session-later">
              {later === 1 ? "This measure reads the next session too" : `This measure reads sessions up to ${later} later`}; the
              candles below are of {fmtDate(sel.date)} only, the session it is listed under.
            </p>
          ) : undefined}
          position={`${int(open! + 1)} of ${int(rows.length)}`}
          onPrev={open! > 0 ? () => setOpen(open! - 1) : undefined}
          onNext={open! < rows.length - 1 ? () => setOpen(open! + 1) : undefined} />
      )}
    </Section>
  );
}

const ROW_H = 34;
type SessionRow = { date: string; outcome: Outcome; value: number | null };
interface ExtraColumn { key: string; label: string; full: string; kind?: string | null; unit: string | null; byDate: Map<string, number | null>; ready: boolean }

/** A column header that sorts the list (aria-sort says the order). */
function SortHead({ col, label, title, sort, onSort, right }: {
  col: string; label: string; title?: string; sort?: SortKey; onSort?: (c: string) => void; right?: boolean;
}) {
  const on = sort?.col === col;
  if (!onSort) return <span className={right ? "r" : undefined} title={title}>{label}</span>;
  return (
    <span className={right ? "r" : undefined} role="columnheader" aria-sort={on ? (sort!.up ? "ascending" : "descending") : "none"}>
      <button type="button" className="v12r-sort" onClick={() => onSort(col)} title={title ? `${title}\nClick to sort` : "Click to sort"}
        data-testid={`sessions-sort-${col}`}>
        {label}{on ? (sort!.up ? " ▲" : " ▼") : ""}
      </button>
    </span>
  );
}

function SessionList({ rows, hasValue, frequency, selected, onPick, valueKind, unit, valueLabel = "Value", valueFull, extra = [], sort, onSort }: {
  rows: SessionRow[]; hasValue: boolean; frequency: boolean; selected: number | null;
  onPick: (i: number) => void;
  valueKind?: string | null;
  unit?: string | null;
  valueLabel?: string;
  valueFull?: string;
  extra?: ExtraColumn[];
  sort?: SortKey;
  onSort?: (col: string) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const v = useVirtualizer({ count: rows.length, getScrollElement: () => box.current, estimateSize: () => ROW_H, overscan: 14 });
  // the group(s) each session is in, when the server sends them (`groups` on a row): a study comparing groups listed its
  // sessions with no way to tell a red open from another day (users r1 #275, #299). Never worked out here.
  const groupsOf = (r: unknown): string[] | null => (Array.isArray((r as { groups?: unknown }).groups) ? (r as { groups: string[] }).groups : null);
  const hasGroups = rows.some((r) => groupsOf(r) !== null);
  const cols = useMemo(() => ["minmax(120px, 1.2fr)", "70px", ...(hasGroups ? ["minmax(120px, 1.4fr)"] : []), ...(frequency ? ["minmax(90px, 1fr)"] : []),
    ...(hasValue ? ["minmax(120px, 1.2fr)"] : []), ...extra.map(() => "minmax(120px, 1.2fr)")].join(" "), [frequency, hasValue, hasGroups, extra]);
  return (
    <div ref={box} className="v12-tbox v12r-vbox" style={{ maxHeight: 440 }} data-testid="session-list">
      <div className="v12r-vrow head" style={{ gridTemplateColumns: cols }}>
        <SortHead col="date" label="Date" sort={sort} onSort={onSort} /><span>Day</span>{hasGroups && <span>Group</span>}
        {frequency && <SortHead col="outcome" label="Happened" title={valueFull} sort={sort} onSort={onSort} />}
        {hasValue && <SortHead col="value" label={valueLabel} title={valueFull} sort={sort} onSort={onSort} right />}
        {extra.map((c) => <SortHead key={c.key} col={c.key} label={c.label} title={c.full} sort={sort} onSort={onSort} right />)}
      </div>
      <div style={{ height: v.getTotalSize(), position: "relative" }}>
        {v.getVirtualItems().map((it) => {
          const r = rows[it.index];
          return (
            <button key={it.key} className={`v12r-vrow${selected === it.index ? " sel" : ""}`} data-testid="session-row"
              style={{ gridTemplateColumns: cols, position: "absolute", top: 0, left: 0, right: 0, height: ROW_H,
                transform: `translateY(${it.start}px)` }}
              onClick={() => onPick(it.index)}>
              <span>{fmtDate(r.date)}</span>
              <span className="mute">{weekday(r.date)}</span>
              {hasGroups && <span className="v12r-wrap" data-testid="session-group">{groupsOf(r)?.length ? groupsOf(r)!.join(", ") : "none"}</span>}
              {frequency && <span>{OUTCOME_WORD[r.outcome] ?? r.outcome ?? "—"}</span>}
              {hasValue && <span className="r">{r.value === null || r.value === undefined ? "—" : valueIn(valueKind, r.value, unit)}</span>}
              {extra.map((c) => {
                const x = c.byDate.get(r.date);
                return <span key={c.key} className="r" data-testid="session-more-value">{c.ready ? (ok(x) ? valueIn(c.kind, x, c.unit) : "—") : "…"}</span>;
              })}
            </button>
          );
        })}
      </div>
    </div>
  );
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

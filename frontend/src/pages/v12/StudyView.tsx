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
import { useSessions, type FrequencyFigure, type MeasureView, type Outcome, type ResultView, type StudyGroup } from "./api";
import { Bars } from "./charts/Bars";
import type { CandleMark } from "./charts/Candles";
import { Histogram } from "./charts/Histogram";
import { date as fmtDate, int, num, pct, plural, points, price } from "./format";
import SessionSheet from "./SessionSheet";
import { seriesColor, T } from "./theme";
import { Empty, Loading, Problem, Section, Table, TableToggle } from "./ui";

/* ------------------------------------------------------------------------------------------------ small pieces */

const ok = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);
const cap = (s: string) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
const stop = (s: string) => (/[.!?]$/.test(s.trim()) ? s.trim() : `${s.trim()}.`);
const colorOf = (m: MeasureView) => seriesColor(m.index) ?? T.neutral;
/** Short names for the measures of one study (the exact wording is on hover and under "What was counted"). */
const MEASURE_NAME = ["This measure", "Second measure", "Third measure", "Fourth measure"];
const measureName = (i: number) => MEASURE_NAME[i] ?? `Measure ${i + 1}`;
/** Fewer sessions than this in the group compared with: no comparison is made at all. */
const TOO_FEW = 30;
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

/** One session's value of a statistics measure in its unit (MeasureView.value_kind). */
export function valueIn(kind: string | null | undefined, x: number | null | undefined): string {
  if (!ok(x)) return "—";
  switch (kind) {
    case "percent": return `${x.toFixed(2)}%`;
    case "price": return price(x);
    case "points": return `${num(x, 2)} points`;
    case "time": {
      const m = Math.round(x);
      return `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(((m % 60) + 60) % 60).padStart(2, "0")}`;
    }
    case "volume": return `${int(x)} shares`;
    case "count": return num(x, 2);
    default: return num(x, 4);
  }
}

const isFrequency = (f: any): f is FrequencyFigure => f && f.type === "frequency" && ok(f.percent);

/* ------------------------------------------------------------------------------------------------ the view */

export default function StudyView({ view }: { view: ResultView }) {
  const s = view.study;
  if (!s || !s.measures?.length) {
    return (
      <Section q="What did the study find?" testid="study-view">
        <Empty>This study stored no measure to show.</Empty>
      </Section>
    );
  }
  const [first, ...rest] = s.measures;
  const groups = s.insight?.groups ?? [];
  // groups with a measure of their own: the plan's measure over every session is then about something else
  const ownMeasures = groups.some((g) => !!g.definition && g.definition.includes("; counted:"));
  const bands = groups.length > 0 && !(view.plan?.groups ?? []).length;
  return (
    <div data-testid="study-view">
      {groups.length > 0 ? (
        <>
          <GroupsSection groups={groups} bands={bands} />
          {!ownMeasures && isFrequency(first.figure) && (
            <>
              <ByYear m={first} f={first.figure} scope="Every session, the groups together." />
              <ByWeekday m={first} f={first.figure} scope="Every session, the groups together." />
            </>
          )}
        </>
      ) : (
        <FirstMeasure m={first} rest={rest} rangeSaid={(view.answer?.short ?? []).some((x) => x.includes("95% range"))} />
      )}
      {rest.length > 0 && (
        <Section q="What else was measured?" ruled testid="more-measures">
          <div className="v12r-more">
            {rest.map((m) => <MoreMeasure key={m.index} m={m} />)}
          </div>
        </Section>
      )}
      <SessionsSection view={view} m={first} grouped={groups.length > 0} ownMeasures={ownMeasures} />
      <LeftOut view={view} />
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------ the first measure */

function FirstMeasure({ m, rest, rangeSaid }: { m: MeasureView; rest: MeasureView[]; rangeSaid: boolean }) {
  const f = m.figure as any;
  if (m.type === "frequency" && isFrequency(f)) return <FrequencyMeasure m={m} f={f} rest={rest} rangeSaid={rangeSaid} />;
  if (m.type === "statistics") return <StatisticsMeasure m={m} />;
  return <OtherMeasure m={m} />;
}

function FrequencyMeasure({ m, f, rest, rangeSaid }: { m: MeasureView; f: FrequencyFigure; rest: MeasureView[]; rangeSaid: boolean }) {
  // an outcome that spans several sessions has no chance figure (neighbouring sessions share it); the record says why
  const withheld: string | null = typeof (f.against_other_sessions as any)?.p_value_withheld === "string"
    ? (f.against_other_sessions as any).p_value_withheld : null;
  const ago = f.against_other_sessions && (ok(f.against_other_sessions.p_value) || withheld) ? f.against_other_sessions : null;
  // the sessions the conditions left out: too few of them (for example only the flat first candles, on which the outcome
  // cannot happen) make every comparison with them, and with every session, meaningless
  const leftOutTooFew = !!ago && ago.other_n < TOO_FEW;
  const base = f.baseline && ok(f.baseline.percent) && ok(f.baseline.n) ? f.baseline : null;
  const showBase = !!base && base.n !== f.n && !leftOutTooFew;   // the same sessions: the baseline is the rate itself
  const others = rest.filter((x) => isFrequency(x.figure));

  const rows: RateRow[] = [
    { key: `m${m.index}`, label: measureName(m.index), full: cap(m.label), percent: f.percent, k: f.k, n: f.n, color: colorOf(m),
      interval: f.interval_95 ?? null },
    ...(showBase ? [{ key: "baseline", label: "Every session",
      full: `Every session that could be judged, without the conditions: ${m.label}`,
      percent: base!.percent, k: base!.k, n: base!.n, color: T.neutral, interval: null }] : []),
    ...others.map((x) => {
      const g = x.figure as FrequencyFigure;
      return { key: `m${x.index}`, label: measureName(x.index), full: cap(x.label), percent: g.percent, k: g.k, n: g.n, color: colorOf(x),
        interval: null };
    }),
  ];

  const said: string[] = [];
  if (showBase) {
    const d = f.percent - base!.percent;
    said.push(Math.abs(d).toFixed(1) === "0.0"
      ? "On every session that could be judged, without the conditions, it was the same to one decimal "
        + `(${pct(base!.percent)} of ${int(base!.n)}).`
      : `On every session that could be judged, without the conditions, it was ${pct(base!.percent)} of ${int(base!.n)}: `
        + `${points(d)} ${d > 0 ? "lower" : "higher"}.`);
  }
  if (ago && !leftOutTooFew) {
    const d = f.percent - ago.other_percent;
    const head = `On the ${plural(ago.other_n, "session")} the conditions left out it was ${pct(ago.other_percent)}`;
    const chance = `${head}; a difference of ${points(d)} or more would come up ${chanceWords(ago.p_value)} by chance if both had `
      + "the same underlying rate.";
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
  const range = f.interval_95 && !rangeSaid
    ? `The thin line across the first bar is its 95% range: ${pct(f.interval_95[0])} to ${pct(f.interval_95[1])}.` : "";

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
      <ByYear m={m} f={f} />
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
function GroupsSection({ groups, bands }: { groups: StudyGroup[]; bands: boolean }) {
  const freq = groups.filter((g) => g.type === "frequency" && ok(g.percent) && ok(g.n) && g.n > 0);
  const word = bands ? "band" : "group";
  if (!freq.length) {
    return (
      <Section q={`How did the ${word}s compare?`} testid="groups">
        <Table columns={[
          { key: "label", label: bands ? "Band" : "Group" },
          { key: "value", label: "Average", right: true, render: (g: StudyGroup) => g.value ?? "—" },
          { key: "n", label: "Sessions", right: true, render: (g: StudyGroup) => int(g.n) },
        ]} rows={groups} rowKey={(g) => g.label} maxHeight={null} />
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
        + `${bands ? "" : " Hover a bar for the group's exact definition."}`}>
      <RateCompare rows={rows} />
    </Section>
  );
}

function YearBars({ m, f, testid }: { m: MeasureView; f: FrequencyFigure; testid?: string }) {
  const ys = m.by_year ?? [];
  if (!ys.length) return <Empty>No year-by-year split was stored for this measure.</Empty>;
  return (
    <Bars orientation="vertical" min={0} max={100} valueLabel="Share" testid={testid}
      reference={{ value: f.percent, label: `all years ${pct(f.percent)}` }}
      items={ys.map((y) => ({ key: String(y.year), label: String(y.year), value: ok(y.percent) ? y.percent : null, color: colorOf(m),
        note: `${int(y.k)} of ${plural(y.n, "session")}` }))} />
  );
}

function ByYear({ m, f, scope }: { m: MeasureView; f: FrequencyFigure; scope?: string }) {
  if (!m.by_year?.length) return null;
  const ys = m.by_year.filter((y) => ok(y.percent));
  const lo = ys.reduce((a, y) => (y.percent < a.percent ? y : a), ys[0]);
  const hi = ys.reduce((a, y) => (y.percent > a.percent ? y : a), ys[0]);
  const pre = scope ? `${scope} ` : "";
  return (
    <Section q="Was it the same every year?" testid="by-year"
      lede={ys.length > 1
        ? `${pre}Each bar is the share in one calendar year; the line is the share over all years. `
          + `It ran from ${pct(lo.percent)} in ${lo.year} to ${pct(hi.percent)} in ${hi.year}.`
        : `${pre}The share in each calendar year; the line is the share over all years.`}>
      <YearBars m={m} f={f} />
    </Section>
  );
}

function ByWeekday({ m, f, scope }: { m: MeasureView; f: FrequencyFigure; scope?: string }) {
  const ws = m.by_weekday ?? [];
  if (!ws.length) return null;
  return (
    <Section q="Was it the same on every day of the week?" testid="by-weekday"
      lede={`${scope ? `${scope} ` : ""}The share on each day of the week; the line is the share over all sessions.`}>
      <Bars orientation="horizontal" min={0} max={100} valueLabel="Share"
        reference={{ value: f.percent, label: `all days ${pct(f.percent)}` }}
        items={ws.map((w) => ({ key: w.weekday, label: w.weekday, value: ok(w.percent) ? w.percent : null, color: colorOf(m),
          note: `${int(w.k)} of ${plural(w.n, "session")}` }))} />
    </Section>
  );
}

function StatisticsMeasure({ m }: { m: MeasureView }) {
  const h = m.values?.histogram;
  if (!h || !h.counts?.length) return null;
  return (
    <Section q="How were the values spread?" lede="Each bar counts the sessions whose value fell in that range." testid="first-measure">
      <Histogram edges={h.edges} counts={h.counts} kind="number" one="session" many="sessions" signed={false} />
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

function OtherMeasure({ m }: { m: MeasureView }) {
  return (
    <Section q="What did the study find?" testid="first-measure">
      <FigureFields f={m.figure as Record<string, any>} />
    </Section>
  );
}

/* ------------------------------------------------------------------------------------------------ further measures */

/** A further measure: its short name, its exact wording once, and what the answer above does not already say (the
    share itself is in the answer: here only its range and its years). */
function MoreMeasure({ m }: { m: MeasureView }) {
  const f = m.figure as any;
  const freq = m.type === "frequency" && isFrequency(f);
  const stats = m.type === "statistics" && ok(f?.mean);
  return (
    <div className="v12r-more-one" data-testid="more-measure">
      <h3><span className="v12-key sq" style={{ background: colorOf(m) }} />{measureName(m.index)}</h3>
      <p className="v12r-note" style={{ marginTop: 0 }}>{stop(cap(m.label))}</p>
      {freq && f.interval_95 && (
        <p className="v12r-said" style={{ marginTop: 10 }}>Its 95% range is {pct(f.interval_95[0])} to {pct(f.interval_95[1])}.</p>
      )}
      {stats && (
        <p className="v12r-said" style={{ marginTop: 10 }}>
          The average was {valueIn(m.value_kind, f.mean)}
          {ok(f.median) ? ` and the median ${valueIn(m.value_kind, f.median)}` : ""}{ok(f.n) ? `, over ${plural(f.n, "session")}` : ""}.
        </p>
      )}
      {!freq && !stats && (m.headline ? <p className="v12r-said">{m.headline}</p> : <FigureFields f={f} />)}
      {freq && m.by_year?.length ? (
        <Disclosure label="By year" testid="more-by-year">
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
const OUTCOME_SAID: Record<string, string> = {
  hit: "it happened on this session", miss: "it did not happen on this session", unknown: "whether it happened could not be told",
};
const hm = (mi: number) => `${String(Math.floor(mi / 60)).padStart(2, "0")}:${String(mi % 60).padStart(2, "0")}`;

/** The times of day the plan names in New York time (minutes after midnight): "open + 5 minutes", "10:30". At most three. */
function planMoments(plan: unknown): number[] {
  const out = new Set<number>();
  const walk = (x: unknown) => {
    if (!x || typeof x !== "object") return;
    if (Array.isArray(x)) { x.forEach(walk); return; }
    const o = x as Record<string, any>;
    const at = o.at;
    if (at && typeof at === "object" && !Array.isArray(at)) {
      if (at.anchor === "open" && ok(at.minutes) && at.minutes > 0) out.add(570 + at.minutes);
      const ny = !at.zone || at.zone === "America/New_York";
      if (typeof at.clock === "string" && ny && /^\d{1,2}:\d{2}$/.test(at.clock)) {
        const [h, mi] = at.clock.split(":").map(Number);
        out.add(h * 60 + mi);
      }
    } else if (typeof at === "string" && /^\d{1,2}:\d{2}$/.test(at)) {
      const [h, mi] = at.split(":").map(Number);
      out.add(h * 60 + mi);
    }
    Object.values(o).forEach(walk);
  };
  walk(plan);
  return [...out].filter((m) => m > 570 && m < 960).sort((a, b) => a - b).slice(0, 3);
}

const NY_HM = new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });

/** A New York clock time on a date as unix seconds (daylight saving included). */
function nyUnix(day: string, minutes: number): number | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(day);
  if (!m) return null;
  const want = `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
  for (const off of [4, 5]) {
    const t = Date.UTC(+m[1], +m[2] - 1, +m[3], Math.floor(minutes / 60) + off, minutes % 60) / 1000;
    if (NY_HM.format(new Date(t * 1000)) === want) return t;
  }
  return null;
}

type Pick = "all" | "counted" | Outcome;

function SessionsSection({ view, m, grouped, ownMeasures }: { view: ResultView; m: MeasureView; grouped: boolean; ownMeasures?: boolean }) {
  const frequency = m.type === "frequency";
  const unknownToo = frequency && ok((m.figure as any)?.outcome_unknown) && (m.figure as any).outcome_unknown > 0;
  const [outcome, setOutcome] = useState<Pick>(unknownToo ? "counted" : "all");
  const q = useSessions(view.id, { measure: m.index, outcome: frequency && outcome !== "counted" ? outcome : "all", limit: 20000 });
  const all = q.data?.rows ?? [];
  // "counted": the sessions on which the outcome could be told (yes and no), read off the list itself
  const rows = useMemo(() => (outcome === "counted" ? all.filter((r) => r.outcome === "hit" || r.outcome === "miss") : all),
    [all, outcome]);
  const hasValue = rows.some((r) => r.value !== null && r.value !== undefined);
  const [open, setOpen] = useState<number | null>(null);
  const filters: { o: Pick; label: string }[] = unknownToo
    ? [{ o: "counted", label: "Counted" }, { o: "hit", label: "Yes" }, { o: "miss", label: "No" }, { o: "unknown", label: "Not known" }]
    : [{ o: "all", label: "All" }, { o: "hit", label: "Yes" }, { o: "miss", label: "No" }];
  const pick = (o: Pick) => { setOutcome(o); setOpen(null); };
  const sel = open !== null ? rows[open] : null;
  const moments = useMemo(() => planMoments(view.plan), [view.plan]);
  const marks: CandleMark[] = sel
    ? moments.map((mi) => ({ t: nyUnix(sel.date, mi) ?? NaN, label: hm(mi), kind: "note" }))
      .filter((x) => Number.isFinite(x.t))
    : [];
  const shown = outcome === "counted" ? rows.length : q.data?.total;

  return (
    <Section q="Which sessions were these?" testid="sessions"
      lede={frequency && ownMeasures
        ? <>Every session with a value and whether, on it, {m.label.replace(/^how often /, "")}: the study's own measure. Each group
          above counts a measure of its own, which this list does not show. Choose one to see its one-minute candles.</>
        : frequency
        ? <>Every session the study counted{grouped ? ", the groups together," : ""} and whether it happened on it. Choose one to see
          its one-minute candles{moments.length ? ", with the plan's times of day marked" : ""}.</>
        : <>Every session the study counted, with its value. Choose one to see its one-minute candles.</>}>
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
                valueKind={m.value_kind} />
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
                Counted as <strong>{OUTCOME_WORD[sel.outcome] ?? sel.outcome}</strong>: {OUTCOME_SAID[sel.outcome] ?? ""}.
              </span>
            )
            : (sel.value !== null && sel.value !== undefined
              ? <>Value: <strong>{valueIn(m.value_kind, sel.value)}</strong></>
              : <>No value on this session.</>)}
          position={`${int(open! + 1)} of ${int(rows.length)}`}
          onPrev={open! > 0 ? () => setOpen(open! - 1) : undefined}
          onNext={open! < rows.length - 1 ? () => setOpen(open! + 1) : undefined} />
      )}
    </Section>
  );
}

const ROW_H = 34;

function SessionList({ rows, hasValue, frequency, selected, onPick, valueKind }: {
  rows: { date: string; outcome: Outcome; value: number | null }[]; hasValue: boolean; frequency: boolean; selected: number | null;
  onPick: (i: number) => void;
  valueKind?: string | null;
}) {
  const box = useRef<HTMLDivElement>(null);
  const v = useVirtualizer({ count: rows.length, getScrollElement: () => box.current, estimateSize: () => ROW_H, overscan: 14 });
  const cols = useMemo(() => ["minmax(120px, 1.2fr)", "70px", ...(frequency ? ["minmax(90px, 1fr)"] : []),
    ...(hasValue ? ["minmax(100px, 1fr)"] : [])].join(" "), [frequency, hasValue]);
  return (
    <div ref={box} className="v12-tbox v12r-vbox" style={{ maxHeight: 440 }} data-testid="session-list">
      <div className="v12r-vrow head" style={{ gridTemplateColumns: cols }}>
        <span>Date</span><span>Day</span>{frequency && <span>Happened</span>}{hasValue && <span className="r">Value</span>}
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
              {frequency && <span>{OUTCOME_WORD[r.outcome] ?? r.outcome ?? "—"}</span>}
              {hasValue && <span className="r">{r.value === null || r.value === undefined ? "—" : valueIn(valueKind, r.value)}</span>}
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

function LeftOut({ view }: { view: ResultView }) {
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
                + "could not be judged and are left out."}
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
        {conds.length === 0 && <p>The study had no conditions: every session that could be judged was counted.</p>}
        {rest.map((x, i) => <p key={`n${i}`} className="mute">{x}</p>)}
      </div>
    </Section>
  );
}

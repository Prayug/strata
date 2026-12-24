/* A study: how often, beside what it is compared with; the same year by year; then every day it counted. What was asked is amber
   and its benchmark grey, on every chart of the page. */
import { useMemo } from "react";
import { useStoredGroupFigures, type MeasureView, type MeasureViewGrouped, type ResultView, unitLabelOf } from "@/pages/v12/api";
import { Histogram } from "@/pages/v12/charts/Histogram";
import { int, pct, plural } from "@/pages/v12/format";
import {
  ByGroup, ByWeekday, GroupTableFromInsight, isFrequency, LeftOut, measureSentence, methodSentence, MoreMeasure, OtherMeasure, shortWording, spreadSentence, StatisticsFigures, TOO_FEW, withStoredGroups,
} from "@/pages/v12/StudyView";
import { Fold } from "../Fold";
import { DayDesk, useMoves } from "./DayDesk";
import { Key, Odds, YearOdds, type Odd, type YearOdd } from "./Odds";

const ok = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);

export function StudyBody({ v }: { v: ResultView }) {
  const s = v.study;
  const groups = s?.insight?.groups ?? [];
  const needStored = !!s?.measures?.length && groups.length > 0 && !(s.measures[0] as MeasureViewGrouped).groups?.length;
  const stored = useStoredGroupFigures(v.id, needStored);
  const measures = useMemo(() => withStoredGroups(s?.measures ?? [], needStored ? stored.data : undefined), [s?.measures, needStored, stored.data]);
  if (!s || !measures.length) return <p className="note" data-testid="study-view">This study stored no measure to show.</p>;
  const [first, ...rest] = measures;
  const shares = groups.filter((g) => g.type === "frequency" && ok(g.percent) && ok(g.n) && g.n > 0);
  const bands = groups.length > 0 && !(v.plan?.groups ?? []).length;
  const own = groups.some((g) => !!g.definition?.includes("; counted:"));   // groups that each count something of their own
  const asked = v.conclusion?.asked ?? null, base = v.conclusion?.benchmark ?? null;
  const freq = isFrequency(first.figure) ? first.figure : null;
  return (
    <div className="res-body" data-testid="study-view">
      {shares.length ? <GroupOdds v={v} first={first} asked={asked} base={base} own={own} />
        : groups.length ? <div className="v8 v12 fold-in"><ByGroup m={first} word={bands ? "band" : "group"} pooled={!own} /></div>
        : freq ? <PlainOdds v={v} m={first} rest={rest} />
        : first.type === "statistics" ? <Spread m={first} />
        : <div className="v8 v12 fold-in"><OtherMeasure m={first} /></div>}
      {!shares.length && !freq && <Rests v={v} m={first} grouped={groups.length > 0} />}
      {(freq || first.type === "statistics" || shares.length > 0) && <DayDesk v={v} m={first} asked={asked} />}
      <div className="folds">
        {groups.length > 0 && shares.length > 0 && (
          <Fold q="Group by group, with ranges" testid="groups">
            {spreadSentence(s.insight) && <p className="v12r-said">{spreadSentence(s.insight)}</p>}
            {(first as MeasureViewGrouped).groups?.length ? <ByGroup m={first} word={bands ? "band" : "group"} pooled={!own} />
              : <GroupTableFromInsight groups={groups} bands={bands} first={first} finding={(s.insight?.findings ?? []).find((x: { id: string; text?: string }) => x.id === "groups")?.text ?? null} />}
          </Fold>
        )}
        {groups.length > 0 && !own && first.type === "statistics" && <Fold q="How the values were spread, the groups together" testid="first-measure-spread"><Spread m={first} /></Fold>}
        {freq && !own && !!first.by_weekday?.length && <Fold q="Day by day of the week" testid="by-weekday-fold"><ByWeekday m={first} f={freq} scope={groups.length ? "All days, the groups together." : undefined} /></Fold>}
        {rest.length > 0 && <Fold q={rest.length === 1 ? "The other thing it measured" : `The ${rest.length} other things it measured`} testid="more-measures">{rest.map((m) => <MoreMeasure key={m.index} m={m} grouped={groups.length > 0} />)}</Fold>}
        <Fold q="What was left out, and why" testid="left-out-fold"><LeftOut view={v} grouped={groups.length > 0 && !bands} />{freq && methodSentence(freq) && <p className="v12r-note">{methodSentence(freq)}</p>}</Fold>
      </div>
    </div>
  );
}

const roleOf = (label: string, asked: string | null, base: string | null): Odd["role"] => (!asked ? "asked" : label === asked ? "asked" : label === base ? "base" : "other");

/** The groups of a study on one scale, and beside them the asked one and its benchmark in each year. */
function GroupOdds({ v, first, asked, base, own }: { v: ResultView; first: MeasureView; asked: string | null; base: string | null; own: boolean }) {
  const groups = (v.study?.insight?.groups ?? []).filter((g) => g.type === "frequency" && ok(g.percent) && ok(g.n) && g.n > 0);
  const moves = useMoves(v.id);
  const rows: Odd[] = groups.map((g, i) => ({ key: `g${i}`, label: g.label, full: g.definition ? `${g.label}: ${g.definition}` : g.label, k: g.k ?? 0, n: g.n!, percent: g.percent!, range: g.interval_95 ?? null, role: roleOf(g.label, asked, base) }));
  const of = (label: string | null) => moves.data?.groups.find((g) => g.label === label)?.years ?? [];
  const a = of(asked), b = of(base);
  const years: YearOdd[] = asked ? a.map((y) => ({ year: y.year, asked: { k: y.k, n: y.n }, base: b.find((x) => x.year === y.year) ?? null }))
    : own ? [] : (first.by_year ?? []).map((y) => ({ year: y.year, asked: { k: y.k, n: y.n } }));
  const askedAll = asked ? groups.find((g) => g.label === asked) : null;
  return (
    <div className={years.length > 1 ? "two" : undefined}>
      <section>
        <div className="pane-h"><h2>{asked ? "How often each was right" : own ? "How often each happened" : "How often it happened in each group"}</h2></div>
        <Odds rows={rows} testid="rate-compare" note={rows.some((r) => r.range) ? "The line through each dot is its 95% range: where the true share could well lie, given this many days." : undefined} />
        <Rests v={v} m={first} grouped />
      </section>
      {years.length > 1 && (
        <section>
          <div className="pane-h"><h2>Year by year</h2>{asked && <Key items={[{ label: shortWording(asked, 30), role: "asked" }, ...(base ? [{ label: shortWording(base, 30), role: "base" as const }] : [])]} />}</div>
          <YearOdds rows={years} asked={asked ?? "Share"} base={base} all={askedAll ? null : isFrequency(first.figure) ? first.figure.percent : null} />
          {!asked && <p className="cap">Every day it could be judged on, in a group or not; the line is the share over all years.</p>}
        </section>
      )}
    </div>
  );
}

/** One share, beside the days the conditions left out (when there are enough of them to say anything) and any further shares. */
function PlainOdds({ v, m, rest }: { v: ResultView; m: MeasureView; rest: MeasureView[] }) {
  const f = m.figure as any;
  const other = f.against_other_sessions && ok(f.against_other_sessions.other_n) && f.against_other_sessions.other_n >= TOO_FEW ? f.against_other_sessions : null;
  const conditions = (v.study?.conditions ?? []).length > 0;
  const rows: Odd[] = [
    { key: "asked", label: conditions ? "On these days" : "Every day", full: m.label, k: f.k, n: f.n, percent: f.percent, range: f.interval_95 ?? null, role: "asked" },
    ...(other ? [{ key: "other", label: "On all the other days", full: `The same on the days the conditions left out: ${m.label}`, k: other.other_k, n: other.other_n, percent: other.other_percent, range: null, role: "base" as const }] : []),
    ...rest.filter((x) => isFrequency(x.figure)).map((x) => { const g = x.figure as any; return { key: `m${x.index}`, label: shortWording(x.label, 40), full: x.label, k: g.k, n: g.n, percent: g.percent, range: g.interval_95 ?? null, role: "other" as const }; }),
  ];
  const years: YearOdd[] = (m.by_year ?? []).map((y) => ({ year: y.year, asked: { k: y.k, n: y.n } }));
  return (
    <div className={years.length > 1 ? "two" : undefined}>
      <section>
        <div className="pane-h"><h2>How often it happened</h2></div>
        <Odds rows={rows} testid="rate-compare" note={rows[0].range ? "The line through the dot is its 95% range: where the true share could well lie, given this many days." : (f.interval_withheld ? `No 95% range is given: ${f.interval_withheld}.` : undefined)} />
        <Rests v={v} m={m} grouped={false} />
      </section>
      {years.length > 1 && (
        <section>
          <div className="pane-h"><h2>Year by year</h2></div>
          <YearOdds rows={years} asked={conditions ? "On these days" : "Every day"} all={f.percent} />
          <p className="cap">The line is the share over all years, {pct(f.percent)}.{years.some((y) => y.asked.n < 30) ? " A year with few days says little." : ""}</p>
        </section>
      )}
    </div>
  );
}

/** An amount rather than a yes or no: how its values were spread, and the figures of that spread. */
function Spread({ m }: { m: MeasureView }) {
  const h = m.values?.histogram;
  return (
    <div className="two" data-testid="first-measure">
      <section>
        <div className="pane-h"><h2>How the values were spread</h2></div>
        {h?.counts?.length ? <Histogram edges={h.edges} counts={h.counts} valueKind={m.value_kind} unitLabel={unitLabelOf(m)} one="day" many="days" signed={false} /> : <p className="note">The spread of the values was not stored.</p>}
        {measureSentence(m) && <p className="cap">{measureSentence(m)}</p>}
      </section>
      <section className="v8 v12"><StatisticsFigures m={m} /></section>
    </div>
  );
}

/** Which days are in the count and which are not, in one line under the charts. */
function Rests({ v, m, grouped }: { v: ResultView; m: MeasureView; grouped: boolean }) {
  const s = v.study!;
  const inPeriod = s.sessions?.in_period, conds = s.conditions ?? [], f = m.figure as any;
  const out: string[] = [];
  if (ok(inPeriod) && ok(s.selected)) {
    if (!conds.length) out.push(grouped ? `Every one of the ${int(inPeriod)} trading days in the period was put in the groups it belongs to.` : s.selected === inPeriod ? `Counts every one of the ${int(inPeriod)} trading days in the period.` : `Counts ${int(s.selected)} of the ${int(inPeriod)} trading days in the period.`);
    else out.push(`Counts ${int(s.selected)} of the ${int(inPeriod)} trading days in the period: ${conds.length === 1 ? `those on which ${conds[0].text}` : `those that met all ${conds.length} conditions`}.`);
  }
  if (ok(s.not_evaluable) && s.not_evaluable > 0) out.push(`${plural(s.not_evaluable, "day")} could not be judged for want of a price.`);
  if (ok(f?.outcome_unknown) && f.outcome_unknown > 0) out.push(`On ${plural(f.outcome_unknown, "day")} the outcome is not known yet.`);
  return out.length ? <p className="rests" data-testid="rests">{out.join(" ")}</p> : null;
}

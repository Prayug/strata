/* A futures study: its shares or sizes on one scale beside what they are compared with, how the days came out, and every day with
   its bars. The figures are the engine's; what each kind of study shows is decided here and nowhere else. */
import { useMemo, type ReactNode } from "react";
import type { ResultView } from "@/pages/v12/api";
import { date as fmtDate, int, num, pct, plural } from "@/pages/v12/format";
import { partWord, SESSION_WORD, unix, useOverview, type FResult } from "../api";
import { AllFigures } from "./AllFigures";
import type { DayMark, DayPane } from "../../charts/DayChart";
import { useChoice, useRested, type Change } from "../../choice";
import { Fold } from "../../Fold";
import { sortFrom, sortTo } from "../../result/desk";
import { weekday } from "../../result/TradeDesk";
import { List, Step, type Col } from "../../result/List";
import { Odds, type Odd } from "../../result/Odds";
import { ShownCsv } from "../../result/ShownCsv";
import { instant, NY, windowOf } from "../forms";
import { level, Prices } from "./Prices";
import { chooseRows, enteredOn, LEFT_OUT_WORD, OUTCOMES, passedFirst, studyRows, VALUE, type Outcome, type Raw, type StudyRow } from "./rows";
import { Sample } from "./Trades";

const ok = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);
const pts = (x: number | null | undefined, signed = false) => (ok(x) ? `${signed && x > 0 ? "+" : ""}${num(x, Math.abs(x) < 100 && x % 1 ? 2 : 0)}` : "—");
/** One day's own distance, to the tick: "58.75". */
const exact = (x: number | null | undefined, signed = false) => (ok(x) ? `${signed && x > 0 ? "+" : ""}${num(x, 2)}` : "—");
const mins = (x: number | null | undefined) => (!ok(x) ? "—" : x < 90 ? `${Math.round(x)} min` : `${(x / 60).toFixed(1)} h`);
const hm = (iso: string | null | undefined) => (iso ? new Intl.DateTimeFormat("en-GB", { timeZone: "America/New_York", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(new Date(iso)) : "");
const hmOf = (t: number) => hm(new Date(t * 1000).toISOString());
const END: Record<string, string> = { high: "Its high", low: "Its low" };
const SIDE: Record<string, string> = { high: "High broken", low: "Low broken", long: "Long", short: "Short" };
const nameOf = (k: string): string => SIDE[k] ?? partWord(k);

export function StudyBody({ v, r }: { v: ResultView; r: FResult }) {
  const m = r.measure, outs = OUTCOMES[m ?? ""] ?? [];
  return (
    <div className="res-body" data-testid="futures-study">
      <Top r={r} chance={!v.conclusion || v.conclusion.benchmark !== null} />
      {(r.rows ?? []).length > 0 && m !== "relationship" ? <Days r={r} outs={outs} /> : null}
      <div className="folds">
        <Fold q="Every figure of this study" testid="futures-figures"><AllFigures r={r} /></Fold>
        <Fold plain q="What was left out, and what the bars are" testid="futures-left-out"><Left r={r} /><Sample r={r} /></Fold>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------ what it found */
const odd = (key: string, label: string, k: number, n: number, percent: number, role: Odd["role"], range?: [number, number] | null): Odd => ({ key, label, k, n, percent, role, range });
const iv = (r: FResult, key: string) => { const x = r.intervals?.[key]; return Array.isArray(x) && ok(x[0]) && ok(x[1]) ? (x as [number, number]) : null; };

/** `chance`: may the share be held against a price without drift? Not where what the bars leave open could turn the answer round: then no line is drawn for it. */
function Top({ r, chance }: { r: FResult; chance: boolean }) {
  const f = r.figures ?? {}, two = (a: ReactNode, b: ReactNode) => <div className="two"><section>{a}</section><section>{b}</section></div>;
  const plan = (r.plan?.measure ?? {}) as Raw;

  if (r.measure === "first_passage") {
    const sides = ["long", "short"].filter((s) => f[s]?.target_first_percent != null), base = r.baseline?.break_even_percent as number, drawn = chance && ok(base), one = sides.length < 2, all = f.all ?? f[sides[0]] ?? {};
    const rows: Odd[] = sides.map((s) => odd(s, one ? "Target first" : `${nameOf(s)}: target first`, f[s].target_first, f[s].target_first + f[s].stop_first, f[s].target_first_percent, "asked", iv(r, one ? "target_first_percent" : `target_first_percent:${s}`) ?? iv(r, "target_first_percent")));
    return two(
      <><h2 className="pane-t">How often the target came first</h2>
        <Odds rows={rows} against={drawn ? { label: "without drift", percent: base } : undefined} testid="futures-interval" note={`Of the entries where one level was clearly reached first. The line through a dot is its 95% range${drawn ? "; the dashed line is what a price without drift would do" : ""}.`} /></>,
      <><h2 className="pane-t">How the entries ended</h2><Counts r={r} n={all.entries ?? 0} what="entries" of={{ target: all.target_first, stop: all.stop_first, both_in_one_bar: all.both_in_one_bar, neither: all.neither }}
        after={{ target: all.median_minutes_to_target, stop: all.median_minutes_to_stop }} />
        {(all.both_in_one_bar ?? 0) > 0 && ok(all.target_first_percent_low) && <p className="cap" data-testid="futures-bounds">With every unclear entry counted as a stop the share is {pct(all.target_first_percent_low)}; with every one as a target, {pct(all.target_first_percent_high)}.</p>}</>,
    );
  }
  if (r.measure === "level_break") {
    const ends = ["high", "low"].filter((s) => f[s]?.continuation_percent != null), all = f.all ?? f[ends[0]] ?? {}, base = r.baseline?.driftless_continuation_percent as number, drawn = chance && ok(base);
    const rv = iv(r, "reversal_percent"), one = ends.length === 1;
    return two(
      <><h2 className="pane-t">How often it went on after the break</h2>
        <Odds rows={[...ends.map((s) => odd(s, nameOf(s), f[s].continuation_first, f[s].continuation_first + f[s].reversal_first, f[s].continuation_percent, one ? "asked" : "other", one && rv ? [100 - rv[1], 100 - rv[0]] : null)),
          ...(one ? [] : [odd("all", "Either end", all.continuation_first, all.continuation_first + all.reversal_first, all.continuation_percent, "asked", rv ? [100 - rv[1], 100 - rv[0]] : null)])]}
          against={drawn ? { label: "without drift", percent: base } : undefined} testid="futures-interval" note={`Of the breaks where one came clearly first.${drawn ? " The dashed line is what a price without drift would do from the same distances." : ""}`} /></>,
      <><h2 className="pane-t">How the days ended</h2><Counts r={r} n={all.dates ?? 0} what="chances" of={{ continuation: all.continuation_first, reversal: all.reversal_first, both_in_one_bar: all.both_in_one_bar, undecided_in_break_bar: all.undecided_in_break_bar, neither: all.neither, unbroken: (all.dates ?? 0) - (all.broken ?? 0) }} />
        {(all.both_in_one_bar ?? 0) + (all.undecided_in_break_bar ?? 0) > 0 && ok(all.continuation_percent_low) && <p className="cap" data-testid="futures-bounds">With every unclear break counted as turned back it went on {pct(all.continuation_percent_low)} of the time; with every one as gone on, {pct(all.continuation_percent_high)}.</p>}
        {ok(all.closed_back_inside_percent) && <p className="cap">After {pct(all.closed_back_inside_percent)} of the breaks the price was back on the other side of the broken line at the end, inside the range or beyond its other end.</p>}</>,
    );
  }
  if (r.measure === "sessions") {
    const rows = Object.entries(f).filter(([, x]) => x && ok((x as Raw).mean_range_points)) as [string, Raw][];
    return two(
      <><h2 className="pane-t">How far it travelled, from high to low</h2><Sizes rows={rows.map(([k, x]) => ({ key: k, label: nameOf(k), value: x.mean_range_points, range: iv(r, `mean_range_points:${k}`), hint: `${plural(x.dates, "day")}; half of them under ${pts(x.median_range_points)} points` }))} unit="points" />
        {!!r.turns?.length && <><h2 className="pane-t again">How often it went against the session before</h2>
          <Odds testid="futures-turns" rows={r.turns.map((t) => odd(`${t.session}-turn`, `${nameOf(t.session)} after ${nameOf(t.before)}`, t.against, t.days, t.percent, "asked", t.range))} against={{ label: "a coin", percent: 50 }}
            note="One ended higher than it began and the other lower, on the days both are stored." /></>}</>,
      <><h2 className="pane-t">How often it ended higher than it began</h2><Odds rows={rows.map(([k, x]) => odd(k, nameOf(k), Math.round((x.up_days_percent * x.dates) / 100), x.dates, x.up_days_percent, "asked"))} against={{ label: "a coin", percent: 50 }} testid="futures-up" note="From each session’s first price to its last. Near the dashed line it leaned neither way." /></>,
    );
  }
  if (r.measure === "opening_range") {
    return two(
      <><h2 className="pane-t">Which ends of the range were passed</h2><Counts r={r} n={f.dates ?? 0} what="days" of={{ both: f.both, high: f.only_high, low: f.only_low, neither: f.neither }} /></>,
      <><h2 className="pane-t">Where it closed</h2><Odds testid="futures-close" rows={[["above", "Above the range"], ["inside", "Inside it"], ["below", "Below it"]].filter(([k]) => ok(f[`close_${k}_percent`])).map(([k, label]) => odd(k, label, Math.round((f[`close_${k}_percent`] * f.dates) / 100), f.dates, f[`close_${k}_percent`], "asked"))} /></>,
    );
  }
  if (r.measure === "session_conditional" && ok(f.then_up_percent)) {
    const b = r.baseline ?? {};
    return two(
      <><h2 className="pane-t">How often it ended higher</h2>
        <Odds testid="futures-interval" rows={[odd("yes", "Days that qualified", Math.round((f.then_up_percent * f.dates) / 100), f.dates, f.then_up_percent, "asked", iv(r, "then_up_percent")), ...(ok(b.then_up_percent) ? [odd("all", "Every day", Math.round((b.then_up_percent * b.dates) / 100), b.dates, b.then_up_percent, "base")] : [])]} note="The line through the dot is its 95% range." /></>,
      <><h2 className="pane-t">How far it went</h2><Sizes unit="points" signed rows={[{ key: "yes", label: "Days that qualified", value: f.then_mean_change, range: iv(r, "then_mean_change"), hint: `${plural(f.dates, "day")}` }, ...(ok(b.then_mean_change) ? [{ key: "all", label: "Every day", value: b.then_mean_change as number, range: null, hint: `${plural(b.dates, "day")}` }] : [])]} /></>,
    );
  }
  if (r.measure === "excursion" && ok(f.all?.up_mean)) {
    const a = f.all;
    return two(
      <><h2 className="pane-t">How far it went each way before the end</h2><Sizes unit="points" rows={[{ key: "up", label: "Above the entry", value: a.up_mean, range: iv(r, "up_mean"), hint: `on half the days under ${pts(a.up_median)} points` }, { key: "down", label: "Below the entry", value: a.down_mean, range: iv(r, "down_mean"), hint: `on half the days under ${pts(a.down_median)} points` }]} /></>,
      <><h2 className="pane-t">How often it ended higher</h2><Odds testid="futures-up" rows={[odd("up", "Ended above the entry", Math.round((a.ending_above_percent * a.entries) / 100), a.entries, a.ending_above_percent, "asked")]} against={{ label: "a coin", percent: 50 }} /></>,
    );
  }
  if (r.measure === "time_to_move") {
    const rows = Object.entries(f).filter(([k, x]) => /^\d/.test(k) && x) as [string, Raw][];
    return two(
      <><h2 className="pane-t">How long the move took, in the middle case</h2><Sizes unit="min" rows={rows.filter(([, x]) => ok(x.median_minutes)).map(([k, x]) => ({ key: k, label: `${pts(Number(k))} points`, value: x.median_minutes, range: ok(x.q25_minutes) ? [x.q25_minutes, x.q75_minutes] : null, hint: "the line covers the middle half of the entries" }))} /></>,
      <><h2 className="pane-t">How often it got there</h2><Odds testid="futures-interval" rows={rows.map(([k, x]) => odd(k, `${pts(Number(k))} points`, x.reached, x.entries, x.reached_percent, "asked", iv(r, `reached_percent:${k}`)))} /></>,
    );
  }
  if (r.measure === "time_profile" && Array.isArray(f.buckets)) {
    const b = [...(f.buckets as Raw[])].sort((x, y) => x.bucket - y.bucket);
    return <section><h2 className="pane-t">How far it travels in each part of the day, New York time</h2><Sizes unit="points" rows={b.map((x) => ({ key: String(x.bucket), label: String(x.start_new_york), value: x.mean_range, range: null, hint: `${plural(x.dates, "day")}; ${int(x.mean_volume)} contracts traded on average` }))} /></section>;
  }
  if (r.measure === "relationship" && ok(f.correlation)) {
    return <dl className="facts"><div><dt>They move together</dt><dd>{f.correlation.toFixed(2)}</dd><small>1.00 is exactly together, 0 is not at all{iv(r, "correlation") ? `; 95% range ${iv(r, "correlation")![0].toFixed(2)} to ${iv(r, "correlation")![1].toFixed(2)}` : ""}</small></div>
      <div><dt>{r.symbol} moves</dt><dd>{f.beta?.toFixed(2)}%</dd><small>for each 1% of {plan.other ?? "the other"}</small></div><div><dt>Bars compared</dt><dd>{int(f.bars_aligned)}</dd><small>those both had at the same time</small></div></dl>;
  }
  return null;
}

/** How many came out each way, as bars of the whole; a click lists them. */
function Counts({ r, n, of, after, what }: { r: FResult; n: number; of: Record<string, number | undefined>; after?: Record<string, number | null | undefined>; what: string }) {
  const { set, params } = useChoice(), show = params.get("show");
  const rows = (OUTCOMES[r.measure ?? ""] ?? []).map((o) => ({ ...o, k: of[o.key] ?? 0 })).filter((o) => o.k > 0 || o.tone);
  return (
    <div className="cnt" data-testid="futures-counts" data-after={after ? true : undefined}>
      {rows.map((o) => (
        <button key={o.key} className="cnt-row" data-key={o.key} data-tone={o.tone} aria-pressed={show === o.key} title={`Show only these ${what} in the list`} disabled={!o.k}
          onClick={() => { set({ show: show === o.key ? null : o.key, day: null }); }}>
          <span>{o.label}</span><span className="bar"><i style={{ width: `${n ? (100 * o.k) / n : 0}%` }} /></span><b>{int(o.k)}</b><small>{n ? pct((100 * o.k) / n) : ""}</small>{after && <small>{ok(after[o.key]) ? `in ${mins(after[o.key])}` : ""}</small>}
        </button>
      ))}
      <p className="cap">Out of {int(n)} {what}.{after ? " The time is the middle case." : ""} Click one to list only those days.</p>
    </div>
  );
}

/** Sizes on one scale from zero, each with its range. */
function Sizes({ rows, unit, signed }: { rows: { key: string; label: string; value: number; range: [number, number] | null; hint?: string }[]; unit: string; signed?: boolean }) {
  const all = rows.flatMap((x) => [x.value, ...(x.range ?? [])]), lo = Math.min(0, ...all), hi = Math.max(0, ...all) || 1, at = (x: number) => ((x - lo) / (hi - lo)) * 100;
  const top = Math.max(...rows.map((x) => Math.abs(x.value)));
  return (
    <div className="siz" data-testid="futures-sizes" role="table">
      {rows.map((x) => (
        <div key={x.key} role="row" className="siz-row" data-top={Math.abs(x.value) === top || undefined} title={x.hint}>
          <span role="rowheader">{x.label}</span>
          <span className="bar" role="presentation"><i style={{ left: `${at(Math.min(0, x.value))}%`, width: `${at(Math.max(0, x.value)) - at(Math.min(0, x.value))}%` }} />{x.range && <u style={{ left: `${at(x.range[0])}%`, width: `${at(x.range[1]) - at(x.range[0])}%` }} />}{lo < 0 && <em style={{ left: `${at(0)}%` }} />}</span>
          <b role="cell">{unit === "min" ? mins(x.value) : pts(Math.abs(x.value) >= 10 ? Math.round(x.value) : x.value, signed)}</b>
        </div>
      ))}
      <p className="cap">{unit === "points" ? "Points, on an average day." : ""}{rows.some((x) => x.range) ? unit === "min" ? "The line covers the middle half of the entries." : " The line at the end of a bar is its 95% range." : ""}</p>
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------ every day */
function Days({ r, outs }: { r: FResult; outs: Outcome[] }) {
  const { params, set, later, resting } = useChoice(), m = r.measure ?? "";
  const choose = (c: Change) => set({ day: null, ...c });
  const all = useMemo(() => studyRows(m, (r.rows ?? []) as Raw[]), [r, m]);
  const list: Outcome[] = outs.length ? outs : m === "sessions" ? [...new Set(all.map((x) => x.out))].filter(Boolean).map((k) => ({ key: k!, label: nameOf(k!), one: nameOf(k!) })) : [];
  const sides = [...new Set(all.map((x) => x.raw.side as string | undefined))].filter(Boolean) as string[];
  const show = list.some((o) => o.key === params.get("show")) ? params.get("show")! : "all", side = sides.includes(params.get("side") ?? "") ? params.get("side") : null, find = params.get("find") ?? "";
  const sort = sortFrom(params.get("sort"), "-date"), val = VALUE[m];
  const rows = useMemo(() => chooseRows(all, { show, side, find, sort }), [all, show, side, find, sort.key, sort.dir]);
  const asked = params.get("day"), open = (asked !== null && all.find((x) => x.id === asked)) || rows[0] || null, shown = useRested(open, resting);
  const word = (x: StudyRow) => list.find((o) => o.key === x.out);
  const minutes = val?.key === "minutes";
  const cols: Col<StudyRow>[] = [
    { key: "date", label: "Date", width: "118px", sort: { key: "date", first: "down" }, cell: (x) => <>{weekday(x.date)} {fmtDate(x.date)}</> },
    ...(sides.length > 1 ? [{ key: "side", label: m === "level_break" ? "End" : "Side", width: "44px", cell: (x: StudyRow) => x.raw.side } as Col<StudyRow>] : []),
    { key: "out", label: m === "sessions" ? "Session" : m === "time_to_move" ? "Move" : list.length ? "Came out" : "From", width: "minmax(0, 1fr)", cell: (x) => m === "time_to_move" ? <span className={x.raw.reached ? undefined : "quiet"}>{pts(x.raw.move)} points{x.raw.reached ? "" : ", not reached"}</span> : <span className={word(x)?.tone === "hit" ? "up" : word(x)?.tone === "miss" ? "down" : "quiet"}>{word(x)?.one.replace(/ morning$/, " a.m.").replace(/ afternoon$/, " p.m.") ?? (x.raw.entry_clock ?? x.raw.start ?? hm(x.raw.time))}</span> },
    ...(val ? [{ key: "value", label: val.label, width: m === "sessions" ? "62px" : "74px", right: true, sort: { key: "value", first: "down" }, cell: (x: StudyRow) => (minutes ? (x.value === null ? "" : mins(x.value)) : exact(x.value, /change|end/.test(val.key))) } as Col<StudyRow>] : []),
  ];
  const go = (i: number) => rows[i] && later({ day: rows[i].id });
  return (
    <section className="desk" id="days" data-testid="futures-rows" aria-label="Every day">
      <div className="desk-bar">
        <h2>{m === "first_passage" || m === "excursion" || m === "time_to_move" ? "Every entry" : m === "time_profile" ? "Every part of every day" : "Every day"}</h2>
        {list.length > 1 && (
          <div className="opts" role="group" aria-label="Which days">
            <button aria-pressed={show === "all"} onClick={() => choose({ show: null })} data-testid="days-all">All <span>{int(all.length)}</span></button>
            {list.map((o) => ({ ...o, n: all.filter((x) => x.out === o.key).length })).filter((o) => o.n).slice(0, 4).map((o) => <button key={o.key} aria-pressed={show === o.key} onClick={() => choose({ show: o.key })} data-testid={`days-${o.key}`}>{o.label} <span>{int(o.n)}</span></button>)}
          </div>
        )}
        {sides.length > 1 && <select value={side ?? ""} onChange={(e) => choose({ side: e.target.value })} aria-label={m === "level_break" ? "Which end" : "Which side"} data-testid="days-side"><option value="">{m === "level_break" ? "Either end" : "Both sides"}</option>{sides.map((s) => <option key={s} value={s}>{m === "level_break" ? END[s] ?? s : nameOf(s)}</option>)}</select>}
        <input type="search" value={find} onChange={(e) => later({ day: null, find: e.target.value })} placeholder="Find a date" aria-label="Find a date, such as 2026-10 or 9 Oct" data-testid="days-search" />
        <span className="desk-count" data-testid="days-count">{rows.length === all.length ? (all.length < (r.rows_total ?? 0) ? `the first ${int(all.length)} of ${int(r.rows_total)}` : "") : `${int(rows.length)} of ${int(all.length)} shown`}</span>
        <ShownCsv id={r.result_id} file="sessions" shown={rows.map((x) => Number(x.id) + 1)} all={all.length} />
      </div>
      <div className="desk-two">
        <List rows={rows} cols={cols} id={(x) => x.id} open={open?.id ?? null} onOpen={(x) => later({ day: x.id })} sort={sort} onSort={(s) => choose({ sort: sortTo(s) === "-date" ? null : sortTo(s) })}
          label="Days. Up and down open the next one." testid="days-list" rowTestid="day-row" height={520} empty={<>No day matches. <button className="lnk" onClick={() => set({ show: null, side: null, find: null })}>Show every day</button></>} />
        <div className="desk-open">{shown && <OpenDay r={r} x={shown} word={word(shown)?.label ?? null} moving={shown !== open} step={<Step at={rows.findIndex((x) => x.id === open?.id)} of={rows.length} onGo={go} one="day" />} />}</div>
      </div>
    </section>
  );
}

/** What is drawn of a row, and what it says. */
export function lookOf(m: string, x: Raw, when: [number, number] | null = null): { marks: DayMark[]; points: DayPane["points"]; lines: DayPane["lines"]; around: [number, number] | null; facts: [string, string][] } {
  const at = unix(x.time ?? x.break_time ?? null), marks: DayMark[] = [], lines: DayPane["lines"] = [], points: DayPane["points"] = [], facts: [string, string][] = [];
  const end = Number.isFinite(at) && ok(x.minutes) ? at + x.minutes * 60 : at;
  if (m === "first_passage") {
    const side = `${x.side === "short" ? "Short" : "Long"} ${hm(x.time)}`, same = !(end - 60 > at);   // decided in the bar it began
    if (x.outcome !== "target" && x.outcome !== "stop") marks.push({ t: at, label: side });
    else if (same) marks.push({ t: at, label: `${side}, ${x.outcome} in the same bar` });
    else marks.push({ t: at, label: side }, { t: end - 60, label: x.outcome === "target" ? "Target" : "Stop" });
    points.push({ t: at, price: x.entry });
    lines.push({ price: x.target_price, label: "Target", tone: "gain" }, { price: x.stop_price, label: "Stop", tone: "loss" });
    facts.push(["Entry", level(x.entry)], ["Target", level(x.target_price)], ["Stop", level(x.stop_price)], ["Decided after", mins(x.minutes)]);
  } else if (m === "level_break") {
    lines.push({ price: x.level, label: x.side === "high" ? "Range high" : "Range low" });
    if (ok(x.continuation_level)) lines.push({ price: x.continuation_level, label: "Goes on", tone: "gain" });
    if (ok(x.other_level)) lines.push({ price: x.other_level, label: "Back", tone: "loss" });
    if (x.broken) marks.push({ t: at, label: `Broken ${hm(x.break_time)}` });
    if (x.outcome === "continuation" || x.outcome === "reversal") marks.push({ t: end - 60, label: x.outcome === "continuation" ? "Went on" : "Turned back" });
    facts.push([x.side === "high" ? "Range high" : "Range low", level(x.level)], ["Goes on at", level(x.continuation_level)], ["Back at", level(x.other_level)], ["Decided after", mins(x.minutes)]);
  } else if (m === "opening_range") {
    lines.push({ price: x.high, label: "Range high" }, { price: x.low, label: "Range low" });
    if (x.up_break_time) marks.push({ t: unix(x.up_break_time), label: `High passed ${hm(x.up_break_time)}` });
    if (x.down_break_time) marks.push({ t: unix(x.down_break_time), label: `Low passed ${hm(x.down_break_time)}` });
    facts.push(["Range", `${exact(x.range_points)} points`], ["Passed first", passedFirst(x)], ["Closed", String(x.close_vs_range ?? "—")]);
  } else if (m === "sessions") {
    if (when) marks.push({ t: when[0], label: `${SESSION_WORD[x.window ?? ""] ?? "From"} ${hmOf(when[0])}` }, { t: when[1], label: `Ends ${hmOf(when[1])}` });
    lines.push({ price: x.high, label: "High" }, { price: x.low, label: "Low" });
    facts.push(["Range", `${exact(x.range_points)} points`], ["First price", level(x.open)], ["Last price", level(x.close)], ["Change", `${exact(x.change_points, true)} points`]);
  } else if (m === "session_conditional") {
    facts.push(["The first session", `${exact(x.given_change_points, true)} points`], ["Needed", ok(x.threshold) ? `${pts(x.threshold)} points` : "—"], ["The second session", `${exact(x.then_change_points, true)} points`], ["Its range", `${exact(x.then_range)} points`]);
  } else if (m === "time_profile") {
    if (when) marks.push({ t: when[0], label: `From ${hmOf(when[0])}` }, { t: when[1], label: `To ${hmOf(when[1])}` });
    facts.push(["Range", `${exact(x.range)} points`], ["Change", `${exact(x.change, true)} points`], ["Contracts traded", int(x.volume)]);
  } else {
    if (Number.isFinite(at)) { marks.push({ t: at, label: `From ${hm(x.time)}` }); if (ok(x.entry)) points.push({ t: at, price: x.entry }); }
    if (m === "excursion") facts.push(["Highest above", `${exact(x.up_points)} points`], ["Lowest below", `${exact(x.down_points)} points`], ["Ended", `${exact(x.end_points, true)} points`]);
    if (m === "time_to_move") facts.push(["Move", `${pts(x.move)} points`], ["Reached", x.reached ? `after ${mins(x.minutes)}` : "no"]);
  }
  const span: [number, number] | null = Number.isFinite(at) && (m === "first_passage" || m === "level_break" || m === "time_to_move") ? [at, end] : when;
  return { marks, lines: (lines ?? []).filter((l) => ok(l.price)), points: (points ?? []).filter((p) => ok(p.price)), around: span, facts };
}

function OpenDay({ r, x, word, moving, step }: { r: FResult; x: StudyRow; word: string | null; moving: boolean; step: ReactNode }) {
  const sessions = useOverview().data?.sessions;
  const m = r.measure ?? "", part = (r.plan?.measure as Raw | undefined)?.bucket_minutes ?? 60;
  const from = m === "time_profile" && x.raw.start ? instant(x.date, x.raw.start, NY) / 1000 - (x.raw.start >= "18:00" ? 86_400 : 0) : null;   // the trading day begins the evening before
  const look = lookOf(m, x.raw, m === "sessions" ? windowOf(sessions?.find((s) => s.key === x.raw.window), x.date) : from ? [from, from + part * 60] : null);
  const eve = enteredOn(x.raw.time ?? x.raw.break_time, x.date), facts: [string, string][] = [...(eve ? [[x.raw.time ? "Entered" : "Broken", eve] as [string, string]] : []), ...look.facts.filter(([, w]) => !w.startsWith("—"))];
  const side = x.raw.side ? `, ${m === "level_break" ? (x.raw.side === "high" ? "its high" : "its low") : x.raw.side}` : "";
  return (
    <article className="open" data-testid="open-day" data-day={x.date} aria-busy={moving || undefined}>
      <header><h3>{weekday(x.date)} {fmtDate(x.date)} <span>{word ? `${word}${side}` : side.slice(2)}</span></h3>{step}</header>
      {facts.length > 0 && <dl className="open-facts">{facts.map(([k, w]) => <div key={k}><dt>{k}</dt><dd>{w}</dd></div>)}</dl>}
      <Prices id={r.result_id} date={x.date} view={`${r.result_id}:${x.id}`} marks={look.marks} points={look.points} lines={look.lines} around={look.around} />
      {(x.out === "both_in_one_bar" || x.out === "undecided_in_break_bar") && <p className="note" data-testid="open-unclear">One bar held both levels. The bars do not say which came first, so this one is counted as neither.</p>}
    </article>
  );
}

function Left({ r }: { r: FResult }) {
  const lo = Object.entries(r.left_out ?? {}).filter(([, n]) => n > 0);
  if (!lo.length) return <p className="note">Nothing was left out: every trading day of the period was used.</p>;
  return (
    <div className="exact"><p>{int(r.trade_dates?.used)} of {int(r.trade_dates?.in_period)} trading days were used. Left out:</p>
      <ul>{lo.map(([k, n]) => <li key={k}>{int(n)}: {LEFT_OUT_WORD[k] ?? k.replace(/_/g, " ")}{(r.left_out_examples?.[k] ?? []).length ? `, such as ${r.left_out_examples![k].slice(0, 3).map((d) => fmtDate(d)).join(", ")}` : ""}</li>)}</ul></div>
  );
}

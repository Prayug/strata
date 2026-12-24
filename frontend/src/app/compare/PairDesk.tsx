/* Any two strategies day by day: how far apart they are on average and whether chance alone gives that, then the days that made
   the difference, largest first, and both trades of the open day on one chart. */
import { useMemo, useRef, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useTrade, useTrades, type TradeView } from "@/pages/v12/api";
import { date as fmtDate, int, moneySigned } from "@/pages/v12/format";
import { closedSentence, tradedWords, tradeSentence, type Row } from "../result/trade";
import { DayChart, type DayMark, type DayPane } from "../charts/DayChart";
import { useChoice, useRested, type Change } from "../choice";
import { dateMatches, sortFrom, sortTo } from "../result/desk";
import { List, Step, type Col } from "../result/List";
import { contractPanes, marksOf, underlyingPane } from "../result/tradeChart";
import { weekday } from "../result/TradeDesk";
import { atChosen, chanceOf, every, pairDays, type PairDay, type PairShow, type SideBySide, type State } from "./api";
import { short, Tag, tone, type Strat } from "./ComparePage";
import { FuturesDay } from "./FuturesDay";

export function PairDesk({ v, strats, slippage }: { v: SideBySide; strats: Strat[]; slippage: number | null }) {
  const { params, set, later, resting } = useChoice();
  const ranked = [...strats].sort((a, b) => (v.scopes.full.items[b.id]?.net ?? 0) - (v.scopes.full.items[a.id]?.net ?? 0));
  const x = strats.find((s) => s.id === params.get("x")) ?? (strats.length === 2 ? strats[0] : ranked[0]);
  const y = strats.find((s) => s.id === params.get("y") && s.id !== x.id) ?? (strats.length === 2 ? strats[1] : ranked.find((s) => s.id !== x.id)!);
  const choose = (a: string, b: string) => set({ x: a, y: b, day: null });
  const { e, pair } = every(v.pairs, x.id, y.id);
  const pick = (which: 0 | 1, id: string) => (which === 0 ? choose(id, id === y.id ? x.id : y.id) : choose(id === x.id ? y.id : x.id, id));
  return (
    <section className="desk pair" id="cmp-pairs" data-testid="cmp-pairs" aria-label="Two strategies day by day">
      <div className="desk-bar">
        <h2>One against another</h2>
        <select value={x.id} onChange={(ev) => pick(0, ev.target.value)} aria-label="The first strategy" data-testid="pick-x">{strats.map((s) => <option key={s.id} value={s.id}>{s.letter}: {s.name}</option>)}</select>
        <span className="q">against</span>
        <select value={y.id} onChange={(ev) => pick(1, ev.target.value)} aria-label="The second strategy" data-testid="pick-y">{strats.map((s) => <option key={s.id} value={s.id}>{s.letter}: {s.name}</option>)}</select>
      </div>
      <div className="pair-top">
        {strats.length > 2 && strats.length <= 7 && <Grid v={v} strats={strats} x={x.id} y={y.id} choose={choose} />}
        <div className="pair-say">
          <p data-testid="pair-words">{e?.words ?? pair?.no_every ?? "These two are not compared day by day."}</p>
          {e?.day_words && <p>{e.day_words} {e.largest && <button className="lnk" onClick={() => set({ day: e.largest!.date })}>Open that day</button>}</p>}
          <p className="q">{e ? `Of these ${int(e.days)} days both traded on ${int(e.both)}, only ${v.all.find((s) => s.id === pair!.a)?.letter} on ${int(e.a_only)}, only ${v.all.find((s) => s.id === pair!.b)?.letter} on ${int(e.b_only)}. A day a rule sat out, or its own limits kept it out, counts as $0.${e.left_out ? ` ${e.left_out === 1 ? "One more day is" : `${int(e.left_out)} more days are`} left out: one of the two could not trade for want of a price or a market${e.lag ? ", or a trade opened on such a day ended then" : ""}.` : ""}` : ""}</p>
          {pair?.verdict && <details className="more"><summary>Only the days both traded</summary><p>{pair.verdict}</p></details>}
        </div>
      </div>
      <PairDays v={v} x={x} y={y} slippage={slippage} params={params} set={set} later={later} resting={resting} />
    </section>
  );
}

/** The average gap a day of every pair: a row against a column. A clear one is brighter, a click opens it below. */
function Grid({ v, strats, x, y, choose }: { v: SideBySide; strats: Strat[]; x: string; y: string; choose: (a: string, b: string) => void }) {
  return (
    <table className="pair-grid" data-testid="pair-grid">
      <caption>Average gap a day, row against column</caption>
      <thead><tr><th />{strats.map((s) => <th key={s.id} scope="col"><Tag s={s} /></th>)}</tr></thead>
      <tbody>
        {strats.map((a) => (
          <tr key={a.id}><th scope="row"><Tag s={a} /></th>
            {strats.map((b) => {
              if (a.id === b.id) return <td key={b.id} />;
              const { e, flip } = every(v.pairs, a.id, b.id), m = e?.mean_difference;
              const gap = typeof m === "number" ? (flip ? -m : m) : null, { clear, words } = chanceOf(e);
              return (
                <td key={b.id}><button aria-pressed={(a.id === x && b.id === y)} data-clear={clear || undefined} onClick={() => choose(a.id, b.id)} data-testid="pair-cell"
                  title={`${a.letter} against ${b.letter}: ${words}`}>
                  {gap === null ? "—" : moneySigned(gap)}</button></td>
              );
            })}
          </tr>
        ))}
      </tbody>
      {v.pairs.some((p) => chanceOf(p.every).clear) && <tfoot><tr><td colSpan={strats.length + 1}>Bright: more than chance alone usually gives.</td></tr></tfoot>}
    </table>
  );
}

const SAID: Record<State, string> = { t: "", n: "stayed out", l: "kept out", x: "could not", o: "not tested", u: "no trade" };
/** What is said of a strategy on a day it did not trade. */
export const NO_TRADE = (v: SideBySide, id: string, s: State) => (s === "n" ? "Its rule did not ask for a trade that day."
  : s === "l" ? `Its own limits kept it out that day${reasons(v, id, "held")}. That counts as $0.`
  : s === "x" ? `It asked for a trade that could not be made${reasons(v, id, "could_not")}. The day is left out of the comparison.`
  : s === "o" ? "It was not tested on that day, so the day is left out of the comparison." : "It made no trade that day; why was not recorded.");
/** A day both sides of which are known, left out all the same. */
export const CARRIED = "Left out of the comparison: a trade that ended on this day was opened on a day the other could not trade.";

function PairDays({ v, x, y, slippage, params, set, later, resting }: { v: SideBySide; x: Strat; y: Strat; slippage: number | null; params: URLSearchParams; set: (c: Change) => void; later: (c: Change) => void; resting: boolean }) {
  const { e } = every(v.pairs, x.id, y.id);
  const all = useMemo(() => pairDays(v.days, x.id, y.id, e?.left_out_dates), [v.days, x.id, y.id, e]);
  const show = (["both", "x", "y"].includes(params.get("show") ?? "") ? params.get("show") : "all") as PairShow;
  const find = params.get("find") ?? "", sort = sortFrom(params.get("sort"), "-gap");
  const n = useMemo(() => ({ all: all.length, both: all.filter((d) => d.sx === "t" && d.sy === "t").length, x: all.filter((d) => d.sx === "t" && d.sy !== "t").length, y: all.filter((d) => d.sy === "t" && d.sx !== "t").length }), [all]);
  const rows = useMemo(() => {
    const by = sort.dir === "down" ? -1 : 1, val = (d: PairDay): number | null => (sort.key === "gap" ? (d.gap === null ? null : Math.abs(d.gap)) : sort.key === "x" ? d.x : sort.key === "y" ? d.y : null);
    return all.filter((d) => (show === "all" || (show === "both" ? d.sx === "t" && d.sy === "t" : show === "x" ? d.sx === "t" && d.sy !== "t" : d.sy === "t" && d.sx !== "t")) && dateMatches(d.date, find)).sort((a, b) => {
      const days = a.date < b.date ? -1 : 1;
      if (sort.key === "date") return by * days;
      const p = val(a), q = val(b);
      return p === null || q === null ? (p === null ? 1 : 0) - (q === null ? 1 : 0) || days : by * (p - q) || days;
    });
  }, [all, show, find, sort.key, sort.dir]);
  const asked = params.get("day"), open = asked && all.some((d) => d.date === asked) ? asked : rows[0]?.date ?? null;
  const shown = useRested(open, resting);   // both trades of a day are read when the list comes to rest on it
  const at = rows.findIndex((d) => d.date === open), day = all.find((d) => d.date === shown);
  const cell = (s: State, x: number | null): ReactNode => (s === "t" ? <span className={tone(x)}>{short(x)}</span> : <span className="q">{SAID[s]}</span>);
  const cols: Col<PairDay>[] = [
    { key: "date", label: "Date", width: "118px", sort: { key: "date", first: "down" }, cell: (d) => <>{weekday(d.date)} {fmtDate(d.date)}</> },
    { key: "x", label: x.letter, width: "minmax(0, 1fr)", right: true, sort: { key: "x", first: "down" }, cell: (d) => cell(d.sx, d.x) },
    { key: "y", label: y.letter, width: "minmax(0, 1fr)", right: true, sort: { key: "y", first: "down" }, cell: (d) => cell(d.sy, d.y) },
    { key: "gap", label: `${x.letter} ahead by`, width: "76px", right: true, sort: { key: "gap", first: "down" }, cell: (d) => (d.gap === null ? <span className="q">left out</span> : short(d.gap)), hint: "Ordered by size, whichever is ahead. A day a rule sat out, or its own limits kept it out, counts as $0." },
  ];
  const go = (i: number) => rows[i] && later({ day: rows[i].date });
  const leave = () => day && set({ without: [...v.without, day.date].join(","), day: null });
  return (
    <>
      <div className="desk-bar pair-bar">
        <h2>The days behind it</h2>
        <div className="opts" role="group" aria-label="Which days to list">
          {([["all", "All"], ["both", "Both traded"], ["x", `Only ${x.letter}`], ["y", `Only ${y.letter}`]] as const).map(([k, label]) => <button key={k} aria-pressed={show === k} onClick={() => set({ show: k === "all" ? null : k, day: null })} data-testid={`days-${k}`}>{label} <span>{int(n[k])}</span></button>)}
        </div>
        <input type="search" value={find} onChange={(e) => later({ find: e.target.value, day: null })} placeholder="Find a date" aria-label="Find a date, such as 2025-04 or 9 Apr" data-testid="days-search" />
        <span className="desk-count">{rows.length === all.length ? "" : `${int(rows.length)} of ${int(all.length)} shown`}</span>
      </div>
      <div className="desk-two">
        <List rows={rows} cols={cols} id={(d) => d.date} open={open} onOpen={(d) => later({ day: d.date })} sort={sort} onSort={(s) => set({ sort: sortTo(s) === "-gap" ? null : sortTo(s), day: null })} label="Days. Up and down open the next one."
          testid="top-sessions" rowTestid="pair-day" height={520} empty={<>No day matches. <button className="lnk" onClick={() => set({ show: null, find: null })}>Show every day</button></>} />
        <div className="desk-open">{day && (v.all.every((s) => s.asset_class === "future")
          ? <FuturesDay d={day} x={x} y={y} step={{ at, of: rows.length, go }} leave={leave} why={(id, s) => NO_TRADE(v, id, s)} />
          : <OpenDay key={x.id + y.id} v={v} slippage={slippage} d={day} moving={shown !== open} x={x} y={y} at={at} of={rows.length} go={go} leave={leave} />)}</div>
      </div>
    </>
  );
}

/** The first trade a strategy opened on this day, and how many it opened. */
function useTradeOn(id: string, date: string, traded: boolean) {
  const list = useTrades(traded ? id : undefined);
  const mine = (list.data?.rows ?? []).filter((r) => r.date.slice(0, 10) === date);
  const q = useTrade(id, mine[0]?.n ?? null), failed = list.isError ? list : q.isError ? q : null;   // without its list there is no trade to ask for
  return {
    v: q.data && q.data.row.date.slice(0, 10) === date ? q.data : null, count: mine.length,
    error: failed ? (failed.error as Error).message : traded && list.data && !mine.length ? "Its trade of this day is not in its record." : null, again: failed ? () => void failed.refetch() : null,
  };
}

function OpenDay({ v, slippage, d, moving, x, y, at, of, go, leave }: { v: SideBySide; slippage: number | null; d: PairDay; moving: boolean; x: Strat; y: Strat; at: number; of: number; go: (i: number) => void; leave: () => void }) {
  const tx = useTradeOn(x.id, d.date, d.sx === "t"), ty = useTradeOn(y.id, d.date, d.sy === "t");
  const waiting = (d.sx === "t" && !tx.v && !tx.error) || (d.sy === "t" && !ty.v && !ty.error);
  const last = useRef<ReactNode>(null);
  const got = [[x, tx.v], [y, ty.v]].filter((p): p is [Strat, TradeView] => !!p[1]);
  const same = got.length === 2 && got[0][1].row.what === got[1][1].row.what && got[0][1].row.exit_time === got[1][1].row.exit_time && got[0][1].row.entry_time === got[1][1].row.entry_time;
  const chart = got.length === 0 ? null : (() => {
    const drawn = same ? got.slice(0, 1) : got;
    const panes: DayPane[] = [underlyingPane(drawn[0][1], 210), ...drawn.flatMap(([s, t]) => contractPanes(t, drawn.length > 1 ? 112 : 150, same ? "" : s.letter, 2))];
    // one line where both acted at the same minute
    const marks: DayMark[] = [];
    for (const [s, t] of drawn) for (const m of marksOf(t, drawn.length > 1 ? s.letter : "")) {
      const had = marks.find((o) => o.t === m.t);
      if (had) { if (!had.label.startsWith("Both")) had.label = `Both ${m.label.replace(/^\S+ /, "")}`; } else marks.push(m);
    }
    return <DayChart panes={panes} marks={marks} view={`${d.date}:${x.id}:${y.id}`} step={5} testid="pair-chart" caption={`${drawn[0][1].underlying?.symbol ?? ""} above, the option${panes.length > 2 ? "s" : ""} below. New York time.`} />;
  })();
  if (chart && !waiting) last.current = chart;
  const said = (s: Strat, st: State, t: ReturnType<typeof useTradeOn>, made: number | null) => (
    <div>
      <h4><Tag s={s} name /></h4>
      {st === "t" ? (t.v ? <><p>{[tradeSentence(t.v), atChosen(v.items.find((i) => i.id === s.id), made, slippage, t.count)].filter(Boolean).join(" ")}</p><p className="q">{closedSentence(t.v)}</p><p>{t.count > 1 ? `The first of ${t.count} trades that day. ` : ""}<Link className="lnk" to={`/r/${s.id}?trade=${t.v.row.n}`}>Open this trade</Link></p></> : <Unread error={t.error} again={t.again} />)
        : <p className="q">{NO_TRADE(v, s.id, st)}</p>}
    </div>
  );
  return (
    <article className="open" data-testid="open-day" data-day={d.date} aria-busy={waiting || moving || undefined}>
      <header>
        <h3>{weekday(d.date)} {fmtDate(d.date)}{got.length === 1 || same ? <span>{tradedWords(got[0][1].row as Row)}</span> : null}</h3>
        {d.gap !== null && <b>{d.gap === 0 ? "the same" : `${d.gap > 0 ? x.letter : y.letter} ahead by ${moneySigned(Math.abs(d.gap), true).replace("+", "")}`}</b>}
        <Step at={at} of={of} onGo={go} one="day" />
      </header>
      {d.gap === null && d.sx !== "x" && d.sy !== "x" && d.sx !== "u" && d.sy !== "u" && <p className="q">{CARRIED}</p>}
      {waiting ? last.current ?? <p className="note" aria-busy>Reading the trades…</p> : chart}
      <div className="open-two">{said(x, d.sx, tx, d.x)}{said(y, d.sy, ty, d.y)}</div>
      <p className="pair-leave"><button className="btn2" onClick={leave} data-testid="leave-out">Leave this day out</button> <span className="q">Works out everything on this page again without it.</span></p>
    </article>
  );
}

/** In the place of a trade that is not there yet, or could not be read. */
export function Unread({ error, again }: { error: string | null; again: (() => void) | null }) {
  return error ? <p role="alert">{error}{again && <> <button className="lnk" onClick={again} data-testid="read-again">Try again</button></>}</p> : <p className="q">Reading the trade…</p>;
}

const reasons = (v: SideBySide, id: string, of: "held" | "could_not") => { const r = v.items.find((i) => i.id === id)?.[of].reasons ?? []; return r.length === 1 ? ` (${r[0].words})` : r.length ? ` (${r.map((q) => q.words).join(", or ")})` : ""; };

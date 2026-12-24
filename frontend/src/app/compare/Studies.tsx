/* Questions of "how often", held against each other on the days all of them counted (/compare with the ids of studies): each one's share there and
   on all of its own days, on one scale each; then the days themselves, those on which two of them part first, with the prices of the open day.
   For a question beside itself with a condition added: each one's own share, and that of the days the condition left out.
   Which days are listed, their order and the open one live in the address. */
import { useMemo, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useBars } from "@/pages/v12/api";
import { date as fmtDate, dateRange, int, listed, pctSigned, plural } from "@/pages/v12/format";
import { nyUnix, planMoments } from "@/pages/v12/StudyView";
import { DayChart, type DayMark, type DayPane } from "../charts/DayChart";
import { useChoice, useRested, type Change } from "../choice";
import { useMoves } from "../result/DayDesk";
import { dateMatches, sortFrom, sortTo } from "../result/desk";
import { List, Step, type Col } from "../result/List";
import { Odds, type Odd } from "../result/Odds";
import { weekday } from "../result/TradeDesk";
import { Said } from "../Said";
import { levelOf, staleBecause } from "../stale";
import { studyRows, type StudyShow, type StudySide, type Together } from "./api";

const SHOWS: [StudyShow, (v: Together) => string][] = [["all", () => "All"], ["part", () => "They part"], ["first", (v) => `Only ${v.items[0].who}`], ["second", (v) => `Only ${v.items[1].who}`]];
const tone = (x: number | null | undefined) => (!x ? undefined : x > 0 ? "up" : "down");

/** One row for each share: what was asked of every study first, then the simpler rule each is held against. */
function odds(v: Together, of: "own" | "common"): Odd[] {
  return [0, 1].flatMap((at) => v.items.flatMap((i): Odd[] => {
    const c = i.counts[at], s = c?.[of];
    if (!c || !s || s.percent === null) return [];
    return [{ key: `${i.id}-${at}`, label: c.name ? `${i.who}: ${c.name}` : i.who, full: `${i.title}${c.name ? `\n${c.name}` : ""}`, k: s.k, n: s.n, percent: s.percent, role: at ? "base" : "asked", range: s.range }];
  }));
}

export function Studies({ v, choosing, choose, toggle }: { v: Together; choosing: boolean; choose: ReactNode; toggle: () => void }) {
  const old = v.items.filter((i) => ["affected", "data"].includes(levelOf(i.stale) ?? "")), two = v.items.length === 2, [a, b] = v.items, left = v.pair?.left_out;
  const line = "The line through each dot is its 95% range.";
  const own = (
    <section><h2 className="pane-t">On all of its own days</h2><Odds testid="odds-own" rows={odds(v, "own")}
      note={left ? line : two ? (a.only_here || b.only_here ? `${listed([a, b].filter((i) => i.only_here).map((i) => `${i.who} counted ${plural(i.only_here, "day")} that ${i === a ? b.who : a.who} did not`))}.` : "They counted the same days.") : undefined} /></section>);
  return (
    <div className="pg res" data-testid="compare" data-kind="study">
      <header className="ans">
        <p className="ans-top"><b data-testid="compare-title">{a.who === a.symbol ? "" : `${a.symbol}: `}{two ? `${a.who} against ${b.who}` : listed(v.items.map((i) => i.who))}</b>
          {v.common.first && v.common.last && <span>{dateRange(v.common.first, v.common.last)}</span>}<span>{plural(v.common.days, "day")} {two ? "both" : "all of them"} counted</span></p>
        <h1 data-testid="compare-lead"><Said text={v.conclusion.lead} /></h1>
        {v.conclusion.second && <p className="ans-second" data-testid="compare-second"><Said text={v.conclusion.second} /></p>}
        {v.conclusion.why && <p className="ans-why" data-testid="compare-why"><Said text={v.conclusion.why} /></p>}
        <ul className="cmp-names">{v.items.map((i) => <li key={i.id}><b>{i.who}</b> <Link className="lnk" to={`/r/${i.id}`}>{i.title.replace(new RegExp(`^${i.symbol}: `), "")}</Link></li>)}</ul>
      </header>
      {old.length > 0 && <div className="old" role="note" data-testid="compare-stale"><p>{old.map((i) => <span key={i.id}>{i.who} {staleBecause(i.stale)}. <Link className="lnk" to={`/r/${i.id}`}>Open it</Link> to run it again. </span>)}</p></div>}
      <div className="acts">
        <div className="acts-row"><button className="btn2" aria-expanded={choosing} onClick={toggle} data-testid="add-or-remove">Choose others</button></div>
        {choosing && choose}
      </div>
      {v.common.days > 0 && <>
        <div className="two cmp-two">
          {left ? <>{own}<section><h2 className="pane-t">On the {plural(left.days, "day")} {v.items[left.kept_by].who} left out</h2><Odds testid="odds-left-out"
            rows={left.shares.flatMap((s, at): Odd[] => (s.percent === null ? [] : [{ key: String(at), label: s.name ?? "It happened", k: s.k, n: s.n, percent: s.percent, role: at ? "base" : "asked", range: s.range }]))} /></section></>
            : <><section><h2 className="pane-t">On the {plural(v.common.days, "day")} {two ? "both" : "all of them"} counted</h2><Odds testid="odds-common" rows={odds(v, "common")} note={line} /></section>{own}</>}
        </div>
        <Days v={v} />
      </>}
    </div>
  );
}

type Row = Together["rows"][number];

function Days({ v }: { v: Together }) {
  const { params, set, later, resting } = useChoice(), two = v.items.length === 2;
  const choose = (c: Change) => set({ day: null, ...c });
  const show = (SHOWS.find(([k]) => k === params.get("show"))?.[0] ?? (two && v.pair!.only_first + v.pair!.only_second ? "part" : "all")) as StudyShow;
  const sort = sortFrom(params.get("sort"), "-date"), find = params.get("find") ?? "";
  const rows = useMemo(() => {
    const got = studyRows(v.rows, two ? show : "all").filter((r) => !find.trim() || dateMatches(r[0], find));
    return sort.dir === "down" ? got : [...got].reverse();        // the server gives the newest first
  }, [v, show, find, sort.dir, two]);
  const wanted = params.get("day"), open = rows.some((r) => r[0] === wanted) ? wanted : rows[0]?.[0] ?? null, shown = useRested(open, resting);
  const at = rows.findIndex((r) => r[0] === open), said = v.items[0].counts[0].name ? ["Wrong", "Right"] : ["No", "Yes"];
  const cols: Col<Row>[] = [
    { key: "date", label: "Date", width: "124px", sort: { key: "date", first: "down" }, cell: (r) => <>{weekday(r[0])} {fmtDate(r[0])}</> },
    ...v.items.map((i, n): Col<Row> => ({ key: i.id, label: i.who, width: "minmax(0, 1fr)", cell: (r) => <span className={r[n + 1] ? undefined : i.counts[0].name ? "down" : "quiet"}>{said[Number(r[n + 1])]}</span> })),
  ];
  return (
    <section className="desk pair" data-testid="both-days" aria-label="The days all of them counted">
      <div className="desk-bar">
        <h2>Day by day</h2>
        {two && v.pair!.only_first + v.pair!.only_second > 0 && <div className="opts" role="group" aria-label="Which days">{SHOWS.map(([k, label]) => (
          <button key={k} aria-pressed={show === k} onClick={() => choose({ show: k === "part" ? null : k })} data-testid={`both-${k}`}>{label(v)} <span>{int(studyRows(v.rows, k).length)}</span></button>))}</div>}
        <input type="search" value={find} onChange={(e) => later({ day: null, find: e.target.value })} placeholder="Find a date" aria-label="Find a date, such as 2025-04 or 9 Apr" data-testid="both-search" />
      </div>
      <div className="desk-two">
        <List rows={rows} cols={cols} id={(r) => r[0]} open={open} onOpen={(r) => later({ day: r[0] })} sort={sort} onSort={(s) => choose({ sort: sortTo(s) === "-date" ? null : sortTo(s) })}
          label="Days. Up and down open the next one." testid="both-list" rowTestid="both-row" height={430} empty={<>No day matches. <button className="lnk" onClick={() => set({ show: "all", find: null })}>Show every day</button></>} />
        <div className="desk-open">{shown && v.rows.some((r) => r[0] === shown) && <Open v={v} row={v.rows.find((r) => r[0] === shown)!} moving={shown !== open} said={said} at={at} of={rows.length} go={(n) => rows[n] && later({ day: rows[n][0] })} />}</div>
      </div>
    </section>
  );
}

/** One day: the prices of each market it is about, with the moments the questions look at, and what each came to. */
function Open({ v, row, moving, said, at, of, go }: { v: Together; row: Row; moving: boolean; said: string[]; at: number; of: number; go: (i: number) => void }) {
  const day = row[0], symbols = [...new Set(v.items.map((i) => i.symbol))].slice(0, 2);
  const p = useBars(symbols[0], day), q = useBars(symbols[1], day), got = [p, q].slice(0, symbols.length), failed = got.find((x) => x.isError);
  const moments = new Set(v.items.flatMap((i) => planMoments(i.plan)));
  const marks: DayMark[] = [...moments].flatMap((m) => { const t = nyUnix(day, m); return t ? [{ t, label: `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}` }] : []; });
  const panes = symbols.map((s, n): DayPane => ({ id: s, name: s, bars: (got[n].data?.bars ?? []) as DayPane["bars"], height: symbols.length > 1 ? 184 : 300, empty: `No one-minute prices of ${s} are stored for this day.` }));
  return (
    <article className="open" data-testid="open-day" data-day={day} aria-busy={moving || got.some((x) => x.isLoading) || undefined}>
      <header><h3>{weekday(day)} {fmtDate(day)}</h3><Step at={at} of={of} onGo={go} one="day" /></header>
      {failed ? <p className="note warn" role="alert">The prices of this day could not be read: {(failed.error as Error).message} <button className="lnk" onClick={() => got.forEach((x) => void x.refetch())}>Try again</button></p>
        : got.some((x) => !x.data) ? <p className="note" aria-busy>Reading the day's prices…</p>
        : <DayChart panes={panes} marks={marks} view={`${v.items.map((i) => i.id).join()}:${day}`} testid="both-candles" step={5} caption={`${listed(symbols)}, New York time`} />}
      <div className="open-two">{v.items.slice(0, 2).map((i, n) => <Side key={i.id} i={i} day={day} said={said[Number(row[n + 1])]} />)}</div>
    </article>
  );
}

function Side({ i, day, said }: { i: StudySide; day: string; said: string }) {
  const q = useMoves(i.id), m = q.data, moved = m?.rows[day] ?? [];
  return (
    <div data-testid="both-side">
      <h4>{i.who}: <span className={said === "Wrong" ? "down" : undefined}>{said.toLowerCase()}</span></h4>
      {q.isLoading && <p className="quiet" aria-busy>Reading how far it went…</p>}
      {q.isError && <p className="quiet">How far it went could not be read. <button className="lnk" onClick={() => q.refetch()}>Try again</button></p>}
      {(m?.columns ?? []).map((c, n) => <p key={c}>{c}: {moved[n] === null || moved[n] === undefined ? "not known" : <b className={tone(moved[n])}>{pctSigned(moved[n], 2)}</b>}</p>)}
      <p><Link className="lnk" to={`/r/${i.id}?day=${day}`}>Open this day in its own answer</Link></p>
    </div>
  );
}

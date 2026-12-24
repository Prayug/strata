/* The open day of two futures backtests set side by side: the trade each made that trade date, both on the bars of the day. */
import { type ReactNode } from "react";
import { Link } from "react-router-dom";
import { date as fmtDate, moneySigned, plural } from "@/pages/v12/format";
import { useFuturesResult, type FTrade } from "../futures/api";
import { level, Prices } from "../futures/result/Prices";
import { CLOSED, hm } from "../futures/result/rows";
import { Step } from "../result/List";
import { weekday } from "../result/TradeDesk";
import { sameMoment, type PairDay, type State } from "./api";
import { Tag, tone, type Strat } from "./ComparePage";
import { CARRIED, Unread } from "./PairDesk";

const at = (iso: string) => Math.floor(Date.parse(iso) / 1000);

/** The first trade a strategy entered on this trade date, and how many it entered. */
function useOn(id: string, date: string) {
  const q = useFuturesResult(id), mine = (q.data?.trades ?? []).filter((t) => t.trade_date === date);
  return { t: mine[0] ?? null, count: mine.length, symbol: q.data?.symbol ?? "", ready: !!q.data, error: q.isError && !q.data ? (q.error as Error).message : null, again: () => void q.refetch() };
}

const said = (t: FTrade) => `${t.side === "long" ? "Bought" : "Sold short"} ${plural(t.contracts, "contract")} at ${level(t.entry_price)}, ${hm(t.entry_ny)}`;

export function FuturesDay({ d, x, y, step, leave, why }: { d: PairDay; x: Strat; y: Strat; step: { at: number; of: number; go: (i: number) => void }; leave: () => void; why: (id: string, s: State) => string }) {
  const a = useOn(x.id, d.date), b = useOn(y.id, d.date);
  const got = [{ s: x, on: a }, { s: y, on: b }].flatMap(({ s, on }) => (on.t ? [{ s, t: on.t, symbol: on.symbol }] : []));
  const one = got.length < 2 || got[0].symbol === got[1].symbol;   // two markets have two scales: a chart each
  const charts = (one ? [got] : got.map((g) => [g])).filter((g) => g.length);
  const box = (s: Strat, st: State, on: ReturnType<typeof useOn>): ReactNode => (
    <div>
      <h4><Tag s={s} name /></h4>
      {st === "t" ? (on.t ? <>
        <p>{said(on.t)}. {CLOSED[on.t.exit_reason ?? ""] ?? "Closed"} at {level(on.t.exit_price)}, {hm(on.t.exit_ny)}: <b className={tone(on.t.pnl)}>{moneySigned(on.t.pnl, true)}</b> after costs.</p>
        {on.t.ambiguous && <p className="q">Its last bar held both the stop and the target; it is counted as the stop.</p>}
        <p>{on.count > 1 ? `The first of ${on.count} trades that day. ` : ""}<Link className="lnk" to={`/r/${s.id}?trade=${on.t.id}`}>Open this trade</Link></p>
      </> : on.ready ? <p className="q">Its trade of this day is not in its record.</p> : <Unread error={on.error} again={on.again} />)
        : <p className="q">{why(s.id, st)}</p>}
    </div>
  );
  return (
    <article className="open" data-testid="open-day" data-day={d.date} aria-busy={(!a.ready && !a.error) || (!b.ready && !b.error) || undefined}>
      <header>
        <h3>{weekday(d.date)} {fmtDate(d.date)}</h3>
        {d.gap !== null && <b>{d.gap === 0 ? "the same" : `${d.gap > 0 ? x.letter : y.letter} ahead by ${moneySigned(Math.abs(d.gap), true).replace("+", "")}`}</b>}
        <Step at={step.at} of={step.of} onGo={step.go} one="day" />
      </header>
      {d.gap === null && d.sx !== "x" && d.sy !== "x" && d.sx !== "u" && d.sy !== "u" && <p className="q">{CARRIED}</p>}
      {charts.map((g) => {
        const marks = sameMoment(g.flatMap(({ s, t }) => {
          const who = g.length > 1 || !one ? s.letter : "";
          return [{ t: at(t.entry_time), who, what: t.side, clock: hm(t.entry_ny) }, { t: at(t.exit_time), who, what: (CLOSED[t.exit_reason ?? ""] ?? "out").toLowerCase(), clock: hm(t.exit_ny) }];
        }));
        const when = g.flatMap(({ t }) => [at(t.entry_time), at(t.exit_time)]);
        return <Prices key={g[0].s.id} id={g[0].s.id} date={d.date} marks={marks} view={`${d.date}:${g.map(({ s }) => s.id).join()}`} around={[Math.min(...when), Math.max(...when)]} height={one ? 300 : 210}
          points={g.flatMap(({ t }) => [[t.entry_time, t.entry_price], [t.exit_time, t.exit_price]] as [string, number | null][]).flatMap(([iso, price]) => (price === null ? [] : [{ t: at(iso), price }]))} />;
      })}
      <div className="open-two">{box(x, d.sx, a)}{box(y, d.sy, b)}</div>
      <p className="pair-leave"><button className="btn2" onClick={leave} data-testid="leave-out">Leave this day out</button> <span className="q">Works out everything on this page again without it.</span></p>
    </article>
  );
}

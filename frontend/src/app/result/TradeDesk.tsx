/* Every trade of a backtest beside the open one: the list on the left with its filters and order, and on the right what that
   trade was, both price series on one clock, why it was opened, how it was closed and where the money went. What is open and how
   the list is filtered live in the address. */
import { useMemo, useRef } from "react";
import { useTrade, useTrades, type BacktestView as BV, type ResultView, type TradeView } from "@/pages/v12/api";
import { EXIT_NOT_RECORDED_NOTE, exitDay, exitReasons, exitsRecorded, reasonWords, rowExitNotRecorded } from "@/pages/v12/BacktestView";
import { date as fmtDate, int, moneySigned, moneyTrade, moneyWhole } from "@/pages/v12/format";
import { closedSentence, countOf, EXIT_FILTER_WORDS, netPrice, optPrice, PRICE_TITLE, rowExitWords, ruleSentence, settledLeg, tradedWords, tradeSentence, type Row } from "./trade";
import { DayChart } from "../charts/DayChart";
import { useChoice, useRested, type Change } from "../choice";
import { among, chooseTrades, sortFrom, sortTo, type TradeShow } from "./desk";
import { List, Step, type Col } from "./List";
import { ShownCsv } from "./ShownCsv";
import { contractPanes, marksOf, underlyingPane } from "./tradeChart";

const ok = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);
const tone = (x: number | null | undefined) => (!ok(x) || x === 0 ? undefined : x > 0 ? "up" : "down");
const WD = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
export const weekday = (iso: string) => WD[new Date(`${iso.slice(0, 10)}T12:00:00Z`).getUTCDay()] ?? "";

/** "15:55", or "+1d 10:00" when it was closed on a later day. */
function closedAt(r: Row): string {
  const d = exitDay(r), e = r.date.slice(0, 10);
  const hm = /(\d{2}:\d{2})$/.exec(r.exit_time ?? "")?.[1] ?? r.exit_time ?? "";
  const days = Math.round((Date.parse(d) - Date.parse(e)) / 86_400_000);
  return days > 0 ? `+${days}d ${hm}` : hm;
}

export function TradeDesk({ v, bt }: { v: ResultView; bt: BV }) {
  const { params, set, later, resting } = useChoice();
  const choose = (c: Change) => set({ trade: null, ...c });   // another order or filter opens its first row
  const q = useTrades(v.id);
  const all = (q.data?.rows ?? []) as Row[];
  const show = (["won", "lost"].includes(params.get("show") ?? "") ? params.get("show") : "all") as TradeShow;
  const kinds = (bt.exit_kinds ?? []).filter((k) => k.count > 0);
  const reasons = exitReasons(bt);
  const positions = (bt.positions ?? []).map((p) => p.label).filter(Boolean);
  // a choice in the address that this test does not have is no choice: the boxes above the list would not show it
  const exit = among(params.get("exit"), kinds.map((k) => k.kind)), rule = among(params.get("rule"), reasons.map((r) => r.reason)), position = among(params.get("position"), positions), find = params.get("find") ?? "";
  const sort = sortFrom(params.get("sort"), "-date");
  const full = params.get("view") === "table";
  const rows = useMemo(() => chooseTrades(all, { show, exit, rule, position, find, sort }), [q.data, show, exit, rule, position, find, sort.key, sort.dir]); // eslint-disable-line react-hooks/exhaustive-deps
  const asked = Number(params.get("trade"));
  const open = Number.isInteger(asked) && asked > 0 && all.some((r) => r.n === asked) ? asked : rows[0]?.n ?? null;
  const at = rows.findIndex((r) => r.n === open);
  const recorded = exitsRecorded(v, all);
  const won = all.filter((r) => r.pnl > 0).length, lost = all.filter((r) => r.pnl < 0).length;

  const how = (r: Row) => (!recorded && r.exit_kind === "on_time" ? rowExitNotRecorded(r) : rowExitWords(r));
  const quiet = (r: Row) => (r.exit_kind === "on_time" || r.exit_kind === "reach_not_recorded" ? "quiet" : "late");
  const cols: Col<Row>[] = [
    { key: "date", label: "Date", width: "118px", sort: { key: "date", first: "down" }, cell: (r) => <>{weekday(r.date)} {fmtDate(r.date)}</> },
    { key: "what", label: "Traded", width: "minmax(0, 1fr)", cell: (r) => tradedWords(r), title: (r) => `${tradedWords(r)}${positions.length > 1 ? ` (${r.position})` : ""}` },
    { key: "out", label: "Closed", width: "62px", cell: (r) => <span className={quiet(r)}>{closedAt(r)}</span>,
      title: how, hint: "New York time. White: not closed at its planned minute; point at it to see why." },
    { key: "pnl", label: "After costs", width: "80px", right: true, sort: { key: "pnl", first: show === "lost" ? "up" : "down" }, cell: (r) => <span className={tone(r.pnl)}>{moneySigned(r.pnl, true)}</span> },
  ];
  // the whole table: the same rows, order and filters, with the prices and how each was closed in place of the chart
  const price = (key: string, label: string, x: (r: Row) => number | null | undefined, at: "entry" | "exit"): Col<Row> =>
    ({ key, label, width: all.some((r) => (r.legs?.length ?? 1) > 1) ? "112px" : "70px", right: true, hint: PRICE_TITLE, cell: (r) => netPrice(x(r), r.legs?.length ?? 1, at), title: (r) => netPrice(x(r), r.legs?.length ?? 1, at) });
  const wide: Col<Row>[] = [
    cols[0], cols[1],
    { key: "in", label: "Opened", width: "56px", right: true, hint: "New York time", cell: (r) => <span className="quiet">{r.entry_time}</span> },
    { ...cols[2], width: all.some((r) => exitDay(r) !== r.date.slice(0, 10)) ? "78px" : "56px", right: true },
    price("price-in", "Price in", (r) => r.entry_price, "entry"), price("price-out", "Price out", (r) => r.exit_price, "exit"),
    { ...cols[3], width: "96px" },
    { key: "how", label: "How it was closed", width: "minmax(0, 1.6fr)", cell: (r) => <span className={quiet(r)}>{how(r)}</span>, title: how },
  ];
  const go = (i: number) => rows[i] && later({ trade: String(rows[i].n) });
  const shown = useRested(open, resting);   // the prices of a trade are read when the list comes to rest on it

  return (
    <section className="desk" id="trades" data-testid="bt-trades" aria-label="Every trade">
      <div className="desk-bar">
        <h2>Every trade</h2>
        <div className="opts" role="group" aria-label="Which trades">
          {([["all", "All", all.length], ["won", "Made money", won], ["lost", "Lost money", lost]] as const).map(([k, label, n]) => (
            <button key={k} aria-pressed={show === k} onClick={() => choose({ show: k === "all" ? null : k })} data-testid={`trades-${k === "won" ? "win" : k === "lost" ? "loss" : k}`}>{label} <span>{int(n)}</span></button>
          ))}
        </div>
        {positions.length > 1 && (
          <select value={position ?? ""} onChange={(e) => choose({ position: e.target.value })} aria-label="Which position" data-testid="trades-position">
            <option value="">Every position</option>
            {positions.map((p) => <option key={p} value={p}>{p}</option>)}
          </select>
        )}
        {kinds.length > 1 && (
          <select value={exit ?? ""} onChange={(e) => choose({ exit: e.target.value })} aria-label="How the trade was closed" data-testid="trades-exit-filter">
            <option value="">Closed any way</option>
            {kinds.map((k) => <option key={k.kind} value={k.kind}>{k.kind === "on_time" && !recorded ? "At the planned time" : EXIT_FILTER_WORDS[k.kind] ?? k.label ?? k.kind} ({int(k.count)})</option>)}
          </select>
        )}
        {reasons.length > 1 && (
          <select value={rule ?? ""} onChange={(e) => choose({ rule: e.target.value })} aria-label="Which rule closed the trade" data-testid="trades-reason-filter">
            <option value="">Closed by any rule</option>
            {reasons.map((r) => <option key={r.reason} value={r.reason}>{reasonWords(r)} ({int(r.count)})</option>)}
          </select>
        )}
        <input type="search" value={find} onChange={(e) => later({ trade: null, find: e.target.value })} placeholder="Find a date" aria-label="Find a date, such as 2025-04 or 9 Apr" data-testid="trades-search" />
        <span className="desk-count" data-testid="trades-count">{rows.length === all.length ? "" : `${int(rows.length)} of ${int(all.length)} shown${rows.length ? `, together ${moneyWhole(rows.reduce((a, r) => a + (r.pnl ?? 0), 0), true)}` : ""}`}</span>
        <ShownCsv id={v.id} file="trades" shown={rows.map((r) => r.n)} all={all.length} />
        <button className="lnk quiet" onClick={() => set({ view: full ? null : "table" }, true)} aria-pressed={full} data-testid="trades-full">{full ? "Back to the chart" : "Full table"}</button>
      </div>
      {q.isError ? <p className="note warn" role="alert">{(q.error as Error).message} <button className="lnk" onClick={() => q.refetch()}>Try again</button></p>
        : !q.data ? <p className="note" aria-busy>Reading the trades…</p>
        : (
          <>
          {asked > 0 && asked !== open && <p className="note" data-testid="trade-not-here">There is no trade {int(asked)} in this backtest, so another one is open.</p>}
          <div className={full ? "desk-full" : "desk-two"}>
            <List rows={rows} cols={full ? wide : cols} id={(r) => String(r.n)} open={open === null ? null : String(open)} onOpen={(r) => later({ trade: String(r.n) })}
              onEnter={full ? (r) => set({ trade: String(r.n), view: null }, true) : undefined}
              sort={sort} onSort={(s) => choose({ sort: sortTo(s) === "-date" ? null : sortTo(s) })} label={full ? "Trades. Up and down move, Enter opens the trade with its chart." : "Trades. Up and down open the next one."}
              testid="trades-list" rowTestid="trade-row" height={560}
              empty={<>No trade matches. <button className="lnk" onClick={() => set({ show: null, exit: null, rule: null, position: null, find: null })}>Show every trade</button></>} />
            {full ? <p className="note">Times are New York time. Enter, or a double click, opens a trade with its chart.</p> : (
              <div className="desk-open">
                {shown !== null && <OpenTrade id={v.id} n={shown} moving={shown !== open} at={at} of={rows.length} go={go} recorded={recorded} />}
              </div>
            )}
          </div>
          </>
        )}
    </section>
  );
}

function OpenTrade({ id, n, moving, at, of, go, recorded }: { id: string; n: number; moving: boolean; at: number; of: number; go: (i: number) => void; recorded: boolean }) {
  const q = useTrade(id, n);
  // while the next one loads, the one before stays on screen, dimmed
  const last = useRef<TradeView | null>(null);
  if (q.data) last.current = q.data;
  const v = q.data ?? last.current;
  if (q.isError) return <p className="note warn" role="alert">{(q.error as Error).message} <button className="lnk" onClick={() => q.refetch()}>Try again</button></p>;
  if (!v) return <p className="note" aria-busy>Reading the trade…</p>;
  return (
    <article className="open" data-testid="open-trade" data-trade={v.row.n} aria-busy={!q.data || moving || undefined}>
      <header>
        <h3>{weekday(v.row.date)} {fmtDate(v.row.date)} <span>trade {v.row.n}, {tradedWords(v.row as Row)}</span></h3>
        <b className={tone(v.row.pnl)} data-testid="open-pnl">{moneySigned(v.row.pnl, true)}</b>
        <Step at={at} of={of} onGo={go} one="trade" />
      </header>
      <Prices v={v} id={id} />
      <div className="open-two">
        <Why v={v} recorded={recorded} />
        <Money v={v} />
      </div>
    </article>
  );
}

const clean = (s: string) => s.trim().replace(/([^.!?])$/, "$1.");

function Prices({ v, id }: { v: TradeView; id: string }) {
  const u = v.underlying, cs = v.contracts ?? [], many = cs.length > 1;
  const panes = [underlyingPane(v, many ? 170 : 210), ...contractPanes(v, many ? 104 : 150)], marks = marksOf(v);
  const none = cs.filter((c) => !(c.bars ?? []).length);
  return (
    <>
      <DayChart panes={panes} marks={marks} view={`${id}:${v.row.n}`} testid="trade-chart" step={5}
        caption={`${u?.symbol ?? ""}${cs.length ? " above, the option below" : ""}. New York time.`} />
      {none.map((c, i) => <p className="note" key={i}>{c.label}: {clean(c.note || "no recorded trades of this contract are stored for this day")}</p>)}
      {cs.length > 4 && <p className="note">The first four of {cs.length} contracts are drawn.</p>}
    </>
  );
}

function Why({ v, recorded }: { v: TradeView; recorded: boolean }) {
  const said = (v.why?.entered ?? []).map(clean);
  const main = said.find((s) => /\bheld\b|condition/i.test(s)) ?? said[0];
  const rest = said.filter((s) => s !== main);
  const rule = ruleSentence(v);
  return (
    <div className="open-why">
      <h4>Why it was opened</h4>
      <p data-testid="open-why">{main ?? "No reason was recorded for this trade."}</p>
      <h4>How it was closed</h4>
      <p data-testid="trade-exit" data-kind={v.exit?.kind}>{!recorded && v.exit?.kind === "on_time" ? EXIT_NOT_RECORDED_NOTE : v.exit?.note || closedSentence(v)}</p>
      {(rest.length > 0 || rule) && (
        <details className="more" data-testid="open-more">
          <summary>All of the reasoning</summary>
          <p>{clean(tradeSentence(v))}</p>
          {rest.map((s, i) => <p key={i}>{s}</p>)}
          {rule && <p>{rule}</p>}
        </details>
      )}
    </div>
  );
}

/** Recorded prices, filled prices, and the way from the trade itself to what was left of it. */
function Money({ v }: { v: TradeView }) {
  const one = v.legs.length <= 1;
  const row = (label: string, x: number | null | undefined, cls = "") => <tr className={cls}><th scope="row" colSpan={2}>{label}</th><td className={cls ? tone(x) : undefined}>{moneySigned(x, true)}</td></tr>;
  const age = (s: unknown) => (ok(s) && s > 0 ? <small>{s < 90 ? `${Math.round(s)} s` : `${Math.round(s / 60)} min`} old</small> : null);
  return (
    <div className="open-money">
      <h4>Where the money went</h4>
      <table data-testid="trade-numbers">
        <thead><tr><th scope="col" /><th scope="col">Recorded</th><th scope="col">Filled</th></tr></thead>
        <tbody>
          {v.legs.map((l, i) => {
            const name = one ? "" : `${l.label || `Leg ${i + 1}`}, `;
            const n = countOf(v, l);
            return [
              <tr key={`${i}a`}><th scope="row">{name}{l.side === "sell" ? "sold" : "bought"} {int(n)}</th><td>{optPrice(l.entry_print)}{age(l.entry_print_age_seconds)}</td><td>{optPrice(l.entry_price)}</td></tr>,
              <tr key={`${i}b`}><th scope="row">{name}{settledLeg(l) ? "settled" : l.side === "sell" ? "bought back" : "sold"}</th><td>{settledLeg(l) ? "at expiration" : <>{optPrice(l.exit_print)}{age(l.exit_print_age_seconds)}</>}</td><td>{optPrice(l.exit_price)}</td></tr>,
            ];
          })}
        </tbody>
        <tbody className="sum">
          {row("Before costs", v.costs?.before_costs)}
          {row("Slippage", ok(v.costs?.slippage) ? -Math.abs(v.costs.slippage) : null)}
          {row("Commissions", ok(v.costs?.commissions) ? -Math.abs(v.costs.commissions) : null)}
          {row("After costs", v.costs?.net, "total")}
        </tbody>
      </table>
      {v.legs.some(settledLeg) && <p className="note" data-testid="trade-settle-note">At expiration an option is worth what the official closing price makes it. That price can differ by a few cents from the last minute of the chart.</p>}
      {v.legs.length > 0 && v.legs[0].multiplier !== 1 && <p className="note">An option price is for one share; a contract is 100, so {optPrice(1)} is {moneyTrade(100)}.</p>}
    </div>
  );
}

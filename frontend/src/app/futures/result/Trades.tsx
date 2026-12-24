/* A futures backtest: the account beside the same trades in other cases, the figures it is judged by, and every trade with its chart.
   What is open and how the list is filtered live in the address, as on every result. */
import { useMemo, type ReactNode } from "react";
import type { ResultView } from "@/pages/v12/api";
import { EquityChart } from "@/pages/v12/BacktestView";
import { useTimeLink } from "@/pages/v12/charts/TimeSeries";
import { date as fmtDate, int, moneyEach, moneySigned, moneyTrade, moneyWhole, pct, plural } from "@/pages/v12/format";
import { SESSION_WORD, unix, WEEKDAY_WORD, type FGroup, type FResult, type FTrade } from "../api";
import { useMyZone, zoneClock, zoneWord } from "../zones";
import { useChoice, useRested, type Change } from "../../choice";
import { Fold } from "../../Fold";
import { among, sortFrom, sortTo } from "../../result/desk";
import { weekday } from "../../result/TradeDesk";
import { List, Step, type Col } from "../../result/List";
import { ShownCsv } from "../../result/ShownCsv";
import { CaseBars } from "../../result/WhatIf";
import { NY } from "../forms";
import { level, Prices } from "./Prices";
import { casesOf, chooseTrades, ended, hm, onDay, someDates, wayOut } from "./rows";
import { Sides } from "./Sides";

const ok = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);
const tone = (x: number | null | undefined) => (!ok(x) || x === 0 ? undefined : x > 0 ? "up" : "down");
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const whole = (x: number) => moneyWhole(x, true);
const NO_RANGE: Record<string, string> = { dates: "too few days to give a range", trades: "too few trades to give a range", alike: "all came out alike, so no range" };
/** Were the changes of contract of a joined history found by the size of a price jump alone? */
const guessed = (r: FResult) => r.series?.kind === "provider_continuous" && r.series?.rolls === "detected";

export function TradesBody({ v, r }: { v: ResultView; r: FResult }) {
  const { params, set, later, resting } = useChoice();
  const choose = (c: Change) => set({ trade: null, ...c });
  const all = r.trades ?? [], sessions = [...new Set(all.map((t) => t.session))], exits = [...new Set(all.map((t) => t.exit_reason ?? ""))].filter(Boolean);
  const show = ["won", "lost", "unclear"].includes(params.get("show") ?? "") ? params.get("show")! : "all";
  const exit = among(params.get("exit"), exits), session = among(params.get("session"), sessions), find = params.get("find") ?? "", sort = sortFrom(params.get("sort"), "-date");
  const rows = useMemo(() => chooseTrades(all, { show, exit, session, find, sort }), [r, show, exit, session, find, sort.key, sort.dir]); // eslint-disable-line react-hooks/exhaustive-deps
  const asked = Number(params.get("trade")), open = all.find((t) => t.id === asked) ?? rows[0] ?? null, shown = useRested(open, resting);
  const go = (i: number) => rows[i] && later({ trade: String(rows[i].id) });
  const mixed = new Set(all.map((t) => `${t.side} ${hm(t.entry_ny)}`)).size > 1, once = new Set(all.map((t) => hm(t.entry_ny))).size === 1;   // what is the same every day is said once, above
  const counts: [string, string, number][] = [["all", "All", all.length], ["won", "Made money", all.filter((t) => t.pnl > 0).length], ["lost", "Lost money", all.filter((t) => t.pnl <= 0).length], ["unclear", "Unclear bars", all.filter((t) => t.ambiguous).length]];
  const out = (reason: string | null) => wayOut(reason, guessed(r));
  const cols: Col<FTrade>[] = [
    { key: "date", label: "Date", width: "120px", sort: { key: "date", first: "down" }, cell: (t) => <>{weekday(t.trade_date)} {fmtDate(t.trade_date)}</> },
    ...(mixed ? [{ key: "side", label: once ? "Side" : "Opened", width: once ? "44px" : "82px", cell: (t: FTrade) => once ? t.side : `${t.side} ${hm(t.entry_ny)}` } as Col<FTrade>] : []),
    { key: "out", label: "Closed", width: "minmax(0, 1fr)", cell: (t) => <span className={t.ambiguous ? "late" : "quiet"}>{out(t.exit_reason).split(" ").slice(0, /^Possible/.test(out(t.exit_reason)) ? 3 : 2).join(" ").toLowerCase()} {(once || !mixed) && hm(t.exit_ny)}</span>, title: (t) => `${out(t.exit_reason)}${t.ambiguous ? ". One bar held both the stop and the target" : ""}`, hint: "New York time. White: one bar held both the stop and the target" },
    { key: "pnl", label: "After costs", width: "78px", right: true, sort: { key: "pnl", first: show === "lost" ? "up" : "down" }, cell: (t) => <span className={tone(t.pnl)}>{moneySigned(t.pnl, true)}</span> },
  ];
  return (
    <div className="res-body" data-testid="futures-backtest">
      <div className="two">
        <section><Equity r={r} onTrade={(id) => { choose({ trade: String(id), show: null, exit: null, session: null, find: null }); document.getElementById("trades")?.scrollIntoView({ block: "nearest" }); }} /></section>
        <section data-testid="futures-bounds">
          <div className="pane-h"><h2>The same trades in other cases</h2></div>
          <CaseBars rows={casesOf(r)} testid="futures-case" />
          <p className="cap">
            {(r.ambiguous?.trades ?? 0) > 0 ? <>In {plural(r.ambiguous!.trades, "trade")} one bar held both the stop and the target; the bars do not say which came first, so the stop is counted. </>
              : (r.ambiguous?.bars ?? 0) > 0 ? <>{plural(r.ambiguous!.bars, "bar")} held both the stop and the target; {r.ambiguous!.resolved_with_finer_bars >= r.ambiguous!.bars ? "finer bars settled every one" : "no trade’s end depends on which came first"}. </> : "No bar held both the stop and the target. "}
            Worked out on paper from these trades, not a new test.
          </p>
        </section>
      </div>
      <Facts r={r} />
      <Sides r={r} />
      <section className="desk" id="trades" data-testid="futures-trades" aria-label="Every trade">
        <div className="desk-bar">
          <h2>Every trade</h2>
          <div className="opts" role="group" aria-label="Which trades">
            {counts.filter(([k, , n]) => k !== "unclear" || n > 0).map(([k, label, n]) => <button key={k} aria-pressed={show === k} onClick={() => choose({ show: k === "all" ? null : k })} data-testid={`trades-${k}`}>{label} <span>{int(n)}</span></button>)}
          </div>
          {exits.length > 1 && <select value={exit ?? ""} onChange={(e) => choose({ exit: e.target.value })} aria-label="How the trade was closed" data-testid="trades-exit-filter"><option value="">Closed any way</option>{exits.map((k) => <option key={k} value={k}>{out(k)}</option>)}</select>}
          {sessions.length > 1 && <select value={session ?? ""} onChange={(e) => choose({ session: e.target.value })} aria-label="Session" data-testid="trades-session-filter"><option value="">Any session</option>{sessions.map((k) => <option key={k} value={k}>{SESSION_WORD[k] ?? k}</option>)}</select>}
          <input type="search" value={find} onChange={(e) => later({ trade: null, find: e.target.value })} placeholder="Find a date" aria-label="Find a date, such as 2026-10 or 9 Oct" data-testid="trades-search" />
          <span className="desk-count" data-testid="trades-count">{rows.length === all.length ? "" : `${int(rows.length)} of ${int(all.length)} shown`}</span>
          <ShownCsv id={r.result_id} file="trades" shown={rows.map((t) => t.id)} all={all.length} />
        </div>
        <div className="desk-two">
          <List rows={rows} cols={cols} id={(t) => String(t.id)} open={open ? String(open.id) : null} onOpen={(t) => later({ trade: String(t.id) })} sort={sort} onSort={(s) => choose({ sort: sortTo(s) === "-date" ? null : sortTo(s) })}
            label="Trades. Up and down open the next one." testid="trades-list" rowTestid="trade-row" height={560} empty={<>No trade matches. <button className="lnk" onClick={() => set({ show: null, exit: null, session: null, find: null })}>Show every trade</button></>} />
          <div className="desk-open">{shown && <Open r={r} t={shown} moving={shown !== open} step={<Step at={rows.findIndex((t) => t.id === open?.id)} of={rows.length} onGo={go} one="trade" />} />}</div>
        </div>
      </section>
      <div className="folds">
        <Fold plain q="By session and by day of the week" testid="futures-split"><Groups r={r} /></Fold>
        {v.symbol && <Fold plain q="The account, and what is not in it" testid="futures-account"><Basis r={r} /></Fold>}
        <Fold plain q="What was skipped, and what the bars are" testid="futures-sample-section"><Sample r={r} /></Fold>
      </div>
    </div>
  );
}

function Equity({ r, onTrade }: { r: FResult; onTrade: (id: number) => void }) {
  const link = useTimeLink(), eq = r.equity ?? [];
  const by = useMemo(() => { const m = new Map<string, FTrade[]>(); for (const t of r.trades ?? []) m.set(t.trade_date, [...(m.get(t.trade_date) ?? []), t]); return m; }, [r]);
  if (!eq.length) return <p className="note">No account values were stored for this backtest.</p>;
  const start = r.account?.start ?? 0, end = eq[eq.length - 1].equity;
  const say = (d: string): ReactNode => { const ts = by.get(d); return ts?.length ? ts.slice(0, 3).map((t) => `${t.side} ${moneySigned(t.pnl, true)}`).join(", ") : null; };
  return (
    <div data-testid="futures-equity">
      <div className="pane-h"><h2>The account</h2></div>
      <EquityChart points={eq.map((e) => [e.trade_date, e.equity])} start={start} link={link} note={say} height={230} onPick={(d) => { const t = by.get(d.slice(0, 10)); if (t?.length) onTrade(t[0].id); }} />
      <p className="cap">Started at {moneyTrade(start)}{r.account?.start_is_default ? ", assumed," : ""} and ended at {moneyTrade(end)}. Click a day to open its trade.</p>
      {r.account?.wiped_out && r.account.wiped_words && <p className="note warn" role="note" data-testid="futures-wiped-out">{r.account.wiped_words}</p>}
    </div>
  );
}

function Facts({ r }: { r: FResult }) {
  const f = r.figures ?? {}, iv = r.intervals?.average_trade, a = r.account;
  return (
    <>
      <dl className="facts" data-testid="futures-figures">
        <div><dt>Trades that made money</dt><dd>{pct(f.win_rate_percent)}</dd><small>{int(f.winners)} of {plural(f.trades ?? 0, "trade")}{ok(r.bounds?.win_rate_percent_optimistic) && (r.ambiguous?.trades ?? 0) > 0 ? `; ${pct(r.bounds!.win_rate_percent_optimistic)} the other way round` : ""}</small></div>
        <div><dt>Average trade</dt><dd className={tone(f.average_trade)}>{moneySigned(f.average_trade, true)}</dd><small>{iv ? <>95% range <span className="nb">{moneySigned(iv[0], true)}</span> to <span className="nb">{moneySigned(iv[1], true)}</span></> : NO_RANGE[r.no_range ?? "trades"]}</small></div>
        <div><dt>Largest fall from a peak</dt><dd className="down">{ok(f.max_drawdown_dollars) ? moneySigned(-Math.abs(f.max_drawdown_dollars)) : "—"}</dd><small>{ok(a?.drawdown_percent) ? `${pct(a!.drawdown_percent)} of the starting account` : ""}</small></div>
        <div><dt>Best and worst trade</dt><dd>{ok(f.largest_winner) ? <span className={tone(f.largest_winner)}>{whole(f.largest_winner)}</span> : "—"} <i>/</i> {ok(f.largest_loser) ? <span className={tone(f.largest_loser)}>{whole(f.largest_loser)}</span> : "—"}</dd><small>{ok(f.average_minutes) ? `open ${f.average_minutes < 90 ? `${Math.max(1, Math.round(f.average_minutes))} min` : `${(f.average_minutes / 60).toFixed(1)} hours`} on average` : ""}</small></div>
      </dl>
      <p className="sum" data-testid="futures-money">
        <span>Before costs <b className={tone(f.before_costs)}>{moneySigned(f.before_costs, true)}</b></span> <span>slippage <b>{moneySigned(-(f.slippage ?? 0), true)}</b></span> <span>commissions <b>{moneySigned(-(f.commission ?? 0), true)}</b></span>{" "}
        <span>after costs <b className={tone(f.net_pnl)}>{moneySigned(f.net_pnl, true)}</b></span>{" "}
        <span className="q">{r.sizing ? `${r.sizing.contracts_min === r.sizing.contracts_max ? plural(r.sizing.contracts_min, "contract") : `${r.sizing.contracts_min} to ${r.sizing.contracts_max} contracts`} a trade, ${moneyEach(r.sizing.multiplier)} a point.` : ""}</span>
      </p>
    </>
  );
}

/** What slippage did to the entry price, as the plan charged it. */
function stepsIn(r: FResult): string {
  const k = (r.plan as { costs?: { slippage_ticks?: number } } | undefined)?.costs?.slippage_ticks;
  return k === 0 ? "with no slippage added" : ok(k) ? `${k === 1 ? "one step" : `${k} steps`} of slippage included` : "slippage included";
}

function Open({ r, t, moving, step }: { r: FResult; t: FTrade; moving: boolean; step: ReactNode }) {
  const mine = useMyZone(), a = unix(t.entry_time), b = unix(t.exit_time);
  const ends = (t.parts?.length ?? 0) > 1 ? t.parts! : [{ reason: t.exit_reason ?? "", price: t.exit_price, time: t.exit_time, ny: t.exit_ny }];   // a trade closed in parts has no one price it was closed at
  const twin = t.ambiguous ? (r.optimistic_trades ?? []).find((x) => x.id === t.id) : null;
  const per = r.spec?.point_value ?? null;
  return (
    <article className="open" data-testid="open-trade" data-trade={t.id} aria-busy={moving || undefined}>
      <header>
        <h3>{weekday(t.trade_date)} {fmtDate(t.trade_date)} <span>trade {t.id}, {t.side} {plural(t.contracts, "contract")}</span></h3>
        <b className={tone(t.pnl)} data-testid="open-pnl">{moneySigned(t.pnl, true)}</b>
        {step}
      </header>
      <Prices id={r.result_id} date={t.trade_date} view={`${r.result_id}:${t.id}`} around={[a, b]}
        marks={[{ t: a, label: `${cap(t.side)} ${hm(t.entry_ny)}` }, ...ends.map((x) => ({ t: unix(x.time), label: `${wayOut(x.reason, guessed(r))} ${hm(x.ny)}` }))]}
        points={[...(ok(t.entry_price) ? [{ t: a, price: t.entry_price }] : []), ...ends.flatMap((x) => (ok(x.price) ? [{ t: unix(x.time), price: x.price }] : []))]}
        lines={[...(ok(t.stop_price) ? [{ price: t.stop_price, label: "Stop", tone: "loss" as const }] : []), ...t.target_prices.map((p, i) => ({ price: p, label: t.target_prices.length > 1 ? `Target ${i + 1}` : "Target", tone: "gain" as const }))]} />
      <div className="open-two">
        <div className="open-why">
          <h4>What happened</h4>
          <p data-testid="open-why">
            {t.side === "long" ? "Bought" : "Sold short"} {plural(t.contracts, "contract")} at {level(t.entry_price)}, the start of the {hm(t.entry_ny)} bar{mine !== NY ? ` (${zoneClock(t.entry_time, mine)} ${zoneWord(mine)})` : ""}{onDay(t, t.entry_ny)}, {stepsIn(r)}. {ended(t, guessed(r))}
          </p>
          {t.ambiguous && <p data-testid="open-unclear">That bar held both the stop and the target, and nothing stored says which came first. It is counted as the stop{twin ? <>; as the target it would have been <span className={tone(twin.pnl)}>{moneySigned(twin.pnl, true)}</span></> : ""}.</p>}
          {t.after_wiped_out && <p className="note warn" data-testid="futures-after-wiped-out">The account had already reached zero, so this trade could not have been placed. It is still in the figures.</p>}
        </div>
        <div className="open-money">
          <h4>Where the money went</h4>
          <table data-testid="trade-numbers">
            <tbody>
              <tr><th scope="row">In at</th><td>{level(t.entry_price)}</td></tr>
              <tr><th scope="row">{ends.length > 1 ? "Out at, on average" : "Out at"}</th><td>{level(t.exit_price)}</td></tr>
              <tr><th scope="row">{ok(t.points) ? `${t.points > 0 ? "+" : ""}${level(t.points)} points${per ? ` at ${moneyEach(per)}` : ""}${t.contracts > 1 ? `, ${t.contracts} contracts` : ""}` : "Points"}</th><td>{moneySigned(t.gross, true)}</td></tr>
            </tbody>
            <tbody className="sum">
              <tr><th scope="row">Slippage, already in the prices above</th><td>{moneySigned(-(t.slippage ?? 0), true)}</td></tr>
              <tr><th scope="row">Commissions</th><td>{moneySigned(-(t.commission ?? 0), true)}</td></tr>
              <tr className="total"><th scope="row">After costs</th><td className={tone(t.pnl)}>{moneySigned(t.pnl, true)}</td></tr>
            </tbody>
          </table>
          {ok(t.mfe) && ok(t.mae) && <p className="note">While it was open it stood between {moneySigned(t.mae, true)} and {moneySigned(t.mfe, true)}.</p>}
        </div>
      </div>
    </article>
  );
}

const Group = ({ rows, word, head }: { rows: FGroup[]; word: Record<string, string>; head: string }) => (
  <table className="tbl"><thead><tr><th>{head}</th><th className="r">Trades</th><th className="r">Made money</th><th className="r">After costs</th></tr></thead>
    <tbody>{rows.map((g) => <tr key={g.group}><th scope="row">{word[g.group] ?? g.group}</th><td className="r">{int(g.trades)}</td><td className="r">{pct(g.win_rate_percent)}</td><td className={`r ${tone(g.net_pnl) ?? ""}`}>{moneySigned(g.net_pnl, true)}</td></tr>)}</tbody></table>
);
function Groups({ r }: { r: FResult }) {
  const s = r.by_session ?? [], w = r.by_weekday ?? [];
  return (
    <>
      <div className="open-two flat">{s.length > 0 && <Group rows={s} word={SESSION_WORD} head="Session" />}{w.length > 0 && <Group rows={w} word={WEEKDAY_WORD} head="Weekday" />}</div>
      <p className="note">Sessions are counted by the hour a trade was opened, New York time. Weekdays are counted by trading day, which begins at 18:00 New York the evening before: a trade opened on Monday at 18:30 counts as Tuesday.{w.some((g) => g.trades < 20) ? " Fewer than 20 trades say little on their own." : ""}</p>
    </>
  );
}

function Basis({ r }: { r: FResult }) {
  const a = r.account;
  return <div className="exact" data-testid="futures-account-basis">{a ? <><p>Starting balance: {a.start_words}.</p><p>{a.margin_note}</p><p>The largest fall is measured on closed trades: {a.drawdown_basis}.</p></> : <p>This result was stored without its account.</p>}</div>;
}

/** What the result rests on: which bars, how many days, what was skipped and what was found in the file. */
export function Sample({ r }: { r: FResult }) {
  const skipped = Object.entries(r.entries?.skipped ?? {}).filter(([, n]) => n > 0), s = r.series ?? {};
  const say: Record<string, string> = { no_bar: "no bar at that time", market_closed: "nothing trades from 17:00 to 18:00 New York time", after_flat: "it was at or after the time everything is closed", incomplete_window: "the day was cut short", max_open_trades: "a trade was still open", max_contracts: "the largest position was reached", max_trades_per_day: "the most trades a day were made",
    daily_loss_limit: "the daily loss limit had been reached", risk_too_small: "one contract would have risked more than allowed", distance_unavailable: "the distance could not be worked out yet", segment_end: "a gap in the bars", end_of_data: "the bars ended" };
  return (
    <div className="exact">
      {r.entries && <p>{int(r.entries.traded)} of {int(r.entries.due)} planned entries became trades{skipped.length ? <>. Skipped: {skipped.map(([k, n]) => { const on = someDates(r.skipped_dates?.[k], fmtDate); return `${int(n)} because ${say[k] ?? k.replace(/_/g, " ")}${on ? ` (${on})` : ""}`; }).join("; ")}</> : ""}.</p>}
      <p>{int(r.sample.in_period)} trading days{r.sample.used !== r.sample.in_period && r.sample.used !== null ? `, ${int(r.sample.used)} of them used` : ""}, from {String(s.id ?? r.symbol)}{s.provider ? ` (${s.provider === "import" ? "your file" : s.provider === "cnbc" ? "the CNBC sample" : s.provider})` : ""}.
        {r.sample.short_history ? ` A year is about ${int(r.sample.short_history_dates ?? 250)}, so this shows how the rule behaved in these weeks, not that it works.` : ""}</p>
      {s.priced_from && <p>Priced from {s.priced_from}’s bars at {r.symbol}’s own point value: the micro contract’s bars are not stored.</p>}
      {r.finer?.used && <p>Where one bar held both the stop and a target, the {r.finer.res} bars settled which came first{r.finer.without?.length ? `, except in ${r.finer.without.join(" and ")}, which has none stored` : ""}{(r.ambiguous?.finer_differ ?? 0) > 0 ? `. Not on ${int(r.ambiguous!.finer_differ)} of ${plural(r.ambiguous!.bars, "such bar")}: there they show another high or low than the bar itself, because a minute is missing or that file holds other prices` : ""}.</p>}
      {(r.quality?.short_sessions ?? 0) > 0 && <p>{plural(r.quality!.short_sessions, "day")} ended before 17:00 New York in the bars: an early close, a halt, or bars the file does not hold.</p>}
      {(r.quality?.warnings ?? []).map((w) => <p key={w}>{w}</p>)}
      {(s.limitations as string[] | undefined)?.map((w) => <p key={w} className="q">{w}</p>)}
    </div>
  );
}

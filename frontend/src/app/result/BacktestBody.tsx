/* A backtest: the account over the test beside what the same trades would have made in other cases, the figures it is judged by,
   where the money went in one line, then every trade with its chart. */
import { useCallback } from "react";
import { useSearchParams } from "react-router-dom";
import type { BacktestView as BV, ResultView } from "@/pages/v12/api";
import { CalendarSection, carefulOf, CarefulSection, drawdownBasis, ExitsSection, MoneySection, moneyShown, SkippedSection } from "@/pages/v12/BacktestView";
import { date as fmtDate, int, moneySigned, moneyTrade, moneyWhole, pct, plural } from "@/pages/v12/format";
import { Account } from "./Account";
import { Fold } from "../Fold";
import { patch } from "../choice";
import { TradeDesk } from "./TradeDesk";
import { WhatIf, type WhatIfView } from "./WhatIf";

const ok = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);
const whole = (x: number | null | undefined) => moneyWhole(x, true);
const tone = (x: number | null | undefined) => (!ok(x) || x === 0 ? undefined : x > 0 ? "up" : "down");

export function BacktestBody({ v }: { v: ResultView }) {
  const bt = v.backtest;
  const [, setParams] = useSearchParams();
  const show = useCallback((change: Record<string, string | null>) => {
    setParams((p) => patch(p, { show: null, exit: null, rule: null, find: null, trade: null, view: null, ...change }), { replace: true, state: history.state?.usr });
    document.getElementById("trades")?.scrollIntoView({ block: "start" });
  }, [setParams]);
  if (!bt) return <p className="note" data-testid="backtest-view">The figures of this backtest are not in the engine's answer.</p>;
  if (v.empty) {
    return (
      <div data-testid="backtest-view" data-empty="true">
        <div className="v8 v12 fold-in shown"><SkippedSection bt={bt} /><CarefulSection bt={bt} /></div>
      </div>
    );
  }
  const what = (bt as BV & { what_if?: WhatIfView | null }).what_if ?? null;
  const careful = carefulOf(bt), cautions = careful.list.filter((f) => f.tone === "caution").length;
  return (
    <div className="res-body" data-testid="backtest-view">
      <div className={what ? "two" : undefined}>
        <section><Account id={v.id} bt={bt} onTrade={(n) => { setParams((p) => patch(p, { trade: String(n), view: null }), { replace: true, state: history.state?.usr }); document.getElementById("trades")?.scrollIntoView({ block: "nearest" }); }} /></section>
        {what && <section><WhatIf w={what} /></section>}
      </div>
      <Facts v={v} bt={bt} />
      <Skipped bt={bt} />
      <TradeDesk v={v} bt={bt} />
      <div className="folds">
        {(careful.list.length > 0 || careful.last) && <Fold q={`What to be careful about${cautions ? ` (${cautions})` : ""}`} testid="bt-findings-fold"><CarefulSection bt={bt} /></Fold>}
        {bt.costs && moneyShown(bt) && <Fold q="Where the money went, and how targets and stops were checked" testid="bt-costs-fold"><MoneySection bt={bt} /></Fold>}
        {((bt.monthly?.length ?? 0) > 0 || (bt.yearly?.length ?? 0) > 0) && <Fold q="Months and years" testid="bt-calendar-fold"><CalendarSection bt={bt} /></Fold>}
        <Fold q="How the trades were closed" testid="bt-exits-fold"><ExitsSection view={v} bt={bt} onShow={(k) => show({ exit: k })} onShowReason={(r) => show({ rule: r })} /></Fold>
        <Fold q="What was skipped, and why" testid="bt-skipped-fold"><SkippedSection bt={bt} /></Fold>
      </div>
    </div>
  );
}

function Facts({ v, bt }: { v: ResultView; bt: BV }) {
  const f = bt.figures ?? {}, c = bt.costs, dd = bt.drawdown_dates;
  // the range as it is judged below (insight.trade_test): none from under ten trades, and none beside a sentence that says why it cannot be trusted
  const s = bt.insight?.sample, r = (s && !s.luck ? s.interval_95 : null) as [number, number] | null | undefined;
  const fall = ok(f.max_drawdown_dollars) ? -Math.abs(f.max_drawdown_dollars) : null;
  const span = dd && typeof dd.trough_date === "string" ? `${typeof dd.peak_date === "string" ? fmtDate(dd.peak_date) : "the start"} to ${fmtDate(dd.trough_date)}` : null;
  const start = bt.account?.start, end = bt.account?.end;
  return (
    <>
      <dl className="facts" data-testid="backtest-figures">
        <div><dt>Trades that made money</dt><dd>{pct(f.win_rate_percent)}</dd><small>{int(f.winners)} of {plural(f.trades, "trade")}</small></div>
        <div><dt>Average trade</dt><dd className={tone(f.average_pnl)}>{moneySigned(f.average_pnl, true)}</dd><small>{Array.isArray(r) && ok(r[0]) && ok(r[1]) ? <>95% range <span className="nb">{moneySigned(r[0], true)}</span> to <span className="nb">{moneySigned(r[1], true)}</span></> : `median ${moneySigned(f.median_pnl, true)}`}</small></div>
        <div title={drawdownBasis(dd)}><dt>Largest fall from a peak</dt><dd className={fall ? "down" : undefined}>{moneySigned(fall)}</dd><small>{[ok(f.max_drawdown_percent) && `${pct(f.max_drawdown_percent)} of the account`, span].filter(Boolean).join(", ")}</small></div>
        <div><dt>Best and worst trade</dt><dd><span className={tone(f.best_pnl)}>{whole(f.best_pnl)}</span> <i>/</i> <span className={tone(f.worst_pnl)}>{whole(f.worst_pnl)}</span></dd><small>{f.average_winner && f.average_loser ? `typical win ${moneyTrade(f.average_winner)}, loss ${moneyTrade(Math.abs(f.average_loser))}` : ""}</small></div>
        {ok(f.underlying_change_percent) && <div><dt>{v.symbol} itself</dt><dd>{f.underlying_change_percent > 0 ? "+" : ""}{pct(f.underlying_change_percent)}</dd><small>over the same dates, just held</small></div>}
      </dl>
      {c && [c.before_costs, c.slippage, c.commissions, c.net].every(ok) && (
        <p className="sum" data-testid="money-line">
          <span>Before costs <b className={tone(c.before_costs)}>{moneySigned(c.before_costs, true)}</b></span> <span>slippage <b>{moneySigned(-c.slippage, true)}</b></span> <span>commissions <b>{moneySigned(-c.commissions, true)}</b></span>{" "}
          <span>after costs <b className={tone(c.net)}>{moneySigned(c.net, true)}</b></span>{" "}{ok(start) && ok(end) && <span className="q">The account went from {moneyTrade(start)} to {moneyTrade(end)}.</span>}
        </p>
      )}
    </>
  );
}

/** How many entries gave no trade, with the main reason, in one line. */
function Skipped({ bt }: { bt: BV }) {
  const e = bt.entries ?? {}, list: { reason: string; count: number }[] = Array.isArray(e.skipped) ? e.skipped : [];
  const n = list.reduce((a, x) => a + (ok(x.count) ? x.count : 0), 0);
  if (!ok(e.trades)) return null;
  const main = [...list].sort((a, b) => b.count - a.count)[0];
  const short = main ? main.reason.split(/:\s| \(/)[0].trim().replace(/,$/, "") : "";
  const open = bt.unresolved?.length ?? 0;   // opened, and no price to close it at: in no figure
  return (
    <>
    <p className="rests" data-testid="rests">
      {n === 0 ? open > 0 ? "" : `Every one of the ${int(e.moments ?? e.trades)} entries became a trade.` : <>{int(n)} of {int(e.moments ?? n + e.trades)} entries gave no trade, {list.length === 1 ? "" : "most often "}because {short}.</>}
      {ok(bt.coverage?.pairs_missing) && bt.coverage!.pairs_missing > 0 && ` Prices were never downloaded for ${plural(bt.coverage!.trades_affected, "trade")}.`}
      {open > 0 && ` ${plural(open, "position")} ${open === 1 ? "was" : "were"} opened and ${open === 1 ? "has" : "have"} no price to close at, so ${open === 1 ? "it is" : "they are"} in none of these figures.`}
    </p>
    {(bt.beside ?? []).map((w) => <p key={w} className="rests" data-testid="beside-figures">{w}</p>)}
    </>
  );
}

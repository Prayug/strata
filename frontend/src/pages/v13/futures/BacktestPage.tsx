// V13: the body of a futures backtest's page, answer first: the net result (both conventions when a bar's order is unknown),
// where the money went, the account, sessions and weekdays, the trades (each opens the bars of its trade date), the sample.
import { useMemo, useState } from "react";
import { Prose, Section, Table, Empty, type Column } from "@/pages/v12/ui";
import { TimeSeries } from "@/pages/v12/charts/TimeSeries";
import { Bars } from "@/pages/v12/charts/Bars";
import { date as fmtDate, int, moneySigned, moneyTrade, num, pct, plural } from "@/pages/v12/format";
import { T } from "@/pages/v12/theme";
import { SESSION_WORD, WEEKDAY_WORD, ZONE_WORD, unix, type FGroup, type FResult, type FTrade } from "./api";
import { DaySheet } from "./DaySheet";
import { CalculatedSection, SampleSection, clockOf, level, useMyZone, zoneClock, zoneWord } from "./common";

const EXIT_WORD: Record<string, string> = { stop: "stop", target: "target", flat_at: "flat at the set time", session_end: "session end", max_minutes: "time limit",
  roll_flat: "closed at the roll", roll_reopen: "rolled", daily_loss_limit: "daily loss limit", end_of_data: "end of the data", trail: "trailing stop", break_even: "break-even stop" };

function BoundsSection({ r }: { r: FResult }) {
  const f = r.figures || {};
  const a = r.ambiguous;
  if (!a || (!a.bars && !a.trades)) return null;
  if (!a.trades) {
    return (
      <Section q="Does the answer depend on which came first inside a bar?" testid="futures-bounds"
        lede={`No. ${plural(a.bars, "bar")} reached both the stop and a target; all ${int(a.resolved_with_finer_bars)} were settled with finer bars, so one result stands.`} />
    );
  }
  const optNet = r.bounds?.net_pnl_optimistic;
  return (
    <Section q="Does the answer depend on which came first inside a bar?" testid="futures-bounds"
      lede={`Yes. On ${plural(a.trades, "trade")} one bar reached both the stop and a target and finer bars could not say which came first, so the result is a range, not one number.`}>
      <div className="fut-side" data-testid="futures-bounds-pair">
        <div className="fig">
          <div className="v" style={{ color: (f.net_pnl ?? 0) >= 0 ? T.gain : T.loss }}>{moneySigned(f.net_pnl, true)}</div>
          <div className="l">conservative: the stop taken first on those bars; {pct(f.win_rate_percent)} of trades made money</div>
        </div>
        <div className="fig">
          <div className="v" style={{ color: (optNet ?? 0) >= 0 ? T.gain : T.loss }}>{moneySigned(optNet, true)}</div>
          <div className="l">optimistic: the target taken first on those bars; {pct(r.bounds?.win_rate_percent_optimistic)} of trades made money</div>
        </div>
      </div>
    </Section>
  );
}

function MoneySection({ r }: { r: FResult }) {
  const f = r.figures || {};
  return (
    <Section q="Where did the money go?" testid="futures-money"
      lede={`${plural(f.trades ?? 0, "trade")} made ${moneySigned(f.before_costs ?? f.gross_pnl, true)} at the market's prices before costs; commissions and slippage took ${moneyTrade(f.total_costs)}.`}>
      <dl className="v12-numbers">
        {/* before_costs is at the market's prices (the server adds back the slippage that the fill prices hold), so the four rows add up */}
        <dt>Before costs</dt><dd>{moneySigned(f.before_costs ?? f.gross_pnl, true)}</dd>
        <dt>Commissions</dt><dd>{moneySigned(-(f.commission ?? 0), true)}</dd>
        <dt>Slippage</dt><dd>{moneySigned(-(f.slippage ?? 0), true)}</dd>
        <dt className="gap total">After costs</dt><dd className={`gap total ${(f.net_pnl ?? 0) >= 0 ? "gain" : "loss"}`}>{moneySigned(f.net_pnl, true)}</dd>
        <dt className="gap">Average trade</dt><dd className="gap">{moneySigned(f.average_trade, true)}</dd>
        <dt>Average winner / loser</dt><dd>{moneySigned(f.average_winner, true)} / {moneySigned(f.average_loser, true)}</dd>
        <dt>Largest fall from a peak</dt><dd>{moneyTrade(f.max_drawdown_dollars)}</dd>
      </dl>
      {r.sizing && <p className="v12-chart-note">One point of {r.symbol} is {moneyTrade(r.sizing.multiplier)} a contract and one tick {moneyTrade(r.sizing.tick_value)}; trades held {r.sizing.contracts_min === r.sizing.contracts_max ? plural(r.sizing.contracts_min, "contract") : `${int(r.sizing.contracts_min)} to ${int(r.sizing.contracts_max)} contracts`}.</p>}
    </Section>
  );
}

function AccountSection({ r }: { r: FResult }) {
  const eq = r.equity ?? [];
  if (!eq.length) return null;
  const start = (r.plan?.account?.equity as number | undefined) ?? null;
  return (
    <Section q="How did the account move?" testid="futures-account"
      lede={`${start !== null ? `From ${moneyTrade(start)}, ` : ""}the account ended at ${moneyTrade(eq[eq.length - 1].equity)} after ${int(eq.length)} trade dates (the conservative convention).`}>
      <TimeSeries series={[{ id: "equity", name: "Account", points: eq.map((e) => [e.trade_date, e.equity]) }]} kind="money" wash washTo={start ?? undefined} height={260} xLabel="Trade date" testid="futures-equity" />
    </Section>
  );
}

const groupCols = (word: (g: string) => string): Column<FGroup>[] => [
  { key: "group", label: "", render: (g) => word(g.group) },
  { key: "trades", label: "Trades", right: true, render: (g) => int(g.trades) },
  { key: "win", label: "Made money", right: true, render: (g) => pct(g.win_rate_percent) },
  { key: "net_pnl", label: "Net after costs", right: true, render: (g) => <span style={{ color: g.net_pnl >= 0 ? T.gain : T.loss }}>{moneySigned(g.net_pnl, true)}</span> },
];

function SplitSection({ r }: { r: FResult }) {
  const s = r.by_session ?? [], w = r.by_weekday ?? [];
  if (!s.length && !w.length) return null;
  const n = r.figures?.trades ?? 0;
  const small = w.some((g) => g.trades < 20);
  return (
    <Section q="Did it depend on the session or the weekday?" testid="futures-split"
      lede={`Each trade counted in the session and on the weekday it was entered (New York time).${small ? " Groups of fewer than 20 trades say little on their own." : ""}`}>
      <Bars items={w.map((g) => ({ key: g.group, label: WEEKDAY_WORD[g.group] ?? g.group, value: g.net_pnl, color: g.net_pnl >= 0 ? T.gain : T.loss, note: `${plural(g.trades, "trade")} of ${int(n)}` }))}
        kind="money" signed valueLabel="Net after costs" testid="futures-weekday-bars" />
      <div className="fut-side" style={{ marginTop: 18, maxWidth: "none" }}>
        {/* one session only (a rule that enters at one time): a one-row table says nothing a sentence does not (users r1 #331) */}
        {s.length === 1 ? <p className="v12-under" data-testid="futures-by-session">Every trade was entered {s[0].group === "other" ? "outside the named sessions" : `in the ${SESSION_WORD[s[0].group] ?? s[0].group} session`} ({plural(s[0].trades, "trade")}).</p>
          : <Table columns={groupCols((g) => SESSION_WORD[g] ?? g)} rows={s} maxHeight={null} rowKey={(g) => g.group} testid="futures-by-session" />}
        <Table columns={groupCols((g) => WEEKDAY_WORD[g] ?? g)} rows={w} maxHeight={null} rowKey={(g) => g.group} testid="futures-by-weekday" />
      </div>
    </Section>
  );
}

function TradesSection({ r, open }: { r: FResult; open: (t: FTrade) => void }) {
  const [which, setWhich] = useState<"all" | "winners" | "losers" | "ambiguous">("all");
  const all = r.trades ?? [];
  const rows = useMemo(() => all.filter((t) => which === "all" || (which === "winners" ? t.pnl > 0 : which === "losers" ? t.pnl <= 0 : t.ambiguous)), [all, which]);
  const ex = ZONE_WORD[r.exchange_zone] ?? r.exchange_zone;
  const mine = useMyZone();
  // your clock (a display setting) is added unless it is one of the two zones already written
  const third = mine !== r.exchange_zone && mine !== "America/New_York" ? zoneWord(mine) : null;
  const cols: Column<FTrade>[] = [
    { key: "id", label: "#", render: (t) => <button className="fut-link" onClick={() => open(t)} aria-label={`Open the bars of trade ${t.id}, ${fmtDate(t.trade_date)}`}>{t.id}</button> },
    { key: "trade_date", label: "Trade date", render: (t) => <button className="fut-link" onClick={() => open(t)}>{fmtDate(t.trade_date)}</button> },
    { key: "contract", label: "Contract" },
    { key: "side", label: "Side" },
    { key: "entry", label: `Entry (${ex} · New York${third ? ` · ${third}` : ""})`, render: (t) => `${clockOf(t.entry_exchange)} · ${clockOf(t.entry_ny)}${third ? ` · ${zoneClock(t.entry_time, mine)}` : ""}` },
    { key: "exit", label: `Exit (${ex} · New York${third ? ` · ${third}` : ""})`, render: (t) => `${clockOf(t.exit_exchange)} · ${clockOf(t.exit_ny)}${third ? ` · ${zoneClock(t.exit_time, mine)}` : ""}` },
    { key: "prices", label: "Entry → exit", right: true, render: (t) => `${level(t.entry_price)} → ${level(t.exit_price)}` },
    { key: "points", label: "Points", right: true, render: (t) => num(t.points, 2) },
    { key: "ticks", label: "Ticks", right: true, render: (t) => num(t.ticks, 0) },
    { key: "pnl", label: "Net", right: true, render: (t) => <span style={{ color: t.pnl > 0 ? T.gain : T.loss }}>{moneySigned(t.pnl, true)}</span> },
    { key: "costs", label: "Costs", right: true, render: (t) => moneyTrade(t.costs) },
    { key: "mfe", label: "Best / worst while open", right: true, render: (t) => `${moneySigned(t.mfe, true)} / ${moneySigned(t.mae, true)}` },
    { key: "exit_reason", label: "Closed by", render: (t) => `${EXIT_WORD[t.exit_reason ?? ""] ?? t.exit_reason ?? "—"}${t.ambiguous ? " (order in the bar unknown)" : ""}` },
  ];
  return (
    <Section q="Which trades made the result?" testid="futures-trades"
      lede={`Every trade, in order. Choose a trade to see the bars of its trade date with the entry, exit, stop and target. Best and worst while open are the trade's running result in dollars at the best and worst prices it reached, less the commission paid so far: the exit's commission is not in them, so a best a tick short of the target can read a few dollars above a target win.`}>
      <div className="v12-toggles" role="group" aria-label="Which trades to list" style={{ display: "flex", gap: 16, marginBottom: 10 }}>
        {(["all", "winners", "losers", "ambiguous"] as const).map((k) => (
          <button key={k} className="v12-quiet" aria-pressed={which === k} style={which === k ? { color: "var(--paper)" } : undefined} onClick={() => setWhich(k)}>
            {k === "all" ? `All ${int(all.length)}` : k === "winners" ? "Made money" : k === "losers" ? "Lost money" : "Order in a bar unknown"}
          </button>
        ))}
      </div>
      {rows.length ? <Table columns={cols} rows={rows} maxHeight={480} rowKey={(t) => t.id} testid="futures-trades-table" /> : <Empty>No trades of this kind.</Empty>}
    </Section>
  );
}

function RollsSection({ r }: { r: FResult }) {
  const rolls = r.rolls ?? [];
  const kind = r.series?.kind;
  return (
    <Section q="Did any trade cross a roll?" testid="futures-rolls"
      lede={rolls.length ? `${plural(rolls.length, "trade")} closed at a roll or were reopened on the next contract.`
        : kind === "contract" ? "No: the test used one dated contract, so there was no roll inside it." : "No trade closed at a roll or was reopened on the next contract."} />
  );
}

export function BacktestPage({ r }: { r: FResult }) {
  const [t, setT] = useState<FTrade | null>(null);
  const mine = useMyZone();
  const markers = t ? [
    { t: unix(t.entry_time), label: `Entry ${t.side} ${level(t.entry_price)}`, price: t.entry_price, kind: "entry" },
    { t: unix(t.exit_time), label: `Exit ${level(t.exit_price)}`, price: t.exit_price, kind: "exit" },
  ] : [];
  const lines = t ? [
    ...(t.stop_price != null ? [{ price: t.stop_price, label: "stop" }] : []),
    ...t.target_prices.map((p, i) => ({ price: p, label: t.target_prices.length > 1 ? `target ${i + 1}` : "target" })),
  ] : [];
  return (
    <>
      <BoundsSection r={r} />
      <MoneySection r={r} />
      <AccountSection r={r} />
      <SplitSection r={r} />
      <TradesSection r={r} open={setT} />
      <SampleSection r={r} />
      <RollsSection r={r} />
      <CalculatedSection r={r} />
      {t && (
        <DaySheet rid={r.result_id} day={t.trade_date} onClose={() => setT(null)} markers={markers} lines={lines}
          title={`Trade ${t.id}: ${t.side} ${t.contract ?? ""}, ${fmtDate(t.trade_date)}`}>
          <Prose>
            <p className="v12-under">
              {t.side === "long" ? "Bought" : "Sold"} {plural(t.contracts, "contract")} at {level(t.entry_price)} at {clockOf(t.entry_ny)} New York ({clockOf(t.entry_exchange)} {ZONE_WORD[r.exchange_zone] ?? r.exchange_zone}{mine !== r.exchange_zone && mine !== "America/New_York" ? `, ${zoneClock(t.entry_time, mine)} ${zoneWord(mine)}` : ""});
              closed at {level(t.exit_price)} at {clockOf(t.exit_ny)} New York{mine !== "America/New_York" ? ` (${zoneClock(t.exit_time, mine)} ${zoneWord(mine)})` : ""} by {EXIT_WORD[t.exit_reason ?? ""] ?? t.exit_reason}: {num(t.points, 2)} points, {num(t.ticks, 0)} ticks,
              {" "}{moneySigned(t.before_costs ?? t.gross, true)} at the market's prices before {moneyTrade(t.costs)} of costs, {moneySigned(t.pnl, true)} after
              (the prices shown are the fills, slippage included).
              {t.ambiguous ? " One bar reached both the stop and the target; this is the conservative outcome." : ""}
            </p>
          </Prose>
        </DaySheet>
      )}
    </>
  );
}

export default BacktestPage;

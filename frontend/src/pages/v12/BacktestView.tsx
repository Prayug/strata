/* The body of a backtest's page under its answer (route /r/:id, kind "backtest"). Props are fixed: {view}.
   Sections, each a heading written as the question it answers (DESIGN.md):
     figures row        profit after costs, share of trades that made money, largest fall from a peak (a figure that the
                        answer sentence above already gives is left out)
     where the money went   before costs, minus slippage, minus commissions, equals after costs (a small waterfall)
     the account over time  account value with the starting value as a faint line, the fall from the peak under it
                            (both share one time range; hovering a date shows that day's trade)
     what a single trade made, months and years, what to be careful about (the stored findings), how trades were closed
     (only when some were not closed at the planned time, with a link that filters the table to them), what was skipped,
     and every trade (a virtual table with a column for how each trade was closed, quiet when at the planned time; a
     filter by kind of exit; a click opens the trade in TradeSheet). Times are New York time, said once above the table.
   Every figure comes from the server's ResultView / TradeRow; nothing here calculates a result, only sums the trades of one
   day for the hover note and filters and sorts the rows. */
import {
  BaselineSeries, createChart, LineStyle, type IChartApi, type ISeriesApi, type MouseEventParams, type Time,
} from "lightweight-charts";
import { useVirtualizer } from "@tanstack/react-virtual";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from "react";
import { useWidth } from "@/pages/v8/chartkit";
import { useTrades, type BacktestView as BV, type ResultView, type TradeRow } from "./api";
import { Drawdown } from "./charts/Drawdown";
import { Histogram } from "./charts/Histogram";
import { MonthGrid } from "./charts/MonthGrid";
import { baseOptions, joinLink, keyOf, placeTip, Tip, timeLabel, useTimeLink, type TimeLink, type TipState } from "./charts/TimeSeries";
import { date as fmtDate, int, money, moneyAxis, moneySigned, moneyTrade, pct, plural } from "./format";
import { CHART, T, toneColor, wash } from "./theme";
import TradeSheet, { EXIT_FILTER_WORDS, EXIT_WORDS, optPrice, rowExitWords, tradedWords, type Row } from "./TradeSheet";
import { Empty, Figures, Loading, Problem, Prose, Section, Table, TableToggle, type FigureItem } from "./ui";

const ok = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);
const tone = (x: number | null | undefined) => (!ok(x) || x === 0 ? null : x > 0 ? "gain" : "loss") as "gain" | "loss" | null;
/** "made $12.40" / "lost $80.77" (a trade's amount in words). */
const made = (x: number | null | undefined, trade = true) => {
  if (!ok(x)) return "—";
  const m = (v: number) => (trade ? moneyTrade(v) : money(v));
  return x >= 0 ? `made ${m(x)}` : `lost ${m(-x)}`;
};
const cap = (s: string) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
/** "a, b and c" */
const and = (xs: string[]) => (xs.length <= 1 ? xs.join("") : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`);

export default function BacktestView({ view }: { view: ResultView }) {
  const bt = view.backtest;
  const trades = useTrades(view.id, view.status === "confirmed" && !!bt);
  const rows = trades.data?.rows;
  const byDate = useMemo(() => {
    const m = new Map<string, TradeRow[]>();
    for (const r of rows ?? []) {
      const k = r.date.slice(0, 10);
      if (!m.has(k)) m.set(k, []);
      m.get(k)!.push(r);
    }
    return m;
  }, [rows]);
  // which kind of exit the trade table shows (null: every exit); "How were the trades closed?" can set it
  const [exitFilter, setExitFilter] = useState<string | null>(null);
  const showExits = useCallback((kind: string) => {
    setExitFilter(kind);
    document.querySelector('[data-testid="bt-trades"]')?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, []);
  if (!bt) return <Problem testid="backtest-view">The figures of this backtest are not in the answer from the server.</Problem>;
  return (
    <div data-testid="backtest-view">
      <TopFigures view={view} bt={bt} />
      <MoneySection bt={bt} />
      <AccountSection bt={bt} byDate={byDate} />
      <TradeSizeSection bt={bt} />
      <CalendarSection bt={bt} />
      <CarefulSection bt={bt} />
      <ExitsSection view={view} bt={bt} onShow={showExits} />
      <SkippedSection bt={bt} />
      <TradesSection view={view} bt={bt} query={trades} exitFilter={exitFilter} setExitFilter={setExitFilter} />
    </div>
  );
}

/** True when the record says how old each exit price was (engine 7.1.0 or later records the age of every leg's price). */
function agesRecorded(view: ResultView, rows: Row[] | undefined): boolean {
  const m = /^(\d+)\.(\d+)/.exec(view.engine_version ?? "");
  if (m && (Number(m[1]) > 7 || (Number(m[1]) === 7 && Number(m[2]) >= 1))) return true;
  return (rows ?? []).some((r) => ok(r.exit_price_age_seconds));
}

/* ------------------------------------------------------------------------------------------------ 1. figures row */
/** True when the answer sentence already gives this amount (written with or without its sign, with or without cents). */
function inLead(lead: string, values: string[]): boolean {
  if (!lead) return false;
  return values.some((v) => v && lead.includes(v));
}
function moneyForms(x: number): string[] {
  const a = Math.abs(x);
  return [
    `$${a.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`,
    ...(a >= 1000 ? [`$${Math.round(a).toLocaleString("en-US")}`] : []),
  ];
}

function TopFigures({ view, bt }: { view: ResultView; bt: BV }) {
  const f = bt.figures ?? {};
  const lead = view.answer?.lead ?? "";
  const items: FigureItem[] = [];
  const net = ok(bt.costs?.net) ? bt.costs.net : f.net_pnl;
  if (ok(net) && !inLead(lead, moneyForms(net))) {
    items.push({ key: "net", value: moneySigned(net), label: "profit after costs", tone: tone(net) });
  }
  if (ok(f.win_rate_percent) && !inLead(lead, [pct(f.win_rate_percent), `${Math.round(f.win_rate_percent)}%`])) {
    const label = ok(f.trades) ? `of ${plural(f.trades, "trade")} made money` : "of the trades made money";
    items.push({ key: "win", value: pct(f.win_rate_percent), label });
  }
  if (ok(f.max_drawdown_dollars) && !inLead(lead, moneyForms(f.max_drawdown_dollars))) {
    items.push({
      key: "dd",
      value: money(-Math.abs(f.max_drawdown_dollars)),
      label: <>
        largest fall from a peak (max drawdown){ok(f.max_drawdown_percent) ? `, ${pct(f.max_drawdown_percent)} of the account` : ""}
      </>,
    });
  }
  if (!items.length) return null;
  return <div className="v12-section" style={{ marginTop: 40 }}><Figures items={items} testid="backtest-figures" /></div>;
}

/* ------------------------------------------------------------------------------------------------ 2. where the money went */
function MoneySection({ bt }: { bt: BV }) {
  const c = bt.costs;
  if (!c || ![c.before_costs, c.slippage, c.commissions, c.net].every(ok)) return null;
  const costs = c.slippage + c.commissions;
  if (c.slippage === 0 && c.commissions === 0) {
    // nothing to draw: a waterfall of two empty steps says less than one sentence
    return (
      <Section q="Where did the money go?" testid="bt-costs"
        lede="No commissions or slippage were charged in this backtest, so its profit before costs and after costs is the same." />
    );
  }
  let sentence: string;
  if (c.profitable_before_costs && !c.profitable_after_costs) {
    sentence = `Before costs the trades made ${money(c.before_costs)}. Slippage took ${money(c.slippage)} and commissions ` +
      `${money(c.commissions)}, so after costs the result was a loss of ${money(-c.net)}: positive before costs, negative after.`;
  } else if (c.before_costs < 0) {
    sentence = `The trades lost ${money(-c.before_costs)} before any costs; slippage (${money(c.slippage)}) and commissions ` +
      `(${money(c.commissions)}) made the loss ${money(-c.net)}.`;
  } else {
    sentence = `Before costs the trades made ${money(c.before_costs)}. Slippage took ${money(c.slippage)} and commissions ` +
      `${money(c.commissions)}, ${money(costs)} in all, leaving ${money(c.net)} after costs.`;
  }
  // a waterfall: each step starts where the one before it ended
  const steps = [
    { key: "before", label: "Before costs", from: 0, to: c.before_costs, value: c.before_costs, color: toneColor(c.before_costs) },
    { key: "slip", label: "Slippage", from: c.before_costs, to: c.before_costs - c.slippage, value: -c.slippage, color: T.loss },
    { key: "comm", label: "Commissions", from: c.before_costs - c.slippage, to: c.before_costs - c.slippage - c.commissions,
      value: -c.commissions, color: T.loss },
    { key: "net", label: "After costs", from: 0, to: c.net, value: c.net, color: toneColor(c.net) },
  ];
  const lo = Math.min(0, ...steps.flatMap((s) => [s.from, s.to]));
  const hi = Math.max(0, ...steps.flatMap((s) => [s.from, s.to]));
  const span = Math.max(1e-9, hi - lo);
  const at = (v: number) => ((v - lo) / span) * 100;
  return (
    <Section q="Where did the money go?" lede={sentence} testid="bt-costs">
      <div className="v12-fall" role="table" aria-label="Profit before costs, the costs, and profit after costs">
        {steps.map((s) => {
          const left = at(Math.min(s.from, s.to));
          const width = Math.max(0.4, at(Math.max(s.from, s.to)) - left);
          const down = s.to < s.from;
          const r = CHART.barRadius;
          return (
            <div className={`row${s.key === "net" ? " total" : ""}`} role="row" key={s.key}>
              <span className="lab" role="cell">{s.label}</span>
              <span className="track" role="cell" aria-hidden>
                <span className="zero" style={{ left: `${at(0)}%` }} />
                <span className="bar" style={{
                  left: `${left}%`, width: `${width}%`, background: s.color, borderRadius: down ? `${r}px 0 0 ${r}px` : `0 ${r}px ${r}px 0`,
                }} />
              </span>
              <span className={`val tab ${tone(s.value) ?? ""}`} role="cell">{moneySigned(s.value)}</span>
            </div>
          );
        })}
      </div>
    </Section>
  );
}

/* ------------------------------------------------------------------------------------------------ 3. the account over time */
function dayNote(list: TradeRow[] | undefined): ReactNode | null {
  if (!list || !list.length) return null;
  if (list.length === 1) return `Trade ${list[0].n} (${list[0].what}): ${moneySigned(list[0].pnl, true)}`;
  const sum = list.reduce((a, r) => a + (ok(r.pnl) ? r.pnl : 0), 0);
  return `${list.length} trades: ${moneySigned(sum, true)}`;
}

function AccountSection({ bt, byDate }: { bt: BV; byDate: Map<string, TradeRow[]> }) {
  const link = useTimeLink();
  const eq = bt.equity ?? [];
  if (!eq.length) {
    return <Section q="How did the account do over time?"><Empty>No account values were stored for this backtest.</Empty></Section>;
  }
  const start = ok(bt.account?.start) ? bt.account.start : eq[0][1];
  const end = ok(bt.account?.end) ? bt.account.end : eq[eq.length - 1][1];
  const lede = `The account started at ${money(start)} and ended at ${money(end)}, ${end >= start ? "up" : "down"} ` +
    `${money(Math.abs(end - start))}. The faint line is the starting value; below, how far the account stood under its earlier peak.`;
  const dd = new Map((bt.drawdown ?? []).map(([d, v]) => [d.slice(0, 10), v]));
  const tableRows = eq.map(([d, v]) => ({ d: d.slice(0, 10), v, dd: dd.get(d.slice(0, 10)), note: dayNote(byDate.get(d.slice(0, 10))) }));
  const chart = (
    <div>
      <EquityChart points={eq} start={start} link={link} note={(d) => dayNote(byDate.get(d))} />
      <p className="v12-chart-note" style={{ margin: "14px 0 4px" }}>Below the earlier peak, in percent</p>
      <Drawdown points={bt.drawdown ?? []} link={link} table={false} height={140} testid="bt-drawdown" />
    </div>
  );
  return (
    <Section q="How did the account do over time?" lede={lede} testid="bt-account">
      <TableToggle chart={chart} table={
        <Table rows={tableRows} rowKey={(r) => r.d} columns={[
          { key: "d", label: "Date", render: (r) => fmtDate(r.d) },
          { key: "v", label: "Account value", right: true, render: (r) => moneyTrade(r.v) },
          { key: "dd", label: "Below the earlier peak", right: true, render: (r) => (ok(r.dd) ? pct(r.dd, 2) : "—") },
          { key: "note", label: "Trade that day", render: (r) => r.note ?? "" },
        ]} />
      } />
    </Section>
  );
}

/** The account value as a line with a 10% wash to the starting value, and the starting value as a faint line. It shares
    its time range and crosshair with the Drawdown pane under it through `link`. */
function EquityChart({ points, start, link, note }: {
  points: [string, number][]; start: number; link: TimeLink; note: (day: string) => ReactNode | null;
}) {
  const [boxRef, width] = useWidth<HTMLDivElement>();
  const el = useRef<HTMLDivElement>(null);
  const seriesRef = useRef<ISeriesApi<any> | null>(null);
  const noteRef = useRef(note);
  noteRef.current = note;
  const [tip, setTip] = useState<TipState | null>(null);
  const height = width < 600 ? 220 : 280;
  useEffect(() => {
    if (!el.current) return;
    const c: IChartApi = createChart(el.current, baseOptions({ axis: moneyAxis, intraday: false }) as any);
    const s = c.addSeries(BaselineSeries, {
      priceScaleId: "left", baseValue: { type: "price", price: start }, lineWidth: CHART.line,
      topLineColor: T.neutral, bottomLineColor: T.neutral, topFillColor1: wash(T.neutral), topFillColor2: wash(T.neutral),
      bottomFillColor1: wash(T.neutral), bottomFillColor2: wash(T.neutral),
      priceLineVisible: false, lastValueVisible: false, crosshairMarkerRadius: 3, crosshairMarkerBorderColor: T.surface,
      crosshairMarkerBackgroundColor: T.neutral,
      autoscaleInfoProvider: (orig: () => any) => {
        const r = orig();
        if (!r) return r;
        return { ...r, priceRange: { minValue: Math.min(r.priceRange.minValue, start), maxValue: Math.max(r.priceRange.maxValue, start) } };
      },
    });
    seriesRef.current = s;
    const seen = new Map<string, { time: Time; value: number }>();
    for (const [d, v] of points) if (ok(v)) seen.set(d.slice(0, 10), { time: d.slice(0, 10) as Time, value: v });
    s.setData([...seen.values()].sort((a, b) => ((a.time as string) < (b.time as string) ? -1 : 1)));
    s.createPriceLine({
      price: start, color: T.faint, lineWidth: 1, lineStyle: LineStyle.Solid, axisLabelVisible: true, axisLabelColor: T.ink2,
      axisLabelTextColor: T.paper2, title: "start",
    });
    c.timeScale().fitContent();
    const host = el.current;
    c.subscribeCrosshairMove((m: MouseEventParams) => {
      if (!m.time || !m.point || m.point.x < 0) { setTip(null); return; }
      const d = m.seriesData.get(s) as any;
      if (!d || !ok(d.value)) { setTip(null); return; }
      const n = noteRef.current(keyOf(m.time));
      setTip({
        ...placeTip(m.point.x, m.point.y, host.clientWidth, host.clientHeight, 230, 44 + (n ? 34 : 0)), title: timeLabel(m.time),
        rows: [{ color: T.neutral, name: "Account", value: moneyTrade(d.value) }], note: n,
      });
    });
    const unlink = joinLink(link, host, { chart: c, first: () => seriesRef.current });
    return () => {
      unlink();
      c.remove();
      seriesRef.current = null;
    };
  }, [points, start, link]);
  return (
    <div ref={boxRef} className="v12-chart" data-testid="bt-equity">
      <div ref={el} style={{ position: "relative", height }} onPointerLeave={() => setTip(null)}>
        <Tip tip={tip} />
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------ 4. a single trade */
function TradeSizeSection({ bt }: { bt: BV }) {
  const f = bt.figures ?? {};
  const parts: string[] = [];
  if (ok(f.median_pnl)) parts.push(`The middle trade (the median) ${made(f.median_pnl)}.`);
  if (ok(f.average_winner) && ok(f.average_loser)) {
    const lost = moneyTrade(Math.abs(f.average_loser));
    parts.push(`A winning trade made ${moneyTrade(f.average_winner)} on average, a losing one lost ${lost}.`);
  }
  if (ok(f.best_pnl) && ok(f.worst_pnl)) parts.push(`The best trade ${made(f.best_pnl)} and the worst ${made(f.worst_pnl)}.`);
  const h = bt.histogram;
  return (
    <Section q="What did a single trade make?" lede={parts.join(" ") || undefined} testid="bt-histogram">
      {h && h.counts?.length ? <Histogram edges={h.edges} counts={h.counts} kind="money" /> : <Empty>No trades to count.</Empty>}
    </Section>
  );
}

/* ------------------------------------------------------------------------------------------------ 5. months and years */
function CalendarSection({ bt }: { bt: BV }) {
  const years = bt.yearly ?? [];
  const months = bt.monthly ?? [];
  if (!months.length && !years.length) return null;
  const traded = months.filter((m) => m.trades > 0);
  const up = traded.filter((m) => m.pnl > 0).length;
  const lede = traded.length
    ? "Each square is one month: green made money, red lost it, and the stronger the shade the larger the amount. " +
      `${up} of ${plural(traded.length, "month")} with trades made money.`
    : undefined;
  return (
    <Section q="Which months and years made the result?" lede={lede} testid="bt-calendar">
      {months.length > 0 && <MonthGrid months={months} />}
      {years.length > 0 && (
        <div style={{ marginTop: 28, maxWidth: 620 }}>
          <Table maxHeight={null} rows={years} rowKey={(r) => r.year} testid="bt-years" columns={[
            { key: "year", label: "Year" },
            { key: "trades", label: "Trades", right: true, render: (r) => int(r.trades) },
            { key: "pnl", label: "Profit after costs", right: true,
              render: (r) => <span className={tone(r.pnl) ?? undefined}>{moneySigned(r.pnl)}</span> },
            { key: "win", label: "Made money", right: true, render: (r) => pct(r.win_rate_percent) },
          ]} />
        </div>
      )}
    </Section>
  );
}

/* ------------------------------------------------------------------------------------------------ 6. what to be careful about */
const showsExits = (bt: BV) => (bt.exit_kinds ?? []).some((k) => k.kind !== "on_time" && k.count > 0);

function CarefulSection({ bt }: { bt: BV }) {
  const all = bt.insight?.findings ?? [];
  if (!all.length) return null;
  // the costs finding says what "Where did the money go?" already says, and the exits finding what "How were the trades
  // closed?" says when that section is shown: a figure is not repeated on one page
  const last = all[all.length - 1]?.id === "not_an_edge" ? all[all.length - 1] : null;
  const list = all.filter((f) => f !== last && f.id !== "costs" && !(f.id === "exits" && showsExits(bt)));
  return (
    <Section q="What to be careful about" testid="bt-findings">
      <Prose>
        <ul className="v12-findings">
          {list.map((f) => (
            <li key={f.id} className={f.tone === "caution" ? "caution" : undefined} data-tone={f.tone}>
              <span className="t">{f.title}</span>
              <span className="x">{f.text}</span>
            </li>
          ))}
        </ul>
        {last && <p className="v12-closing">{last.text}</p>}
      </Prose>
    </Section>
  );
}

/* ------------------------------------------------------------------------------------------------ 7. how the trades were closed */
/** Trades of engine 7.1.0 that had no exit price are kept apart (`_unresolved`) and are in no figure; the record counts them. */
function unresolvedCount(bt: BV): number {
  if ((bt.exit_kinds ?? []).some((k) => k.kind === "unavailable")) return 0;
  const n = bt.figures?.exit_kinds?.unavailable;
  return ok(n) && n > 0 ? n : 0;
}

/** What a trade closed at the planned time used, said once on the page ("A trade closed ..." or "Every trade was closed ..."). */
function onTimeWords(recordedAges: boolean, every = false): string {
  const from = recordedAges
    ? "from a trade recorded in that minute"
    : "from the last trade recorded in the five minutes before that minute; the trade's exact age was not recorded";
  return every ? `Every trade was closed at the planned time, ${from}.` : `A trade closed at the planned time was filled ${from}.`;
}

function ExitsSection({ view, bt, onShow }: { view: ResultView; bt: BV; onShow: (kind: string) => void }) {
  const unresolved = unresolvedCount(bt);
  if (!showsExits(bt) && !unresolved) return null;
  const kinds = (bt.exit_kinds ?? []).filter((k) => k.count > 0);
  const total = kinds.reduce((a, k) => a + k.count, 0);
  const onTime = kinds.find((k) => k.kind === "on_time");
  const others = kinds.filter((k) => k.kind !== "on_time");
  return (
    <Section q="How were the trades closed?" testid="bt-exits"
      lede={`Of ${plural(total, "trade")}: ${and(kinds.map((k) => `${int(k.count)} ${k.label || EXIT_WORDS[k.kind] || k.kind}`))}.`}>
      <Prose>
        {others.length > 0 && (
          <p>
            {others.map((k, i) => (
              <span key={k.kind}>
                {i > 0 && <span className="mute"> · </span>}
                <button className="v12-action" onClick={() => onShow(k.kind)} data-testid={`exits-show-${k.kind}`}>
                  Show the {k.count === 1 ? "trade" : `${int(k.count)} trades`} closed {k.label || EXIT_WORDS[k.kind] || k.kind}
                </button>
              </span>
            ))}
          </p>
        )}
        {onTime && <p className="v12-empty">{onTimeWords(agesRecorded(view, undefined))}</p>}
        {unresolved > 0 && (
          <p className="v12-empty" data-testid="exits-unresolved">
            {unresolved === 1 ? "One more trade" : `${int(unresolved)} more trades`} had no exit price at all;{" "}
            {unresolved === 1 ? "it is" : "they are"} left
            out of every figure on this page.
          </p>
        )}
      </Prose>
    </Section>
  );
}

/* ------------------------------------------------------------------------------------------------ 8. what was skipped */
/** A record of engine 7.1.0 may say which recorded prices were missing and what early closes changed. Where the view model
    places them is read from the view's top level, its figures or its entries (none of the saved results has them yet). */
const extra = (bt: BV, key: string): Record<string, any> | null => {
  const b = bt as unknown as Record<string, any>;
  const x = b[key] ?? bt.figures?.[key] ?? bt.entries?.[key];
  return x && typeof x === "object" ? x : null;
};

function coverageWords(bt: BV): string | null {
  const c = extra(bt, "coverage");
  if (!c || !ok(c.pairs_missing) || c.pairs_missing <= 0) return null;
  const of = ok(c.pairs_needed) ? ` of the ${int(c.pairs_needed)}` : "";
  const who = ok(c.trades_affected) ? (c.trades_affected === 1 ? "One trade was" : `${int(c.trades_affected)} trades were`) : null;
  const hit = who ? ` ${who} affected.` : "";
  return `Recorded prices were missing for ${int(c.pairs_missing)}${of} contract-and-session pairs the test needed.${hit}`;
}

function earlyCloseWords(bt: BV): string | null {
  const e = extra(bt, "early_closes");
  if (!e || !ok(e.sessions_in_period) || e.sessions_in_period <= 0) return null;
  const bits: string[] = [];
  if (ok(e.entries_not_taken) && e.entries_not_taken > 0) bits.push(`${plural(e.entries_not_taken, "entry", "entries")} not taken`);
  if (ok(e.exits_moved_to_close) && e.exits_moved_to_close > 0) {
    bits.push(`${plural(e.exits_moved_to_close, "exit")} moved to the early close`);
  }
  const s = e.sessions_in_period === 1
    ? "One session in the period closed early"
    : `${int(e.sessions_in_period)} sessions in the period closed early`;
  const none = ok(e.entries_not_taken) && ok(e.exits_moved_to_close) ? ", and no entry or exit was changed by it" : "";
  return `${s}${bits.length ? `: ${and(bits)}` : none}.`;
}

function SkippedSection({ bt }: { bt: BV }) {
  const e = bt.entries ?? {};
  const skipped: { reason: string; count: number; examples?: string[] }[] = Array.isArray(e.skipped) ? e.skipped : [];
  const met = ok(e.moments) ? e.moments : ok(e.sessions_meeting_conditions) ? e.sessions_meeting_conditions : null;
  const n = skipped.reduce((a, s) => a + (ok(s.count) ? s.count : 0), 0);
  const lede = met !== null && ok(e.trades)
    ? `${int(met)} session${met === 1 ? "" : "s"} met the conditions and ${plural(e.trades, "trade")} came of them` +
      `${n ? `; ${int(n)} had no trade` : ""}.`
    : undefined;
  const more = [coverageWords(bt), earlyCloseWords(bt)].filter((s): s is string => !!s);
  return (
    <Section q="What was skipped?" lede={lede} testid="bt-skipped">
      <Prose>
        {more.map((s, i) => <p key={i} className="v12-empty" data-testid="bt-skipped-more">{s}</p>)}
        {skipped.length === 0 ? (
          <p className="v12-empty">Nothing was skipped: every session that met the conditions has its trade.</p>
        ) : (
          <ul className="v12-plainlist">
            {skipped.map((s, i) => {
              const ex = (s.examples ?? []).slice(0, 3).map(fmtDate);
              return (
                <li key={i}>
                  {cap(`${plural(s.count, "session")} ${s.count === 1 ? "was" : "were"} skipped because ${s.reason}.`)}
                  {ex.length > 0 && (
                    <span className="ex">
                      {" "}{s.count === ex.length ? (ex.length === 1 ? "It was" : "They were") : "For example"} {and(ex)}.
                    </span>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </Prose>
    </Section>
  );
}

/* ------------------------------------------------------------------------------------------------ 9. every trade */
type Outcome = "all" | "win" | "loss";
type SortKey = "date" | "pnl";
const ROW_H = 38;
const COLS = "100px minmax(96px, 1.2fr) 50px 50px 76px 76px 96px minmax(170px, 1.5fr)";
// below this width the two price columns are left out (the inspector gives both prices) so that how each trade was
// closed stays in view without scrolling sideways
const NARROW = 860;
/** The width of a box, read at once when it mounts and then on every resize (0 until it is known). */
function useBoxWidth(): [RefObject<HTMLDivElement | null>, number] {
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    setW(el.clientWidth);
    const ro = new ResizeObserver((e) => setW(Math.floor(e[0].contentRect.width)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}
const COLS_NARROW = "96px minmax(84px, 1fr) 46px 46px 92px minmax(170px, 1.6fr)";

function TradesSection({ view, bt, query, exitFilter, setExitFilter }: {
  view: ResultView; bt: BV; query: ReturnType<typeof useTrades>; exitFilter: string | null; setExitFilter: (k: string | null) => void;
}) {
  const all = (query.data?.rows ?? []) as Row[];
  const [outcome, setOutcome] = useState<Outcome>("all");
  const [position, setPosition] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<{ key: SortKey; desc: boolean }>({ key: "date", desc: false });
  const [open, setOpen] = useState<number | null>(null);

  const positions = useMemo(() => {
    const fromView = (bt.positions ?? []).map((p) => p.label).filter(Boolean);
    return fromView.length ? fromView : [...new Set(all.map((r) => r.position))];
  }, [bt.positions, all]);
  // the kinds of exit that occur, in the order of the view's own count (on time first)
  const kinds = useMemo(() => {
    const seen = new Set(all.map((r) => String(r.exit_kind)));
    const order = (bt.exit_kinds ?? []).map((k) => String(k.kind)).filter((k) => seen.has(k));
    return [...order, ...[...seen].filter((k) => !order.includes(k))];
  }, [all, bt.exit_kinds]);
  const recordedAges = agesRecorded(view, all);
  const allOnTime = all.length > 0 && kinds.length === 1 && kinds[0] === "on_time";

  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase();
    let out = all.filter((r) =>
      (outcome === "all" || (outcome === "win" ? r.pnl > 0 : r.pnl < 0)) &&
      (!position || r.position === position) &&
      (!exitFilter || r.exit_kind === exitFilter) &&
      (!needle || r.date.includes(needle) || fmtDate(r.date).toLowerCase().includes(needle)));
    const dir = sort.desc ? -1 : 1;
    out = [...out].sort((a, b) => {
      if (sort.key === "pnl") return dir * ((a.pnl ?? 0) - (b.pnl ?? 0)) || a.n - b.n;
      return dir * (a.date < b.date ? -1 : a.date > b.date ? 1 : a.n - b.n);
    });
    return out;
  }, [all, outcome, position, exitFilter, q, sort]);

  const scroller = useRef<HTMLDivElement>(null);
  const [boxRef, boxWidth] = useBoxWidth();
  const narrow = boxWidth > 0 && boxWidth < NARROW;
  const cols = narrow ? COLS_NARROW : COLS;
  const virt = useVirtualizer({ count: shown.length, getScrollElement: () => scroller.current, estimateSize: () => ROW_H, overscan: 14 });

  const idx = open === null ? -1 : shown.findIndex((r) => r.n === open);
  const go = useCallback((i: number) => {
    const r = shown[i];
    if (!r) return;
    setOpen(r.n);
    virt.scrollToIndex(i, { align: "auto" });
  }, [shown, virt]);

  const sortBy = (key: SortKey) => setSort((s) => (s.key === key ? { key, desc: !s.desc } : { key, desc: key === "pnl" }));
  const arrow = (key: SortKey) => (sort.key === key ? (sort.desc ? " ↓" : " ↑") : "");
  type Aria = "descending" | "ascending" | "none";
  const ariaSort = (key: SortKey): Aria => (sort.key === key ? (sort.desc ? "descending" : "ascending") : "none");
  const total = query.data?.total ?? all.length;
  // said once here when "How were the trades closed?" is not on the page (every trade closed at the planned time)
  const exitNote = allOnTime && !showsExits(bt)
    ? ` ${onTimeWords(recordedAges, true)}`
    : "";

  return (
    <Section q="Every trade" testid="bt-trades"
      lede={`Times are New York time.${exitNote} Click a trade to see why it was opened, the prices around it and how it was closed; ` +
        "click Date or After costs to sort."}>
      <div ref={boxRef}>
      {query.isError && <Problem error={query.error} what="Open the result again to retry." />}
      <Loading loading={query.isLoading || query.isFetching} text="Loading the trades…">
        {query.data && (
          <>
            <div className="v12-trade-filters">
              <div className="v12-toggles" role="group" aria-label="Which trades">
                {([["all", "All"], ["win", "Made money"], ["loss", "Lost money"]] as [Outcome, string][]).map(([k, label]) => (
                  <button key={k} aria-pressed={outcome === k} onClick={() => setOutcome(k)} data-testid={`trades-${k}`}>{label}</button>
                ))}
              </div>
              {positions.length > 1 && (
                <div className="v12-toggles" role="group" aria-label="Which position">
                  <button aria-pressed={position === null} onClick={() => setPosition(null)}>Every position</button>
                  {positions.map((p) => <button key={p} aria-pressed={position === p} onClick={() => setPosition(p)}>{p}</button>)}
                </div>
              )}
              {kinds.length > 1 && (
                <div className="v12-toggles" role="group" aria-label="How the trade was closed" data-testid="trades-exit-filter">
                  <button aria-pressed={exitFilter === null} onClick={() => setExitFilter(null)} data-testid="trades-exit-all">
                    Every exit
                  </button>
                  {kinds.map((k) => (
                    <button key={k} aria-pressed={exitFilter === k} onClick={() => setExitFilter(k)} data-testid={`trades-exit-${k}`}>
                      {EXIT_FILTER_WORDS[k] ?? cap(EXIT_WORDS[k] ?? k)}
                    </button>
                  ))}
                </div>
              )}
              <div className="v12-trade-search">
                <input className="v12-search" type="search" value={q} onChange={(e) => setQ(e.target.value)}
                  placeholder="Find a date, e.g. 2024-02 or 19 Jan" aria-label="Find a date" data-testid="trades-search" />
                <span className="count tab" data-testid="trades-count">
                  {shown.length === total ? `${plural(total, "trade")}` : `${int(shown.length)} of ${plural(total, "trade")}`}
                </span>
              </div>
            </div>
            {shown.length === 0 ? (
              <Empty>No trade matches these choices. Choose All, Every exit, or clear the date.</Empty>
            ) : (
              <div className="v12-vtable" ref={scroller} role="table" aria-label="Every trade" aria-rowcount={shown.length + 1}
                data-testid="trades-table">
                <div className="in" style={narrow ? { minWidth: 0 } : undefined}>
                  <div className="head" role="row" style={{ gridTemplateColumns: cols }}>
                    <button role="columnheader" aria-sort={ariaSort("date")} onClick={() => sortBy("date")}>Date{arrow("date")}</button>
                    <span role="columnheader">Traded</span>
                    <span role="columnheader" className="r">In</span>
                    <span role="columnheader" className="r">Out</span>
                    {!narrow && <span role="columnheader" className="r">Price in</span>}
                    {!narrow && <span role="columnheader" className="r">Price out</span>}
                    <button role="columnheader" aria-sort={ariaSort("pnl")} className="r" onClick={() => sortBy("pnl")}>
                      After costs{arrow("pnl")}
                    </button>
                    <span role="columnheader">How it was closed</span>
                  </div>
                  <div className="body" style={{ height: virt.getTotalSize() }}>
                    {virt.getVirtualItems().map((it) => {
                      const r = shown[it.index];
                      const traded = tradedWords(r);
                      const exit = rowExitWords(r);
                      const onTime = r.exit_kind === "on_time";
                      return (
                        <div key={r.n} role="row" tabIndex={0} aria-rowindex={it.index + 2} className={`vrow${r.n === open ? " on" : ""}`}
                          style={{ gridTemplateColumns: cols, height: ROW_H, transform: `translateY(${it.start}px)` }}
                          onClick={() => setOpen(r.n)}
                          onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setOpen(r.n); } }}
                          data-testid="trade-row" data-exit={r.exit_kind}>
                          <span role="cell">{fmtDate(r.date)}</span>
                          <span role="cell" className="w" title={positions.length > 1 ? `${traded} (${r.position})` : traded}>
                            {traded}
                          </span>
                          <span role="cell" className="r">{r.entry_time}</span>
                          <span role="cell" className="r">{r.exit_time}</span>
                          {!narrow && <span role="cell" className="r">{optPrice(r.entry_price)}</span>}
                          {!narrow && <span role="cell" className="r">{optPrice(r.exit_price)}</span>}
                          <span role="cell" className={`r ${tone(r.pnl) ?? ""}`}>{moneySigned(r.pnl, true)}</span>
                          <span role="cell" className={onTime ? "k" : "k late"} title={exit}
                            style={onTime ? { color: "var(--mute)" } : { color: "var(--paper)", fontWeight: 500 }}>{exit}</span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              </div>
            )}
          </>
        )}
      </Loading>
      </div>
      {open !== null && (
        <TradeSheet resultId={view.id} n={open} onClose={() => setOpen(null)}
          onPrev={idx > 0 ? () => go(idx - 1) : undefined}
          onNext={idx >= 0 && idx < shown.length - 1 ? () => go(idx + 1) : undefined} />
      )}
    </Section>
  );
}

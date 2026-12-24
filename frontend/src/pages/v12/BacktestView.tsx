/* Parts of an options backtest that are opened in place on its page (src/app/result/BacktestBody.tsx): where the money went, months and years,
   what to be careful about (the stored findings), how the trades were closed, what was skipped; and the curve of an account. Every figure comes
   from the server; nothing here calculates a result. */
import { BaselineSeries, createChart, LineStyle, type IChartApi, type ISeriesApi, type MouseEventParams, type Time } from "lightweight-charts";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useWidth } from "@/pages/v8/chartkit";
import { type BacktestView as BV, type BacktestViewWithReasons, type ExitReasonCount, type ResultView, type TradeRow } from "./api";
import { MonthGrid } from "./charts/MonthGrid";
import { baseOptions, daysSpanned, joinLink, keyOf, placeTip, readByKeys, Tip, tickMarkWithin, timeLabel, tipWords, xLabel, type TimeLink, type TipState } from "./charts/TimeSeries";
import { date as fmtDate, int, listed, money, moneyAxis, moneyAxisFor, moneySigned, moneyTrade, pct, plural } from "./format";
import { CHART, T, toneColor, wash } from "./theme";
import { REASON_WORDS, closedHow, exitKindWords, type Row } from "@/app/result/trade";
import { Prose, Section, staleOf, Table } from "./ui";
import "./backtest.css";

const ok = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);
const tone = (x: number | null | undefined) => (!ok(x) || x === 0 ? null : x > 0 ? "gain" : "loss") as "gain" | "loss" | null;
const cap = (s: string) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
/** "a, b and c" */
const MON: Record<string, string> = { Jan: "01", Feb: "02", Mar: "03", Apr: "04", May: "05", Jun: "06", Jul: "07", Aug: "08", Sep: "09", Oct: "10", Nov: "11", Dec: "12" };
/** The New York date a trade was closed ("YYYY-MM-DD"). The server writes an exit on the entry session as "HH:MM" and one
    on a later session as "D Mon YYYY HH:MM"; an exit_date field, when a server sends one, is used as it is. */
export function exitDay(r: TradeRow): string {
  const given = (r as TradeRow & { exit_date?: string | null }).exit_date;
  if (given) return given.slice(0, 10);
  const m = /^(\d{1,2}) ([A-Z][a-z]{2}) (\d{4})/.exec(r.exit_time ?? "");
  return m && MON[m[2]] ? `${m[3]}-${MON[m[2]]}-${m[1].padStart(2, "0")}` : r.date.slice(0, 10);
}

// what the record's row price is (library trade_row: one unit of the whole position, per share, after slippage, signed)

/** True when the record says how old each exit price was (engine 7.1.0 or later records the age of every leg's price). */
export function agesRecorded(view: ResultView, rows: Row[] | undefined): boolean {
  const m = /^(\d+)\.(\d+)/.exec(view.engine_version ?? "");
  if (m && (Number(m[1]) > 7 || (Number(m[1]) === 7 && Number(m[2]) >= 1))) return true;
  return (rows ?? []).some((r) => ok(r.exit_price_age_seconds));
}

/* ------------------------------------------------------------------------------------------------ 1. figures row */
/** On what the drawdown was measured (round r2 A6: a reader compared it with an intraday rule that failed on day one). The
    engine's daily account (portfolio.equity at each session's close: cash plus any position still open at its mid price) is
    what plan/backtest._drawdown walks, so the fall during a day is not in it. The peak, trough and recovery dates are the
    server's (`drawdown_dates`, worked out from the stored daily account when the record is read); the page finds none itself.
    A peak date of null is the starting balance, before the first day. */
export function drawdownBasis(dd: BV["drawdown_dates"]): string {
  const basis = "Measured on the account at each day's close, a position still open at its mid price: falls during a day are not in it.";
  if (!dd || typeof dd.trough_date !== "string") return basis;
  const from = typeof dd.peak_date === "string" ? `From the peak on ${fmtDate(dd.peak_date)}` : "From the starting balance";
  const back = typeof dd.recovered_date === "string" ? `, back to the peak on ${fmtDate(dd.recovered_date)}` : ", not back to the peak by the end";
  return `${from} to the low on ${fmtDate(dd.trough_date)}${back}. ${basis}`;
}

/* ------------------------------------------------------------------------------------------------ 2. where the money went */
export const moneyShown = (bt: BV) => !!bt.costs && [bt.costs.before_costs, bt.costs.slippage, bt.costs.commissions, bt.costs.net].every(ok);

export function MoneySection({ bt }: { bt: BV }) {
  const c = bt.costs;
  if (!c || !moneyShown(bt)) return null;
  const costs = c.slippage + c.commissions;
  // the break-even costs (insight's break_even finding): how much in costs the same trades could have paid
  const be = bt.insight?.findings?.find((f) => f.id === "break_even")?.text ?? "";
  if (c.slippage === 0 && c.commissions === 0) {
    // nothing to draw: a waterfall of two empty steps says less than one sentence
    return (
      <Section q="Where did the money go?" testid="bt-costs"
        lede={"No commissions or slippage were charged in this backtest, so its profit before costs and after costs is the same."
          + (be ? ` ${be.replace(/^This run assumed no costs at all\. /, "")}` : "")}>
        <CostBasis bt={bt} />
      </Section>
    );
  }
  // final walk (results-shell D10): to the cent, as the headline and the trade table's totals row give the same figures; a total
  // over $10,000 written in whole dollars ("$11,014") read as another figure than the headline's "-$11,013.72"
  const m = moneyTrade;
  let sentence: string;
  if (c.profitable_before_costs && !c.profitable_after_costs) {
    sentence = `Before costs the trades made ${m(c.before_costs)}. Slippage took ${m(c.slippage)} and commissions ` +
      `${m(c.commissions)}, so after costs the result was a loss of ${m(-c.net)}: positive before costs, negative after.`;
  } else if (c.before_costs < 0) {
    sentence = `The trades lost ${m(-c.before_costs)} before any costs; slippage (${m(c.slippage)}) and commissions ` +
      `(${m(c.commissions)}) made the loss ${m(-c.net)}.`;
  } else {
    sentence = `Before costs the trades made ${m(c.before_costs)}. Slippage took ${m(c.slippage)} and commissions ` +
      `${m(c.commissions)}, ${m(costs)} in all, leaving ${m(c.net)} after costs.`;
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
    <Section q="Where did the money go?" lede={be ? `${sentence} ${be}` : sentence} testid="bt-costs">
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
              <span className={`val tab ${tone(s.value) ?? ""}`} role="cell">{moneySigned(s.value, true)}</span>
            </div>
          );
        })}
      </div>
      <CostBasis bt={bt} />
    </Section>
  );
}

/** Under the costs (engine 7.2.3, w6-FIELDS): the server's sentence on what prices targets and stops were checked on, and the
    average slippage charged per option share on the fills, as the server gives it. Nothing for an older record. */
function CostBasis({ bt }: { bt: BV }) {
  const words = bt.trigger_basis_words?.trim();
  const sl = bt.slippage_per_share;
  const slip = sl && ok(sl.dollars) && sl.dollars > 0
    ? `Slippage charged on the fills averaged ${optCents(sl.dollars)} a share` +
      `${ok(sl.cents) ? ` (${sl.cents.toLocaleString("en-US", { maximumFractionDigits: 2 })} cents)` : ""}` +
      `${ok(sl.dollars_a_contract) ? `, ${money(sl.dollars_a_contract)} a contract` : ""}.`
    : null;
  if (!words && !slip) return null;
  return (
    <div className="v12-under" data-testid="bt-cost-basis" style={{ marginTop: 12 }}>
      {words && <p data-testid="bt-trigger-basis">{words}</p>}
      {slip && <p data-testid="bt-slippage-per-share">{slip}</p>}
    </div>
  );
}
/** A small dollar amount with enough decimals to be read: $0.0047, $0.01, $0.125. */
const optCents = (x: number) => `$${x.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: x < 0.1 ? 4 : 3 })}`;

/* ------------------------------------------------------------------------------------------------ 3. the account over time */
export function dayNote(list: TradeRow[] | undefined): ReactNode | null {
  if (!list || !list.length) return null;
  if (list.length === 1) return `Closed trade ${list[0].n} (${list[0].what}): ${moneySigned(list[0].pnl, true)}`;
  const sum = list.reduce((a, r) => a + (ok(r.pnl) ? r.pnl : 0), 0);
  return `Closed ${list.length} trades: ${moneySigned(sum, true)}`;
}

/** The account value as a line with a 10% wash to the starting value, and the starting value as a faint line. It shares
    its time range and crosshair with the Drawdown pane under it through `link`. */
export function EquityChart({ points, start, link, note, height: fixed, onPick }: {
  points: [string, number][]; start: number; link: TimeLink; note: (day: string) => ReactNode | null; height?: number; onPick?: (day: string) => void;
}) {
  const [boxRef, width] = useWidth<HTMLDivElement>();
  const el = useRef<HTMLDivElement>(null);
  const seriesRef = useRef<ISeriesApi<any> | null>(null);
  const noteRef = useRef(note);
  noteRef.current = note;
  const [tip, setTip] = useState<TipState | null>(null);
  const [said, setSaid] = useState("");           // the day reached with the keyboard, for a screen reader
  const height = fixed ?? (width < 600 ? 220 : 280);
  const pickRef = useRef(onPick);
  pickRef.current = onPick;
  useEffect(() => {
    if (!el.current) return;
    // the axis's ticks must be told apart: a $9 move on a $100,000 account read "$100K, $100K, $100K" (round r1)
    const vals = [start, ...points.map(([, v]) => v)].filter(ok);
    const axis = vals.length ? moneyAxisFor(Math.min(...vals), Math.max(...vals)) : moneyAxis;
    const c: IChartApi = createChart(el.current, baseOptions({ axis, intraday: false }) as any);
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
    const data = [...seen.values()].sort((a, b) => ((a.time as string) < (b.time as string) ? -1 : 1));
    s.setData(data);
    // over about four months the axis names months and years only: a day label between them was a stray ("Aug 2024, 16 Oct,
    // 2025", round r1 #324, #328); the drawdown chart under it (TimeSeries) follows the same rule
    const span = data.length > 1 ? daysSpanned(data[0].time, data[data.length - 1].time) : 0;
    c.applyOptions({ timeScale: { tickMarkFormatter: tickMarkWithin(() => span) } });
    s.createPriceLine({
      price: start, color: T.faint, lineWidth: 1, lineStyle: LineStyle.Solid, axisLabelVisible: true, axisLabelColor: T.ink2,
      axisLabelTextColor: T.paper2, title: "",
    });
    c.timeScale().fitContent();
    const host = el.current;
    const tell = (time: Time, px: number, py: number): TipState | null => {
      const d = seen.get(keyOf(time));
      if (!d) { setTip(null); return null; }
      const n = noteRef.current(keyOf(time));
      const got = {
        ...placeTip(px + c.priceScale("left").width(), py, host.clientWidth, host.clientHeight, 230, 44 + (n ? 34 : 0)), title: timeLabel(time),
        rows: [{ color: T.neutral, name: "Account", value: moneyTrade(d.value) }], note: n,
      };
      setTip(got);
      return got;
    };
    c.subscribeCrosshairMove((m: MouseEventParams) => { if (!m.time || !m.point || m.point.x < 0) setTip(null); else tell(m.time, m.point.x, m.point.y); });
    const unkey = readByKeys(host, c, {
      times: () => data.map((d) => d.time), hide: () => setTip(null), pick: (t) => pickRef.current?.(keyOf(t)),
      show: (t) => {
        const v = seen.get(keyOf(t))!.value, px = c.timeScale().timeToCoordinate(t);
        if (px === null) { setTip(null); return; }
        c.setCrosshairPosition(v, t, s);
        const got = tell(t, px, s.priceToCoordinate(v) ?? 0);
        if (got) setSaid(tipWords(got));
      },
    });
    c.subscribeClick((m: MouseEventParams) => { if (m.time) pickRef.current?.(keyOf(m.time)); });
    const unlink = joinLink(link, host, { chart: c, first: () => seriesRef.current });
    return () => {
      unlink();
      unkey();
      c.remove();
      seriesRef.current = null;
    };
  }, [points, start, link]);
  return (
    <div ref={boxRef} className="v12-chart" data-testid="bt-equity">
      <div ref={el} style={{ position: "relative", height }} onPointerLeave={() => setTip(null)} tabIndex={0} role="img"
        aria-label={`The account day by day${points.length ? `, from ${xLabel(points[0][0])} to ${xLabel(points[points.length - 1][0])}` : ""}. The arrow keys go from day to day${onPick ? ", Return opens a trade closed on it" : ""}.`}>
        <Tip tip={tip} />
      </div>
      <span className="sr-only" aria-live="polite">{said}</span>
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------ 4. a single trade */
/* ------------------------------------------------------------------------------------------------ 5. months and years */
export function CalendarSection({ bt }: { bt: BV }) {
  const years = bt.yearly ?? [];
  const months = bt.monthly ?? [];
  if (!months.length && !years.length) return null;
  const traded = months.filter((m) => m.trades > 0);
  const up = traded.filter((m) => m.pnl > 0).length;
  const lede = traded.length
    ? "Each square is one month: green made money, red lost it, and the stronger the shade the larger the amount. A trade counts in the month it was closed. " +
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
/** The server's count of trades per rule that closed them (profit target, stop, planned exit time ...), in its own order;
    empty from a server that does not send it. The page never counts the rows itself: the table may be filtered or partial. */
export const exitReasons = (bt: BV): ExitReasonCount[] =>
  ((bt as BacktestViewWithReasons).exit_reasons ?? []).filter((r) => !!r && !!r.reason && ok(r.count) && r.count > 0);
/** A rule's words: the server's label, else the page's words for the engine's reason. */
export const reasonWords = (r: ExitReasonCount) => r.label || REASON_WORDS[r.reason] || r.reason.replace(/_/g, " ");

/** The findings that part shows, and the sentence it closes with. */
export function carefulOf(bt: BV) {
  const all = bt.insight?.findings ?? [];
  // the costs finding says what "Where did the money go?" already says, and the exits finding what "How were the trades
  // closed?" says when that section is shown: a figure is not repeated on one page
  const last = all[all.length - 1]?.id === "not_an_edge" ? all[all.length - 1] : null;
  // the trigger-basis finding is the same sentence the costs section prints from `trigger_basis_words`: said once
  const list = all.filter((f) => f !== last && f.id !== "costs" && !(f.id === "break_even" && moneyShown(bt))
    && !(f.id === "exits" && showsExits(bt)) && !(f.id === "trigger_basis" && moneyShown(bt) && !!bt.trigger_basis_words?.trim()));
  return { list, last };
}

export function CarefulSection({ bt }: { bt: BV }) {
  const { list, last } = carefulOf(bt);
  if (!list.length && !last) return null;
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
  // "on time" is when, not why: a stop or a target filled at the minute it fired is on time too
  return every ? `Every trade was closed on time (at the minute its exit rule chose), ${from}.`
    : `A trade closed on time (at the minute its exit rule chose, whichever rule that was) was filled ${from}.`;
}

/** final walk (stored D): a record made before engine 7.1.0 does not hold how each trade was closed (plan/affected.py
    "v12-exit-kinds"): the server's reason says so, or the engine that made it is older than 7.1.0. Its rows then carry the kind
    "on time" only because nothing else was recorded, so the page does not say "on time" of them. */
const EXITS_NOT_RECORDED = "Its trades do not record how each one was closed";
export function exitsRecorded(view: ResultView, rows: Row[] | undefined): boolean {
  if (staleOf(view.stale)?.reasons.some((r) => r.startsWith(EXITS_NOT_RECORDED))) return false;
  return agesRecorded(view, rows);
}
export const EXIT_NOT_RECORDED_NOTE = "Each trade's planned closing time is shown; how each exit was carried out (on time, from an earlier " +
  "trade, at settlement) was not recorded by the engine that made this result.";
/** A row of such a record: the rule that closed it (its planned closing time) and that how it was carried out is not known. */
export function rowExitNotRecorded(r: Row): string {
  // the server's own words name the rule ("Planned closing time, on time"): its rule is kept, its "on time" is not
  const own = /^(.+?),\s*on time\.?$/i.exec(((r as Row & { exit_words?: string }).exit_words ?? "").trim())?.[1];
  const rule = own || (r.exit_reason ? REASON_WORDS[r.exit_reason] || r.exit_reason.replace(/_/g, " ") : "planned closing time");
  return `${rule.charAt(0).toUpperCase()}${rule.slice(1)}; how it was carried out was not recorded`;
}

export function ExitsSection({ view, bt, onShow, onShowReason }: {
  view: ResultView; bt: BV; onShow: (kind: string) => void; onShowReason: (reason: string) => void;
}) {
  const unresolved = unresolvedCount(bt);
  const reasons = exitReasons(bt);
  // one rule for every trade says nothing a reader needs here; two or more (373 by the target, 314 by the stop) do
  const byRule = reasons.length > 1, everyOnTime = !showsExits(bt) && !unresolved;
  const kinds = (bt.exit_kinds ?? []).filter((k) => k.count > 0);
  const total = kinds.reduce((a, k) => a + k.count, 0);
  const onTime = kinds.find((k) => k.kind === "on_time");
  const others = kinds.filter((k) => k.kind !== "on_time");
  return (
    <Section q="How were the trades closed?" testid="bt-exits"
      // an older record's "on time" is what was left when nothing else was recorded: said as its planned closing time (final walk, stored D)
      lede={showsExits(bt) || unresolved ? `Of ${plural(total, "trade")}: ${listed(kinds.map((k) => `${int(k.count)} ${k.kind === "on_time" && !exitsRecorded(view, undefined)
        ? "at the planned closing time of their rule" : exitKindWords(k.kind, k.label)}`))}.` : undefined}>
      <Prose>
        {byRule && (
          <p data-testid="exits-reasons">
            By the rule that closed them:{" "}
            {reasons.map((r, i) => (
              <span key={r.reason}>
                {i > 0 && <span className="mute"> · </span>}
                <button className="v12-action" onClick={() => onShowReason(r.reason)} data-testid={`exits-reason-${r.reason}`}
                  title={`Show only the trades closed by the ${reasonWords(r)}`}>
                  {int(r.count)} {reasonWords(r)}
                </button>
              </span>
            ))}
          </p>
        )}
        {others.length > 0 && (
          <p>
            {others.map((k, i) => (
              <span key={k.kind}>
                {i > 0 && <span className="mute"> · </span>}
                <button className="v12-action" onClick={() => onShow(k.kind)} data-testid={`exits-show-${k.kind}`}>
                  Show the {k.count === 1 ? "trade" : `${int(k.count)} trades`} {closedHow(k.kind, k.label)}
                </button>
              </span>
            ))}
          </p>
        )}
        {onTime && <p className="v12-empty" data-testid="exits-on-time">{exitsRecorded(view, undefined) ? onTimeWords(agesRecorded(view, undefined), everyOnTime) : EXIT_NOT_RECORDED_NOTE}</p>}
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
  return `${s}${bits.length ? `: ${listed(bits)}` : none}.`;
}

export function SkippedSection({ bt }: { bt: BV }) {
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
        {(bt.unresolved?.length ?? 0) > 0 && <p className="v12-empty">{plural(bt.unresolved!.length, "position")} {bt.unresolved!.length === 1 ? "was" : "were"} opened and could not be closed at any recorded price: {bt.unresolved!.length === 1 ? "it is" : "they are"} in none of the figures.</p>}
        {skipped.length === 0 ? (bt.unresolved?.length ?? 0) > 0 ? null : (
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
                      {" "}{s.count === ex.length ? (ex.length === 1 ? "It was" : "They were") : "For example"} {listed(ex)}.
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

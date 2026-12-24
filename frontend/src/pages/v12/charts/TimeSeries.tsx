/* TimeSeries: one or several lines over dates (or over minutes), drawn with lightweight-charts.

   Props
     series      [{id, name, color?, points: [[x, value | null], ...]}]   x is a date "YYYY-MM-DD" or unix seconds (then the
                 axis is New York time). color defaults to the series colour of the item's position in this array: when
                 the same things appear on several charts, pass color = seriesColor(<the thing's own index>) so that a
                 thing keeps its colour. null values leave a gap. At most eight series (more: the chart says so and draws
                 nothing; let the reader choose up to eight).
     kind        "money" | "percent" | "price" | "number" (default "number"): how values and axis ticks are written
     format      value formatter for the tooltip and the table (overrides kind); axisFormat the same for axis ticks
     wash        a 10% wash of the line's colour under the line (to the bottom of the chart, or to `washTo` when given)
     washTo      the value the wash is drawn to (e.g. 0 for a fall from the peak)
     includeZero the value axis always includes 0;   zeroLine  a hairline at 0
     note        (x) => text | null: an extra line in the tooltip for that date (e.g. "Trade 41: -$80.77")
     height      px of the whole chart including its time axis (default 280, 220 below 600px wide)
     link        a TimeLink from useTimeLink(): charts given the same link share their visible time range and crosshair
                 (an equity curve above, its Drawdown below). Linked charts should have the same `reserveRight`.
     table       false to leave out the "Show as table" twin (default true); tableLabel: the heading of the x column
     xLabel      the heading of the date column in the table (default "Date")
     toScale     daily x only: give every weekday from the first date to the last a place on the axis. lightweight-charts
                 spaces points by their index, so a series with few, irregular dates (the sessions several backtests
                 all traded) was drawn as if evenly spaced in time; with toScale a month is a month wide, whatever the
                 number of points in it. The lines still join a series' own points; nothing is invented between them.
     testid      data-testid of the outer element

   Rules it keeps (DESIGN.md): colours only from theme.ts; one value axis (on the left); a legend when two or more series,
   and a name at the end of each line when four or fewer; crosshair and tooltip; lines 2px; solid hairline grid; the
   container's height includes the axis band, so nothing is clipped. The mouse wheel scrolls the page, never the chart;
   drag to pan, drag the time axis to zoom, double-click it to reset. */
import {
  AreaSeries, BaselineSeries, ColorType, createChart, CrosshairMode, LineSeries, LineStyle, MismatchDirection, TickMarkType,
  type IChartApi, type ISeriesApi, type MouseEventParams, type Time,
} from "lightweight-charts";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { etChartTime } from "@/components/charts/LWChart";
import { useWidth } from "@/pages/v8/chartkit";
import { date as fmtDate, dateNY, MONTH_NAMES, money, moneyAxis, num, pct, pctAxis, price, timeNY } from "../format";
import { CHART, MAX_SERIES, SERIES, T, wash as washOf } from "../theme";
import { Problem, Table, TableToggle, type Column } from "../ui";

export type X = string | number;
export type TSPoint = [X, number | null];
export interface TSSeries { id: string; name: string; color?: string; points: TSPoint[] }
export type ValueKind = "money" | "percent" | "price" | "number";

/* ------------------------------------------------------------------------------------------------ shared pieces */

export const formatters = (kind: ValueKind): { value: (v: number) => string; axis: (v: number) => string } => {
  switch (kind) {
    case "money": return { value: money, axis: moneyAxis };
    case "percent": return { value: (v) => pct(v), axis: pctAxis };
    case "price": return { value: price, axis: (v) => price(v) };
    default: return { value: (v) => num(v, 2), axis: (v) => num(v, 2) };
  }
};

const pad = (n: number) => String(n).padStart(2, "0");
/** Year, month, day (and hour, minute for intraday) of a chart time. Unix times were shifted to read as New York time. */
export function partsOf(t: Time): { y: number; m: number; d: number; hh: number; mm: number; intraday: boolean } {
  if (typeof t === "number") {
    const d = new Date(t * 1000);
    return { y: d.getUTCFullYear(), m: d.getUTCMonth() + 1, d: d.getUTCDate(), hh: d.getUTCHours(), mm: d.getUTCMinutes(), intraday: true };
  }
  if (typeof t === "string") {
    const [y, m, d] = t.slice(0, 10).split("-").map(Number);
    return { y, m, d, hh: 0, mm: 0, intraday: false };
  }
  return { y: t.year, m: t.month, d: t.day, hh: 0, mm: 0, intraday: false };
}
export const keyOf = (t: Time) => (typeof t === "number" ? String(t) : typeof t === "string" ? t.slice(0, 10) : `${t.year}-${pad(t.month)}-${pad(t.day)}`);
export const toTime = (x: X): Time => (typeof x === "number" ? etChartTime(x) : (x.slice(0, 10) as Time));

/** Axis ticks: years as "2025", months as "Mar 2025", days as "4 Mar", minutes as "09:35". */
export const tickMark = (t: Time, type: TickMarkType): string => {
  const p = partsOf(t);
  if (type === TickMarkType.Year) return String(p.y);
  if (type === TickMarkType.Month) return `${MONTH_NAMES[p.m - 1]} ${p.y}`;
  if (type === TickMarkType.DayOfMonth) return `${p.d} ${MONTH_NAMES[p.m - 1]}`;
  return `${pad(p.hh)}:${pad(p.mm)}`;
};
/** The days between two chart times (calendar days; for a daily series). */
const dayNo = (t: Time) => { const p = partsOf(t); return Date.UTC(p.y, p.m - 1, p.d) / 86_400_000; };
/** Ticks for a view spanning `span()` calendar days: over about four months a day label ("16 Oct") between month labels is a
    stray (round r1 #324, #328: "Aug 2024, 16 Oct, 2025"): the axis then names months and years only. Zoomed in, days return. */
export const tickMarkWithin = (span: () => number) => (t: Time, type: TickMarkType): string =>
  type === TickMarkType.DayOfMonth && span() > 120 ? "" : tickMark(t, type);
/** The calendar days between the first and the last of some chart times (for tickMarkWithin). */
export const daysSpanned = (first: Time, last: Time) => dayNo(last) - dayNo(first);
/** The crosshair's label on the time axis and the tooltip's first line. */
export const timeLabel = (t: Time): string => {
  const p = partsOf(t);
  const day = `${p.d} ${MONTH_NAMES[p.m - 1]} ${p.y}`;
  return p.intraday ? `${day}, ${pad(p.hh)}:${pad(p.mm)}` : day;
};
/** An x value as text (table rows). */
export const xLabel = (x: X) => (typeof x === "number" ? `${fmtDate(dateNY(x))}, ${timeNY(x)}` : fmtDate(x));

/** Chart options in the V12 look (left value axis, solid hairline grid, quiet crosshair, no wheel capture). */
export function baseOptions(o: { axis: (v: number) => string; intraday: boolean; axisWidth?: number }) {
  return {
    autoSize: true,
    layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: T.axis, fontSize: CHART.tickSize, fontFamily: CHART.font, attributionLogo: false },
    grid: { vertLines: { visible: false }, horzLines: { color: T.grid, style: LineStyle.Solid } },
    leftPriceScale: { visible: true, borderVisible: false, entireTextOnly: true, minimumWidth: o.axisWidth ?? 68, scaleMargins: { top: 0.1, bottom: 0.08 } },
    rightPriceScale: { visible: false },
    timeScale: {
      borderVisible: true, borderColor: T.grid, timeVisible: o.intraday, secondsVisible: false, fixLeftEdge: true, fixRightEdge: true,
      lockVisibleTimeRangeOnResize: true, tickMarkFormatter: tickMark, minBarSpacing: 0.05,
    },
    crosshair: {
      mode: CrosshairMode.Normal,
      vertLine: { color: T.faint, width: 1 as const, style: LineStyle.Solid, labelBackgroundColor: T.ink2 },
      horzLine: { visible: false, labelVisible: false },
    },
    localization: { priceFormatter: o.axis, timeFormatter: timeLabel },
    handleScroll: { mouseWheel: false, pressedMouseMove: true, horzTouchDrag: true, vertTouchDrag: false },
    handleScale: { mouseWheel: false, pinch: true, axisPressedMouseMove: { time: true, price: false }, axisDoubleClickReset: { time: true, price: true } },
  };
}

/* ------------------------------------------------------------------------------------------------ linking charts */
interface Member { chart: IChartApi; first: () => ISeriesApi<any> | null; }
export interface TimeLink { members: Set<Member>; active: Member | null }
/** One link for charts that should move together (same visible time range, one crosshair). */
export function useTimeLink(): TimeLink {
  return useRef<TimeLink>({ members: new Set(), active: null }).current;
}
/** Registers a chart in a link; returns the function that removes it. Only a chart under the reader's hand leads. */
export function joinLink(link: TimeLink | undefined, host: HTMLElement, m: Member): () => void {
  if (!link) return () => {};
  link.members.add(m);
  const others = () => [...link.members].filter((o) => o !== m);
  const onRange = (r: any) => {
    if (!r || link.active !== m) return;
    for (const o of others()) { try { o.chart.timeScale().setVisibleRange(r); } catch { /* no data yet */ } }
  };
  m.chart.timeScale().subscribeVisibleTimeRangeChange(onRange);
  const onMove = (p: MouseEventParams) => {
    if (!p.sourceEvent) return;
    for (const o of others()) {
      const s = o.first();
      if (!s) continue;
      try { if (p.time) o.chart.setCrosshairPosition(NaN, p.time, s); else o.chart.clearCrosshairPosition(); } catch { /* outside its range */ }
    }
  };
  m.chart.subscribeCrosshairMove(onMove);
  let release: ReturnType<typeof setTimeout> | null = null;
  const hold = () => { if (release) clearTimeout(release); link.active = m; };
  const let_go = () => { if (link.active === m) release = setTimeout(() => { if (link.active === m) link.active = null; }, 300); };
  const leave = () => { for (const o of others()) { try { o.chart.clearCrosshairPosition(); } catch { /* gone */ } } };
  host.addEventListener("pointerdown", hold);
  host.addEventListener("touchstart", hold, { passive: true });
  host.addEventListener("pointerleave", leave);
  window.addEventListener("pointerup", let_go);
  window.addEventListener("touchend", let_go);
  return () => {
    link.members.delete(m);
    if (link.active === m) link.active = null;
    if (release) clearTimeout(release);
    try { m.chart.timeScale().unsubscribeVisibleTimeRangeChange(onRange); m.chart.unsubscribeCrosshairMove(onMove); } catch { /* removed */ }
    host.removeEventListener("pointerdown", hold);
    host.removeEventListener("touchstart", hold);
    host.removeEventListener("pointerleave", leave);
    window.removeEventListener("pointerup", let_go);
    window.removeEventListener("touchend", let_go);
  };
}

/* ------------------------------------------------------------------------------------------------ the keyboard */
/** The keyboard on a line chart, as the mouse has it: Left and Right go point by point (with Shift twenty at a time), Home and End to the ends,
    Return opens the day, + and - zoom around the point and 0 shows everything again. `show` marks a point and draws its tooltip. */
export function readByKeys(host: HTMLElement, chart: IChartApi, o: { times: () => Time[]; show: (t: Time) => void; hide: () => void; pick?: (t: Time) => void }): () => void {
  const scale = chart.timeScale();
  let at = -1;
  const around = (t: Time, half: number) => { const i = scale.timeToIndex(t, true); if (i !== null) scale.setVisibleLogicalRange({ from: i - half, to: i + half }); };
  const key = (e: KeyboardEvent) => {
    const ts = o.times(), n = ts.length, view = scale.getVisibleLogicalRange();
    if (e.metaKey || e.ctrlKey || e.altKey || !n || !view) return;
    const by = e.shiftKey ? 20 : 1, half = (view.to - view.from) / 2;
    if (at >= n) at = -1;   // other lines are drawn now
    const to = e.key === "ArrowLeft" ? (at < 0 ? n - 1 : at - by) : e.key === "ArrowRight" ? (at < 0 ? 0 : at + by) : e.key === "Home" ? 0 : e.key === "End" ? n - 1 : null;
    if (to !== null) {
      at = Math.max(0, Math.min(n - 1, to));
      const x = scale.timeToCoordinate(ts[at]);
      if (x === null || x < 0 || x > scale.width()) around(ts[at], half);
      requestAnimationFrame(() => { if (at >= 0 && at < n) o.show(ts[at]); });
    } else if (e.key === "Enter" && at >= 0 && o.pick) o.pick(ts[at]);
    else if (e.key === "+" || e.key === "=") around(ts[Math.max(0, at)], half * 0.6);
    else if (e.key === "-" && half * 2 < n) around(ts[Math.max(0, at)], half / 0.6);
    else if (e.key === "-" || e.key === "0") scale.fitContent();
    else return;
    e.preventDefault();
    e.stopPropagation();
  };
  const blur = () => { try { chart.clearCrosshairPosition(); } catch { /* gone */ } o.hide(); };
  host.addEventListener("keydown", key);
  host.addEventListener("blur", blur);
  return () => { host.removeEventListener("keydown", key); host.removeEventListener("blur", blur); };
}
/** What a tooltip says, as one line to be read aloud. */
export const tipWords = (t: TipState) => `${t.title}: ${t.rows.map((r) => (t.rows.length > 1 ? `${r.name} ${r.value}` : r.value)).join(", ")}${typeof t.note === "string" ? `. ${t.note}` : ""}`;

/* ------------------------------------------------------------------------------------------------ tooltip */
export interface TipState { left?: number; right?: number; top: number; title: string; rows: { color: string; name: string; value: string }[]; note?: ReactNode }
export function Tip({ tip }: { tip: TipState | null }) {
  if (!tip) return null;
  return (
    <div className="v12-tip" style={{ left: tip.left, right: tip.right, top: tip.top }} role="presentation">
      <div className="d">{tip.title}</div>
      {tip.rows.map((r, i) => (
        <div className="row" key={i}>
          {tip.rows.length > 1 && <span className="v12-key" style={{ background: r.color }} />}
          {tip.rows.length > 1 && <span className="n">{r.name}</span>}
          <span className="x">{r.value}</span>
        </div>
      ))}
      {tip.note && <div className="note">{tip.note}</div>}
    </div>
  );
}
/** Where a tooltip goes: beside the pointer, flipped to its left near the right edge, kept inside the box. `x` counts from the box's own left edge:
    the chart gives its points from the value axis on, whose width has to be added. */
export function placeTip(x: number, y: number, boxW: number, boxH: number, tipW = 190, tipH = 70) {
  const top = Math.max(0, Math.min(Number.isFinite(y) ? y - tipH / 2 : 8, boxH - tipH - 30));
  return x + 16 + tipW > boxW && x > boxW / 2 ? { right: boxW - x + 16, top } : { left: x + 16, top };   // held by its near edge: how wide the words are does not matter
}

/* ------------------------------------------------------------------------------------------------ the chart */
export interface TimeSeriesProps {
  series: TSSeries[];
  kind?: ValueKind;
  format?: (v: number) => string;
  axisFormat?: (v: number) => string;
  wash?: boolean;
  washTo?: number;
  includeZero?: boolean;
  zeroLine?: boolean;
  note?: (x: X) => ReactNode | null;
  height?: number;
  link?: TimeLink;
  reserveRight?: number;
  table?: boolean;
  xLabel?: string;
  toScale?: boolean;
  testid?: string;
}

export function TimeSeries(p: TimeSeriesProps) {
  const fm = formatters(p.kind ?? "number");
  const valueFmt = p.format ?? fm.value;
  const many = p.series.length > MAX_SERIES;
  const colored = useMemo(() => p.series.map((s, i) => ({ ...s, color: (s.color ?? SERIES[i % SERIES.length]) as string })), [p.series]);
  if (many) return <Problem testid="too-many-lines">There are {p.series.length} lines here; at most eight can be told apart. Choose up to eight to draw.</Problem>;
  const allEmpty = colored.every((s) => !s.points.some((q) => q[1] !== null && Number.isFinite(q[1] as number)));
  if (allEmpty) return <Problem testid="no-points">There are no values to draw.</Problem>;
  const chart = (
    <div data-testid={p.testid}>
      {colored.length >= 2 && (
        <div className="v12-legend" aria-label="Legend">
          {colored.map((s) => <span key={s.id}><span className="v12-key" style={{ background: s.color }} />{s.name}</span>)}
        </div>
      )}
      <TimeSeriesChart {...p} series={colored} valueFmt={valueFmt} axisFmt={p.axisFormat ?? fm.axis} />
    </div>
  );
  if (p.table === false) return chart;
  return <TableToggle chart={chart} table={<SeriesTable series={colored} fmt={valueFmt} xLabel={p.xLabel} note={p.note} />} />;
}

function SeriesTable({ series, fmt, xLabel: xl, note }: { series: (TSSeries & { color: string })[]; fmt: (v: number) => string; xLabel?: string; note?: (x: X) => ReactNode | null }) {
  const rows = useMemo(() => {
    const m = new Map<string, { x: X; v: Record<string, number | null> }>();
    for (const s of series) for (const [x, v] of s.points) {
      const k = String(x);
      if (!m.has(k)) m.set(k, { x, v: {} });
      m.get(k)!.v[s.id] = v;
    }
    return [...m.values()].sort((a, b) => (a.x < b.x ? -1 : a.x > b.x ? 1 : 0));
  }, [series]);
  const cols: Column<{ x: X; v: Record<string, number | null> }>[] = [
    { key: "x", label: xl ?? (typeof rows[0]?.x === "number" ? "Time (New York)" : "Date"), render: (r) => xLabel(r.x) },
    ...series.map((s) => ({ key: `s-${s.id}`, label: series.length > 1 ? s.name : "Value", right: true, render: (r: { v: Record<string, number | null> }) => (r.v[s.id] === null || r.v[s.id] === undefined ? "—" : fmt(r.v[s.id] as number)) })),
  ];
  if (note) cols.push({ key: "note", label: "Note", render: (r) => note(r.x) ?? "" });
  return <Table columns={cols} rows={rows} rowKey={(r) => String(r.x)} testid="series-table" />;
}

/** Every Monday-to-Friday date from a to b ("YYYY-MM-DD", inclusive); empty when either is not a date. */
function weekdays(a: string, b: string): string[] {
  const t0 = Date.parse(`${a}T00:00:00Z`), t1 = Date.parse(`${b}T00:00:00Z`);
  if (!Number.isFinite(t0) || !Number.isFinite(t1) || t1 < t0) return [];
  const out: string[] = [];
  for (let t = t0; t <= t1 && out.length < 20_000; t += 86_400_000) {
    const d = new Date(t).getUTCDay();
    if (d !== 0 && d !== 6) out.push(new Date(t).toISOString().slice(0, 10));
  }
  return out;
}

interface Handle { id: string; name: string; color: string; api: ISeriesApi<any>; at: Map<string, number> }

function TimeSeriesChart(p: Omit<TimeSeriesProps, "series"> & { series: (TSSeries & { color: string })[]; valueFmt: (v: number) => string; axisFmt: (v: number) => string }) {
  const [boxRef, width] = useWidth<HTMLDivElement>();
  const el = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  // the calendar days the view spans now (daily series only), read by the tick formatter
  const spanRef = useRef(0);
  const ticksRef = useRef<((span: number) => void) | null>(null);
  const handles = useRef<Handle[]>([]);
  const fillerRef = useRef<ISeriesApi<any> | null>(null);
  const [tip, setTip] = useState<TipState | null>(null);
  const [said, setSaid] = useState("");           // the point reached with the keyboard, for a screen reader
  const times = useRef<Time[]>([]);
  const [ends, setEnds] = useState<{ id: string; name: string; color: string; y: number }[]>([]);
  const intraday = p.series.some((s) => s.points.some((q) => typeof q[0] === "number"));
  const height = p.height ?? (width < 600 ? 220 : 280);
  const endLabels = p.series.length >= 2 && p.series.length <= CHART.endLabelsUpTo;
  const band = endLabels ? Math.min(160, Math.max(...p.series.map((s) => s.name.length)) * 6.6 + 30) : (p.reserveRight ?? 0);
  const fmts = useRef({ value: p.valueFmt, note: p.note });
  fmts.current = { value: p.valueFmt, note: p.note };
  const xOf = useRef(new Map<string, X>());
  // drawn again only when the data really change (an inline array on every render must not reset the view)
  const sig = useMemo(() => JSON.stringify(p.series.map((s) => [s.id, s.name, s.color, s.points])), [p.series]);

  // where the names at the ends of the lines go: at the last visible value, pushed apart so they never overlap
  const place = () => {
    const c = chartRef.current;
    if (!c || !endLabels) return;
    const r = c.timeScale().getVisibleLogicalRange();
    const plotH = (el.current?.clientHeight ?? height) - c.timeScale().height();
    const out: { id: string; name: string; color: string; y: number }[] = [];
    for (const h of handles.current) {
      const d = r ? (h.api.dataByIndex(Math.floor(r.to), MismatchDirection.NearestLeft) as any) : null;
      const y = d && Number.isFinite(d.value) ? h.api.priceToCoordinate(d.value) : null;
      if (y !== null && Number.isFinite(y)) out.push({ id: h.id, name: h.name, color: h.color, y: y as number });
    }
    out.sort((a, b) => a.y - b.y);
    for (let i = 1; i < out.length; i++) if (out[i].y - out[i - 1].y < 16) out[i].y = out[i - 1].y + 16;
    for (let i = out.length - 1; i >= 0; i--) {
      const max = i === out.length - 1 ? plotH - 8 : out[i + 1].y - 16;
      if (out[i].y > max) out[i].y = max;
      if (out[i].y < 8) out[i].y = 8;
    }
    setEnds(out);
  };
  const placeRef = useRef(place);
  placeRef.current = place;

  useEffect(() => {
    if (!el.current) return;
    const c = createChart(el.current, baseOptions({ axis: p.axisFmt, intraday }) as any);
    // the chart keeps the labels it formatted: a new formatter is given whenever the view crosses the four-month line
    const ticksFor = (span: number) => {
      const was = spanRef.current > 120;
      spanRef.current = span;
      if (was !== span > 120 || !ticksSet) c.applyOptions({ timeScale: { tickMarkFormatter: tickMarkWithin(() => spanRef.current) } });
      ticksSet = true;
    };
    let ticksSet = false;
    ticksRef.current = ticksFor;
    ticksFor(0);
    chartRef.current = c;
    const host = el.current;
    const tell = (time: Time, px: number, py: number): TipState | null => {
      const k = keyOf(time), rows = handles.current.flatMap((h) => { const v = h.at.get(k); return v === undefined ? [] : [{ color: h.color, name: h.name, value: fmts.current.value(v) }]; });
      if (!rows.length) { setTip(null); return null; }
      const x = xOf.current.get(k);
      const note = fmts.current.note && x !== undefined ? fmts.current.note(x) : null;
      const got = { ...placeTip(px + c.priceScale("left").width(), py, host.clientWidth, host.clientHeight, 200, 40 + rows.length * 18 + (note ? 20 : 0)), title: timeLabel(time), rows, note };
      setTip(got);
      return got;
    };
    c.subscribeCrosshairMove((m: MouseEventParams) => { if (!m.time || !m.point || m.point.x < 0) setTip(null); else tell(m.time, m.point.x, m.point.y); });
    const unkey = readByKeys(host, c, {
      times: () => times.current, hide: () => setTip(null),
      show: (t) => {
        const k = keyOf(t), h = handles.current.find((q) => q.at.has(k)), px = c.timeScale().timeToCoordinate(t);
        if (!h || px === null) { setTip(null); return; }
        c.setCrosshairPosition(h.at.get(k)!, t, h.api);
        const got = tell(t, px, h.api.priceToCoordinate(h.at.get(k)!) ?? 0);
        if (got) setSaid(tipWords(got));
      },
    });
    const onRange = () => {
      const r = c.timeScale().getVisibleRange();
      if (r) ticksFor(dayNo(r.to) - dayNo(r.from));
      requestAnimationFrame(() => placeRef.current());
    };
    c.timeScale().subscribeVisibleLogicalRangeChange(onRange);
    c.timeScale().subscribeSizeChange(onRange);
    const unlink = joinLink(p.link, host, { chart: c, first: () => handles.current[0]?.api ?? null });
    return () => {
      unlink();
      unkey();
      c.remove();
      chartRef.current = null;
      fillerRef.current = null;
      handles.current = [];
    };
    // the chart is made once per kind of time axis; data and formatters are applied below
  }, [intraday, p.link]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    chartRef.current?.applyOptions({ localization: { priceFormatter: p.axisFmt, timeFormatter: timeLabel } });
  }, [p.axisFmt]);

  useEffect(() => {
    const c = chartRef.current;
    if (!c) return;
    for (const h of handles.current) { try { c.removeSeries(h.api); } catch { /* rebuilt */ } }
    if (fillerRef.current) { try { c.removeSeries(fillerRef.current); } catch { /* rebuilt */ } fillerRef.current = null; }
    handles.current = [];
    xOf.current = new Map();
    const auto = p.includeZero
      ? (orig: () => any) => {
          const r = orig();
          return r ? { ...r, priceRange: { minValue: Math.min(r.priceRange.minValue, 0), maxValue: Math.max(r.priceRange.maxValue, 0) } } : r;
        }
      : undefined;
    p.series.forEach((s, i) => {
      const common = { priceScaleId: "left", lineWidth: CHART.line, priceLineVisible: false, lastValueVisible: false, crosshairMarkerRadius: 3, crosshairMarkerBorderColor: T.surface, crosshairMarkerBackgroundColor: s.color, ...(auto ? { autoscaleInfoProvider: auto } : {}) };
      const api = !p.wash
        ? c.addSeries(LineSeries, { ...common, color: s.color })
        : p.washTo !== undefined
          ? c.addSeries(BaselineSeries, {
              ...common, baseValue: { type: "price", price: p.washTo },
              topLineColor: s.color, bottomLineColor: s.color, topFillColor1: washOf(s.color), topFillColor2: washOf(s.color), bottomFillColor1: washOf(s.color), bottomFillColor2: washOf(s.color),
            })
          : c.addSeries(AreaSeries, { ...common, lineColor: s.color, topColor: washOf(s.color), bottomColor: washOf(s.color) });
      const seen = new Map<string, any>();
      for (const [x, v] of s.points) {
        const t = toTime(x);
        const k = keyOf(t);
        xOf.current.set(k, x);
        seen.set(k, v === null || v === undefined || !Number.isFinite(v) ? { time: t } : { time: t, value: v });
      }
      const data = [...seen.values()].sort((a, b) => (keyOf(a.time) < keyOf(b.time) ? -1 : 1));
      // unix keys sort as numbers, not as text
      if (intraday) data.sort((a, b) => (a.time as number) - (b.time as number));
      api.setData(data);
      if (i === 0 && p.zeroLine) api.createPriceLine({ price: 0, color: T.rule2, lineWidth: 1, lineStyle: LineStyle.Solid, axisLabelVisible: false, title: "" });
      handles.current.push({ id: s.id, name: s.name, color: s.color, api, at: new Map(data.flatMap((d) => (d.value === undefined ? [] : [[keyOf(d.time), d.value] as [string, number]]))) });
      // the whole series is in view at first: its span decides the ticks before the first paint
      if (i === 0 && data.length > 1) ticksRef.current?.(dayNo(data[data.length - 1].time) - dayNo(data[0].time));
    });
    const every = new Map(p.series.flatMap((s) => s.points.filter((q) => q[1] !== null && Number.isFinite(q[1])).map((q) => { const t = toTime(q[0]); return [keyOf(t), t] as [string, Time]; })));
    times.current = [...every.values()].sort((a, b) => (typeof a === "number" && typeof b === "number" ? a - b : keyOf(a) < keyOf(b) ? -1 : 1));
    if (p.toScale && !intraday) {
      // a series of empty (whitespace) points on every weekday: it draws nothing and has no tooltip row, it only gives
      // the time axis a place for each day, so the drawn lines are spaced by the calendar instead of by their count
      const xs = p.series.flatMap((s) => s.points.map((q) => String(q[0]).slice(0, 10))).sort();
      const days = xs.length ? weekdays(xs[0], xs[xs.length - 1]) : [];
      if (days.length) {
        const filler = c.addSeries(LineSeries, { priceScaleId: "left", color: "rgba(0,0,0,0)", lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
        filler.setData(days.map((d) => ({ time: toTime(d) })));
        fillerRef.current = filler;
      }
    }
    c.timeScale().fitContent();
    requestAnimationFrame(() => placeRef.current());
  }, [sig, p.wash, p.washTo, p.includeZero, p.zeroLine, p.toScale, intraday]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { requestAnimationFrame(() => placeRef.current()); }, [endLabels, height, width]); // eslint-disable-line react-hooks/exhaustive-deps

  const ends0 = p.series.flatMap((s) => (s.points.length ? [s.points[0][0], s.points[s.points.length - 1][0]] : [])).sort((a, b) => (a < b ? -1 : 1));
  return (
    <div ref={boxRef} className="v12-chart" style={{ display: "flex", height }}>
      <div ref={el} style={{ position: "relative", flex: 1, minWidth: 0, height }} onPointerLeave={() => setTip(null)} tabIndex={0} role="img"
        aria-label={`${p.series.map((s) => s.name).join(", ")}, from ${xLabel(ends0[0])} to ${xLabel(ends0[ends0.length - 1])}. The arrow keys go from point to point.`}>
        <Tip tip={tip} />
      </div>
      <span className="sr-only" aria-live="polite">{said}</span>
      {band > 0 && (
        <div style={{ position: "relative", width: band, flex: "none", height }} aria-hidden={!endLabels}>
          {endLabels && (
            <div className="v12-endlabels" style={{ width: band }}>
              {ends.map((e) => <span key={e.id} style={{ top: e.y, maxWidth: band - 8 }}><span className="v12-key" style={{ background: e.color }} />{e.name}</span>)}
            </div>
          )}
        </div>
      )}
    </div>
  );
}


/* Candles: the stored one-minute bars of one session (or of the few sessions a position was held), on a New York time
   axis. Up candles in the gain colour, down candles in the loss colour, wicks the same. Entry and exit are arrows with
   a text label ("in 09:35 $1.16", "out 15:30 $2.68") and a faint horizontal line at each price. For an option contract
   with thin trading, mode "line" draws a plain line through the closes (with a dot on every minute that traded when
   there are few). With no bars it says so in one sentence instead of drawing an empty frame.

   Props
     bars        [[unix seconds, open, high, low, close, volume], ...] (TradeView.underlying.bars, TradeView.contracts[i].bars,
                 BarsResponse.bars)
     markers     [{t: unix seconds, label, price?, kind: "entry" | "exit" | "note"}]: placed on the minute that contains t
                 (an entry points up from below its price, an exit down from above, a note is a small dot)
     priceLines  [{price, label?}]: extra faint horizontal lines (e.g. the previous close)
     mode        "candles" (default) or "line"
     height      px including the time axis (default 300, 240 below 600px wide)
     emptyText   the sentence when there are no bars (default "No recorded trades for this contract on this session.")
     priceFormat how a price is written on the axis, the lines, the tip and the table (default dollars; futures index points pass
                 a plain number: "29,477.25", never "$29,477.25", round r1 #307, #329)
     table, testid
   When two marks are too close for their text to be read side by side (an entry and an exit a few minutes apart, round r1
   #314), the arrows carry only "in" / "out" and the full labels are written once under the chart. The table twin marks the
   minutes of the entry and the exit, opens scrolled to the first of them, and can be paged with the keyboard (#280). */
import { CandlestickSeries, createChart, createSeriesMarkers, LineSeries, LineStyle, type IChartApi, type ISeriesApi, type MouseEventParams, type SeriesMarker, type Time } from "lightweight-charts";
import { useEffect, useRef, useState } from "react";
import { etChartTime } from "@/components/charts/LWChart";
import { useWidth } from "@/pages/v8/chartkit";
import { int, price as fmtPrice } from "../format";
import { CHART, T } from "../theme";
import { Empty, Table, TableToggle } from "../ui";
import { baseOptions, placeTip, Tip, timeLabel, xLabel, type TipState } from "./TimeSeries";

export type CandleBar = [number, number, number, number, number, number];
export interface CandleMark { t: number; label: string; price?: number | null; kind?: "entry" | "exit" | "note" | string }

export function Candles({ bars, markers = [], priceLines = [], mode = "candles", height, emptyText, table = true, testid, priceFormat = fmtPrice }: {
  bars: CandleBar[];
  priceFormat?: (x: number) => string;
  markers?: CandleMark[];
  priceLines?: { price: number; label?: string }[];
  mode?: "candles" | "line";
  height?: number;
  emptyText?: string;
  table?: boolean;
  testid?: string;
}) {
  if (!bars || bars.length === 0) return <Empty testid="no-bars">{emptyText ?? "No recorded trades for this contract on this session."}</Empty>;
  const chart = <CandleChart bars={bars} markers={markers} priceLines={priceLines} mode={mode} height={height} testid={testid} fmt={priceFormat} />;
  if (!table) return chart;
  // each mark on the minute that holds it (the last bar at or before it), for the table's "Mark" column
  const sorted = [...bars].filter((b) => Array.isArray(b) && Number.isFinite(b[0])).sort((a, b) => a[0] - b[0]);
  const markAt = new Map<number, string[]>();
  for (const m of markers) {
    if (!Number.isFinite(m.t) || !sorted.length) continue;
    let pick = sorted[0][0];
    for (const b of sorted) { if (b[0] <= m.t) pick = b[0]; else break; }
    markAt.set(pick, [...(markAt.get(pick) ?? []), m.label]);
  }
  const marked = markAt.size > 0;
  return (
    <TableToggle chart={chart} table={
      <Table columns={[
        { key: "t", label: "Time (New York)", render: (r) => xLabel(r[0]) },
        ...(marked ? [{ key: "m", label: "Mark", render: (r: CandleBar) => (markAt.get(r[0]) ?? []).join("; ") }] : []),
        { key: "o", label: "Open", right: true, render: (r) => priceFormat(r[1]) },
        { key: "h", label: "High", right: true, render: (r) => priceFormat(r[2]) },
        { key: "l", label: "Low", right: true, render: (r) => priceFormat(r[3]) },
        { key: "c", label: "Close", right: true, render: (r) => priceFormat(r[4]) },
        { key: "v", label: "Volume", right: true, render: (r) => int(r[5]) },
      ]} rows={sorted as any} rowKey={(r: any) => r[0]} highlight={marked ? (r: any) => markAt.has(r[0]) : undefined}
        label="Prices minute by minute" />
    } />
  );
}

function CandleChart({ bars, markers, priceLines, mode, height, testid, fmt }: {
  bars: CandleBar[]; markers: CandleMark[]; priceLines: { price: number; label?: string }[]; mode: "candles" | "line"; height?: number; testid?: string;
  fmt: (x: number) => string;
}) {
  const fmtRef = useRef(fmt);
  fmtRef.current = fmt;
  const [crowded, setCrowded] = useState(false);
  const [boxRef, width] = useWidth<HTMLDivElement>();
  const el = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const seriesRef = useRef<ISeriesApi<any> | null>(null);
  const byTime = useRef(new Map<number, CandleBar>());
  const [tip, setTip] = useState<TipState | null>(null);
  const h = height ?? (width < 600 ? 240 : 300);
  // drawn again only when the marks really change (an inline array on every render must not reset the view)
  const markSig = JSON.stringify([markers, priceLines]);

  useEffect(() => {
    if (!el.current) return;
    const c = createChart(el.current, baseOptions({ axis: (x: number) => fmtRef.current(x), intraday: true }) as any);
    chartRef.current = c;
    const host = el.current;
    c.subscribeCrosshairMove((m: MouseEventParams) => {
      if (!m.time || !m.point || m.point.x < 0) { setTip(null); return; }
      const b = byTime.current.get(m.time as number);
      if (!b) { setTip(null); return; }
      const rows = mode === "line"
        ? [{ color: T.neutral, name: "", value: `${fmtRef.current(b[4])}, ${int(b[5])} traded` }]
        : [
            { color: T.neutral, name: "Open", value: fmtRef.current(b[1]) }, { color: T.neutral, name: "High", value: fmtRef.current(b[2]) },
            { color: T.neutral, name: "Low", value: fmtRef.current(b[3]) }, { color: T.neutral, name: "Close", value: fmtRef.current(b[4]) },
            { color: T.neutral, name: "Volume", value: int(b[5]) },
          ];
      setTip({ ...placeTip(m.point.x, m.point.y, host.clientWidth, host.clientHeight, 170, 30 + rows.length * 18), title: timeLabel(m.time), rows: rows.length > 1 ? rows.map((r) => ({ ...r, color: "transparent" })) : rows });
    });
    return () => {
      c.remove();
      chartRef.current = null;
      seriesRef.current = null;
    };
  }, [mode]);

  useEffect(() => {
    const c = chartRef.current;
    if (!c) return;
    if (seriesRef.current) { try { c.removeSeries(seriesRef.current); } catch { /* rebuilt */ } }
    const sorted = [...bars].filter((b) => Array.isArray(b) && Number.isFinite(b[0])).sort((a, b) => a[0] - b[0]);
    const map = new Map<number, CandleBar>();
    const rows: CandleBar[] = [];
    for (const b of sorted) {
      const t = etChartTime(b[0]) as number;
      if (map.has(t)) continue;
      map.set(t, b);
      rows.push(b);
    }
    byTime.current = map;
    const s = mode === "line"
      ? c.addSeries(LineSeries, { priceScaleId: "left", color: T.neutral, lineWidth: CHART.line, priceLineVisible: false, lastValueVisible: false, pointMarkersVisible: rows.length <= 60, pointMarkersRadius: 2.5 })
      : c.addSeries(CandlestickSeries, { priceScaleId: "left", upColor: T.gain, downColor: T.loss, wickUpColor: T.gain, wickDownColor: T.loss, borderVisible: false, priceLineVisible: false, lastValueVisible: false });
    seriesRef.current = s;
    s.setData(rows.map((b) => (mode === "line" ? { time: etChartTime(b[0]), value: b[4] } : { time: etChartTime(b[0]), open: b[1], high: b[2], low: b[3], close: b[4] })) as any);
    // a mark sits on the minute that contains it (the last bar at or before it; the first bar when it comes before all)
    const at = (t: number): Time => {
      let pick = rows[0][0];
      for (const b of rows) { if (b[0] <= t) pick = b[0]; else break; }
      return etChartTime(pick);
    };
    // the view drawn below spans rows.length + 2 * pad bars over about plotW pixels: two marks closer than a label's width
    // (about 120 px) would print over each other, so the arrows then carry a short word and the labels go under the chart
    const plotW = Math.max(200, (el.current?.clientWidth ?? 700) - 80);
    // room each side for half the widest label (about 6.5 px a character, at least 70 px): a note on the first minutes
    // ("09:35 price = close of the 09:34 bar", about 230 px wide) was cut off at the plot's left edge (final walk, results-shell D9)
    const half = Math.min(plotW / 4, Math.max(70, ...markers.filter((m) => Number.isFinite(m.t)).map((m) => 3.25 * m.label.length + 8)));
    const pad = Math.max(3, Math.ceil((half * rows.length) / Math.max(60, plotW - 2 * half)));
    const pxPerBar = plotW / Math.max(1, rows.length - 1 + 2 * pad);
    const idx = new Map(rows.map((b, i) => [b[0], i]));
    const placed = markers.filter((m) => Number.isFinite(m.t) && m.kind !== "note").map((m) => idx.get(pickOf(rows, m.t)) ?? 0)
      .sort((a, b) => a - b);
    const tight = placed.some((x, i) => i > 0 && (x - placed[i - 1]) * pxPerBar < 120);
    setCrowded(tight);
    const short = (m: CandleMark) => (m.kind === "entry" ? "in" : m.kind === "exit" ? "out" : "");
    const ms: SeriesMarker<Time>[] = markers.filter((m) => Number.isFinite(m.t)).map((m) => {
      const hasPrice = typeof m.price === "number" && Number.isFinite(m.price);
      const base = { time: at(m.t), color: T.paper2, text: tight ? short(m) : m.label, size: 1 };
      if (m.kind === "entry") return hasPrice ? { ...base, position: "atPriceBottom", price: m.price!, shape: "arrowUp" } : { ...base, position: "belowBar", shape: "arrowUp" };
      if (m.kind === "exit") return hasPrice ? { ...base, position: "atPriceTop", price: m.price!, shape: "arrowDown" } : { ...base, position: "aboveBar", shape: "arrowDown" };
      return hasPrice ? { ...base, position: "atPriceMiddle", price: m.price!, shape: "circle", size: 0.6 } : { ...base, position: "aboveBar", shape: "circle", size: 0.6 };
    }) as SeriesMarker<Time>[];
    ms.sort((a, b) => (a.time as number) - (b.time as number));
    if (ms.length) createSeriesMarkers(s, ms);
    for (const m of markers) if (typeof m.price === "number" && Number.isFinite(m.price) && m.kind !== "note") {
      s.createPriceLine({ price: m.price, color: T.faint, lineWidth: 1, lineStyle: LineStyle.Solid, axisLabelVisible: true, axisLabelColor: T.ink2, axisLabelTextColor: T.paper2, title: "" });
    }
    for (const pl of priceLines) if (Number.isFinite(pl.price)) {
      s.createPriceLine({ price: pl.price, color: T.faint, lineWidth: 1, lineStyle: LineStyle.Solid, axisLabelVisible: true, axisLabelColor: T.ink2, axisLabelTextColor: T.paper2, title: pl.label ?? "" });
    }
    // room at both ends, so that the text of a mark on the first or last minute is not cut off
    c.applyOptions({ timeScale: { fixLeftEdge: false, fixRightEdge: false } });
    c.timeScale().setVisibleLogicalRange({ from: -pad, to: rows.length - 1 + pad });
  }, [bars, markSig, mode]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div ref={boxRef} className="v12-chart" data-testid={testid ?? "candles"}>
      <div ref={el} style={{ position: "relative", height: h }} onPointerLeave={() => setTip(null)}>
        <Tip tip={tip} />
      </div>
      {crowded && (
        <p className="v12-under" data-testid="candles-marks">
          {markers.filter((m) => Number.isFinite(m.t) && m.kind !== "note").map((m) => m.label).join(" · ")}
        </p>
      )}
    </div>
  );
}

/** The time of the bar that holds `t`: the last bar at or before it, the first bar when `t` comes before all. */
function pickOf(rows: CandleBar[], t: number): number {
  let pick = rows[0][0];
  for (const b of rows) { if (b[0] <= t) pick = b[0]; else break; }
  return pick;
}

export default Candles;

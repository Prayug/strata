/* The session as far as it may be seen. Times on the axis are the session's own clock on a day that is not named; the price scale is made from
   the bars on screen and from distances that were known before the decision, never from what is still to come. */
import { CandlestickSeries, ColorType, createChart, createSeriesMarkers, CrosshairMode, HistogramSeries, LineStyle, type IChartApi, type ISeriesApi, type Logical, type ISeriesMarkersPluginApi, type SeriesMarker, type Time } from "lightweight-charts";
import { useCallback, useEffect, useRef, useState } from "react";
import { CHART, T } from "@/pages/v12/theme";
import type { Bar } from "./api";
import { apart, clockAt, windowOf } from "./play";

export interface Line { price: number; label: string; tone: "gain" | "loss" | "quiet" }
export interface Tag { y: number; line: Line; under: boolean }
export interface Mark { minute: number; price: number; label: string; tone: "in" | "gain" | "loss" | "quiet" }

const points = (x: number) => x.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export function SessionChart({ bars, at, lines, marks, keep, veil, label }: {
  /** only what may be seen; the first bar at or after the moment has minute 0 or later */
  bars: Bar[]; at: string; lines: Line[]; marks: Mark[];
  /** prices that stay in the scale whatever is shown */
  keep: number[];
  /** the words over the part that is still hidden; null once everything stored is shown */
  veil: string | null; label: string;
}) {
  const host = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi | null>(null), candles = useRef<ISeriesApi<"Candlestick"> | null>(null), volume = useRef<ISeriesApi<"Histogram"> | null>(null);
  const dots = useRef<ISeriesMarkersPluginApi<Time> | null>(null);
  const before = bars.reduce((n, b) => n + (b[0] < 0 ? 1 : 0), 0), shown = bars.length - before;
  const [, h, m] = /^(\d+):(\d+)$/.exec(at) ?? ["", "0", "0"];
  const base = 5_000 * 86_400 + (Number(h) * 60 + Number(m)) * 60;   // an invented day: its clock is right, its date is none
  const time = useCallback((minute: number) => (base + minute * 60) as Time, [base]);
  const now = useRef({ bars, keep, lines, before, shown, at, base });
  now.current = { bars, keep, lines, before, shown, at, base };
  const own = useRef(false);        // the reader has moved the chart: it is no longer moved for them
  const [edge, setEdge] = useState<number | null>(null), [wide, setWide] = useState<number | null>(null);
  const [tags, setTags] = useState<Tag[]>([]);
  const [read, setRead] = useState<Bar | null>(null);

  /** A time whose words would be cut by an edge has none (half a clock time is about 18 points wide). The chart keeps the labels it wrote, so they
      are given anew when other bars stand at the edges. */
  const labelled = useRef("");
  const times = useCallback((c: IChartApi, w: number) => {
    const n = now.current, first = c.timeScale().coordinateToLogical(18), last = c.timeScale().coordinateToLogical(w - 18);
    if (!n.bars.length || first === null || last === null) return;
    const of = (i: number) => n.base + n.bars[i][0] * 60, from = first > 0 && first < n.bars.length ? of(first) : -Infinity, to = last >= 0 && last < n.bars.length ? of(last) : Infinity;
    const sig = `${from}|${to}`;
    if (labelled.current === sig) return;
    labelled.current = sig;
    c.applyOptions({ timeScale: { tickMarkFormatter: (t: Time) => (Number(t) < from || Number(t) > to ? "" : clockAt("00:00", (Number(t) / 60) % 1440)) } });
  }, []);

  const place = useCallback(() => {
    const c = chart.current, s = candles.current, el = host.current;
    if (!c || !s || !el) return;
    const w = c.timeScale().width();
    if (!w) return;                 // not laid out yet: every place would be 0
    setWide(w);
    times(c, w);
    // the place between the last bar and the next one; the chart knows only whole bars, and answers 0 for anything between them
    const n = now.current, a = c.timeScale().logicalToCoordinate((n.bars.length - 1) as Logical), b = c.timeScale().logicalToCoordinate(n.bars.length as Logical);
    setEdge(a === null || b === null ? null : Math.round(Math.max(0, Math.min(w, (a + b) / 2))));
    const next = apart(n.lines.flatMap((line) => { const y = s.priceToCoordinate(line.price); return y === null || !line.label ? [] : [{ y: Math.round(y), line, under: false }]; }));
    setTags((was) => (JSON.stringify(was) === JSON.stringify(next) ? was : next));
  }, []);

  useEffect(() => {
    if (!host.current) return;
    const c = createChart(host.current, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: T.axis, fontSize: CHART.tickSize, fontFamily: CHART.font, attributionLogo: false },
      grid: { vertLines: { visible: false }, horzLines: { color: "#1a1d23", style: LineStyle.Solid } },
      rightPriceScale: { borderVisible: false, minimumWidth: 74, entireTextOnly: true, scaleMargins: { top: 0.07, bottom: 0.14 } },
      timeScale: { borderColor: T.grid, timeVisible: true, secondsVisible: false, minBarSpacing: 0.5, rightOffset: 0, lockVisibleTimeRangeOnResize: true, tickMarkFormatter: (t: Time) => clockAt("00:00", (Number(t) / 60) % 1440) },
      localization: { timeFormatter: (t: Time) => clockAt("00:00", (Number(t) / 60) % 1440), priceFormatter: points },
      crosshair: { mode: CrosshairMode.Normal, vertLine: { color: T.faint, width: 1, style: LineStyle.Solid, labelBackgroundColor: T.ink2 }, horzLine: { color: T.faint, width: 1, style: LineStyle.Dotted, labelBackgroundColor: T.ink2 } },
      handleScroll: { mouseWheel: true, pressedMouseMove: true, horzTouchDrag: true, vertTouchDrag: false },
      handleScale: { mouseWheel: true, pinch: true, axisPressedMouseMove: { time: true, price: false }, axisDoubleClickReset: { time: true, price: true } },
    });
    const s = c.addSeries(CandlestickSeries, {
      upColor: T.gain, downColor: T.loss, wickUpColor: T.gain, wickDownColor: T.loss, borderVisible: false, priceLineVisible: false, lastValueVisible: true, priceFormat: { type: "custom", formatter: points, minMove: 0.01 },
      autoscaleInfoProvider: (own_: () => { priceRange: { minValue: number; maxValue: number } | null } | null) => {
        const got = own_(), r = got?.priceRange, k = now.current.keep;
        if (!r) return got as any;
        return { ...got, priceRange: { minValue: Math.min(r.minValue, ...k), maxValue: Math.max(r.maxValue, ...k) } } as any;
      },
    });
    const v = c.addSeries(HistogramSeries, { priceScaleId: "traded", priceLineVisible: false, lastValueVisible: false, color: "#272b34" });
    c.priceScale("traded").applyOptions({ scaleMargins: { top: 0.9, bottom: 0 }, visible: false });
    labelled.current = "";
    chart.current = c; candles.current = s; volume.current = v; dots.current = createSeriesMarkers(s, []);
    // told whenever the chart has laid itself out anew, so that the names stay on their lines
    s.attachPrimitive({ updateAllViews: () => { requestAnimationFrame(place); }, paneViews: () => [] });
    c.timeScale().subscribeVisibleLogicalRangeChange(() => place());
    c.timeScale().subscribeSizeChange(() => requestAnimationFrame(place));
    c.subscribeCrosshairMove((mv) => {
      const i = mv.logical === undefined || !mv.point ? -1 : Math.round(Number(mv.logical));
      setRead(now.current.bars[i] ?? null);
    });
    const ro = new ResizeObserver(() => requestAnimationFrame(place));
    ro.observe(host.current);
    const el = host.current, took = () => { own.current = true; };
    el.addEventListener("wheel", took, { passive: true }); el.addEventListener("pointerdown", took);
    return () => { ro.disconnect(); el.removeEventListener("wheel", took); el.removeEventListener("pointerdown", took); dots.current = null; c.remove(); chart.current = null; candles.current = null; };
  }, [place]);

  // a new round, or bars taken back, are drawn afresh; one more bar is added to what stands there
  const drawn = useRef({ first: 0, count: 0, at: "" });
  useEffect(() => {
    const s = candles.current, v = volume.current, c = chart.current;
    if (!s || !v || !c || !bars.length) return;
    const bar = (b: Bar) => ({ time: time(b[0]), open: b[1], high: b[2], low: b[3], close: b[4] }), vol = (b: Bar) => ({ time: time(b[0]), value: b[5] });
    const was = drawn.current, same = was.at === at && was.first === bars[0][1] && was.count > 0 && bars.length >= was.count;
    if (same && bars.length - was.count < 40) for (const b of bars.slice(was.count)) { s.update(bar(b)); v.update(vol(b)); }
    else { s.setData(bars.map(bar)); v.setData(bars.map(vol)); own.current = false; }
    drawn.current = { first: bars[0][1], count: bars.length, at };
    if (!own.current) c.timeScale().setVisibleLogicalRange(windowOf(before, shown));
    place();
  }, [bars, at, before, shown, time, place]);

  useEffect(() => {
    const s = candles.current;
    if (!s) return;
    s.priceLines().forEach((l) => s.removePriceLine(l));
    for (const l of lines) s.createPriceLine({ price: l.price, color: l.tone === "gain" ? T.gain : l.tone === "loss" ? T.loss : T.faint, lineWidth: 1, lineStyle: l.tone === "quiet" ? LineStyle.Dotted : LineStyle.Dashed, axisLabelVisible: l.tone !== "quiet", title: "" });
    s.applyOptions({});            // the scale takes the new lines in
    requestAnimationFrame(place);
  }, [JSON.stringify(lines), JSON.stringify(keep), place]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    dots.current?.setMarkers(marks.filter((k) => bars.some((b) => b[0] === k.minute)).map((k): SeriesMarker<Time> => ({
      time: time(k.minute), position: "atPriceMiddle", price: k.price, shape: "circle", size: 1.1, color: k.tone === "gain" ? T.gain : k.tone === "loss" ? T.loss : k.tone === "in" ? T.amber : T.faint, text: k.label,
    })));
  }, [JSON.stringify(marks), bars, time]); // eslint-disable-line react-hooks/exhaustive-deps

  // the price now is marked while the day runs; the last price of a day that is over says nothing about the trade
  useEffect(() => { candles.current?.applyOptions({ lastValueVisible: veil !== null }); }, [veil === null]); // eslint-disable-line react-hooks/exhaustive-deps

  const last = read ?? bars[bars.length - 1];
  return (
    <figure className="pr-chart">
      <figcaption aria-live="off" data-testid="pr-read">{last && <><b>{clockAt(at, last[0])}</b> {points(last[4])} <span>high {points(last[2])}, low {points(last[3])}, {last[5].toLocaleString("en-US")} traded</span></>}</figcaption>
      <div className="pr-plot">
        <div ref={host} role="img" aria-label={label} data-testid="pr-chart" />
        <div className="pr-over" style={{ width: wide ?? undefined }} aria-hidden>
          {veil !== null && edge !== null && <div className="pr-veil" style={{ left: edge }}><span>{veil}</span></div>}
          {tags.map(({ y, line, under }) => <em key={line.label} data-tone={line.tone} data-under={under || undefined} style={{ top: y }}>{line.label}</em>)}
        </div>
      </div>
    </figure>
  );
}

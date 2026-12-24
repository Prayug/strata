/* One session (or the few a position was held through): the underlying on top, the contract's own trades under it, on one time
   axis with one crosshair. Minutes without a trade stay empty. The entry and the exit are lines through both, labelled.
   Keyboard, with the chart focused: left and right read bar by bar, + and - zoom, 0 shows the whole day again. */
import { CandlestickSeries, ColorType, createChart, createSeriesMarkers, CrosshairMode, LineStyle, TickMarkType, type IChartApi, type ISeriesApi, type Time } from "lightweight-charts";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { etChartTime } from "@/components/charts/LWChart";
import { int, price as dollars, timeNY } from "@/pages/v12/format";
import { xLabel } from "@/pages/v12/charts/TimeSeries";
import { CHART, T } from "@/pages/v12/theme";
import { axisLabel, grid, join, placeLabels, placeOf, slots, type Bar, type Placed } from "./day";
import "./day.css";

export interface DayPane {
  id: string; name: string; bars: Bar[]; height: number;
  /** a price on this pane's axis and in the reading above the chart */
  fmt?: (x: number) => string;
  /** fills of this instrument, drawn as a ring at their price */
  points?: { t: number; price: number }[];
  /** quiet level lines (a previous close, a stop) */
  lines?: { price: number; label: string; tone?: "gain" | "loss" }[];
  empty?: string;
}
export interface DayMark { t: number; label: string; tone?: "quiet" }

const STEPS = [1, 5, 15];

export function DayChart({ panes, marks = [], view, step: first = 5, testid, caption, quietDay = false }: {
  panes: DayPane[]; marks?: DayMark[];
  /** what is on screen (a trade, a day): when it changes the whole day is shown again */
  view: string;
  step?: number; testid?: string; caption?: ReactNode;
  /** never write the date (a hidden practice session) */
  quietDay?: boolean;
}) {
  const [step, setStep] = useState(first);
  const [table, setTable] = useState(false);
  const [zoomed, setZoomed] = useState(false);
  const [read, setRead] = useState<number | null>(null);         // the place on the grid under the crosshair
  const [flags, setFlags] = useState<Placed[]>([]);
  const [levels, setLevels] = useState<{ y: number; right: number; text: string; tone?: "gain" | "loss" }[]>([]);  // the names of the level lines
  const host = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi | null>(null);
  const series = useRef<ISeriesApi<"Candlestick">[]>([]);
  const markers = useRef<{ detach: () => void }[]>([]);
  const drawn = panes.filter((p) => p.bars.length > 0);
  const layout = drawn.map((p) => `${p.id}:${p.height}`).join("|");
  const height = drawn.reduce((s, p) => s + p.height, 0) + 22;

  const data = useMemo(() => {
    const joined = drawn.map((p) => join(p.bars, step));
    const times = grid(joined, step);
    return { times, rows: joined.map((b) => slots(b, times)) };
  }, [step, JSON.stringify(drawn.map((p) => [p.id, p.bars.length, p.bars[0]?.[0], p.bars[p.bars.length - 1]?.[0], p.bars[p.bars.length - 1]?.[4]]))]); // eslint-disable-line react-hooks/exhaustive-deps
  const now = useRef({ data, marks, drawn });
  now.current = { data, marks, drawn };

  const place = useCallback(() => {
    const c = chart.current, el = host.current;
    if (!c || !el) return;
    const { data: d, marks: ms } = now.current;
    if (!d.times.length) { setFlags([]); return; }
    const w = el.clientWidth - c.priceScale("right").width();
    const at = ms.map((m) => ({ x: Number(c.timeScale().timeToCoordinate(etChartTime(d.times[placeOf(d.times, m.t)]) as Time) ?? -1), text: m.label })).filter((m) => m.x >= 0 && m.x <= w);
    setFlags(placeLabels(at, w));
    let top = 0;
    setLevels(now.current.drawn.flatMap((p, i) => {
      const from = top, tall = c.panes()[i]?.getHeight() ?? p.height;
      top += tall + 1;
      return (p.lines ?? []).flatMap((l) => {
        const y = series.current[i]?.priceToCoordinate(l.price);
        return y === null || y === undefined || y < 12 || y > tall - 2 ? [] : [{ y: from + y, right: el.clientWidth - w + 4, text: `${l.label} ${(p.fmt ?? dollars)(l.price)}`, tone: l.tone }];
      });
    }));
  }, []);
  /** The chart keeps the labels it wrote, so they are given anew for each kind of view: with the whole day on screen the last one has none where its
      words would be cut by the edge (half a clock time is about 18 points wide). */
  const labelled = useRef<string>("");
  const label = useCallback((all: boolean) => {
    const c = chart.current, { times } = now.current.data, n = times.length;
    if (!c || !n) return;
    const first = Number(etChartTime(times[0])), wide = c.timeScale().width(), room = Math.ceil((18 * n) / Math.max(1, wide) + 0.5);
    const cutFrom = all && wide > 0 && room < n ? Number(etChartTime(times[n - room])) : Infinity, sig = `${first}|${cutFrom}`;
    if (labelled.current === sig) return;
    labelled.current = sig;
    c.applyOptions({ timeScale: { tickMarkFormatter: (t: Time, type: TickMarkType) => axisLabel(Number(t), first, type < TickMarkType.Time, quietDay, cutFrom) } });
  }, [quietDay]);
  const whole = useCallback(() => {
    const n = now.current.data.times.length;
    label(true);
    chart.current?.timeScale().setVisibleLogicalRange({ from: -0.5, to: n - 0.5 });
    setZoomed(false);
    requestAnimationFrame(place);
  }, [place, label]);

  // the chart itself lives as long as its panes do; a new day only changes the data
  useEffect(() => {
    if (!host.current || !drawn.length) return;
    const c = createChart(host.current, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: T.axis, fontSize: CHART.tickSize, fontFamily: CHART.font, attributionLogo: false, panes: { separatorColor: T.grid, enableResize: false } },
      grid: { vertLines: { visible: false }, horzLines: { color: "#1e2128", style: LineStyle.Solid } },
      rightPriceScale: { borderVisible: false, minimumWidth: 58, entireTextOnly: true, scaleMargins: { top: 0.12, bottom: 0.06 } },
      timeScale: { borderColor: T.grid, timeVisible: true, secondsVisible: false, minBarSpacing: 0.3 },   // its labels: `label`
      crosshair: { mode: CrosshairMode.Normal, vertLine: { color: T.faint, width: 1, style: LineStyle.Solid, labelVisible: false }, horzLine: { color: T.faint, width: 1, style: LineStyle.Dotted, labelBackgroundColor: T.ink2 } },
      handleScroll: { mouseWheel: false, pressedMouseMove: true, horzTouchDrag: true, vertTouchDrag: false },
      handleScale: { mouseWheel: false, pinch: true, axisPressedMouseMove: { time: true, price: true }, axisDoubleClickReset: { time: true, price: true } },
    });
    chart.current = c;
    labelled.current = "";
    series.current = now.current.drawn.map((_, i) => c.addSeries(CandlestickSeries, {
      upColor: T.gain, downColor: T.loss, wickUpColor: T.gain, wickDownColor: T.loss, borderVisible: false, priceLineVisible: false, lastValueVisible: false,
      priceFormat: { type: "custom", formatter: (x: number) => (now.current.drawn[i]?.fmt ?? dollars)(x), minMove: 0.0001 },
    }, i));
    // each pane its own share of the height; the lower ones leave room for their name above the first candle
    now.current.drawn.forEach((p, i) => {
      c.panes()[i]?.setStretchFactor(p.height);
      if (i) series.current[i].priceScale().applyOptions({ scaleMargins: { top: Math.min(0.3, 24 / p.height), bottom: 0.07 } });
    });
    c.subscribeCrosshairMove((m) => {
      if (m.logical === undefined || m.logical === null || !m.point) { setRead(null); return; }
      const i = Math.round(m.logical);
      setRead(i >= 0 && i < now.current.data.times.length ? i : null);
    });
    const moved = () => {
      const r = c.timeScale().getVisibleLogicalRange(), n = now.current.data.times.length;
      if (r) { const part = r.from > 0.5 || r.to < n - 1.5; setZoomed(part); label(!part); }
      place();
    };
    c.timeScale().subscribeVisibleLogicalRangeChange(moved);
    const ro = new ResizeObserver(() => { whole(); });
    ro.observe(host.current);
    return () => { ro.disconnect(); markers.current = []; series.current = []; c.remove(); chart.current = null; };
  }, [layout, table]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const c = chart.current;
    if (!c) return;
    markers.current.forEach((m) => m.detach());
    markers.current = [];
    series.current.forEach((s, i) => {
      const p = drawn[i];
      if (!p) return;
      s.setData(data.rows[i].map(({ t, bar }) => (bar ? { time: etChartTime(t) as Time, open: bar[1], high: bar[2], low: bar[3], close: bar[4] } : { time: etChartTime(t) as Time })));
      s.priceLines().forEach((l) => s.removePriceLine(l));
      for (const l of p.lines ?? []) s.createPriceLine({ price: l.price, title: l.label, color: l.tone === "gain" ? T.gain : l.tone === "loss" ? T.loss : T.faint, lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: false });
      if (p.points?.length) {
        markers.current.push(createSeriesMarkers(s, p.points.filter((x) => Number.isFinite(x.price)).map((x) => ({
          time: etChartTime(data.times[placeOf(data.times, x.t)]) as Time, position: "atPriceMiddle" as const, price: x.price, shape: "circle" as const, color: T.amber, size: 0.9,
        }))));
      }
    });
    whole();
  }, [data, view, table, JSON.stringify(drawn.map((p) => [p.points, p.lines]))]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(place, [JSON.stringify(marks), place]);

  const zoom = (by: number) => {
    const ts = chart.current?.timeScale(), r = ts?.getVisibleLogicalRange();
    if (!ts || !r) return;
    const mid = read ?? (r.from + r.to) / 2, n = data.times.length;
    const half = Math.min(n / 2, Math.max(4, ((r.to - r.from) / 2) * by));
    const from = Math.max(-0.5, Math.min(mid - half, n - 0.5 - 2 * half));
    ts.setVisibleLogicalRange({ from, to: Math.min(n - 0.5, from + 2 * half) });
  };
  const readAt = (i: number) => {
    const c = chart.current, s = series.current[0];
    const k = Math.max(0, Math.min(data.times.length - 1, i));
    setRead(k);
    const v = data.rows[0]?.[k]?.bar?.[4] ?? data.rows[0]?.find((x) => x.bar)?.bar?.[4];
    if (c && s && v !== undefined) c.setCrosshairPosition(v, etChartTime(data.times[k]) as Time, s);
  };
  const keys = (e: React.KeyboardEvent) => {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.key === "ArrowRight" || e.key === "ArrowLeft") { e.preventDefault(); e.stopPropagation(); readAt((read ?? (e.key === "ArrowRight" ? -1 : data.times.length)) + (e.key === "ArrowRight" ? 1 : -1)); }
    else if (e.key === "+" || e.key === "=") { e.preventDefault(); zoom(0.6); }
    else if (e.key === "-") { e.preventDefault(); zoom(1 / 0.6); }
    else if (e.key === "0") { e.preventDefault(); whole(); }
  };

  if (!drawn.length) return <p className="day-empty" data-testid="no-bars">{panes[0]?.empty ?? "No one-minute prices are stored for this day."}</p>;
  const k = read;
  return (
    <figure className="day" data-testid={testid}>
      <figcaption className="day-bar">
        <span className="day-read" aria-live="off" data-testid="day-read">
          {k === null ? caption ?? "Move over the chart, or focus it and press ← →, to read a price."
            : <><b>{timeNY(data.times[k])}</b>{drawn.map((p, i) => <Reading key={p.id} name={p.name} bar={data.rows[i][k]?.bar ?? null} fmt={p.fmt ?? dollars} />)}</>}
        </span>
        <span className="day-tools" role="group" aria-label="Chart">
          {!table && STEPS.filter((m) => m <= Math.max(first, 5) || m === 15).map((m) => <button key={m} aria-pressed={step === m} onClick={() => setStep(m)} data-testid={`day-step-${m}`}>{m} min</button>)}
          {!table && <button onClick={() => zoom(0.6)} aria-label="Zoom in">+</button>}
          {!table && <button onClick={() => zoom(1 / 0.6)} aria-label="Zoom out" disabled={!zoomed}>−</button>}
          {!table && zoomed && <button onClick={whole} data-testid="day-reset">Whole day</button>}
          <button aria-pressed={table} onClick={() => setTable(!table)} data-testid="day-table">Table</button>
        </span>
      </figcaption>
      {table ? <DayTable panes={drawn} marks={marks} quietDay={quietDay} /> : (
        <div className="day-plot" style={{ height }} tabIndex={0} role="img" onKeyDown={keys}
          aria-label={`${drawn.map((p) => p.name).join(" and ")}, ${step}-minute candles${marks.length ? `, with ${marks.map((m) => m.label).join(", ")}` : ""}. The table button gives the same prices as text.`}>
          <div ref={host} style={{ height }} />
          <div className="day-over" aria-hidden>
            {flags.map((f) => <i key={`${f.text}${f.x}`} style={{ left: f.x }}><span data-side={f.side} style={{ top: 2 + f.row * 15 }}>{f.text}</span></i>)}
            {levels.map((l) => <em key={l.text} data-tone={l.tone} style={{ top: l.y - 17, right: l.right }}>{l.text}</em>)}
            {drawn.length > 1 && drawn.map((p, i) => <b key={p.id} style={{ top: drawn.slice(0, i).reduce((s, q) => s + q.height, 0) + (i ? 6 : 18) }}>{p.name}</b>)}
          </div>
        </div>
      )}
    </figure>
  );
}

function Reading({ name, bar, fmt }: { name: string; bar: Bar | null; fmt: (x: number) => string }) {
  return <span>{name} {bar ? <>{fmt(bar[4])} <em>high {fmt(bar[2])}, low {fmt(bar[3])}, {int(bar[5])} traded</em></> : <em>no trade</em>}</span>;
}

function DayTable({ panes, marks, quietDay }: { panes: DayPane[]; marks: DayMark[]; quietDay: boolean }) {
  const times = grid(panes.map((p) => join(p.bars, 1)), 1);
  const at = panes.map((p) => new Map(join(p.bars, 1).map((b) => [b[0], b])));
  const said = new Map<number, string[]>();
  for (const m of marks) { const t = times[placeOf(times, m.t)]; said.set(t, [...(said.get(t) ?? []), m.label]); }
  return (
    <div className="day-table" tabIndex={0} role="region" aria-label="Prices minute by minute">
      <table>
        <thead><tr><th>New York time</th>{panes.map((p) => <th key={p.id} colSpan={2}>{p.name}, last price and trades</th>)}<th>Mark</th></tr></thead>
        <tbody>
          {times.map((t) => (
            <tr key={t} data-mark={said.has(t) || undefined}>
              <td>{quietDay ? timeNY(t) : xLabel(t)}</td>
              {at.map((m, i) => { const b = m.get(t); return [<td key={`${i}p`} className="r">{b ? (panes[i].fmt ?? dollars)(b[4]) : "no trade"}</td>, <td key={`${i}v`} className="r">{b ? int(b[5]) : ""}</td>]; })}
              <td>{(said.get(t) ?? []).join(", ")}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

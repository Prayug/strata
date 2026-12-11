/* Histogram: how many values fell in each bin, from a stored {edges, counts} (edges has one more entry than counts;
   bin i runs from edges[i] to edges[i+1]). A bin wholly at or above 0 is a gain colour, wholly at or below 0 a loss
   colour, one that straddles 0 the neutral colour. Hover a bin (anywhere in its column) for its range and count;
   "Show as table" gives the same numbers.

   Props
     edges, counts   the stored histogram (BacktestView.histogram, MeasureView.values.histogram, Scope item histogram)
     kind            "money" (default) | "percent" | "number": how the bin edges are written
     valueKind       a statistics measure's unit (MeasureView.value_kind: time, percent, price, points, volume, count);
                     when given it decides how edges are written instead of kind (a time of day is "09:30", not 570)
     one, many       the word for what is counted ("trade", "trades" by default; e.g. "session", "sessions")
     signed          colour by the side of zero (default true); false draws every bin in the neutral colour
     height          px including the axes (default 240)
     table, testid   false to leave out the table twin; data-testid */
import { useMemo } from "react";
import { EChart } from "@/components/charts/EChart";
import { useWidth } from "@/pages/v8/chartkit";
import { int, measureValue, money, moneyAxis, num, pct, pctAxis, valueFormat } from "../format";
import { CHART, ECHARTS_TOOLTIP, T } from "../theme";
import { Problem, Table, TableToggle } from "../ui";

/** What the colours of a signed histogram mean, and which bin spans zero (its range and count, as stored): a grey bar of 23
    trades from -$582 to $120 sat left of the $0 tick and read as 23 losing trades when 18 lost (users r1 #252); nothing said
    what the grey bar was (#277). "" when no bin spans zero. The bins come from the server; the page splits none of them. */
export function straddleNote(bins: { lo: number; hi: number; c: number }[], edge: (v: number) => string, one: string, many: string): string {
  const across = bins.filter((b) => b.lo < 0 && b.hi > 0);
  if (!across.length) return "";
  const word = (c: number) => `${int(c)} ${c === 1 ? one : many}`;
  const said = across.map((b) => `from ${edge(b.lo)} to ${edge(b.hi)}, ${word(b.c)}`).join("; ");
  // the colours named are only those drawn: a chart with no red bar does not explain red
  const loss = bins.some((b) => b.hi <= 0), gain = bins.some((b) => b.lo >= 0);
  const colours = loss && gain ? `Red bars lie wholly below ${edge(0)} and green bars wholly at or above it. `
    : loss ? `Red bars lie wholly below ${edge(0)}. ` : gain ? `Green bars lie wholly at or above ${edge(0)}. ` : "";
  return `${colours}The grey bar spans ${edge(0)} `
    + `(${said}): it holds ${many} on both sides of ${edge(0)}, so it is not a count of losing or of winning ${many}. `
    + "Hover a bar for its range.";
}

export function Histogram({ edges, counts, kind = "money", valueKind, unitLabel, one = "trade", many = "trades", signed = true, height = 240, table = true, testid }: {
  edges: number[];
  counts: number[];
  kind?: "money" | "percent" | "number";
  valueKind?: string | null;
  /** the declared unit of a scaled percent change ("bp"), C-1: printed after every value, never "%" */
  unitLabel?: string | null;
  one?: string;
  many?: string;
  signed?: boolean;
  height?: number;
  table?: boolean;
  testid?: string;
}) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const ok = Array.isArray(edges) && Array.isArray(counts) && counts.length > 0 && edges.length === counts.length + 1;
  const vf = valueKind ? (unitLabel ? { full: measureValue(valueKind, unitLabel), axis: (x: number) => `${num(x, 2)} ${unitLabel}` } : valueFormat(valueKind)) : null;
  const edge = vf ? (v: number) => vf.full(v) : kind === "money" ? money : kind === "percent" ? (v: number) => pct(v) : (v: number) => num(v, 2);
  const axis = vf ? vf.axis : kind === "money" ? moneyAxis : kind === "percent" ? pctAxis : (v: number) => num(v, 2);
  const bins = useMemo(() => (ok ? counts.map((c, i) => ({ lo: edges[i], hi: edges[i + 1], c })) : []), [edges, counts, ok]);
  const option = useMemo(() => {
    if (!bins.length) return {};
    const lo = bins[0].lo, hi = bins[bins.length - 1].hi;
    const plot = Math.max(120, width - 80);
    const binPx = (plot * (bins[0].hi - bins[0].lo)) / Math.max(1e-9, hi - lo);
    const barW = Math.max(1, Math.min(CHART.barMax, binPx - CHART.barGap));
    const color = (b: { lo: number; hi: number }) => (!signed ? T.neutral : b.lo >= 0 ? T.gain : b.hi <= 0 ? T.loss : T.neutral);
    const word = (c: number) => `${int(c)} ${c === 1 ? one : many}`;
    return {
      animation: false,
      grid: { left: 8, right: 16, top: 22, bottom: 8, containLabel: true },
      xAxis: {
        type: "value", min: lo, max: hi, scale: true,
        // times of day on the half hour or the hour from the first edge (09:30, 10:30...), not at 100-minute steps
        interval: valueKind === "time" ? (hi - lo > 240 ? 60 : hi - lo > 60 ? 30 : undefined) : undefined,
        axisLine: { lineStyle: { color: T.grid } }, axisTick: { show: false }, splitLine: { show: false },
        axisLabel: { color: T.axis, fontSize: CHART.tickSize, fontFamily: CHART.font, formatter: axis, hideOverlap: true },
      },
      yAxis: {
        type: "value", minInterval: 1,
        axisLine: { show: false }, axisTick: { show: false },
        splitLine: { lineStyle: { color: T.grid, type: "solid", width: 1 } },
        axisLabel: { color: T.axis, fontSize: CHART.tickSize, fontFamily: CHART.font, formatter: (v: number) => int(v) },
      },
      tooltip: {
        ...ECHARTS_TOOLTIP, trigger: "axis",
        axisPointer: { type: "line", lineStyle: { color: T.faint, width: 1, type: "solid" } },
        formatter: (ps: any) => {
          const p = Array.isArray(ps) ? ps[0] : ps;
          const b = bins[p?.dataIndex];
          return b ? `<div style="color:${T.mute}">From ${edge(b.lo)} to ${edge(b.hi)}</div>${word(b.c)}` : "";
        },
      },
      series: [{
        type: "bar", barWidth: barW, barGap: "0%",
        data: bins.map((b) => ({ value: [(b.lo + b.hi) / 2, b.c], itemStyle: { color: color(b), borderRadius: [CHART.barRadius, CHART.barRadius, 0, 0] } })),
        label: { show: bins.length <= CHART.labelsAtTipsUpTo, position: "top", color: T.paper2, fontSize: 11, fontFamily: CHART.font, formatter: (p: any) => (p.value[1] ? int(p.value[1]) : "") },
        emphasis: { disabled: true },
      }],
    };
  }, [bins, width, signed, kind, valueKind, unitLabel, one, many]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!ok) return <Problem testid="no-histogram">There are no values to count.</Problem>;
  const note = signed ? straddleNote(bins, edge, one, many) : "";
  const chart = (
    <div ref={ref} className="v12-chart" data-testid={testid ?? "histogram"}>
      <EChart option={option} height={height} />
      {note && <p className="v12r-note" data-testid="histogram-straddle">{note}</p>}
    </div>
  );
  if (!table) return chart;
  return (
    <TableToggle chart={chart} table={
      <Table columns={[
        { key: "lo", label: "From", right: true, render: (r) => edge(r.lo) },
        { key: "hi", label: "To", right: true, render: (r) => edge(r.hi) },
        { key: "c", label: many[0].toUpperCase() + many.slice(1), right: true, render: (r) => int(r.c) },
      ]} rows={bins} />
    } />
  );
}

export default Histogram;

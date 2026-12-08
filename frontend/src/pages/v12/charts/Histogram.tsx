/* Histogram: how many values fell in each bin, from a stored {edges, counts} (edges has one more entry than counts;
   bin i runs from edges[i] to edges[i+1]). A bin wholly at or above 0 is a gain colour, wholly at or below 0 a loss
   colour, one that straddles 0 the neutral colour. Hover a bin (anywhere in its column) for its range and count;
   "Show as table" gives the same numbers.

   Props
     edges, counts   the stored histogram (BacktestView.histogram, MeasureView.values.histogram, Scope item histogram)
     kind            "money" (default) | "percent" | "number": how the bin edges are written
     one, many       the word for what is counted ("trade", "trades" by default; e.g. "session", "sessions")
     signed          colour by the side of zero (default true); false draws every bin in the neutral colour
     height          px including the axes (default 240)
     table, testid   false to leave out the table twin; data-testid */
import { useMemo } from "react";
import { EChart } from "@/components/charts/EChart";
import { useWidth } from "@/pages/v8/chartkit";
import { int, money, moneyAxis, num, pct, pctAxis } from "../format";
import { CHART, ECHARTS_TOOLTIP, T } from "../theme";
import { Problem, Table, TableToggle } from "../ui";

export function Histogram({ edges, counts, kind = "money", one = "trade", many = "trades", signed = true, height = 240, table = true, testid }: {
  edges: number[];
  counts: number[];
  kind?: "money" | "percent" | "number";
  one?: string;
  many?: string;
  signed?: boolean;
  height?: number;
  table?: boolean;
  testid?: string;
}) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const ok = Array.isArray(edges) && Array.isArray(counts) && counts.length > 0 && edges.length === counts.length + 1;
  const edge = kind === "money" ? money : kind === "percent" ? (v: number) => pct(v) : (v: number) => num(v, 2);
  const axis = kind === "money" ? moneyAxis : kind === "percent" ? pctAxis : (v: number) => num(v, 2);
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
  }, [bins, width, signed, kind, one, many]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!ok) return <Problem testid="no-histogram">There are no values to count.</Problem>;
  const chart = <div ref={ref} className="v12-chart" data-testid={testid ?? "histogram"}><EChart option={option} height={height} /></div>;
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

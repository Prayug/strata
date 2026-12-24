/* A histogram of what single trades made, drawn on a value range given from outside, so that several of them (one per
   strategy, side by side) share their x-range and can be read against each other. The same look as charts/Histogram.tsx
   (a bin wholly at or above 0 in the gain colour, wholly at or below 0 in the loss colour, one across 0 neutral; hover a
   column for its range and count), which cannot take a range of its own. No table twin here: the comparison page gives
   one table for all of them.

   Props: edges, counts (a stored {edges, counts}); xMin, xMax (the shared range); height (default 190); testid */
import { useMemo } from "react";
import { EChart } from "@/components/charts/EChart";
import { useWidth } from "@/pages/v8/chartkit";
import { int, money, moneyAxis } from "@/pages/v12/format";
import { CHART, ECHARTS_TOOLTIP, T } from "@/pages/v12/theme";
import { Problem } from "@/pages/v12/ui";
import { straddleNote } from "@/pages/v12/charts/Histogram";

export function SharedHistogram({ edges, counts, xMin, xMax, height = 190, testid }: {
  edges: number[]; counts: number[]; xMin: number; xMax: number; height?: number; testid?: string;
}) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const ok = Array.isArray(edges) && Array.isArray(counts) && counts.length > 0 && edges.length === counts.length + 1;
  const bins = useMemo(() => (ok ? counts.map((c, i) => ({ lo: edges[i], hi: edges[i + 1], c })) : []), [edges, counts, ok]);
  const option = useMemo(() => {
    if (!bins.length) return {};
    const plot = Math.max(120, width - 70);
    const binPx = (plot * (bins[0].hi - bins[0].lo)) / Math.max(1e-9, xMax - xMin);
    const barW = Math.max(1, Math.min(CHART.barMax, binPx - CHART.barGap));
    const color = (b: { lo: number; hi: number }) => (b.lo >= 0 ? T.gain : b.hi <= 0 ? T.loss : T.neutral);
    return {
      animation: false,
      grid: { left: 8, right: 14, top: 14, bottom: 6, containLabel: true },
      xAxis: {
        type: "value", min: xMin, max: xMax, scale: true,
        axisLine: { lineStyle: { color: T.grid } }, axisTick: { show: false }, splitLine: { show: false },
        axisLabel: { color: T.axis, fontSize: CHART.tickSize, fontFamily: CHART.font, formatter: moneyAxis, hideOverlap: true },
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
          return b ? `<div style="color:${T.mute}">From ${money(b.lo)} to ${money(b.hi)}</div>${int(b.c)} ${b.c === 1 ? "trade" : "trades"}` : "";
        },
      },
      series: [{
        type: "bar", barWidth: barW, barGap: "0%",
        data: bins.map((b) => ({ value: [(b.lo + b.hi) / 2, b.c], itemStyle: { color: color(b), borderRadius: [CHART.barRadius, CHART.barRadius, 0, 0] } })),
        emphasis: { disabled: true },
      }],
    };
  }, [bins, width, xMin, xMax]);
  if (!ok) return <Problem testid="no-histogram">There are no trades to count here.</Problem>;
  // which bar spans $0 and what the colours mean, as on the single histogram (users r1 #252, #277)
  const note = straddleNote(bins, money, "trade", "trades");
  return (
    <div ref={ref} className="v12-chart" data-testid={testid ?? "shared-histogram"}>
      <EChart option={option} height={height} />
      {note && <p className="v12r-note" data-testid="histogram-straddle">{note}</p>}
    </div>
  );
}


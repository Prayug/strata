/* Bars: a small number of labelled bars with the value at each tip (when there are twelve or fewer). For "50.9% against
   54.0%", rates by year, a few strategies side by side. Hover a bar (anywhere in its row or column) for its value and
   note; "Show as table" gives the same numbers.

   Props
     items        [{key?, label, value, color?, note?}]: value null draws no bar ("—" in the table). color: a series colour
                  from theme.ts (seriesColor(i) of the thing the bar stands for); without one the bar is coloured by
                  its sign when `signed`, else neutral. Text is never drawn in a series colour.
     orientation  "horizontal" (default: labels on the left, bars to the right) or "vertical"
     kind         "percent" (default) | "money" | "number": how values and ticks are written; format overrides it
     signed       colour bars without their own colour gain/loss by the sign of the value (default false)
     reference    {value, label}: a hairline across the bars (e.g. the 50% of a coin toss, or a baseline rate)
     min, max     fix the value axis (e.g. 0 and 100 for rates); by default it fits the values and includes 0
     height       px including axes (default: 40 px a bar plus the axis for horizontal, 260 for vertical)
     valueLabel   the heading of the value column in the table (default "Value")
     table, testid */
import { useMemo } from "react";
import { EChart } from "@/components/charts/EChart";
import { money, moneyAxis, num, pct, pctAxis } from "../format";
import { alpha, CHART, ECHARTS_TOOLTIP, T, toneColor } from "../theme";
import { Problem, Table, TableToggle } from "../ui";

export interface BarItem { key?: string; label: string; value: number | null; color?: string; note?: string }

export function Bars({ items, orientation = "horizontal", kind = "percent", format, signed = false, reference, min, max, height, valueLabel = "Value", table = true, testid }: {
  items: BarItem[];
  orientation?: "horizontal" | "vertical";
  kind?: "percent" | "money" | "number";
  format?: (v: number) => string;
  signed?: boolean;
  reference?: { value: number; label: string } | null;
  min?: number;
  max?: number;
  height?: number;
  valueLabel?: string;
  table?: boolean;
  testid?: string;
}) {
  const fmt = format ?? (kind === "money" ? money : kind === "percent" ? (v: number) => pct(v) : (v: number) => num(v, 2));
  const axisFmt = kind === "money" ? moneyAxis : kind === "percent" ? pctAxis : (v: number) => num(v, 2);
  const horizontal = orientation === "horizontal";
  const h = height ?? (horizontal ? Math.max(90, items.length * 40 + 44) : 260);
  const option = useMemo(() => {
    const color = (it: BarItem) => it.color ?? (signed ? toneColor(it.value) : T.neutral);
    const r = CHART.barRadius;
    const radius = (v: number) => (horizontal ? (v >= 0 ? [0, r, r, 0] : [r, 0, 0, r]) : v >= 0 ? [r, r, 0, 0] : [0, 0, r, r]);
    const tip = items.length <= CHART.labelsAtTipsUpTo;
    // horizontal bars read from the top: ECharts puts the first category at the bottom, so the list is reversed
    const list = horizontal ? [...items].reverse() : items;
    const cat = {
      type: "category", data: list.map((x) => x.label),
      axisLine: { lineStyle: { color: T.grid } }, axisTick: { show: false },
      // every year is labelled (users r2 B7): many upright bars turn their labels 45 degrees instead of hiding every other one
      axisLabel: { color: T.paper2, fontSize: horizontal || items.length <= 12 ? 12 : 11, fontFamily: CHART.font, width: horizontal ? 200 : 110, overflow: "truncate", interval: 0, rotate: !horizontal && items.length > 12 ? 45 : 0, hideOverlap: false },
    };
    const val = {
      type: "value", min, max, scale: false,
      axisLine: { show: false }, axisTick: { show: false },
      splitLine: { lineStyle: { color: T.grid, type: "solid", width: 1 } },
      axisLabel: { color: T.axis, fontSize: CHART.tickSize, fontFamily: CHART.font, formatter: axisFmt, hideOverlap: true },
    };
    return {
      animation: false,
      // a reference line across upright bars is named past the right end of the plot, clear of the last bar's own label
      grid: { left: 8, right: tip && horizontal ? 64 : reference && !horizontal && reference.label ? Math.min(150, 16 + Math.ceil(6.3 * reference.label.length)) : 20,
        top: (tip && !horizontal) || (reference && horizontal) ? 30 : 12, bottom: 8, containLabel: true },
      xAxis: horizontal ? val : cat,
      yAxis: horizontal ? cat : val,
      tooltip: {
        ...ECHARTS_TOOLTIP, trigger: "axis", axisPointer: { type: "shadow", shadowStyle: { color: alpha(T.paper, 0.04) } },
        formatter: (ps: any) => {
          const p = Array.isArray(ps) ? ps[0] : ps;
          const it = list[p?.dataIndex];
          if (!it) return "";
          return `<div style="color:${T.mute}">${esc(it.label)}</div>${it.value === null ? "—" : fmt(it.value)}${it.note ? `<div style="color:${T.paper2};white-space:normal;max-width:260px">${esc(it.note)}</div>` : ""}`;
        },
      },
      series: [{
        type: "bar", barMaxWidth: CHART.barMax, barCategoryGap: "30%",
        data: list.map((it) => ({ value: it.value, itemStyle: { color: color(it), borderRadius: radius(it.value ?? 0) } })),
        label: {
          show: tip, color: T.paper2, fontSize: 12, fontFamily: CHART.font,
          position: horizontal ? "right" : "top", distance: 6,
          formatter: (p: any) => (p.value === null || p.value === undefined ? "" : fmt(p.value)),
        },
        labelLayout: (p: any) => {
          // a negative bar has its label at its own tip, on the other side
          const it = list[p.dataIndex];
          if (!it || it.value === null || it.value >= 0) return {};
          return horizontal ? { x: p.rect.x - 6, align: "right" } : { y: p.rect.y + p.rect.height + 14 };
        },
        emphasis: { disabled: true },
        markLine: reference ? {
          silent: true, symbol: "none", animation: false,
          lineStyle: { color: T.paper2, width: 1, type: "solid" },
          label: { color: T.mute, fontSize: 11, fontFamily: CHART.font, formatter: reference.label, position: "end" },
          data: [horizontal ? { xAxis: reference.value } : { yAxis: reference.value }],
        } : undefined,
      }],
    };
  }, [items, horizontal, kind, signed, reference, min, max]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!items.length) return <Problem testid="no-bars">There is nothing to compare.</Problem>;
  const chart = <div className="v12-chart" data-testid={testid ?? "bars"}><EChart option={option} height={h} /></div>;
  if (!table) return chart;
  return (
    <TableToggle chart={chart} table={
      <Table columns={[
        { key: "label", label: "" },
        { key: "value", label: valueLabel, right: true, render: (r) => (r.value === null ? "—" : fmt(r.value)) },
        ...(items.some((x) => x.note) ? [{ key: "note", label: "Note" }] : []),
      ]} rows={items} rowKey={(r, i) => r.key ?? i} />
    } />
  );
}

const esc = (s: string) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]!));

export default Bars;

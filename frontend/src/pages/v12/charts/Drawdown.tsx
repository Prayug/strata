/* Drawdown: how far the account (or a running profit) stood below its earlier peak, day by day, as its own pane.
   Drawn as a loss-coloured line with a 10% wash between it and 0; the value axis always reaches 0 (the peak).
   Put it directly under a TimeSeries of the same dates and give both the same `link` (useTimeLink()) to share the time
   range and the crosshair; give both the same `reserveRight` when the chart above has end labels (2 to 4 lines).

   Props
     points        [[date, value <= 0], ...]: the stored fall (BacktestView.drawdown is in percent below the earlier peak)
     equity        instead of points: [[date, account value or cumulative profit]]; the fall is worked out from it
     mode          "percent" (default) or "dollars": what the values are (with `equity`, what to work out)
     name          the word for one value in the tooltip and the table (default "Below the earlier peak")
     height        px including the time axis (default 150)
     link, reserveRight, table, testid   as in TimeSeries */
import { useMemo } from "react";
import { T } from "../theme";
import { TimeSeries, type TimeLink } from "./TimeSeries";

/** The fall from the earlier peak of a running value: in percent of the peak, or in dollars. */
export function drawdownOf(equity: [string, number][], mode: "percent" | "dollars" = "percent"): [string, number][] {
  let peak = Number.NEGATIVE_INFINITY;
  return equity.map(([d, v]) => {
    if (!Number.isFinite(v)) return [d, NaN];
    peak = Math.max(peak, v);
    if (mode === "dollars") return [d, v - peak];
    return [d, peak > 0 ? (v / peak - 1) * 100 : 0];
  });
}

export function Drawdown({ points, equity, mode = "percent", name = "Below the earlier peak", height = 150, link, reserveRight, table, testid }: {
  points?: [string, number][];
  equity?: [string, number][];
  mode?: "percent" | "dollars";
  name?: string;
  height?: number;
  link?: TimeLink;
  reserveRight?: number;
  table?: boolean;
  testid?: string;
}) {
  const series = useMemo(() => {
    const pts = points ?? (equity ? drawdownOf(equity, mode) : []);
    return [{ id: "drawdown", name, color: T.loss, points: pts.map(([d, v]) => [d, Number.isFinite(v) ? Math.min(0, v) : null] as [string, number | null]) }];
  }, [points, equity, mode, name]);
  return (
    <TimeSeries series={series} kind={mode === "dollars" ? "money" : "percent"} wash washTo={0} includeZero height={height}
      link={link} reserveRight={reserveRight} table={table} testid={testid ?? "drawdown"} />
  );
}

export default Drawdown;

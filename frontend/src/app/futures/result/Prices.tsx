/* The bars of one trading day around what happened in it, on the same day chart as every other result. A trade decided in minutes
   would be lost in a 23-hour day, so the chart opens on the half hour before and the half hour after it. */
import { useState } from "react";
import { useDayBars } from "@/pages/v13/futures/api";
import { DayChart, type DayMark, type DayPane } from "../../charts/DayChart";

/** A futures price is index points, not dollars: "25,237.25". */
export const level = (x: number | null | undefined) => (typeof x === "number" && Number.isFinite(x) ? x.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : "—");

export function Prices({ id, date, marks, points = [], lines = [], view, around, height = 330 }: {
  id: string; date: string; marks: DayMark[]; points?: DayPane["points"]; lines?: DayPane["lines"]; view: string;
  /** the first and the last moment that matter; left out: the whole day */
  around?: [number, number] | null; height?: number;
}) {
  const q = useDayBars(id, date), [whole, setWhole] = useState(false);
  if (q.isError) return <p className="note warn" role="alert">The prices of this day could not be read: {(q.error as Error).message} <button className="lnk" onClick={() => q.refetch()}>Try again</button></p>;
  if (!q.data) return <p className="note" aria-busy style={{ height }}>Reading the prices…</p>;
  const all = q.data.bars as unknown as DayPane["bars"], cut = !whole && around;
  const bars = cut ? all.filter((b) => b[0] >= around[0] - 1800 && b[0] <= around[1] + 1800) : all;
  return (
    <>
      <DayChart panes={[{ id: "f", name: q.data.symbol, bars, height, fmt: level, points, lines, empty: "No bars are stored for this day." }]} marks={marks} view={`${view}:${whole}`} step={q.data.bar_minutes} testid="futures-day-candles"
        caption={<>{q.data.symbol}, {q.data.bar_minutes}-minute bars, New York time.</>} />
      {around && bars.length < all.length + (whole ? 1 : 0) && (
        <p className="note"><button className="lnk quiet" onClick={() => setWhole(!whole)} data-testid="futures-day-zoom">{whole ? "Only the hours around it" : "The whole trading day"}</button></p>
      )}
    </>
  );
}

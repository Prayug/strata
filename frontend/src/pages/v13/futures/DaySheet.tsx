// V13: the bars of one trade date around a futures trade or a study row, as a candle chart in the side sheet.
import { useState, type ReactNode } from "react";
import { Candles, type CandleMark } from "@/pages/v12/charts/Candles";
import { Problem, Sheet, Loading } from "@/pages/v12/ui";
import { date as fmtDate } from "@/pages/v12/format";
import { useDayBars } from "./api";
import { level, useMyZone, zoneGapWords } from "./common";

export function DaySheet({ rid, day, title, markers = [], lines = [], children, onClose }: {
  rid: string; day: string; title: ReactNode; markers?: CandleMark[]; lines?: { price: number; label?: string }[]; children?: ReactNode; onClose: () => void;
}) {
  const q = useDayBars(rid, day);
  const d = q.data;
  const mine = useMyZone();
  // users r1 #249, #256, #286: a trade decided in minutes was lost in a 23-hour chart. With markers, the chart opens on the hour before
  // the first and the hour after the last (the same stored bars, fewer drawn); one click shows the whole trade date.
  const [whole, setWhole] = useState(false);
  const ts = markers.map((m) => m.t).filter((t) => Number.isFinite(t));
  const lo = ts.length ? Math.min(...ts) - 3600 : -Infinity, hi = ts.length ? Math.max(...ts) + 3600 : Infinity;
  const bars = d ? (whole || !ts.length ? d.bars : d.bars.filter((b) => b[0] >= lo && b[0] <= hi)) : [];
  const cut = !!d && bars.length < d.bars.length;
  return (
    <Sheet title={title} onClose={onClose} testid="futures-day-sheet">
      {children}
      {q.isError ? (
        <Problem error={q.error} what="The bars of this trade date could not be read; the result itself is unchanged." />
      ) : (
        <Loading loading={q.isLoading} text={`Reading the bars of ${fmtDate(day)}…`}>
          {d && (
            <>
              <p className="v12-chart-note" data-testid="futures-day-source">
                {d.series} from {d.provider}, {d.bar_minutes}-minute bars of trade date {fmtDate(d.trade_date)} (18:00 New York the evening before to
                17:00), times in New York{mine !== "America/New_York" ? ` (${zoneGapWords(`${d.trade_date}T17:00:00Z`, mine)} on this date)` : ""}. {d.bars.length >= 1500 ? "Only the first 1,500 bars are drawn." : ""}
                {ts.length > 0 && (cut || whole) && (
                  <>{" "}{whole ? "The whole trade date is drawn." : `Drawn: the hour before the entry to the hour after the exit (${bars.length} of ${d.bars.length} bars).`}{" "}
                    <button className="fut-link" onClick={() => setWhole(!whole)} data-testid="futures-day-zoom">{whole ? "Show the trade's hours only" : "Show the whole trade date"}</button></>
                )}
              </p>
              <Candles bars={bars} markers={markers} priceLines={lines} height={340} emptyText="No bars are stored for this trade date." testid="futures-day-candles"
                priceFormat={level} />
            </>
          )}
        </Loading>
      )}
    </Sheet>
  );
}

export default DaySheet;

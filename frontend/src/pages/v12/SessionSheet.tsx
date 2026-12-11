/* One session's one-minute candles in the side sheet (props {symbol, date, marks, onClose} as before, plus optional
   ones): the stored bars of the regular session (GET /api/lib/bars), the day's open, high, low, close and change in one
   plain line, the marks it was given drawn on the chart, and "Previous day" / "Next day" that move through the list it
   was opened from when the caller passes onPrev / onNext (the left and right arrow keys do the same).
     note      a line under the title (e.g. how the study counted this session)
     position  where this session is in the caller's list ("12 of 2,720")
   The day's figures are read off the stored bars: open = the first bar's open, high and low over all bars, close = the
   last bar's close, change against the previous session's stored close (or, when there is none, against the open). A session
   with no one-minute bars (before the minute history began) shows the server's daily record of it instead, when it sends
   one, and says that it has no candles: before, the sheet showed only "no bars" and nothing on why the day counted. */
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";
import { useBars, type BarsResponse, type BarsResponseWithDay } from "./api";
import { Candles, type CandleMark } from "./charts/Candles";
import { date as fmtDate, price, pctSigned } from "./format";
import { Loading, Problem, Sheet } from "./ui";

export default function SessionSheet({ symbol, date, marks, onClose, onPrev, onNext, note, position }: {
  symbol: string;
  date: string;
  marks?: CandleMark[];
  onClose: () => void;
  onPrev?: () => void;
  onNext?: () => void;
  note?: ReactNode;
  position?: string;
}) {
  const q = useBars(symbol, date);
  // keep the day on screen (dimmed) while the next one loads
  const last = useRef<BarsResponse | null>(null);
  if (q.data) last.current = q.data;
  const shown = q.data ?? last.current;
  const stale = !q.data && !!shown;

  const nav = useRef({ onPrev, onNext });
  nav.current = { onPrev, onNext };
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable)) return;
      if (e.key === "ArrowLeft" && nav.current.onPrev) { e.preventDefault(); nav.current.onPrev(); }
      if (e.key === "ArrowRight" && nav.current.onNext) { e.preventDefault(); nav.current.onNext(); }
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);

  const arrows = (onPrev || onNext) ? (
    <div className="v12r-arrows">
      <button className="v12-quiet" onClick={onPrev} disabled={!onPrev} aria-label="Previous day" title="Previous day (left arrow)"
        data-testid="session-prev">
        <ChevronLeft size={16} /><span>Previous day</span>
      </button>
      <button className="v12-quiet" onClick={onNext} disabled={!onNext} aria-label="Next day" title="Next day (right arrow)"
        data-testid="session-next">
        <span>Next day</span><ChevronRight size={16} />
      </button>
    </div>
  ) : null;

  return (
    <Sheet title={`${symbol}, ${fmtDate(date)}`} onClose={onClose} testid="session-sheet" aside={arrows}>
      {(note || position) && (
        <p className="v12r-sheet-note">
          {note}
          {position && <span className="mute">{note ? " " : ""}({position} in the list)</span>}
        </p>
      )}
      {q.isError && !stale && <Problem error={q.error} what="This session's bars could not be read." />}
      <Loading loading={q.isLoading && !shown} text="Reading the session's bars…">
        {shown && (
          <div className={stale ? "v12-loading" : "v12-ready"}>
            <DayLine r={shown} />
            <div className="mt-5">
              <Candles bars={shown.bars} markers={stale ? [] : marks ?? []}
                priceLines={shown.previous_close !== null && shown.previous_close !== undefined
                  ? [{ price: shown.previous_close, label: "previous close" }] : []}
                emptyText={(shown as BarsResponseWithDay).day
                  ? "No one-minute bars are stored for this session, so there are no candles to draw; the line above is its daily record."
                  : "No one-minute bars are stored for this session."} testid="session-candles" />
            </div>
          </div>
        )}
      </Loading>
    </Sheet>
  );
}

/** "Open $484.63, high $487.02, low $483.90, close $486.13: +0.67% (+$3.25) from the previous close of $482.88." */
export function DayLine({ r }: { r: BarsResponse }) {
  const bars = [...(r.bars ?? [])].filter((b) => Array.isArray(b) && Number.isFinite(b[0])).sort((a, b) => a[0] - b[0]);
  const day = (r as BarsResponseWithDay).day;
  const fromDay = !bars.length && !!day && [day.open, day.high, day.low, day.close].every((x) => typeof x === "number" && Number.isFinite(x));
  if (!bars.length && !fromDay) return null;
  let open: number, close: number, high = -Infinity, low = Infinity;
  if (fromDay) {
    ({ open, close, high, low } = day!);
  } else {
    open = bars[0][1];
    close = bars[bars.length - 1][4];
    for (const b of bars) { if (b[2] > high) high = b[2]; if (b[3] < low) low = b[3]; }
  }
  const prev = typeof r.previous_close === "number" && Number.isFinite(r.previous_close) && r.previous_close > 0 ? r.previous_close : null;
  const from = prev ?? open;
  const ch = close - from;
  const chp = from ? (100 * ch) / from : null;
  const tone = ch > 0 ? "gain" : ch < 0 ? "loss" : "";
  return (
    <p className="v12r-dayline" data-testid="session-day">
      Open {price(open)}, high {price(high)}, low {price(low)}, close {price(close)}:{" "}
      <span className={tone}>{pctSigned(chp, 2)} ({ch > 0 ? "+" : ""}{price(ch)})</span>{" "}
      {prev !== null ? `from the previous close of ${price(prev)}.` : "from the open (the previous close is not stored)."}
    </p>
  );
}

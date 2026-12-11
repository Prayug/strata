/* One session's one-minute candles in the side sheet (props {symbol, date, marks, onClose} as before, plus optional
   ones): the stored bars of the regular session (GET /api/lib/bars), the day's open, high, low, close and change in one
   plain line, the marks it was given drawn on the chart, and "Previous in list" / "Next in list" that move through the list
   it was opened from when the caller passes onPrev / onNext (the left and right arrow keys do the same). They were called
   "Previous day" / "Next day" and jumped over trading days in a filtered list (users r2 A12).
     note      a line under the title (e.g. how the study counted this session)
     position  where this session is in the caller's list ("12 of 2,720")
   The day's figures are read off the stored bars: open = the first bar's open, high and low over all bars, and the last
   one-minute bar's close, each labelled so; where the server sends the session's daily record its official close is given
   too, and the change is the official close against the previous session's official close (or, when there is none,
   against the open). Before, "close" was the last bar's close and the change used the official closes, so the two did not
   reproduce each other and neither was named (users r2 A12, D11). A session
   with no one-minute bars (before the minute history began) shows the server's daily record of it instead, when it sends
   one, and says that it has no candles: before, the sheet showed only "no bars" and nothing on why the day counted. */
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";
import { useBars, type BarsResponse, type BarsResponseWithDay } from "./api";
import { Candles, type CandleMark } from "./charts/Candles";
import { date as fmtDate, price, pctSigned } from "./format";
import { Loading, Problem, Sheet } from "./ui";

export default function SessionSheet({ symbol, date, marks, onClose, onPrev, onNext, note, position, detail }: {
  symbol: string;
  date: string;
  marks?: CandleMark[];
  onClose: () => void;
  onPrev?: () => void;
  onNext?: () => void;
  note?: ReactNode;
  position?: string;
  /** what the caller knows of this session beyond the candles (the study's later days, when the server sends them) */
  detail?: ReactNode;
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
      <button className="v12-quiet" onClick={onPrev} disabled={!onPrev} aria-label="Previous in list"
        title="The previous session in the list below, not always the previous trading day (left arrow)" data-testid="session-prev">
        <ChevronLeft size={16} /><span>Previous in list</span>
      </button>
      <button className="v12-quiet" onClick={onNext} disabled={!onNext} aria-label="Next in list"
        title="The next session in the list below, not always the next trading day (right arrow)" data-testid="session-next">
        <span>Next in list</span><ChevronRight size={16} />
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
      {detail}
      {q.isError && !stale && <Problem error={q.error} what="This session's bars could not be read." />}
      <Loading loading={q.isLoading && !shown} text="Reading the session's bars…">
        {shown && (
          <div className={stale ? "v12-loading" : "v12-ready"}>
            <DayLine r={shown} />
            <div className="mt-5">
              <Candles bars={shown.bars} markers={stale ? [] : marks ?? []}
                priceLines={shown.previous_close !== null && shown.previous_close !== undefined
                  ? [{ price: shown.previous_close, label: "previous official close" }] : []}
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

/** "One-minute bars: open $484.63, high $487.02, low $483.90, last bar's close $486.10. Official close $486.13: +0.67% (+$3.25)
    from the previous official close of $482.88." Without a daily record: the change from the last bar's close, said so. */
export function DayLine({ r }: { r: BarsResponse }) {
  const bars = [...(r.bars ?? [])].filter((b) => Array.isArray(b) && Number.isFinite(b[0])).sort((a, b) => a[0] - b[0]);
  const day = (r as BarsResponseWithDay).day;
  const fromDay = !bars.length && !!day && [day.open, day.high, day.low, day.close].every((x) => typeof x === "number" && Number.isFinite(x));
  if (!bars.length && !fromDay) return null;
  const official = !!day && typeof day.close === "number" && Number.isFinite(day.close) ? day.close : null;
  let open: number, close: number, high = -Infinity, low = Infinity;
  if (fromDay) {
    ({ open, close, high, low } = day!);
  } else {
    open = bars[0][1];
    close = bars[bars.length - 1][4];
    for (const b of bars) { if (b[2] > high) high = b[2]; if (b[3] < low) low = b[3]; }
  }
  const prev = typeof r.previous_close === "number" && Number.isFinite(r.previous_close) && r.previous_close > 0 ? r.previous_close : null;
  // the change is between two closes of the same kind: the official close against the previous official close
  const end = official ?? close;
  const from = prev ?? open;
  const ch = end - from;
  const chp = from ? (100 * ch) / from : null;
  const tone = ch > 0 ? "gain" : ch < 0 ? "loss" : "";
  const change = <span className={tone}>{pctSigned(chp, 2)} ({ch > 0 ? "+" : ""}{price(ch)})</span>;
  const since = prev !== null ? `from the previous official close of ${price(prev)}.` : "from the open (the previous close is not stored).";
  return (
    <p className="v12r-dayline" data-testid="session-day">
      {fromDay
        ? <>Daily record: open {price(open)}, high {price(high)}, low {price(low)}, official close {price(close)}: {change} {since}</>
        : <>
            One-minute bars: open {price(open)}, high {price(high)}, low {price(low)}, last one-minute bar's close {price(close)}.{" "}
            {official !== null
              ? <>Official close {price(official)}: {change} {since}</>
              : <>The official close is not stored; from the last one-minute bar's close: {change} {since}</>}
          </>}
    </p>
  );
}

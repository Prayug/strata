/* The part of a result page under its conclusion, for a futures result: read from its own record, drawn like every other result. */
import type { ResultView } from "@/pages/v12/api";
import { useFuturesResult } from "@/pages/v13/futures/api";
import "../futures.css";
import { StudyBody } from "./Study";
import { TradesBody } from "./Trades";

export function FuturesBody({ v }: { v: ResultView }) {
  const q = useFuturesResult(v.id), r = q.data;
  if (q.isError) return <p className="note warn" role="alert" data-testid="futures-result-problem">The days behind this result could not be read: {(q.error as Error).message} <button className="lnk" onClick={() => q.refetch()}>Try again</button></p>;
  if (!r) return <p className="note" aria-busy>Reading the days behind it…</p>;
  if (r.empty) return <p className="note" data-testid="futures-empty">{r.empty_lead || "Nothing qualified, so there is no figure to report."}</p>;
  return r.kind === "backtest" ? <TradesBody v={v} r={r} /> : <StudyBody r={r} />;
}

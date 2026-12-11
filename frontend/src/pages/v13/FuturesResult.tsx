// V13: the result page of a futures study or backtest, answer first. Result.tsx (/r/:id) hands over the library's view when it
// says asset_class "future"; this page reads the rest from /api/futures/results/{id} (trades, rows, groups, times in both zones).
// It renders inside Result.tsx's <Page>, so it draws no page of its own.
import { useParams } from "react-router-dom";
import { Prose, Problem, Loading } from "@/pages/v12/ui";
import { useFuturesResult } from "./futures/api";
import { BacktestPage } from "./futures/BacktestPage";
import { StudyPage } from "./futures/StudyPage";
import { CalculatedSection, ZonePicker } from "./futures/common";
import "./futures/futures.css";

const hasDigit = (s: string | null | undefined) => !!s && /\d/.test(s);

export default function FuturesResult({ view }: { view: unknown }) {
  const params = useParams();
  const v = (view && typeof view === "object" ? view : {}) as { id?: string; result_id?: string; question?: string | null };
  const id = v.id || v.result_id || params.id;
  const q = useFuturesResult(id);
  const r = q.data;
  if (q.isError) return <Prose><Problem error={q.error} what="The futures result could not be read. Reload the page; if it stays, open the library and choose it again." testid="futures-result-problem" /></Prose>;
  if (!r) return <Loading loading text="Reading the futures result…" />;
  const confirmed = r.status === "confirmed";
  // nothing qualified and every check passed (status "empty", w6-FIELDS): the server's lead says so and why; it is no withheld result
  const empty = !confirmed && !!r.empty;
  return (
    <div data-testid="futures-result">
      <Prose>
        <p className="v12r-asked" data-testid="result-question">{r.question || v.question || "(no question was recorded)"}</p>
        <h1 className="v12r-lead" data-testid="futures-result-lead">
          {confirmed ? r.headline : empty ? (r.empty_lead || r.headline || "Nothing qualified, so there is no figure to report.")
            : `This result is withheld: ${hasDigit(r.unconfirmed_note) ? "it was not confirmed, so it has no figures." : r.unconfirmed_note ?? "it was not confirmed, so it has no figures."}`}
        </h1>
        {confirmed && r.kind === "backtest" && r.sample.short_history && <p className="v12-under">Short history: {r.sample.in_period} trade dates.</p>}
        {confirmed && <ZonePicker at={r.period?.last ? `${r.period.last}T17:00:00Z` : null} />}
      </Prose>
      {!confirmed ? (
        <CalculatedSection r={r} withheld={!empty} />
      ) : r.kind === "backtest" ? <BacktestPage r={r} /> : <StudyPage r={r} />}
    </div>
  );
}

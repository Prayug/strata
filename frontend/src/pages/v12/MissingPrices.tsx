/* A backtest withheld because recorded option prices its trades needed were never downloaded.
   Says what is missing and what fetching it takes (GET /api/plan/results/{id}/missing: nothing is downloaded by looking),
   and offers to fetch exactly those prices and run the plan again (POST .../fill starts a job; its progress comes from the
   job stream and it can be stopped). The new result is a new record with its own page: this one is never changed.
   Once the prices are stored, the same route says which result the plan was run again as (the new record names this one),
   or, when it has not been run again (the run failed, or the prices arrived another way), offers to run it again. */
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError, queryClient, useJob, useRun, type JobState } from "@/lib/api";

interface Estimate {
  pairs: number; requests: number; est_seconds: number; source: string | null; label: string | null; possible: boolean;
  why_not: string | null; sessions: number; pairs_to_fetch: number; outside_window: number;
}
interface Missing {
  result_id: string; symbol: string; pairs_needed: number; pairs_missing: number; trades_affected: number; sessions: number;
  contracts: number; first: string | null; last: string | null; estimate: Estimate | null; what: string; job?: string | null;
  stored_since?: boolean; run_again_as?: { result_id: string; status: string | null } | null; can_run_again?: boolean;
}
interface Fetched { pairs_ok?: number; pairs_empty?: number; pairs_failed?: number; pairs_unavailable?: number; errors?: string[] }
interface Outcome {
  result_id?: string | null; status?: string | null; message?: string | null; pairs_missing_before?: number; pairs_missing_after?: number;
  fetched?: Fetched | null;
}
const days = (n: number) => `${n.toLocaleString("en-US")} contract-day${n === 1 ? "" : "s"}`;

const said = (e: unknown) => (e instanceof ApiError ? e.message : e instanceof Error ? e.message : String(e));

export default function MissingPrices({ id }: { id: string }) {
  const key = ["v12", "missing", id];
  const q = useQuery({ queryKey: key, queryFn: () => api.get<Missing>(`/api/plan/results/${id}/missing`), retry: false, staleTime: 0 });
  const [job, setJob] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [ended, setEnded] = useState<{ state: JobState; outcome: Outcome | null } | null>(null);
  const [before, setBefore] = useState<number | null>(null);  // contract-days missing when this panel started the fetch

  // a fetch started earlier (another tab, or before a reload) is followed, not started twice
  useEffect(() => { if (q.data?.job && !job && !ended) setJob(q.data.job); }, [q.data?.job, job, ended]);

  // Live progress comes from the job's stream. How it ended (and what it made) is read from the job's own record, which is
  // also asked for every two seconds while it runs, so a dropped stream cannot leave this panel waiting for ever.
  const live = useJob(job);
  const run = useRun(job ?? undefined, true);
  useEffect(() => {
    const r = run.data;
    if (!job || !r || r.id !== job || !["done", "error", "cancelled"].includes(r.status)) return;
    setEnded({ state: { id: job, status: r.status, progress: 1, message: r.message, error: r.error ?? undefined }, outcome: (r.summary ?? null) as Outcome | null });
    setJob(null);
    queryClient.invalidateQueries({ queryKey: ["v12"] });
  }, [run.data, job]);

  const start = async () => {
    setProblem(null); setEnded(null); setStarting(true);
    try {
      const r = await api.post<Missing & { id: string }>(`/api/plan/results/${id}/fill`);
      setBefore(r.pairs_missing);
      setJob(r.id);
    } catch (e) {
      setProblem(said(e));
      queryClient.invalidateQueries({ queryKey: key });  // what is missing may have changed since this panel last looked
    }
    setStarting(false);
  };
  const stop = async () => { if (job) { try { await api.post(`/api/jobs/${job}/cancel`); } catch (e) { setProblem(said(e)); } } };

  if (q.isLoading) return <p className="v12r-check" aria-busy>Looking up which prices are missing…</p>;
  // 404 / 422: not a stored backtest (nothing to say here). 409: nothing is missing any more, or nothing can be fetched now.
  const refusal = q.isError && q.error instanceof ApiError && q.error.status === 409 ? q.error.message : null;
  const m = q.data;
  if (q.isError && !refusal && !m && !ended && !(q.error instanceof ApiError && [404, 422].includes(q.error.status))) {
    return <p className="v12r-check" role="alert" data-testid="missing-problem">Which prices are missing could not be looked up. {said(q.error)} <button className="v12-action" onClick={() => q.refetch()}>Try again</button></p>;
  }
  if (!m && !refusal && !ended) return null;
  const est = m?.estimate;
  const running = !!job;
  const pct = live && Number.isFinite(live.progress) ? Math.round(Math.max(0, Math.min(1, live.progress)) * 100) : 0;
  const again = m?.stored_since ? m.run_again_as ?? null : null;
  const made = !!ended?.outcome?.result_id;  // the job of this panel made a result: its own line says so, with the link
  // contract-days fetched before a Stop: what was missing at the start less what is missing now (unknown for a job started elsewhere)
  const kept = ended?.state.status === "cancelled" && before != null && m && !q.isFetching ? Math.max(0, before - m.pairs_missing) : null;

  return (
    <div className="v12-missing" data-testid="missing-prices">
      {/* once this panel's own fetch has made a result, its closing line says everything: what was missing before it, and
          the offer to fetch, are not shown again (not even for the moment the page takes to ask how things stand now) */}
      {m && !running && !made && (
        <p className="v12r-check" data-testid="missing-what">
          {m.what}
          {again && <> <Link className="v12-action" to={`/r/${again.result_id}`} data-testid="missing-new-result">Open the new result</Link></>}
        </p>
      )}
      {!m && refusal && !ended && <p className="v12r-check" data-testid="missing-what">{refusal}</p>}
      {m && !m.stored_since && est?.possible && !running && !made && (
        <p className="v12-missing-act">
          <button className="v12-action" onClick={start} disabled={starting} data-testid="missing-fetch">
            {ended ? "Fetch what is still missing and run it again" : "Fetch them and run it again"}
          </button>
        </p>
      )}
      {m && m.can_run_again && !running && !made && (
        <p className="v12-missing-act">
          <button className="v12-action" onClick={start} disabled={starting} data-testid="missing-run-again">Run it again</button>
        </p>
      )}
      {running && (
        <div className="v12-missing-run" data-testid="missing-progress" role="status" aria-live="polite">
          <div className="v12-missing-bar"><span style={{ width: `${pct}%` }} /></div>
          <p className="v12-missing-line">
            <span>{pct}%</span>
            <span>{live?.message && live.message !== "started" ? live.message : "starting"}</span>
            <button className="v12-action" onClick={stop} data-testid="missing-stop">Stop</button>
          </p>
        </div>
      )}
      {ended && !running && <Ended state={ended.state} outcome={ended.outcome} kept={kept} />}
      {problem && <p className="v12r-check" data-testid="missing-problem">{problem}</p>}
    </div>
  );
}

/* What the provider could not serve, in a sentence: failed requests (with the first reason it gave) are not the same as
   contract-days it has nothing for. Empty when everything asked for was stored. */
function shortfall(f: Fetched | null | undefined): string {
  if (!f) return "";
  const parts: string[] = [];
  if (f.pairs_failed) parts.push(`${days(f.pairs_failed)} could not be fetched${f.errors?.[0] ? ` (${f.errors[0]})` : ""}`);
  if (f.pairs_unavailable) parts.push(`the provider has nothing for ${days(f.pairs_unavailable)}`);
  return parts.length ? ` ${parts.join("; ").replace(/^./, (c) => c.toUpperCase())}.` : "";
}

function Ended({ state, outcome, kept }: { state: JobState; outcome: Outcome | null; kept: number | null }) {
  if (state.status === "cancelled") {
    return (
      <p className="v12r-check" data-testid="missing-ended">
        Stopped. {kept == null ? "What had been fetched by then is kept" : kept === 0 ? "Nothing had been fetched yet" : `${days(kept)} had been fetched by then and ${kept === 1 ? "is" : "are"} kept`}; the plan was not run again.
      </p>
    );
  }
  if (state.status === "error") {
    return <p className="v12r-check" data-testid="missing-ended">It did not finish: {state.message || state.error || "the job failed"}</p>;
  }
  const short = shortfall(outcome?.fetched);
  if (outcome?.result_id) {
    const still = outcome.status === "withheld";
    const fetched = (outcome.fetched?.pairs_ok ?? 0) + (outcome.fetched?.pairs_empty ?? 0) > 0;
    return (
      <p className="v12r-check" data-testid="missing-ended">
        {still ? "The plan ran again and its result is still withheld." : fetched ? "The prices were fetched and the plan ran again." : "The plan ran again."}
        {short}{" "}
        <Link className="v12-action" to={`/r/${outcome.result_id}`} data-testid="missing-new-result">Open the new result</Link>
      </p>
    );
  }
  return <p className="v12r-check" data-testid="missing-ended">{outcome?.message || "The fetch finished, and the plan was not run again."}{short}</p>;
}

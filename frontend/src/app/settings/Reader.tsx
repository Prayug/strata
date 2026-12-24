/* How well typed questions are understood, measured on written sentences whose right reading is known. Strata's own reader can always be
   measured; an AI model only when one is set up, and until then it is said to be not measured. */
import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, queryClient, useJob } from "@/lib/api";
import { int, when } from "@/pages/v12/format";
import { Table } from "@/pages/v12/ui";

interface Score { cases: number; correct: number; accuracy_pct: number; flagged: number; silent: number; silent_pct?: number }
interface Evaluation { development?: Score; held_out_first_run?: Score; held_out?: Score; run_at?: string; interpreter?: string; note?: string }

export function Reader() {
  const q = useQuery({ queryKey: ["nl-eval"], queryFn: () => api.get<Evaluation>("/api/ai/evaluation") });
  const meta = useQuery({ queryKey: ["ai-meta"], queryFn: () => api.get<{ llm?: { active?: string | null } }>("/api/ai/meta"), staleTime: 30_000 });
  const [jobId, setJobId] = useState<string | null>(null), [failed, setFailed] = useState<string | null>(null);
  const job = useJob(jobId, (st) => { setJobId(null); void queryClient.invalidateQueries({ queryKey: ["nl-eval"] }); if (st.status === "error") setFailed(st.error || "The measurement did not finish."); });
  const run = useMutation({ mutationFn: (model: boolean) => api.post<{ run_id: string }>(`/api/ai/evaluation?llm=${model}`), onMutate: () => setFailed(null), onSuccess: (r) => setJobId(r.run_id), onError: (e) => setFailed((e as Error).message) });
  const r = q.data ?? {}, model = meta.data?.llm?.active, busy = !!jobId || run.isPending;
  const rows = ([["Sentences it was corrected on", r.development], ["New sentences, read once before any correction", r.held_out_first_run], ["The same new sentences now", r.held_out]] as [string, Score | undefined][]).filter((x): x is [string, Score] => !!x[1]);
  return (
    <div id="reader" className="set-reader" data-testid="eval-panel">
      <p className="note">150 written questions whose right reading is known. A wrong reading that did not say it was unsure is the kind that matters. The second line is the honest guess for a question it has never seen.</p>
      {rows.length > 0 ? (
        <Table testid="eval-table" label="How well questions are read" rowKey={(x) => x.what} rows={rows.map(([what, s]) => ({ what, ...s }))} columns={[
          { key: "what", label: "Which questions" }, { key: "cases", label: "How many", right: true, render: (x) => int(x.cases) }, { key: "correct", label: "Read right", right: true, render: (x) => `${int(x.correct)} (${x.accuracy_pct}%)` },
          { key: "flagged", label: "Wrong, and said it was unsure", right: true, render: (x) => int(x.flagged) }, { key: "silent", label: "Wrong without a word", right: true, render: (x) => `${int(x.silent)}${x.silent_pct === undefined ? "" : ` (${x.silent_pct}%)`}` }]} />
      ) : <p className="note">Not measured on this Mac yet.</p>}
      {r.run_at && <p className="note">Measured {when(r.run_at)}, {r.interpreter}.</p>}
      <p className="set-do">
        <button className="btn2" disabled={busy} onClick={() => run.mutate(false)} data-testid="eval-run">{busy ? `${job?.message || "Reading the questions"}…` : "Measure Strata’s own reader"}</button>
        <button className="btn2" disabled={busy || !model} onClick={() => run.mutate(true)}>Measure the AI model</button>
      </p>
      {failed && <p className="note warn" role="alert">{failed}</p>}
      <p className="note" data-testid="eval-llm">{model ? `${model} is measured on the same questions and kept apart from the figures above.` : <>No AI model has been measured: none is set up. One can be added under <Link to="/settings#models">Other AI models</Link>.</>}</p>
    </div>
  );
}

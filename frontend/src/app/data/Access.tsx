/* What stands between this Mac and prices that need a key, and two looks at what is stored: whether Alpaca was reached with a real key
   (and, when not, exactly what is needed and where it goes), Databento's bids and offers and what they would cost, the first question
   Strata was built for, and how complete the minute prices are. */
import { useMutation, useQuery } from "@tanstack/react-query";
import { Check, KeyRound, Loader2, Play, RefreshCw, ShieldAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { ago, cn } from "@/lib/format";
import { readNumber } from "@/lib/typed";
import { Callout, Skeleton } from "@/pages/lab/bits";
import { CoverageHero } from "@/pages/lab/Coverage";
import { date } from "@/pages/v12/format";
import { difference, type Day } from "./first";

const CLASS_TONE: Record<string, string> = { ok: "text-up", authentication: "text-down", entitlement: "text-warn", plan: "text-warn", not_found: "text-warn", rate_limit: "text-warn", empty: "text-warn", bad_request: "text-down", server: "text-down", network: "text-down" };

export function Access({ onJob }: { onJob: (id: string) => void }) {
  const q = useQuery({ queryKey: ["alpaca-access"], queryFn: () => api.get<any>("/api/data/access/alpaca"), refetchInterval: 8000 });
  const run = useMutation({ mutationFn: () => api.post<{ run_id: string }>("/api/data/access/alpaca"), onSuccess: (r) => { onJob(r.run_id); toast.message("Access test started: read-only requests, nothing is downloaded or bought"); }, onError: (e: any) => toast.error(e.message) });
  const [raw, setRaw] = useState(false);
  if (q.isLoading) return <Skeleton className="h-40" />;
  const r = q.data || {};
  const blocked = r.status === "blocked";
  // recheck I: offline, the route puts its "Not checked" sentence first and keeps the report saved by the last check made online (an
  // offline press saves nothing: access.py offline_report). That report's findings, requests and time are shown only under a line
  // that says so, with its date; nothing is printed as if the offline press had tested anything.
  const off = !!r.offline;
  const summary: string[] = r.summary || [];
  const offLine: string | null = off && summary.length ? summary[0] : null;
  const rest = off ? summary.slice(1) : summary;
  const earlierOnline = off && !!r.run_at;
  return (
    <div data-testid="alpaca-access" data-status={r.status}>
      <div>
        <div className="flex flex-wrap items-center gap-2.5">
          {r.verified ? <Check className="size-4 text-up" strokeWidth={3} /> : <ShieldAlert className={cn("size-4", blocked && !r.key_stored ? "text-muted" : blocked ? "text-down" : "text-warn")} />}
          <span className="text-[14.5px] font-medium">Alpaca: {r.verified ? "verified from this installation" : blocked && !r.key_stored ? "optional, not set up" : blocked ? "blocked" : r.status === "not_run" ? "not tested yet" : String(r.status || "").replace(/_/g, " ")}</span>
          {r.run_at && !off && <span className="text-xs dim">tested {ago(r.run_at)}</span>}
          <span className="flex-1" />
          <Link to="/settings#alpaca" className="btn sm" data-testid="enter-key" data-stored={r.key_stored ? "yes" : "no"}><KeyRound />{r.key_stored ? "Key stored (change it in Settings)" : "Enter the key in Settings"}</Link>
          {off ? <button className="btn primary sm" disabled title="Strata was started in offline mode: nothing is sent while offline" data-testid="run-access">Nothing is sent while offline</button>
            : <button className="btn primary sm" disabled={run.isPending} onClick={() => run.mutate()} data-testid="run-access">{run.isPending ? <Loader2 className="animate-spin" /> : <Play />}{r.key_stored ? "Run the access test" : "Re-check without a key"}</button>}
        </div>
        {offLine && <div className="mt-2 text-[13px] soft" data-testid="alpaca-offline">{offLine}</div>}
        {earlierOnline && <div className="mt-2 text-xs dim" data-testid="alpaca-earlier">The last check made while online, on {fmtWhen(r.run_at)}, found:</div>}
        <ul className="mt-2 flex flex-col gap-1 text-[13px] soft">{rest.map((s: string, i: number) => <li key={i}>{s}</li>)}</ul>
        {r.reason && <div className="mt-1.5 text-xs dim">{r.reason}</div>}
      </div>
      {!r.verified && (r.how || []).length > 0 && (
        <div className="mt-3" data-testid="alpaca-how">
          <div className="text-[13.5px] font-medium">What is needed, and where it goes</div>
          <ol className="mt-2 flex list-decimal flex-col gap-1.5 pl-5 text-[13px] soft">{r.how.map((s: string, i: number) => <li key={i}>{s}</li>)}</ol>
          <div className="mt-2.5 text-xs dim">You create the account and type the key yourself. It is stored on this computer, never shown again, and never written to a log, an export or a language-model prompt. A free paper account places no orders: Strata has no code that can.</div>
        </div>
      )}
      {(r.matrix || []).length > 0 && (
        <div className="mt-3 overflow-x-auto rounded-lg border border-line">
          <table className="t" data-testid="access-matrix">
            <thead><tr><th>Period</th><th>Session</th><th className="r">Contracts asked</th><th className="r">Returned observations</th><th className="r">Found by listing</th><th className="r">Found by constructed id</th><th className="r">Option bars</th><th>Underlying minute bars</th><th>Notes</th></tr></thead>
            <tbody>{r.matrix.map((m: any, i: number) => {
              const cs: any[] = m.contracts || [];
              const got = cs.filter((c) => c.has_observations);
              return (
                <tr key={i}><td>{m.period}</td><td className="num">{m.date}</td><td className="r num">{cs.length}</td>
                  <td className={cn("r num font-medium", got.length ? "text-up" : "text-down")}>{got.length}</td>
                  <td className="r num">{got.filter((c) => c.expiration_source === "listed").length} / {cs.filter((c) => c.expiration_source === "listed").length}</td>
                  <td className="r num">{got.filter((c) => c.expiration_source !== "listed").length} / {cs.filter((c) => c.expiration_source !== "listed").length}</td>
                  <td className="r num">{cs.reduce((x, c) => x + (c.bars || 0), 0).toLocaleString()}</td>
                  <td className="num dim">{m.underlying ? `${m.underlying.bars} of ${m.underlying.expected} (${m.underlying.feed})` : "—"}</td>
                  <td className="w-[300px] whitespace-normal text-xs dim">{m.error || (m.bars_request && m.bars_request.class !== "ok" ? `bars: ${m.bars_request.class}` : "")}</td></tr>
              );
            })}</tbody>
          </table>
          <div className="border-t border-line px-3 py-2 text-xs dim">A constructed identifier that returns nothing proves nothing: the contract may not have existed, or may not have traded that session.</div>
        </div>
      )}
      {(r.requests || []).length > 0 && (
        <div className="mt-3">
          <button className="text-xs text-info hover:underline" onClick={() => setRaw((x) => !x)} data-testid="toggle-diagnostics">{raw ? "Hide" : "Show"} the sanitized diagnostics ({r.requests.length} requests{earlierOnline ? `, made by the last check while online, on ${fmtWhen(r.run_at)}` : ""})</button>
          {raw && (
            <div className="mt-2 overflow-x-auto rounded-lg border border-line">
              <table className="t" data-testid="access-diagnostics">
                <thead><tr><th>Asked for</th><th>Endpoint</th><th>Parameters</th><th className="r">Status</th><th>Classified as</th><th>What that means</th></tr></thead>
                <tbody>{r.requests.map((x: any, i: number) => (
                  <tr key={i}><td>{x.what}</td><td className="num text-xs">{x.endpoint}</td><td className="w-[260px] whitespace-normal break-all num text-xs dim">{Object.entries(x.params || {}).map(([k, v]) => `${k}=${v}`).join(" ")}</td><td className="r num">{x.status ?? "—"}</td>
                    <td className={cn("font-medium", CLASS_TONE[x.class] || "soft")}>{String(x.class || "").replace(/_/g, " ")}</td><td className="w-[340px] min-w-[240px] whitespace-normal text-xs dim">{x.explanation}{x.provider_code ? ` (provider code ${x.provider_code})` : ""}</td></tr>
                ))}</tbody>
              </table>
              <div className="border-t border-line px-3 py-2 text-xs dim">No key, token or account identifier is recorded in these rows.</div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export function UseCase({ onJob, busy }: { onJob: (id: string) => void; busy: boolean }) {
  const q = useQuery({ queryKey: ["usecase"], queryFn: () => api.get<any>("/api/research/usecase"), refetchInterval: 15000 });
  const run = useMutation({ mutationFn: () => api.post<{ run_id: string }>("/api/research/usecase"), onSuccess: (r) => { setAsked(true); onJob(r.run_id); }, onError: (e: any) => toast.error(e.message) });
  const [asked, setAsked] = useState(false);     // this part's own run is on its way: said here, where it was pressed
  useEffect(() => { if (!busy) setAsked(false); }, [busy]);
  const going = run.isPending || (asked && busy);
  const [pick, setPick] = useState(3);
  if (q.isLoading) return <Skeleton className="h-40" />;
  const u = q.data || {};
  const ths: any[] = u.thresholds || [];
  const cur = ths.find((t) => t.threshold_pct === pick) || ths[0];
  const all = cur?.periods?.[0];
  const apart: Day[] = (cur?.sessions ?? []).filter((d: Day) => d.agree === false && d.engine && d.reference);
  return (
    <div data-testid="usecase">
      <div className="flex flex-wrap items-start gap-3">
        <blockquote className="min-w-0 flex-1 border-l-2 border-accent/60 pl-3 text-[13.5px] soft">{u.sentence || "Buy ATM SPY 0DTE calls at 6:30 AM Pacific, targeting a 1% increase in SPY, only on days when SPY fell at least 3% the previous trading day."}</blockquote>
        <button className="btn sm" disabled={run.isPending || busy} onClick={() => run.mutate()} data-testid="run-usecase">{going ? <Loader2 className="animate-spin" /> : <RefreshCw />}{going ? "Calculating…" : ths.length ? "Calculate it again" : "Calculate it"}</button>
      </div>
      {going && <p className="mt-2 text-xs dim" role="status" data-testid="usecase-running">It is calculated twice, by two programs, from the prices stored here. {ths.length ? "The new figures take the place of these when it is done." : "The figures stand here when it is done."}</p>}
      {!ths.length && !going && <Callout tone="info" className="mt-3" title="Not computed on this installation yet">It reads only what is stored here: the daily record for the signal, stored option observations for the fills.</Callout>}
      {cur && all && (
        <>
          <div className="mt-3 flex flex-wrap items-center gap-2"><span className="text-xs dim">After a fall of at least</span>{ths.map((t) => <button key={t.threshold_pct} className={cn("chip", cur.threshold_pct === t.threshold_pct && "on")} onClick={() => setPick(t.threshold_pct)}>{t.threshold_pct}%</button>)}{u.run_at && <span className="ml-auto text-xs dim">computed {ago(u.run_at)}</span>}</div>
          <CoverageHero className="mt-3" n={all.priced} of={all.qualifying} what="qualifying sessions are priced on stored option observations"
            counts={{ trades: cur.counts?.priced_by_engine || 0, missing: cur.counts?.missing || 0, no_contract: cur.counts?.no_contract || 0 }} first={u.history?.[0]} last={u.history?.[1]} testid="usecase-coverage" />
          {cur.counts?.priced_by_reference_only > 0 && <p className="mt-1.5 px-1 text-xs dim" data-testid="usecase-second-only">{cur.counts.priced_by_reference_only === 1 ? "1 of these sessions was" : `${cur.counts.priced_by_reference_only.toLocaleString()} of these sessions were`} priced by the second calculation only: Strata's own engine made no trade on {cur.counts.priced_by_reference_only === 1 ? "it" : "them"}.</p>}
          <div className="mt-3 overflow-x-auto rounded-lg border border-line">
            <table className="t" data-testid="usecase-periods">
              <thead><tr><th>Period</th><th className="r">Rule fired</th><th className="r">No 0DTE listed</th><th className="r">Listing unknown</th><th className="r">Priced</th><th className="r">Priced, of fired</th><th className="r">No option prices</th></tr></thead>
              <tbody>{cur.periods.map((p: any, i: number) => (
                <tr key={i}><td className="w-[420px] min-w-[280px] whitespace-normal">{p.label}<div className="num text-xs dim">{p.from} to {p.to}</div></td><td className="r num">{p.qualifying.toLocaleString()}</td><td className="r num dim">{p.no_0dte_contract.toLocaleString()}</td><td className="r num dim">{p.contract_not_established.toLocaleString()}</td>
                  <td className={cn("r num font-medium", p.priced ? "text-up" : "text-down")}>{p.priced.toLocaleString()}</td><td className="r num">{p.priced_pct_of_qualifying ?? "—"}%</td><td className="r num">{p.missing.toLocaleString()}</td></tr>
              ))}</tbody>
            </table>
          </div>
          <div className="mt-3 grid gap-3 md:grid-cols-3">
            <div className="card px-4 py-3"><div className="text-xs dim">Signal: plain arithmetic vs the engine</div><div className={cn("mt-1 text-[15px] font-medium", cur.lists_identical ? "text-up" : "text-down")}>{cur.lists_identical ? "identical lists" : "the lists differ"}</div><div className="mt-0.5 text-xs dim">{cur.qualifying.toLocaleString()} sessions each way</div></div>
            <div className="card px-4 py-3" data-testid="usecase-twice"><div className="text-xs dim">Trades: the engine and a second calculation of its own</div><div className={cn("mt-1 text-[15px] font-medium", cur.counts?.disagree ? "text-warn" : "text-up")}>{cur.counts?.disagree ? `${cur.counts.agree ?? 0} of ${(cur.counts.agree ?? 0) + cur.counts.disagree} are the same` : cur.counts?.agree ? "all the same" : "none to compare"}</div><div className="mt-0.5 text-xs dim">{cur.counts?.disagree ? "the others are listed below" : "bought, sold, fees and money, worked out again from the stored prices"}</div></div>
            <div className="card px-4 py-3"><div className="text-xs dim">The sentence vs a hand-written configuration</div><div className={cn("mt-1 text-[15px] font-medium", cur.from_sentence_identical ? "text-up" : "text-down")}>{cur.from_sentence_identical ? "the same configuration" : "they differ"}</div><div className="mt-0.5 text-xs dim">what the built-in reader produced from the words</div></div>
          </div>
          {apart.length > 0 && (
            <div className="mt-3 text-[13px]" data-testid="usecase-differences">
              <p className="soft">On {apart.length === 1 ? "one day" : `${apart.length} days`} the two calculations made different trades. An option does not trade every minute: the second calculation takes its last trade while that is at most five minutes old, Strata waits for the next one. Times are New York time.</p>
              <ul className="mt-1.5 flex flex-col gap-1.5">{apart.map((d) => <li key={d.date}><b>{date(d.date)}</b> {difference(d)}</li>)}</ul>
            </div>
          )}
          <ul className="mt-3 flex flex-col gap-1 text-xs dim">{(u.notes || []).map((n: string, i: number) => <li key={i}>· {n}</li>)}</ul>
        </>
      )}
    </div>
  );
}

export function Bars() {
  const [sym, setSym] = useState("SPY");
  const q = useQuery({ queryKey: ["bars-audit", sym], queryFn: () => api.get<any>(`/api/data/bars/audit?symbol=${sym}`), staleTime: 60_000, retry: false });
  const a = q.data;
  return (
    <div data-testid="bars-audit">
      <div className="mb-3 flex items-center gap-2"><span className="text-xs dim">Symbol</span>{["SPY", "QQQ", "IWM"].map((s) => <button key={s} className={cn("chip", sym === s && "on")} onClick={() => setSym(s)}>{s}</button>)}</div>
      {q.isLoading && <Skeleton className="h-32" />}
      {q.isError && <Callout tone="info">No price data is stored for {sym}.</Callout>}
      {a && (
        <>
          <div className="grid gap-3" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))" }}>
            {Object.entries(a.finest_resolution_by_session || {}).map(([k, v]: any) => (
              <div key={k} className="card px-4 py-3"><div className="text-xs dim">Finest bars: {k}</div><div className="num mt-1 text-[20px] font-medium">{v.sessions.toLocaleString()}</div><div className="num text-xs dim">{v.first} to {v.last}</div></div>
            ))}
          </div>
          <div className="mt-3 flex flex-col gap-2.5">
            {(a.datasets || []).map((d: any) => (
              <div key={d.dataset} className="rounded-lg border border-line px-3.5 py-2.5" data-testid="bars-dataset">
                <div className="flex flex-wrap items-center gap-2 text-[13px]"><span className={cn("inline-flex items-center gap-1 font-medium", d.ok ? "text-up" : "text-warn")}>{d.ok ? <Check className="size-3.5" strokeWidth={3} /> : <ShieldAlert className="size-3.5" />}{d.provider} {d.resolution}</span><span className="num dim">{d.sessions.toLocaleString()} sessions · {d.bars.toLocaleString()} bars · {d.first} to {d.last}</span>
                  <span className="dim">· {d.intervals?.missing ?? 0} missing interval{d.intervals?.missing === 1 ? "" : "s"}</span></div>
                {(d.findings || []).length > 0 && <ul className="mt-1.5 flex flex-col gap-1 text-xs">{d.findings.map((f: any, i: number) => <li key={i} className="flex gap-2"><span className={cn("shrink-0 font-medium", f.level === "error" ? "text-down" : f.level === "warn" ? "text-warn" : "dim")}>{f.check}</span><span className="dim">{f.detail}</span></li>)}</ul>}
                <div className="mt-1 text-xs text-faint">{d.feed}</div>
              </div>
            ))}
          </div>
          {(a.mixed_feeds || []).length > 0 && <Callout tone="warn" className="mt-3" title="More than one feed is stored for this symbol">{a.mixed_feeds.join(" ")}</Callout>}
          {(a.routes_to_more || []).length > 0 && (
            <div className="mt-3"><div className="text-[13px] font-medium">Routes to more minute bars</div>
              <ul className="mt-1.5 flex flex-col gap-1.5 text-[13px] soft">{a.routes_to_more.map((x: string, i: number) => <li key={i}>· {x}</li>)}</ul>
            </div>
          )}
        </>
      )}
    </div>
  );
}

/** Databento's OPRA quotes: what is needed, what a check found, and what a sample would cost. Nothing billable is asked for
    without a budget typed here, and never more than it. */
export function Quotes({ onJob }: { onJob: (id: string) => void }) {
  const q = useQuery({ queryKey: ["databento-access"], queryFn: () => api.get<any>("/api/data/access/databento"), retry: false });
  const [budget, setBudget] = useState(""), sum = readNumber(budget, { above: 0 });
  const run = useMutation({ mutationFn: (b: number) => api.post<{ id: string }>("/api/data/access/databento", { budget_usd: b, sessions: 20, symbol: "SPY" }), onSuccess: (r) => onJob(r.id), onError: (e: any) => toast.error(e.message) });
  const d = q.data;
  if (!d) return <div className="text-[13px] dim">Loading…</div>;
  const blocked = !d.key_stored;
  const quote = (d.stages || []).find((x: any) => x.stage === "quote");
  return (
    <div className="flex flex-col gap-3" data-testid="databento-access">
      <div className="flex flex-wrap items-center gap-2 text-[13px]">
        <span className={cn("inline-flex h-6 items-center border px-2 text-[11.5px] font-medium", blocked ? "border-warn/50 text-warn" : d.verified ? "border-up/50 text-up" : "border-line-2 text-fg-2")}>{blocked ? "blocked: no key" : d.verified ? "verified with your key" : d.status === "not_run" ? "key stored, not checked" : String(d.status).replace(/_/g, " ")}</span>
        <span className="soft">Databento, OPRA consolidated quotes sampled each minute ({d.documented?.schema || "cbbo-1m"}).</span>
        {d.spent_usd > 0 && <span className="num dim">spent so far through Strata: ${Number(d.spent_usd).toFixed(2)}</span>}
      </div>
      {d.unverified && <div className="text-xs text-warn">{d.unverified}</div>}
      {blocked ? (
        <ol className="flex list-decimal flex-col gap-1 pl-5 text-[13px] soft">{(d.how || []).map((h: string, i: number) => <li key={i}>{h}</li>)}</ol>
      ) : (
        <>
          {(d.stages || []).length > 0 && <div className="flex flex-col gap-1 text-[12.5px]">{d.stages.map((x: any) => <div key={x.stage} className="flex gap-2"><span className={x.ok ? "text-up" : "text-warn"}>{x.ok ? "✓" : "–"}</span><span className="w-24 shrink-0 dim">{x.stage}</span><span className="soft">{x.detail}</span></div>)}</div>}
          <div className="flex flex-wrap items-center gap-2">
            <button className="btn sm" disabled={run.isPending} onClick={() => run.mutate(0)} data-testid="databento-free">{run.isPending ? <Loader2 className="animate-spin" /> : <Play />}Run the free checks</button>
            <span className="text-xs dim">metadata only: the key, the dataset, its date range and the provider's own price for a small sample</span>
          </div>
          <div className="flex flex-wrap items-center gap-2 border-t border-line pt-3">
            <label className="flex items-center gap-1.5 text-xs dim">Budget for the sample, in dollars<input className="field !h-7 !w-24" inputMode="decimal" value={budget} onChange={(e) => setBudget(e.target.value)} aria-invalid={(budget.trim() !== "" && !sum.ok) || undefined} placeholder="0" aria-label="Budget in dollars" /></label>
            <button className="btn sm" disabled={run.isPending || !sum.ok} onClick={() => sum.ok && run.mutate(sum.value)} data-testid="databento-sample">Download the sample within this budget</button>
            {budget.trim() !== "" && !sum.ok && <span className="text-xs text-warn" role="alert">The budget: {sum.why}</span>}
            <span className="text-xs dim">{quote ? `the provider quoted: ${quote.detail}` : "run the free checks first to see the quoted price"}. Nothing is requested unless the budget covers the quote.</span>
          </div>
        </>
      )}
      {(d.notes || []).length > 0 && <div className="flex flex-col gap-1 text-xs dim">{d.notes.map((n: string, i: number) => <div key={i}>· {n}</div>)}</div>}
    </div>
  );
}

/** "11 Dec 2026, 17:52" in the reader's time zone, from an ISO time. */
function fmtWhen(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

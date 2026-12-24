/* Data (/data): what is stored on this Mac and what it can answer, how to get more, and the tools around it. The part shown is in the
   address; the names the earlier page's eleven tabs had still lead to the right place. Looking at this page fetches nothing. */
import { useQuery } from "@tanstack/react-query";
import { useState, type KeyboardEvent, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Failed, JobBar } from "@/components/common";
import { api, queryClient, useJob } from "@/lib/api";
import { bytes } from "@/lib/format";
import { dateRange, int, plural } from "@/pages/v12/format";
import { useChoice } from "../choice";
import { Fold } from "../Fold";
import { useOverview } from "../futures/api";
import { barSizes, spanOf, symbolsOf } from "../futures/forms";
import { Access, Bars, Quotes, UseCase } from "./Access";
import { CollectorPanel } from "./Collection";
import { doneWords, type DataJob } from "./done";
import { failureSentence } from "@/lib/failure";
import { BulkImportPanel, ImportForm } from "./Import";
import { Marketplace } from "./Marketplace";
import { ChainPicker, Datasets, DemoForm, EachSource, FreeHistory, Providers, refreshData } from "./Panels";
import { OneSymbol } from "./OneSymbol";
import "./data.css";

type Part = "stored" | "more" | "collector" | "import" | "details";
const PARTS: [Part, string][] = [["stored", "On this Mac"], ["more", "Get more"], ["collector", "Collector"], ["import", "Import"], ["details", "Details"]];
/** Where each fold and each tab of the earlier page is now. */
const WHERE: Record<string, Part> = { readiness: "stored", coverage: "stored", free: "more", alpaca: "more", quotes: "more", each: "more", providers: "more", bulk: "import",
  chain: "details", datasets: "details", bars: "details", sources: "details", usecase: "details", sandbox: "details" };

interface Span { first: string; last: string; sessions?: number; missing?: number; resolution?: string }
export interface Row { symbol: string; kind: string; synthetic: boolean; daily: Span | null; intraday: Record<string, Span> | null; options: Span | null; option_trades: Span | null }

const FINE = ["1m", "5m", "15m", "30m", "60m"];
const every = (res: string) => (/^\d+m$/.test(res) ? `${parseInt(res, 10)}-minute` : res);

/** The dates something is stored for, and how many days of it. */
function Held({ s, note }: { s: Span | null | undefined; note?: ReactNode }) {
  if (!s) return <td className="q">none</td>;
  return <td>{dateRange(s.first, s.last)}<small>{note ?? (s.sessions !== undefined ? plural(s.sessions, "day") : "")}{s.missing ? <em>, {int(s.missing)} missing</em> : null}</small></td>;
}

function Stored({ rows }: { rows: Row[] }) {
  const { params, set } = useChoice(), o = useOverview().data;
  const real = rows.filter((r) => !r.synthetic), made = rows.filter((r) => r.synthetic);
  const asked = (params.get("symbol") ?? "").toUpperCase();
  const cur = rows.find((r) => r.symbol === asked) ?? real.find((r) => r.symbol === "SPY") ?? real[0];
  const futures = o ? symbolsOf(o).filter((s) => !s.from).map((s) => ({ root: s.root, span: spanOf(o, s.root), finest: barSizes(o, s.root)[0] })) : [];
  return (
    <div data-testid="readiness-page">
      {real.length > 0 && <div className="tbl-x"><table className="tbl data-all" data-testid="stored-table">
        <thead><tr><th>Symbol</th><th>Day by day</th><th>By the minute</th><th>Option trades</th><th>Option bids and offers</th></tr></thead>
        <tbody>
          {real.map((r) => {
            const fine = FINE.filter((k) => r.intraday?.[k]);
            return (
              <tr key={r.symbol} data-on={r.symbol === cur?.symbol || undefined}>
                <th scope="row"><button aria-pressed={r.symbol === cur?.symbol} onClick={() => set({ symbol: r.symbol })} data-testid={`readiness-${r.symbol}`}>{r.symbol}</button></th>
                <Held s={r.daily} />
                <Held s={fine.length ? r.intraday![fine[0]] : null} note={fine.map((k) => `${every(k)}, ${plural(r.intraday![k].sessions ?? 0, "day")}`).join(" · ")} />
                <Held s={r.option_trades} />
                <Held s={r.options} note={r.options?.resolution === "EOD" ? "once a day, at the close" : r.options?.resolution ? `every ${parseInt(r.options.resolution, 10)} minutes` : undefined} />
              </tr>
            );
          })}
          {futures.map(({ root, span, finest }) => (
            <tr key={root}>
              <th scope="row"><Link to="/futures">{root}</Link><small>futures</small></th>
              <td className="q">none</td>
              <Held s={span && { first: span.first, last: span.last }} note={span && `${finest}-minute, ${plural(span.dates, "day")}`} />
              <td className="q" colSpan={2}>Everything about futures is on <Link to="/futures">the Futures page</Link></td>
            </tr>
          ))}
        </tbody>
      </table></div>}
      {!real.length && <p className="note">No prices of shares or options are stored yet. <Link to="/data?tab=free">Get free price history</Link>{futures.length > 0 && <>, or go on with the <Link to="/futures">futures prices</Link> that are</>}.</p>}
      {made.length > 0 && <p className="note">Simulated symbols are stored as well, for testing the software: {made.map((r, i) => <span key={r.symbol}>{i > 0 && ", "}<button className="lnk quiet" onClick={() => set({ symbol: r.symbol })} data-testid={`readiness-${r.symbol}`}>{r.symbol}</button></span>)}. They are no history, and no question reads them unless it names them.</p>}
      {cur && <OneSymbol key={cur.symbol} sym={cur.symbol} made={cur.synthetic} />}
    </div>
  );
}

function More({ at, empty, busy, onJob }: { at: string; empty: boolean; busy: boolean; onJob: (id: string) => void }) {
  return (
    <div className="folds" key={at}>
      <Fold plain q="Free price history, without an account" open={at === "free" || !at} testid="more-free"><FreeHistory onJob={onJob} busy={busy} />{empty && <p className="note">A minute or two after pressing Download, the ready questions under Ask can be run.</p>}</Fold>
      <Fold plain q="Years of minute prices and option trades, with a free Alpaca key" open={at === "alpaca"} testid="more-alpaca"><div className="lab"><Access onJob={onJob} /></div></Fold>
      <Fold plain q="Past option bids and offers, from Databento (paid after a free credit)" open={at === "quotes"} testid="more-quotes"><div className="lab"><Quotes onJob={onJob} /></div></Fold>
      <Fold plain q="One source at a time, with the dates you choose" open={at === "each"} testid="more-each"><EachSource onJob={onJob} busy={busy} /></Fold>
      <Fold plain q="Other providers, with a key of your own" open={at === "providers"} testid="more-providers"><Providers onJob={onJob} /></Fold>
    </div>
  );
}

function Details({ at, rows, busy, onJob }: { at: string; rows: Row[]; busy: boolean; onJob: (id: string) => void }) {
  const chains = rows.filter((r) => r.options);
  return (
    <div className="folds" key={at}>
      <Fold plain q="An option chain, strike by strike" open={at === "chain"} testid="details-chain">
        {chains.length ? <ChainPicker rows={chains} /> : <p className="note">No option bids and offers are stored, so there is no chain to show. <Link to="/data?tab=each">The free sources</Link> have one for each close.</p>}
      </Fold>
      <Fold plain q="Every stored dataset, with its version" open={at === "datasets"} testid="details-datasets"><Datasets /></Fold>
      <Fold plain q="How complete the minute prices are" open={at === "bars"} testid="details-bars"><div className="lab"><Bars /></div></Fold>
      <Fold plain q="Every source of option history that was found, and what was checked here" open={at === "sources"} testid="details-sources"><Marketplace onJob={onJob} /></Fold>
      <Fold plain q="The first question Strata was built for, priced on what is stored" open={at === "usecase"} testid="details-usecase"><div className="lab"><UseCase onJob={onJob} busy={busy} /></div></Fold>
      <Fold plain q="Simulated symbols, for testing the software" open={at === "sandbox"} testid="details-sandbox"><DemoForm onJob={onJob} /></Fold>
    </div>
  );
}

/** What the last job of this visit stored and what it left out. It stays until the next one starts. */
function Finished({ id }: { id: string }) {
  const run = useQuery({ queryKey: ["data-job", id], queryFn: () => api.get<DataJob & { name?: string }>(`/api/runs/${id}`) });
  if (!run.data) return null;
  const [first, ...rest] = doneWords(run.data);
  return <p className={run.data.status === "error" ? "note warn" : "note"} role="status" data-testid="data-done"><b>{first}</b>{rest.length ? ` ${rest.join(" ")}` : ""}</p>;
}

export default function DataPage() {
  const { params, set } = useChoice();
  const cov = useQuery({ queryKey: ["coverage"], queryFn: () => api.get<Row[]>("/api/data/coverage") });
  const storage = useQuery({ queryKey: ["storage"], queryFn: () => api.get<any>("/api/data/storage") });
  const [jobId, setJobId] = useState<string | null>(null);
  const last = useJob(jobId, (s) => {
    if (s.status === "done") toast.success("The data job has finished.");
    if (s.status === "error") toast.error(`The data job did not finish.${s.message?.trim() ? ` ${failureSentence(s.message)}` : ""}`);
    refreshData();
    for (const k of ["readiness", "alpaca-access", "databento-access", "usecase", "bars-audit"]) queryClient.invalidateQueries({ queryKey: [k] });
  });
  // until a job just started has said its first word the state is still that of the job before it: its record would be read as finished and empty
  const job = last && last.id === jobId ? last : null;
  const rows = cov.data ?? [], empty = cov.isSuccess && !rows.some((r) => !r.synthetic);
  const asked = params.get("tab") ?? "", at = WHERE[asked] ? asked : "";
  const part: Part = PARTS.find(([p]) => p === asked)?.[0] ?? WHERE[asked] ?? (empty ? "more" : "stored");
  const go = (p: Part) => set({ tab: p === (empty ? "more" : "stored") ? null : p });
  const step = (e: KeyboardEvent<HTMLDivElement>) => {
    const by = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!by) return;
    const i = PARTS.findIndex(([p]) => p === part), n = (i + by + PARTS.length) % PARTS.length;
    e.preventDefault();
    go(PARTS[n][0]);
    (e.currentTarget.children[n] as HTMLElement).focus();
  };
  const busy = !!job && ["queued", "running"].includes(job.status);
  // while the sizes are being measured nothing is printed as a size, and a sum is made only of what the server returned
  const prices = storage.isSuccess ? Object.values(storage.data?.market || {}).reduce((a: number, b: any) => a + b, 0) as number : null;
  return (
    <div className="pg data" data-testid="data-page">
      <h1 className="pg-h">Data</h1>
      <p className="pg-sub">What is stored on this Mac, and what it can answer. Nothing is fetched unless you ask for it.</p>
      <div className="data-bar">
        <div className="opts" role="tablist" aria-label="Data" onKeyDown={step}>
          {PARTS.map(([p, label]) => <button key={p} role="tab" aria-selected={part === p} tabIndex={part === p ? 0 : -1} onClick={() => go(p)} data-testid={`tab-${p}`}>{label}</button>)}
        </div>
        <JobBar job={job} />
        <span className="data-size">
          {storage.isSuccess ? <span data-testid="data-sizes" title={storage.data?.data_dir ? `In ${storage.data.data_dir}` : undefined}>{bytes(prices)} of prices, {bytes(storage.data?.results)} of results</span>
            : storage.isError ? <span data-testid="data-sizes">the space used could not be read</span> : <span role="status" data-testid="data-sizes-loading">measuring the space used…</span>}
          <button className="lnk quiet" onClick={() => { api.get("/api/data/catalog?refresh=true").then(refreshData, (e: Error) => toast.error(e.message)); }} title="Reads the stored files again, for instance after files were put there by hand">Look again</button>
        </span>
      </div>
      {jobId && job && !busy && <Finished id={jobId} />}
      <div role="tabpanel" aria-label={PARTS.find(([p]) => p === part)![1]}>
        {part === "stored" && (cov.isError ? <Failed what="The stored data could not be read." error={cov.error} again={() => cov.refetch()} /> : cov.isLoading ? <p className="note" role="status">Reading what is stored…</p> : <Stored rows={rows} />)}
        {part === "more" && <>{empty && <p className="lead">Nothing is stored yet. Start with the free history: a few megabytes, no account.</p>}<More at={at} empty={empty} busy={busy} onJob={setJobId} /></>}
        {part === "collector" && <CollectorPanel onJob={setJobId} />}
        {part === "import" && (
          <div className="data-import">
            <p className="note">Files you already have. They are read here and stay on this Mac. Futures prices are imported on <Link to="/futures#import">the Futures page</Link>.</p>
            <ImportForm onJob={setJobId} />
            <BulkImportPanel onJob={setJobId} />
          </div>
        )}
        {part === "details" && <Details at={at} rows={rows} busy={busy || (!!jobId && !job)} onJob={setJobId} />}
      </div>
    </div>
  );
}

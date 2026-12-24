/* The collector (each close's prices and option trades, kept as they come) and the import of whole folders of files. */
import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import { toast } from "sonner";
import { Failed } from "@/components/common";
import { Tip } from "@/components/ui";
import { api, queryClient } from "@/lib/api";
import { ago, bytes } from "@/lib/format";
import { date, dateRange, int, plural } from "@/pages/v12/format";
import { FieldBox } from "../Fields";
import { Fold } from "../Fold";
import { OFF, useOffline } from "./Panels";

const STATE: Record<string, [string, string]> = { collected: ["●", "collected"], pending: ["…", "not due yet"], waiting: ["↻", "not collected yet, still to be had"], missed: ["✕", "missed"], "not applicable": ["–", "has no options to collect"] };
const LONG: Record<string, string> = { "1m": "1 minute", "5m": "5 minutes", "60m": "60 minutes" };

/** Several of a few: each button is on or off by itself. */
function Several<T extends string | number>({ label, all, on, words, onChange }: { label: string; all: T[]; on: T[]; words: (x: T) => string; onChange: (x: T[]) => void }) {
  return (
    <div className="fld" role="group" aria-label={label}><label>{label}</label>
      <span className="opts data-several">{all.map((x) => <button type="button" key={x} aria-pressed={on.includes(x)} onClick={() => onChange(on.includes(x) ? on.filter((y) => y !== x) : all.filter((y) => y === x || on.includes(y)))}>{words(x)}</button>)}</span></div>
  );
}

function Number_({ label, value, onChange, after, note }: { label: string; value: number; onChange: (x: number) => void; after?: string; note?: string }) {
  const [typed, setTyped] = useState<string | null>(null);
  return <FieldBox label={label} type="number" value={typed ?? String(value)} after={after} note={note} onBlur={() => setTyped(null)} onChange={(v) => { setTyped(v); if (v.trim() && Number.isFinite(Number(v))) onChange(Number(v)); }} />;
}

const ENDED: Record<string, string> = { done: "finished", partial: "finished in part", skipped: "did not run", error: "failed", cancelled: "stopped" };
/** How a run ended, and when it was not whole the first reason it gave. */
const whyOf = (r: any): string => (r.status === "done" ? "" : (r.report?.errors || [])[0] || (r.report?.notes || [])[0] || "");

export function CollectorPanel({ onJob }: { onJob: (id: string) => void }) {
  const q = useQuery({ queryKey: ["collector"], queryFn: () => api.get<any>("/api/collector"), refetchInterval: (s) => (s.state.data?.running ? 2500 : 30_000) });
  const [cfg, setCfg] = useState<any>(null);
  const [dirty, setDirty] = useState(false);
  const off = useOffline();
  useEffect(() => { if (q.data && !dirty) setCfg(q.data.config); }, [q.data]); // eslint-disable-line react-hooks/exhaustive-deps
  const save = useMutation({ mutationFn: (c: any) => api.put<any>("/api/collector/config", c), onSuccess: (r) => { setDirty(false); setCfg(r.config); (r.notes || []).forEach((n: string) => toast.info(n)); queryClient.invalidateQueries({ queryKey: ["collector"] }); toast.success("Collector settings saved"); }, onError: (e: Error) => toast.error(e.message) });
  const run = useMutation({ mutationFn: () => api.post<{ id: string }>("/api/collector/run"), onSuccess: (r) => { onJob(r.id); queryClient.invalidateQueries({ queryKey: ["collector"] }); }, onError: (e: Error) => toast.error(e.message) });
  const health = useQuery({ queryKey: ["collector-health"], queryFn: () => api.get<any>("/api/collector/health"), enabled: false, retry: false });
  const d = q.data;
  if (q.isError && !d) return <Failed what="The collector's state could not be read." error={q.error} again={() => q.refetch()} />;
  if (!d || !cfg) return <p className="note" role="status">Reading the collector's state…</p>;
  const up = (patch: any) => { setCfg((c: any) => ({ ...c, ...patch })); setDirty(true); };
  const upo = (patch: any) => { setCfg((c: any) => ({ ...c, options: { ...c.options, ...patch } })); setDirty(true); };
  const last = d.last, waiting: any[] = d.coverage.waiting || [], missed: any[] = d.coverage.missed || [], cont = d.continue;
  const never = !last && !d.config.enabled;   // it was never switched on: a day it did not collect is not a day it missed
  const lists = !!(d.sources || []).find((x: any) => x.name === cfg.options.provider)?.keeps_expired;   // the chosen source keeps expired contracts, and lists them
  const adopt = () => { setCfg((c: any) => ({ ...c, enabled: true, symbols: Array.from(new Set([...cont.symbols, ...c.symbols])), options: { ...c.options, ...cont.options } })); setDirty(true); };
  const used = d.storage.total_bytes / d.storage.limit_bytes, source = (d.sources || []).find((x: any) => x.name === cfg.options.provider);
  return (
    <div className="data-col" data-testid="collector">
      <p className="lead">After each close the collector fetches the day's prices and option trades and keeps them. It only reads market data: it cannot place, change or read orders.</p>
      <p className="note">Collection only happens while this is running: nothing is fetched while the Mac sleeps or Strata is closed. {source?.after_a_miss} {(d.license || []).slice(lists ? 1 : 0).join(" ")}</p>
      <div className="data-free">
        <label className="data-switch"><input type="checkbox" checked={!!cfg.enabled} onChange={(e) => up({ enabled: e.target.checked })} data-testid="collector-enabled" /> Collect after each close</label>
        {dirty && <button className="btn2 main" disabled={save.isPending} onClick={() => save.mutate(cfg)} data-testid="collector-save">Save settings</button>}
        <button className="btn2" disabled={run.isPending || d.running || off} onClick={() => run.mutate()} data-testid="collector-run">{d.running ? "Collecting…" : "Collect now"}</button>
        {off && <span className="note warn">{OFF}</span>}
      </div>
      {cont && !cont.in_effect && (
        <p className="note warn" data-testid="collector-continue">The stored archive is not being continued. {Object.entries(cont.measured.symbols as Record<string, any>).map(([s, v]) => `${s}: ${plural(v.sessions, "day")} to ${date(v.last)}`).join("; ")}, every listed contract within {cont.options.strike_pct}% of the close before, expiring within {plural(Math.max(...cont.options.dte), "day")}. The collector is {cfg.enabled ? "set to collect something else" : "off"}.{" "}
          <button className="btn2" onClick={adopt} data-testid="collector-adopt">Continue this archive</button></p>
      )}
      {cont?.in_effect && cfg.enabled && <p className="note" data-testid="collector-continuing">It continues the stored archive: {cont.symbols.join(", ")} from {source?.label ?? cfg.options.provider}, with the strikes and expirations it holds already.</p>}
      <dl className="data-state">
        <div><dt>Now</dt><dd>{d.config.enabled ? "On" : "Off"}</dd><dd>{d.next_due ? `next ${new Date(d.next_due).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" })}` : "runs only when you press Collect now"}</dd></div>
        <div><dt>Last time</dt><dd>{last ? ago(last.started_at) : "never"}</dd><dd>{last ? `${ENDED[last.status] ?? last.status}, ${int(last.report.bars || 0)} bars of option trades` : "nothing was collected yet"}</dd>{last && whyOf(last) && <dd className="warn" data-testid="collector-why">{whyOf(last)}</dd>}</div>
        {d.coverage.recoverable ? <div><dt>Days to collect</dt><dd>{int(waiting.length)}</dd><dd>{waiting.length ? "still to be had: the next run fetches them" : "nothing is outstanding"}</dd></div>
          : !never && <div><dt>Days missed</dt><dd>{int(missed.length)}</dd><dd>of the last 45, and gone from this source</dd></div>}
        <div><dt>Space used</dt><dd>{bytes(d.storage.total_bytes)}</dd><dd>{(used * 100).toFixed(0)}% of the {cfg.storage_limit_gb} GB it may use</dd></div>
      </dl>

      <h2 className="data-h">What it collects</h2>
      <div className="data-src-pick" role="radiogroup" aria-label="Option source" data-testid="collector-sources">
        <span className="data-lab">Option source</span>
        {(d.sources || []).map((x: any) => (
          <label key={x.name} data-off={!x.available || undefined}><input type="radio" name="collector-source" disabled={!x.available} checked={cfg.options.provider === x.name} onChange={() => upo({ provider: x.name })} data-testid={`collector-source-${x.name}`} />
            <span>{x.label}<small>{x.available ? x.after_a_miss : `Not set up: ${x.detail}.`}</small></span></label>
        ))}
      </div>
      <div className="flds">
        <FieldBox label="Watch-list symbols" type="text" value={cfg.symbols.join(", ")} onChange={(v) => up({ symbols: v.split(/[\s,]+/).filter(Boolean).map((s) => s.toUpperCase()) })} />
        <Several label="Prices every" all={["1m", "5m", "60m"]} on={cfg.bar_resolutions} words={(x) => LONG[x]} onChange={(x) => up({ bar_resolutions: x })} />
        <FieldBox label="Collect after" type="time" value={cfg.run_after} onChange={(v) => up({ run_after: v })} note="New York time" />
        <Several label="Options" all={["C", "P"]} on={cfg.options.enabled ? cfg.options.rights : []} words={(x) => (x === "C" ? "Calls" : "Puts")} onChange={(x) => upo(x.length ? { rights: x, enabled: true } : { enabled: false })} />
        <Several label={lists ? "Expiring within (every listed one)" : "Days to expiration"} all={[0, 1, 3, 7, 14, 30]} on={cfg.options.dte} words={(x) => (x === 0 ? "same day" : String(x))} onChange={(x) => upo({ dte: x })} />
        <Number_ label="Strikes within" value={cfg.options.strike_pct} onChange={(x) => upo({ strike_pct: x })} after="%" note="of the close before" />
        {!lists && <Number_ label="Strikes each side, at most" value={cfg.options.max_strikes_each_side} onChange={(x) => upo({ max_strikes_each_side: x })} />}
      </div>
      <p className="note">{d.universe} {lists
        ? "The strikes are set by the close before each day and widened to that day's open after a gap, never by where the day went later. When the limit of requests is reached, whole days wait for the next run, oldest first."
        : "The strikes are set by the close before each day; when the limit of requests is reached, those nearest the money come first."}</p>
      <details className="more"><summary>Limits, and what is deleted</summary>
        <div className="flds">
          <Number_ label="Requests a run, at most" value={cfg.max_requests_per_cycle} onChange={(x) => up({ max_requests_per_cycle: x })} />
          <Number_ label="Requests a second" value={cfg.rate_per_second[cfg.options.provider] ?? 4} onChange={(x) => up({ rate_per_second: { ...cfg.rate_per_second, [cfg.options.provider]: x } })} />
          <Number_ label="Days looked back" value={cfg.lookback_sessions} onChange={(x) => up({ lookback_sessions: x })} />
          <Number_ label="Space it may use" value={cfg.storage_limit_gb} onChange={(x) => up({ storage_limit_gb: x })} after="GB" />
          <div className="fld"><label htmlFor="col-clean">Old option trades</label><select id="col-clean" value={cfg.cleanup.enabled ? "on" : "off"} onChange={(e) => up({ cleanup: { ...cfg.cleanup, enabled: e.target.value === "on" } })}><option value="off">are kept</option><option value="on">are deleted after</option></select></div>
          {cfg.cleanup.enabled && <Number_ label="Days kept" value={cfg.cleanup.keep_option_trade_days} onChange={(x) => up({ cleanup: { ...cfg.cleanup, keep_option_trade_days: x } })} note="0 keeps all" />}
        </div>
      </details>

      <div className="folds">
        <Fold plain q="Each of the last 45 days" open testid="collector-days"><Days d={d} never={never} missed={missed} /></Fold>
        <Fold plain q="What can still be fetched after a day was missed" testid="collector-missed">
          <Waiting queue={d.queue} />
          <div className="tbl-x"><table className="tbl" data-testid="recoverability">
            <thead><tr><th>Prices</th><th>Source</th><th>How far back</th><th>After a missed session</th></tr></thead>
            <tbody>{(d.recoverability || []).map((x: any, i: number) => <tr key={i}><th scope="row" className="wrap">{x.data}</th><td>{x.source}</td><td className="wrap">{x.window}</td><td className="wrap">{x.after_a_miss}</td></tr>)}</tbody>
          </table></div>
          <p className="note"><button className="btn2" onClick={() => health.refetch()} disabled={health.isFetching || off} data-testid="collector-health">{health.isFetching ? "Asking…" : "Ask the sources whether they answer"}</button></p>
          {health.isError && <p className="note warn" role="alert" data-testid="collector-health-problem">{`The sources could not be asked. ${(health.error as Error).message}`}</p>}
          {health.data && <p className="note" data-testid="collector-health-result">{health.data.sources.map((h: any) => `${h.source} ${h.ok ? "answers" : `does not answer${h.detail ? ` (${String(h.detail).slice(0, 80)})` : ""}`}`).join("; ")}.
            {" "}{health.data.daemon.alive ? "The collector that runs without the window is working." : health.data.daemon.seconds_ago === null ? "The collector that runs without the window was never started on this Mac." : "The collector that runs without the window is not working now."}</p>}
        </Fold>
        <Fold plain q={d.history.length ? `The last ${plural(d.history.length, "run")}` : "Its runs"} testid="collector-runs">{!d.history.length ? <p className="note">It has not run yet.</p> : (
          <div className="tbl-x"><table className="tbl" data-testid="collector-history">
            <thead><tr><th>Started</th><th>Outcome</th><th>By</th><th className="r">Option bars</th><th className="r">Requests</th><th className="r">Seconds</th><th>What it said</th></tr></thead>
            <tbody>{d.history.map((h: any) => (
              <tr key={h.id}><th scope="row">{h.started_at.slice(0, 16).replace("T", " ")}</th><td className={h.status === "done" ? "yes" : "warn"}>{ENDED[h.status] ?? h.status}</td><td>{h.trigger}</td><td className="r">{int(h.report.bars || 0)}</td><td className="r">{h.report.requests ?? ""}</td><td className="r">{h.report.seconds ?? ""}</td>
                <td className="wrap" title={[...(h.report.errors || []), ...(h.report.notes || [])].join("\n")}>{[...(h.report.errors || []), ...(h.report.notes || [])][0] || ""}</td></tr>
            ))}</tbody>
          </table></div>
        )}</Fold>
        {d.quality.some((x: any) => x.contract_sessions > 0) && <Fold plain q="How often the collected options traded" testid="collector-quality">
          <div className="tbl-x"><table className="tbl">
            <thead><tr><th>Symbol</th><th className="r">Contracts, day by day</th><th className="r">Traded</th><th className="r">Did not trade</th><th className="r">In fewer than ten minutes</th><th className="r">Minutes with a trade, in the middle</th><th>Dates</th></tr></thead>
            <tbody>{d.quality.map((x: any) => <tr key={x.symbol}><th scope="row">{x.symbol}</th><td className="r">{int(x.contract_sessions)}</td><td className="r">{x.with_trades != null ? int(x.with_trades) : ""}</td><td className="r">{x.without_trades_pct != null ? `${x.without_trades_pct}%` : ""}</td><td className="r">{x.thinly_traded_pct != null ? `${x.thinly_traded_pct}%` : ""}</td><td className="r">{x.median_bars ?? ""}</td><td>{x.first ? dateRange(x.first, x.last) : ""}</td></tr>)}</tbody>
          </table></div>
          <p className="note">The last price of a contract that hardly trades is often old. A backtest refuses an old price; it does not use it.</p>
        </Fold>}
      </div>
    </div>
  );
}

function Days({ d, never, missed }: { d: any; never: boolean; missed: any[] }) {
  const sessions: string[] = d.coverage.sessions;
  const word = (state: string) => (never && state === "missed" ? ["·", "not collected"] : STATE[state] ?? STATE.pending);
  const kinds = [...new Set(Object.values(d.coverage.symbols as Record<string, any[]>).flat().map((r: any) => r.state))].map(word);
  return (
    <>
      <div className="data-days"><table data-testid="coverage-calendar">
        <thead><tr><td />{sessions.map((s, i) => <th key={s}>{i === 0 || s.slice(5, 7) !== sessions[i - 1].slice(5, 7) ? <b>{date(s).split(" ")[1]}</b> : null}{Number(s.slice(8))}</th>)}</tr></thead>
        <tbody>{Object.entries(d.coverage.symbols as Record<string, any[]>).map(([sym, rows]) => (
          <tr key={sym}><th scope="row">{sym}</th>{rows.map((r) => { const [mark, w] = word(r.state); return (
            <td key={r.date}><Tip content={`${sym}, ${date(r.date)}: ${w}\n${r.underlying ? `prices every ${r.underlying}` : "daily prices only"}, ${plural(r.contracts_with_trades, "contract")} with trades, ${int(r.contracts_without_trades)} without`}><span data-state={never && r.state === "missed" ? "none" : r.state}>{mark}</span></Tip></td>
          ); })}</tr>
        ))}</tbody>
      </table></div>
      <p className="note">{kinds.map(([m, w]) => `${m} ${w}`).join("   ")}.{never ? " The collector has never been on." : missed.length ? ` Missed: ${missed.slice(-6).map((m) => `${m.symbol} ${date(m.date)}`).join(", ")}${missed.length > 6 ? ` and ${int(missed.length - 6)} more` : ""}: ${missed[0].reason}.` : ""}</p>
    </>
  );
}

const QUEUE: [string, string, string][] = [["pending", "to be tried again", "with longer and longer waits, half an hour first and a day at most"], ["abandoned", "given up after repeated failures", "Collect now still asks for them"], ["unrecoverable", "no longer to be had", "recorded as missing, never filled in"]];
function Waiting({ queue }: { queue: any }) {
  const lines: ReactNode[] = QUEUE.filter(([k]) => queue?.[k]?.length).map(([k, what, how]) => (
    <p className="note warn" key={k}>{plural(queue[k].length, "day")} {what} ({how}): {queue[k].slice(0, 5).map((x: any) => `${x.symbol} ${date(x.session)}`).join(", ")}{queue[k].length > 5 ? " and more" : ""}.</p>
  ));
  return <>{lines.length ? lines : <p className="note">No day is waiting to be tried again.</p>}</>;
}

/* ------------------------------------------------------------------------------------------------ a folder of files */
export function BulkImportPanel({ onJob }: { onJob: (id: string) => void }) {
  const [path, setPath] = useState(""), [symbol, setSymbol] = useState(""), [provider, setProvider] = useState("import");
  const [info, setInfo] = useState<any>(null);
  const inspect = useMutation({ mutationFn: () => api.post<any>("/api/data/import/inspect", { path }), onSuccess: setInfo, onError: (e: Error) => { setInfo(null); toast.error(e.message); } });
  const go = useMutation({ mutationFn: () => api.post<{ id: string }>("/api/data/import/bulk", { path, symbol: symbol || null, provider: provider || "import" }), onSuccess: (r) => { onJob(r.id); toast.success("Import started"); }, onError: (e: Error) => toast.error(e.message) });
  return (
    <section data-testid="bulk-import">
      <h2 className="data-h">A folder, a ZIP archive or a large file</h2>
      <p className="note">Files from the usual sellers of prices are recognised by their columns. Look first: what would be read is listed, and nothing is stored until you press Import.</p>
      <div className="data-free">
        <div className="data-path"><FieldBox label="Where it is on this Mac" type="text" placeholder="/Users/you/Downloads/spy_options.zip" value={path} onChange={(v) => { setPath(v); setInfo(null); }} testid="import-path" /></div>
        <FieldBox label="Symbol" type="text" value={symbol} onChange={(v) => setSymbol(v.toUpperCase())} note="only if the files do not say" />
        <FieldBox label="Dataset name" type="text" value={provider} onChange={(v) => setProvider(v.replace(/[^a-z0-9_]/gi, "").toLowerCase())} note="kept apart under this name" />
        <button className="btn2" disabled={!path || inspect.isPending} onClick={() => inspect.mutate()} data-testid="import-inspect">{inspect.isPending ? "Looking…" : "Look first"}</button>
        <button className="btn2 main" disabled={!info?.files?.length || go.isPending} onClick={() => go.mutate()} data-testid="import-go">Import</button>
      </div>
      {info && <>
        <p className="note" role="status">{plural(info.files.length, "importable file")}, {bytes(info.bytes)}{info.kinds.length ? `: ${info.kinds.map((k: string) => k.replace(/_/g, " ")).join(", ")}` : ""}. {info.note}</p>
        <div className="tbl-x"><table className="tbl"><tbody>
          {info.files.slice(0, 30).map((f: any) => <tr key={f.path}><th scope="row" title={f.path}>{f.path.split("/").slice(-1)[0]}</th><td>{f.label}</td><td>{f.archive ? `${plural(f.members, "file")} inside, ${bytes(f.uncompressed_bytes)}` : ""}</td></tr>)}
          {info.unrecognised.map((f: any) => <tr key={f.path}><th scope="row" title={f.path}>{f.path.split("/").slice(-1)[0]}</th><td className="warn" colSpan={2}>not recognised; its columns are {f.columns.slice(0, 6).join(", ")}</td></tr>)}
        </tbody></table></div>
      </>}
      <details className="more"><summary>Files that are recognised</summary>
        <p className="note">{Object.values((info?.formats as Record<string, string>) || FORMATS).join("; ")}. Trades are stored as trades and bids and offers as bids and offers. A row whose bid and offer are crossed or missing is counted and said, never repaired. What is imported never overwrites what was downloaded.</p>
      </details>
    </section>
  );
}
const FORMATS = { a: "OptionsDX (calls and puts side by side)", b: "Cboe DataShop option quotes, at the close or at intervals", c: "historicaloptiondata.com", d: "a DoltHub option_chain export", e: "ThetaData end-of-day exports",
  f: "Polygon or Massive aggregates of options and shares", g: "Databento price bars with OCC symbols", h: "Stooq bars", i: "Yahoo Finance daily files", j: "bars without a header row (Kibot, FirstRate)", k: "any file with expiration, strike, type, bid and ask" };

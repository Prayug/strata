/* The parts of the Data page that fetch, take in or list prices. Each asks for as little as it can; what a source gives and what it
   does not give stands beside the button, not in a notice afterwards. */
import { useMutation, useQuery } from "@tanstack/react-query";
import { useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { Failed } from "@/components/common";
import { api, queryClient } from "@/lib/api";
import { bytes, compact, num, pct } from "@/lib/format";
import { date, dateRange, int, plural, timeNY } from "@/pages/v12/format";
import { FieldBox } from "../Fields";
import "./data.css";

export const refreshData = () => {
  for (const k of ["catalog", "coverage", "storage", "meta", "symbol", "sources", "collector", "marketplace", "alpaca-validation", "onboarding", "datasets", "readiness"]) queryClient.invalidateQueries({ queryKey: [k] });
};
const failed = (e: Error) => { toast.error(e.message); };
const names = (s: string) => s.split(/[\s,]+/).map((x) => x.trim().toUpperCase()).filter(Boolean);

/** Started in offline mode, nothing is asked of any source: no button here could do what it says. */
export const useOffline = () => useQuery({ queryKey: ["health"], queryFn: () => api.get<any>("/api/health"), staleTime: 10_000 }).data?.offline === true;
export const OFF = "Strata was started in offline mode: nothing is fetched until it is started without it.";

/* ------------------------------------------------------------------------------------------------ free history */
export function FreeHistory({ onJob, busy }: { onJob: (id: string) => void; busy: boolean }) {
  const [symbols, setSymbols] = useState("SPY, QQQ, IWM"), off = useOffline();
  const go = useMutation({ mutationFn: () => api.post<{ id: string }>("/api/data/quickstart", { symbols: names(symbols), intraday: true }), onSuccess: (r) => onJob(r.id), onError: failed });
  const check = useMutation({ mutationFn: () => api.get<any>("/api/data/verify/SPY"), onError: failed });
  const v = check.data;
  return (
    <div>
      <p className="note">Daily prices as far back as each symbol goes, with dividends and splits. Minute prices of about the last month, 5-minute prices of two months, 60-minute prices of two years. The official VIX since 1990. From Yahoo Finance and Cboe: a few megabytes, and asking again fetches only what is new.</p>
      <div className="data-free">
        <FieldBox label="Symbols" type="text" value={symbols} onChange={setSymbols} testid="free-symbols" />
        <button className="btn2 main" disabled={off || go.isPending || busy || !names(symbols).length} onClick={() => go.mutate()} data-testid="free-download">{go.isPending || busy ? "Downloading…" : "Download"}</button>
        <button className="btn2" disabled={off || check.isPending} onClick={() => check.mutate()} title="Compares the stored daily closes of SPY with a price table published by someone else">{check.isPending ? "Comparing…" : "Compare SPY with a second source"}</button>
      </div>
      {off && <p className="note warn">{OFF}</p>}
      {v && <p className="note" role="status">{v.compared
        ? <>{int(v.compared)} closes compared, {dateRange(v.first, v.last)}: {(v.within_0_1pct * 100).toFixed(2)}% agree within 0.1%, and the largest difference is {v.max_close_diff_pct.toFixed(3)}%. The second source is {v.reference}.</>
        : "There is nothing to compare yet: download the daily prices of SPY first."}</p>}
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------ one source at a time */
const COST: Record<string, string> = { free: "free, no account", free_key: "a free account", paid: "a paid account" };

export function EachSource({ onJob, busy }: { onJob: (id: string) => void; busy: boolean }) {
  const q = useQuery({ queryKey: ["sources"], queryFn: () => api.get<any[]>("/api/data/sources") });
  const [name, setName] = useState(""), off = useOffline();
  if (q.isError) return <Failed what="The list of sources could not be read." error={q.error} again={() => q.refetch()} />;
  if (!q.data) return <p className="note" role="status">Reading the sources…</p>;
  const cur = q.data.find((s) => s.name === name);
  return (
    <div>
      <div className="tbl-x"><table className="tbl data-src">
        <thead><tr><th>Source</th><th>What it has</th><th>What it takes</th><th /></tr></thead>
        <tbody>{q.data.map((s) => (
          <tr key={s.name} data-on={s.name === name || undefined}>
            <th scope="row">{s.label}<small><a href={s.url} target="_blank" rel="noreferrer">its page</a></small></th>
            <td className="wrap">{s.description}</td>
            <td>{COST[s.tier] ?? s.tier}{!s.available && !off && <small className="warn">not set up here</small>}</td>
            <td className="r"><button className="btn2" aria-expanded={s.name === name} onClick={() => setName(s.name === name ? "" : s.name)}>{s.name === name ? "Close" : "Choose"}</button></td>
          </tr>
        ))}</tbody>
      </table></div>
      {cur && <OneSource key={cur.name} s={cur} onJob={onJob} busy={busy} />}
    </div>
  );
}

function OneSource({ s, onJob, busy }: { s: any; onJob: (id: string) => void; busy: boolean }) {
  const chains = s.datasets.some((d: any) => d.id === "options_eod"), off = useOffline();
  const [f, setF] = useState({ dataset: s.datasets[0].id, symbols: s.name === "cboe" ? "VIX" : "SPY", start: chains ? `${new Date().getFullYear() - 5}-01-01` : "", end: "" });
  const body = () => ({ source: s.name, dataset: f.dataset, symbols: names(f.symbols), start: f.start || null, end: f.end || null });
  const plan = useMutation({ mutationFn: () => api.post<any>("/api/data/sources/plan", body()) });
  const go = useMutation({ mutationFn: () => api.post<{ id: string }>("/api/data/sources/ingest", body()), onSuccess: (r) => onJob(r.id), onError: failed });
  const set = (k: keyof typeof f) => (v: string) => { setF((x) => ({ ...x, [k]: v })); plan.reset(); };
  const ds = s.datasets.find((d: any) => d.id === f.dataset) ?? s.datasets[0], p = plan.data, no = off || !s.available;
  return (
    <div className="data-one" data-testid="one-source">
      <div className="data-free">
        <FieldBox label="What" type="choice" value={f.dataset} onChange={set("dataset")} choices={s.datasets.map((d: any) => [d.id, d.label])} />
        <FieldBox label="Symbols" type="text" value={f.symbols} onChange={set("symbols")} disabled={s.name === "cboe"} />
        {(chains || s.name === "alpaca") && <><FieldBox label="From" type="date" value={f.start} onChange={set("start")} /><FieldBox label="To (empty: the latest)" type="date" value={f.end} onChange={set("end")} /></>}
        <button className="btn2" disabled={no || plan.isPending} onClick={() => plan.mutate()}>{plan.isPending ? "Asking…" : "How large is it?"}</button>
        <button className="btn2 main" disabled={no || go.isPending || busy} onClick={() => { if (!(p?.est_bytes > 300e6) || confirm(`This takes about ${bytes(p.est_bytes)} on this Mac. Go on?`)) go.mutate(); }}>Download</button>
      </div>
      <p className="note">{`${ds.resolution}, ${ds.coverage}.${ds.quote_type === "trades" ? " These are trades: they carry no bid and no offer." : ""} Terms: ${s.license}.`}</p>
      {off ? <p className="note warn">{OFF}</p> : !s.available && <p className="note warn">Not set up here: {s.status}.</p>}
      {p && <p className="note" role="status">About {bytes(p.est_bytes)} on this Mac, in {plural(p.requests, "request")}, {p.est_seconds < 90 ? `${int(p.est_seconds)} seconds` : `${int(Math.round(p.est_seconds / 60))} minutes`}.{Object.entries(p.detail || {}).map(([k, v]: any) => (v.years ? ` ${k}: ${v.years[0]} to ${v.years[v.years.length - 1]}${v.years_already_stored?.length ? `, ${plural(v.years_already_stored.length, "year")} of it here already` : ""}.` : "")).join("")}{p.note ? ` ${p.note}` : ""}</p>}
      {plan.error ? <p className="note warn">{(plan.error as Error).message}</p> : null}
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------ an option chain */
export function ChainPicker({ rows }: { rows: any[] }) {
  const [sym, setSym] = useState(rows.find((r) => !r.synthetic)?.symbol || rows[0].symbol);
  const row = rows.find((r) => r.symbol === sym) || rows[0];
  return (
    <div>
      <div className="flds"><FieldBox label="Symbol" type="choice" value={row.symbol} onChange={setSym} choices={rows.map((r) => [r.symbol, r.synthetic ? `${r.symbol} (simulated)` : r.symbol])} /></div>
      <ChainViewer key={row.symbol} sym={row.symbol} defaultTime={row.options.resolution === "EOD" ? "16:00" : "10:00"} />
    </div>
  );
}

const SIDE: [string, string, (v: any) => string][] = [["iv", "IV", (v) => pct(v, 1)], ["delta", "Delta", (v) => num(v, 2)], ["theta", "Theta", (v) => num(v, 2)], ["volume", "Traded", (v) => compact(v)], ["open_interest", "Open", (v) => compact(v)], ["bid", "Bid", (v) => num(v)], ["ask", "Offer", (v) => num(v)]];

/** The stored bids and offers of one moment, calls on the left and puts on the right. Also on the older Explore page. */
export function ChainViewer({ sym, defaultTime = "10:00" }: { sym: string; defaultTime?: string }) {
  const [day, setDay] = useState(""), [time, setTime] = useState(defaultTime), [exp, setExp] = useState("");
  const asked = /^\d{1,2}:\d{2}$/.test(time) ? time : defaultTime;
  const q = useQuery({ queryKey: ["chain", sym, day, asked], queryFn: () => api.get<any>(`/api/data/chain/${sym}?time=${asked}${day ? `&day=${day}` : ""}`) });
  const d = q.data, e = exp && d?.expirations.includes(exp) ? exp : d?.expirations?.[0];
  const rows = useMemo(() => {
    const m = new Map<number, any>();
    for (const r of d?.rows ?? []) if (r.expiration === e) m.set(r.strike, { ...m.get(r.strike), strike: r.strike, [r.right]: r });
    return [...m.values()].sort((a, b) => a.strike - b.strike);
  }, [d, e]);
  return (
    <div className="chain">
      <div className="flds">
        <FieldBox label="Day" type="date" value={day || d?.date || ""} onChange={setDay} />
        <FieldBox label="New York time" type="time" value={time} onChange={setTime} />
        <FieldBox label="Expires" type="choice" value={e || ""} onChange={setExp} choices={(d?.expirations || []).map((x: string) => [x, x])} />
      </div>
      {q.isError ? <Failed what="There is no chain for that moment." error={q.error} again={() => q.refetch()} /> : !d ? <p className="note" role="status">Reading the chain…</p> : (
        <>
          <p className="note">{sym} stood at {num(d.spot)}. {`Recorded on ${date(d.date)} at ${timeNY(d.ts)} New York time; ${plural(d.snapshots.length, "moment")} of that day ${d.snapshots.length === 1 ? "is" : "are"} stored. What is shaded was in the money.`}</p>
          <div className="chain-x"><table>
            <thead><tr><th colSpan={SIDE.length}>Calls</th><th /><th colSpan={SIDE.length}>Puts</th></tr>
              <tr>{SIDE.map(([k, l]) => <th key={`c${k}`}>{l}</th>)}<th>Strike</th>{SIDE.map(([k, l]) => <th key={`p${k}`}>{l}</th>)}</tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.strike}>
                {SIDE.map(([k, , f]) => <td key={`c${k}`} data-in={r.strike < d.spot || undefined}>{r.C ? f(r.C[k]) : ""}</td>)}
                <th scope="row">{r.strike}</th>
                {SIDE.map(([k, , f]) => <td key={`p${k}`} data-in={r.strike > d.spot || undefined}>{r.P ? f(r.P[k]) : ""}</td>)}
              </tr>
            ))}</tbody>
          </table></div>
        </>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------ providers with a key */
export function Providers({ onJob }: { onJob: (id: string) => void }) {
  const [check, setCheck] = useState(false), off = useOffline();
  const p = useQuery({ queryKey: ["providers", check], queryFn: () => api.get<any[]>(`/api/data/providers?check=${check}`) });
  const [f, setF] = useState({ provider: "thetadata", symbol: "SPY", start: "2024-01-02", end: "2024-01-31", interval: "15", include_options: true });
  const go = useMutation({ mutationFn: () => api.post<{ id: string }>("/api/data/ingest", { ...f, interval: Number(f.interval) || 15 }), onSuccess: (r) => onJob(r.id), onError: failed });
  const set = (k: keyof typeof f) => (v: string) => setF((x) => ({ ...x, [k]: v }));
  return (
    <div>
      <p className="note">These sell option bids and offers. Keys are entered in Settings. What was fetched before is not fetched again, and a missing bid or offer is recorded as missing: it is never filled in with a calculated price.</p>
      {p.isError ? <Failed what="The providers could not be listed." error={p.error} again={() => p.refetch()} /> : (
        <div className="tbl-x"><table className="tbl">
          <thead><tr><th>Provider</th><th>State</th><th>Step</th><th className="r">Kept here</th><th>Setting it up</th></tr></thead>
          <tbody>{(p.data || []).map((x) => (
            <tr key={x.name}><th scope="row">{x.label}</th><td className={x.status.ok ? "yes" : undefined}>{x.status.message}</td><td>{x.resolution}</td><td className="r">{bytes(x.cache_bytes)}</td><td className="wrap">{x.docs}</td></tr>
          ))}</tbody>
        </table></div>
      )}
      <div className="data-free">
        <FieldBox label="Provider" type="choice" value={f.provider} onChange={set("provider")} choices={(p.data || []).map((x) => [x.name, x.label])} />
        <FieldBox label="Symbol" type="text" value={f.symbol} onChange={(v) => set("symbol")(v.toUpperCase())} />
        <FieldBox label="From" type="date" value={f.start} onChange={set("start")} />
        <FieldBox label="To" type="date" value={f.end} onChange={set("end")} />
        <FieldBox label="A moment every" type="int" after="minutes" value={f.interval} onChange={set("interval")} />
        <label className="nb"><input type="checkbox" checked={f.include_options} onChange={(e) => setF({ ...f, include_options: e.target.checked })} /> with option chains</label>
        <button className="btn2 main" onClick={() => go.mutate()} disabled={off || go.isPending}>Download</button>
        <button className="btn2" onClick={() => setCheck(true)} disabled={off || check}>Test the connections</button>
      </div>
      {off && <p className="note warn">{OFF}</p>}
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------ one file */
const KINDS: Record<string, [string, string]> = {
  option_quotes: ["Option bids and offers", "ts, expiration, strike, right (C or P), bid, ask; also read when there: bid_size, ask_size, volume, open_interest, iv, delta, gamma, theta, vega, underlying_price, quote_ts"],
  underlying_minutes: ["Prices by the minute", "ts (when the bar starts), open, high, low, close; also volume"],
  underlying_daily: ["Daily prices", "date, open, high, low, close; also volume"],
  events: ["Events", "date, event_type; also time, description"],
  corporate_actions: ["Splits and dividends", "ex_date, action (split or dividend); also ratio, amount"],
};
const CLOCKS: [string, string][] = [["America/New_York", "New York"], ["America/Chicago", "Chicago"], ["America/Los_Angeles", "Pacific"], ["UTC", "UTC"], ["Europe/London", "London"]];

export function ImportForm({ onJob }: { onJob: (id: string) => void }) {
  const file = useRef<HTMLInputElement>(null);
  const [f, setF] = useState({ kind: "option_quotes", symbol: "", tz: "America/New_York", settlement: "physical", exercise: "american", multiplier: "100" });
  const set = (k: keyof typeof f) => (v: string) => setF((x) => ({ ...x, [k]: v }));
  const up = useMutation({
    mutationFn: () => {
      const chosen = file.current?.files?.[0];
      if (!chosen) throw new Error("Choose a file first.");
      const fd = new FormData();
      fd.append("file", chosen); fd.append("kind", f.kind); fd.append("symbol", f.symbol); fd.append("tz", f.tz);
      fd.append("meta", JSON.stringify({ settlement: f.settlement, exercise: f.exercise, multiplier: Number(f.multiplier) || 100 }));
      return api.form<{ id: string }>("/api/data/import", fd);
    },
    onSuccess: (r) => onJob(r.id), onError: failed,
  });
  const priced = f.kind.startsWith("option") || f.kind.startsWith("underlying");
  return (
    <section>
      <h2 className="data-h">One file with plain columns</h2>
      <div className="data-free">
        <div className="fld" data-type="file"><label htmlFor="data-file">File</label><input id="data-file" ref={file} type="file" accept=".csv,.parquet,.pq" /></div>
        <FieldBox label="What it holds" type="choice" value={f.kind} onChange={set("kind")} choices={Object.entries(KINDS).map(([k, [l]]) => [k, l])} />
        <FieldBox label="Symbol" type="text" value={f.symbol} onChange={(v) => set("symbol")(v.toUpperCase())} placeholder="SPY" />
        <FieldBox label="Its clock" type="choice" value={f.tz} onChange={set("tz")} choices={CLOCKS} />
        <button className="btn2 main" onClick={() => up.mutate()} disabled={up.isPending}>{up.isPending ? "Reading…" : "Import"}</button>
      </div>
      <p className="note">Columns it needs: {KINDS[f.kind][1]}. The usual other names for them are understood. A row with an offer below its bid, a negative price or neither call nor put is left out and counted, never repaired.</p>
      {priced && <details className="more"><summary>What kind of contract its options are (American, settled in shares, 100 a contract)</summary>
        <div className="flds">
          <FieldBox label="Settled in" type="choice" value={f.settlement} onChange={set("settlement")} choices={[["physical", "shares"], ["cash", "cash"]]} />
          <FieldBox label="Exercise" type="choice" value={f.exercise} onChange={set("exercise")} choices={[["american", "American"], ["european", "European"]]} />
          <FieldBox label="Shares a contract" type="int" value={f.multiplier} onChange={set("multiplier")} />
        </div>
      </details>}
    </section>
  );
}

/* ------------------------------------------------------------------------------------------------ simulated symbols */
export function DemoForm({ onJob }: { onJob: (id: string) => void }) {
  const [f, setF] = useState({ start: "2023-01-03", end: "2024-12-31", seed: "20240101", interval: "15" });
  const set = (k: keyof typeof f) => (v: string) => setF((x) => ({ ...x, [k]: v }));
  const go = useMutation({ mutationFn: () => api.post<{ id: string }>("/api/data/demo", { start: f.start, end: f.end, seed: Number(f.seed) || 1, interval: Number(f.interval) || 15 }), onSuccess: (r) => onJob(r.id), onError: failed });
  return (
    <div>
      <p className="note">Makes three invented symbols, DEMO, DEMOX and DEMOVIX, with option chains, by a model. They are no market data: every result on them says SIMULATED, nothing reads them unless it names them, and they never stand in for real prices that are missing. Gaps, stale prices and a missing day are put in on purpose, to test that they are noticed.</p>
      <div className="data-free">
        <FieldBox label="From" type="date" value={f.start} onChange={set("start")} />
        <FieldBox label="To" type="date" value={f.end} onChange={set("end")} />
        <FieldBox label="Seed" type="int" value={f.seed} onChange={set("seed")} note="the same seed makes the same market" />
        <FieldBox label="A moment every" type="int" after="minutes" value={f.interval} onChange={set("interval")} />
        <button className="btn2" onClick={() => confirm("Make the simulated symbols DEMO, DEMOX and DEMOVIX? They are no market data and only for testing the software.") && go.mutate()} disabled={go.isPending}>Make them</button>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------ every dataset */
const HOLDS: Record<string, string> = { quote: "option bids and offers", trade: "option trade prints", index: "option index values" };
const count = (x: any, y?: any) => (typeof x === "number" ? x : Array.isArray(x) ? x.length : typeof y === "number" ? y : Array.isArray(y) ? y.length : 0);

/** One row a dataset: one provider, one kind of price, one step, one version. They are never merged, so a trade is never read as an offer. */
export function Datasets() {
  const q = useQuery({ queryKey: ["datasets"], queryFn: () => api.get<any[]>("/api/data/datasets"), staleTime: 30_000 });
  const [made, setMade] = useState(false);
  if (q.isError) return <Failed what="The stored datasets could not be listed." error={q.error} again={() => q.refetch()} />;
  if (!q.data) return <p className="note" role="status">Reading what is stored…</p>;
  const rows = q.data.filter((d) => made || !d.synthetic);
  return (
    <div>
      <p className="note">What came from different sources, or is of a different kind, is kept apart and never merged. Hold the pointer over a row for its limits.</p>
      {q.data.some((d) => d.synthetic) && <p className="note"><label className="nb"><input type="checkbox" checked={made} onChange={(e) => setMade(e.target.checked)} /> show the simulated ones too</label></p>}
      {!rows.length ? <p className="note">Nothing is stored.</p> : (
        <div className="tbl-x"><table className="tbl">
          <thead><tr><th>Symbol</th><th>What</th><th>From</th><th>Step</th><th>Dates</th><th className="r">Days</th><th className="r">Missing</th><th className="r">In part</th><th className="r">Rows</th><th className="r">Size</th><th>Version</th><th>Terms</th></tr></thead>
          <tbody>{rows.map((d) => {
            const gone = count(d.missing_count, d.missing_sessions), part = count(d.partial_sessions, d.incomplete_sessions);
            return (
              <tr key={d.id} title={(d.limitations || []).join("\n") || undefined}>
                <th scope="row">{d.symbol}{d.synthetic && <small>simulated</small>}</th>
                <td>{d.dtype === "options" ? HOLDS[d.obs] ?? `option ${d.obs}` : d.obs === "index" ? "index values" : "prices"}</td>
                <td>{d.provider}</td><td>{d.resolution}</td><td>{dateRange(d.first, d.last)}</td>
                <td className="r">{int(d.sessions || 0)}</td><td className={gone ? "r warn" : "r q"}>{gone ? int(gone) : "none"}</td><td className={part ? "r warn" : "r q"} title="Days of which only a part was fetched. They are never used as if they were whole.">{part ? int(part) : "none"}</td>
                <td className="r">{compact(d.rows)}</td><td className="r">{bytes(d.bytes)}</td><td title={`${plural(d.manifests, "list")} of its files`}>{d.version}<small>{String(d.head || "").slice(0, 8)}</small></td>
                <td>{d.url ? <a href={d.url} target="_blank" rel="noreferrer">{d.license || "its page"}</a> : d.license || "not recorded"}</td>
              </tr>
            );
          })}</tbody>
        </table></div>
      )}
    </div>
  );
}

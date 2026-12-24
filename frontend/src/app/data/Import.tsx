/* Files the owner already has. Both forms read first and store second, as the Futures page does: what was read is shown with its first and last day,
   the rows that are left out and why, and what storing does to what is there. Dates that can be read two ways are asked about, never guessed. */
import { useMutation } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api, useJob } from "@/lib/api";
import { bytes } from "@/lib/format";
import { wholeNumber } from "@/lib/typed";
import { int, plural } from "@/pages/v12/format";
import { FieldBox } from "../Fields";
import { askWords, closedWords, foundInFile, foundInFolder, foundTitle, foundWords, plainly, storeWords, type Ask, type Found } from "./found";

type Order = "mdy" | "dmy";
const KINDS: Record<string, [string, string]> = {
  option_quotes: ["Option bids and offers", "ts, expiration, strike, right (C or P), bid, ask; also read when there: bid_size, ask_size, volume, open_interest, iv, delta, gamma, theta, vega, underlying_price, quote_ts"],
  underlying_minutes: ["Prices by the minute", "ts (when the bar starts; or date and time), open, high, low, close; also volume"],
  underlying_daily: ["Daily prices", "date, open, high, low, close; also volume"],
  events: ["Events", "date, event_type; also time (New York), description"],
  corporate_actions: ["Splits and dividends", "ex_date, action (split or dividend); also ratio, amount"],
};
const CLOCKS: [string, string][] = [["America/New_York", "New York"], ["America/Chicago", "Chicago"], ["America/Los_Angeles", "Pacific"], ["UTC", "UTC"], ["Europe/London", "London"]];

/** The dates can be read two ways: one press says which, and the files are read again. */
function Which({ ask, busy, onOrder }: { ask: Ask; busy: boolean; onOrder: (o: Order) => void }) {
  const { question, ways } = askWords(ask);
  return (
    <section className="data-found" data-testid="import-ask">
      <h3>How are its dates written?</h3>
      <p>{question}</p>
      <p className="data-found-go">{ways.map(([o, words]) => <button key={o} className="btn2" disabled={busy} onClick={() => onOrder(o)} data-testid={`import-${o}`}>{words}</button>)}</p>
    </section>
  );
}

/** What was read, before anything is stored. */
function What({ found, busy, onStore, onDrop }: { found: Found; busy: boolean; onStore: (fresh: boolean) => void; onDrop: () => void }) {
  const [fresh, setFresh] = useState(false);
  const b = found.before;
  return (
    <section className="data-found" data-testid="import-found">
      <h3>{foundTitle(found)}</h3>
      {foundWords(found).map((w) => <p key={w}>{w}</p>)}
      {found.rows > 0 && <>
        <h4>What storing does</h4>
        {storeWords(found).map((w) => <p key={w}>{w}</p>)}
        {b && <>
          {b.closed > 0 && <p className="warn">{closedWords(b.closed, b.days)}</p>}
          <label className="data-found-tick"><input type="checkbox" checked={fresh} onChange={(e) => setFresh(e.target.checked)} data-testid="import-fresh" />Take out {b.days === 1 ? "the day" : `all ${int(b.days)} days`} of the earlier import first, so that only this file is left. It cannot be undone.</label>
        </>}
      </>}
      <p className="data-found-go">
        {found.rows > 0 && <button className="btn2 main" disabled={busy} onClick={() => onStore(fresh)} data-testid="import-go">{busy ? "Storing…" : "Store these rows"}</button>}
        <button className="lnk quiet" disabled={busy} onClick={onDrop}>{found.rows > 0 ? "Don't store them" : "Put this away"}</button>
      </p>
    </section>
  );
}

const Wrong = ({ words }: { words: string | null }) => words ? <p className="note warn" role="alert" data-testid="import-problem">{words}</p> : null;

/* ------------------------------------------------------------------------------------------------ one file */
export function ImportForm({ onJob }: { onJob: (id: string) => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [f, setF] = useState({ kind: "option_quotes", symbol: "", tz: "America/New_York", settlement: "physical", exercise: "american", multiplier: "100" });
  const [got, setGot] = useState<any>(null), [bad, setBad] = useState<string | null>(null);
  const clear = () => { setGot(null); setBad(null); };
  /** what was read belongs to the choices it was read with: a changed choice puts it away */
  const set = (k: keyof typeof f) => (v: string) => { setF((x) => ({ ...x, [k]: v })); clear(); };
  const wrong = (e: Error) => { setGot(null); setBad(e.message); };
  const priced = f.kind.startsWith("option") || f.kind.startsWith("underlying"), a = wholeNumber(f.multiplier, 1);
  const read = useMutation({
    mutationFn: (order: Order | "") => {
      if (!file) throw new Error("Choose a file first.");
      if (priced && !a.ok) throw new Error(`Shares a contract: ${a.why}`);
      const fd = new FormData();
      for (const [k, v] of [["file", file], ["kind", f.kind], ["symbol", f.symbol], ["tz", f.tz], ["order", order]] as [string, string | File][]) fd.append(k, v);
      fd.append("meta", JSON.stringify({ settlement: f.settlement, exercise: f.exercise, multiplier: a.ok ? a.value : 100 }));
      return api.form<any>("/api/data/import/read", fd);
    },
    onMutate: clear, onSuccess: setGot, onError: wrong,
  });
  const store = useMutation({ mutationFn: (fresh: boolean) => api.post<{ id: string }>("/api/data/import/store", { token: got.token, fresh }), onSuccess: (r) => { clear(); onJob(r.id); }, onError: wrong });
  return (
    <section data-testid="file-import">
      <h2 className="data-h">One file with plain columns</h2>
      <div className="data-free">
        <div className="fld" data-type="file"><label htmlFor="data-file">File</label><input id="data-file" type="file" accept=".csv,.txt,.parquet,.pq" onChange={(e) => { setFile(e.target.files?.[0] ?? null); clear(); }} data-testid="file-import-file" /></div>
        <FieldBox label="What it holds" type="choice" value={f.kind} onChange={set("kind")} choices={Object.entries(KINDS).map(([k, [l]]) => [k, l])} testid="file-import-kind" />
        {f.kind !== "events" && <FieldBox label="Symbol" type="text" value={f.symbol} onChange={(v) => set("symbol")(v.toUpperCase())} placeholder="SPY" testid="file-import-symbol" />}
        <FieldBox label="Its clock" type="choice" value={f.tz} onChange={set("tz")} choices={CLOCKS} />
        <button className="btn2 main" onClick={() => read.mutate("")} disabled={!file || read.isPending} data-testid="file-import-read">{read.isPending ? "Reading…" : "Read the file"}</button>
      </div>
      <p className="note">Columns it needs: {KINDS[f.kind][1]}. The usual other names for them are understood. Reading stores nothing: you see its first and last day first, and which rows cannot be right. Those are left out and counted by reason, never repaired.</p>
      <Wrong words={bad} />
      {got?.ask ? <Which ask={got.ask} busy={read.isPending} onOrder={(o) => read.mutate(o)} /> : got && <What key={got.token ?? "none"} found={foundInFile(got)} busy={store.isPending} onStore={(x) => store.mutate(x)} onDrop={clear} />}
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

/* ------------------------------------------------------------------------------------------------ a folder of files */
export function BulkImportPanel({ onJob }: { onJob: (id: string) => void }) {
  const [f, setF] = useState({ path: "", symbol: "", provider: "import" });
  const [info, setInfo] = useState<any>(null), [got, setGot] = useState<any>(null), [bad, setBad] = useState<string | null>(null);
  const [reading, setReading] = useState<{ id: string; order: Order | null } | null>(null);
  const order = useRef<Order | null>(null);
  const clear = () => { setInfo(null); setGot(null); setBad(null); setReading(null); order.current = null; };
  const set = (k: keyof typeof f) => (v: string) => { setF((x) => ({ ...x, [k]: v })); clear(); };
  const ask = (dry: boolean) => api.post<{ id: string }>("/api/data/import/bulk", { path: f.path, symbol: f.symbol || null, provider: f.provider || "import", order: order.current, dry });
  const wrong = (e: Error) => { setReading(null); setBad(e.message); };
  /** a large archive takes minutes to read, so it is read as a job, whose own words are shown meanwhile */
  const read = useMutation({ mutationFn: () => ask(true), onMutate: () => { setGot(null); setBad(null); }, onSuccess: (r) => setReading({ id: r.id, order: order.current }), onError: wrong });
  const look = useMutation({ mutationFn: () => api.post<any>("/api/data/import/inspect", { path: f.path }), onMutate: clear, onError: wrong,
    onSuccess: (r) => { setInfo(r); if (r.files.length) read.mutate(); else setBad("There is no file there that Strata can read as prices or options."); } });
  const job = useJob(reading?.id, (s) => {
    const id = reading?.id;
    if (s.status !== "done") { setReading(null); setBad(s.status === "cancelled" ? "The reading was stopped. Nothing is stored." : `The files were not read: ${plainly(s.message)}`); return; }
    api.get<any>(`/api/runs/${id}`).then((run) => { setReading(null); setGot(run.summary); }, wrong);
  });
  const store = useMutation({ mutationFn: () => ask(false), onSuccess: (r) => { clear(); onJob(r.id); }, onError: wrong });
  const busy = look.isPending || read.isPending || !!reading;
  useEffect(() => { if (got?.ask) document.querySelector<HTMLElement>("[data-testid=bulk-import] [data-testid=import-ask] button")?.focus(); }, [got]);
  return (
    <section data-testid="bulk-import">
      <h2 className="data-h">A folder, a ZIP archive or a large file</h2>
      <p className="note">Files from the usual sellers of prices are recognised by their columns. They are read first and what is in them is shown; nothing is stored until you ask for it.</p>
      <div className="data-free">
        <div className="data-path"><FieldBox label="Where it is on this Mac" type="text" placeholder="/Users/you/Downloads/spy_options.zip" value={f.path} onChange={set("path")} testid="import-path" /></div>
        <FieldBox label="Symbol" type="text" value={f.symbol} onChange={(v) => set("symbol")(v.toUpperCase())} note="only if the files do not say" />
        <FieldBox label="Dataset name" type="text" value={f.provider} onChange={(v) => set("provider")(v.replace(/[^a-z0-9_]/gi, "").toLowerCase())} note="kept apart under this name" />
        <button className="btn2 main" disabled={!f.path || busy} onClick={() => look.mutate()} data-testid="import-inspect">{busy ? "Reading…" : "Read them"}</button>
      </div>
      {info && <>
        <p className="note" role="status">{plural(info.files.length, "importable file")}, {bytes(info.bytes)}{info.kinds.length ? `: ${info.kinds.map((k: string) => k.replace(/_/g, " ")).join(", ")}` : ""}. {info.note}{reading && job ? ` ${job.message && job.message !== "queued" ? `Reading ${job.message}` : "Reading every row"}…` : ""}</p>
        <div className="tbl-x"><table className="tbl"><tbody>
          {info.files.slice(0, 30).map((x: any) => <tr key={x.path}><th scope="row" title={x.path}>{x.path.split("/").slice(-1)[0]}</th><td>{x.label}</td><td>{x.archive ? `${plural(x.members, "file")} inside, ${bytes(x.uncompressed_bytes)}` : ""}</td></tr>)}
          {info.unrecognised.map((x: any) => <tr key={x.path}><th scope="row" title={x.path}>{x.path.split("/").slice(-1)[0]}</th><td className="warn" colSpan={2}>{x.why ? `not read: ${x.why}` : `not recognised; its columns are ${x.columns.slice(0, 6).join(", ")}`}</td></tr>)}
        </tbody></table></div>
      </>}
      <Wrong words={bad} />
      {got?.ask ? <Which ask={got.ask} busy={busy} onOrder={(o) => { order.current = o; read.mutate(); }} /> : got && <What found={foundInFolder(got)} busy={store.isPending} onStore={() => store.mutate()} onDrop={clear} />}
      <details className="more"><summary>Files that are recognised</summary>
        <p className="note">{Object.values((info?.formats as Record<string, string>) || FORMATS).join("; ")}. Trades are stored as trades and bids and offers as bids and offers. What is imported never overwrites what was downloaded.</p>
      </details>
    </section>
  );
}
const FORMATS = { a: "OptionsDX (calls and puts side by side)", b: "Cboe DataShop option quotes, at the close or at intervals", c: "historicaloptiondata.com", d: "a DoltHub option_chain export", e: "ThetaData end-of-day exports",
  f: "Polygon or Massive aggregates of options and shares", g: "Databento price bars with OCC symbols", h: "Stooq bars", i: "Yahoo Finance daily files", j: "bars without a header row (Kibot, FirstRate)", k: "any file with expiration, strike, type, bid and ask" };

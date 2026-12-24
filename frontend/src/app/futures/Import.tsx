/* Bars of your own from a file. Nothing is stored until the file has been read and shown: what is in it, what is doubtful about it, which rows
   are left out and why, and exactly what storing it does to bars that are already there. */
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { dateRange, int, plural } from "@/pages/v12/format";
import { Problem } from "@/pages/v12/ui";
import { FieldBox } from "../Fields";
import { commitImport, previewImport, type ImportPreview, type Overview } from "./api";

const ZONES: [string, string][] = [["America/Chicago", "Chicago (the exchange)"], ["America/New_York", "New York"], ["America/Los_Angeles", "Pacific"], ["UTC", "UTC"], ["Europe/London", "London"], ["Asia/Tokyo", "Tokyo"]];
const HOLDS: [string, string][] = [["contract", "One contract month"], ["provider_continuous", "Months joined into one history"]];
const STAMP: [string, string][] = [["start", "when it starts (09:30 covers 09:30–09:31)"], ["end", "when it ends (09:31 covers 09:30–09:31)"]];
/** a moment on one city's clock, with its date when asked: "Sunday 15 November 2026 at 18:00" */
const at = (iso: string, zone: string, day = false) => new Intl.DateTimeFormat("en-GB", { timeZone: zone, hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  ...(day ? { weekday: "long", day: "numeric", month: "long", year: "numeric" } as const : {}) }).format(new Date(iso));
const four = (x: number[]) => x.map((v) => v.toLocaleString("en-US", { minimumFractionDigits: 2 })).join(" / ");

export function Import({ o }: { o: Overview }) {
  const qc = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [form, setForm] = useState({ root: o.instruments[0]?.root ?? "NQ", kind: "contract", contract: "", tz: "America/Chicago", stamp: "start" });
  const [busy, setBusy] = useState<"read" | "store" | null>(null);
  const [problem, setProblem] = useState<unknown>(null);
  const [found, setFound] = useState<ImportPreview | null>(null);
  const [stored, setStored] = useState<ImportPreview | null>(null);
  const [replace, setReplace] = useState(false);
  const clear = () => { setFound(null); setStored(null); setProblem(null); setReplace(false); };
  /** what was read belongs to the choices it was read with: a changed choice puts it away */
  const set = (key: keyof typeof form) => (v: string) => { setForm((f) => ({ ...f, [key]: v })); clear(); };

  async function read() {
    if (!file) return;
    clear(); setBusy("read");
    const f = new FormData();
    f.append("file", file);
    for (const [k, v] of Object.entries(form)) if (k !== "contract") f.append(k, v);
    if (form.kind === "contract" && form.contract.trim()) f.append("contract", form.contract.trim());
    try { setFound(await previewImport(f)); } catch (e) { setProblem(e); } finally { setBusy(null); }
  }
  async function store() {
    if (!found?.token) return;
    setBusy("store"); setProblem(null);
    try {
      setStored(await commitImport(found.token, replace));
      setFound(null);
      qc.invalidateQueries({ queryKey: ["futures"] });
    } catch (e) { setProblem(e); } finally { setBusy(null); }
  }

  const q = found?.quality, was = found?.existing;
  const findings = q ? (q.findings ?? q.warnings.map((words) => ({ kind: words, words }))) : [];
  return (
    <div className="fut-import" data-testid="futures-import">
      <div className="flds">
        <div className="fld" data-type="file">
          <label htmlFor="fut-file">File</label>
          <input id="fut-file" type="file" accept=".csv,.parquet,.txt" onChange={(e) => { setFile(e.target.files?.[0] ?? null); clear(); }} data-testid="futures-import-file" />
          <small>CSV or text whose first line names the columns, or Parquet</small>
        </div>
        <FieldBox label="Instrument" type="choice" value={form.root} onChange={set("root")} choices={o.instruments.map((i) => [i.root, `${i.root}, ${i.name}`])} />
        <FieldBox label="What the file holds" type="choice" value={form.kind} onChange={set("kind")} choices={HOLDS}
          note={form.kind === "contract" ? "Prices over many months are usually a joined history" : "Joined prices are no contract you could have traded"} />
        {form.kind === "contract" && (
          <FieldBox label="Contract month" type="text" value={form.contract} onChange={set("contract")} placeholder={`type it, for example ${form.root}Z2026`} note={`${form.root}Z2026 is December 2026`} />
        )}
        <FieldBox label="The file's clock" type="choice" value={form.tz} onChange={set("tz")} choices={ZONES} />
        <FieldBox label="A bar is dated" type="choice" value={form.stamp} onChange={set("stamp")} choices={STAMP} />
      </div>
      <div className="fut-go">
        <button className="btn2 main" onClick={read} disabled={!file || !!busy} data-testid="futures-import-preview">{busy === "read" ? "Reading the file…" : "Read the file"}</button>
        <p>{file ? "Reading stores nothing: you see what is in it first." : "Choose a file first. Reading it stores nothing."}</p>
      </div>
      {problem ? <Problem error={problem} what="Nothing was stored. Correct the choices above or the file, then read it again." testid="futures-import-problem" /> : null}

      {found && q && (
        <section className="fut-found" data-testid="futures-import-report">
          <h3>{int(found.bars)} bars of {q.series}, {dateRange(q.first_trade_date, q.last_trade_date)}</h3>
          <p>
            {plural(q.trade_dates, "trade date")}, {q.res} bars.
            {q.res !== "1d" && found.first ? ` The first bar starts on ${at(found.first, "America/New_York", true)} New York time, ${at(found.first, "America/Chicago")} in Chicago.` : ""}
            {found.clock ? ` ${found.clock}` : ""}
            {q.timezone_check?.words ? <span data-testid="futures-import-clock"> {q.timezone_check.words}</span> : null}
            {q.usable_for.length > 0 && <span data-testid="futures-import-usable"> Good for {q.usable_for.join("; ")}.</span>}
          </p>
          {findings.length > 0 ? (
            <>
              <h4>Look at these first</h4>
              <ul data-testid="futures-import-findings">{findings.map((x) => <li key={x.words}>{x.words}</li>)}</ul>
              <p className="note">Storing keeps the bars exactly as read, and these words stay beside them. If one says the file is not what you chose above, correct the choice and read it again.</p>
            </>
          ) : <p>Nothing about these bars looks wrong.</p>}
          <h4>What storing does</h4>
          <p data-testid={was ? "futures-import-existing" : "futures-import-new"}>{found.will_store}</p>
          {!!was?.other_prices_examples?.length && (
            <div className="tbl-x"><table className="tbl" data-testid="futures-import-differences">
              <caption>{plural(was.other_prices ?? 0, "stored bar")} with other prices in the file{(was.other_prices ?? 0) > was.other_prices_examples.length ? `, the first ${was.other_prices_examples.length}` : ""}</caption>
              <thead><tr><th scope="col">Time (UTC)</th><th scope="col">Stored: open / high / low / close</th><th scope="col">In the file</th></tr></thead>
              <tbody>{was.other_prices_examples.map((x) => <tr key={x.time}><td>{x.time.slice(0, 16).replace("T", " ")}</td><td>{four(x.stored)}</td><td>{four(x.file)}</td></tr>)}</tbody>
            </table></div>
          )}
          {was && !!was.replaced_bars && (
            <label className="fut-tick">
              <input type="checkbox" checked={replace} onChange={(e) => setReplace(e.target.checked)} data-testid="futures-import-replace" />
              Replace {was.replaced_bars === 1 ? "that stored bar" : `those ${int(was.replaced_bars)} stored bars`}. It cannot be undone, and results that used them will say so.
            </label>
          )}
          <div className="fut-go">
            <button className="btn2 main" onClick={store} disabled={!!busy || (!!was?.replaced_bars && !replace)} data-testid="futures-import-commit">{busy === "store" ? "Storing…" : was ? "Add to the stored series" : "Store these bars"}</button>
            <button className="lnk quiet" onClick={clear} disabled={!!busy}>Don't store them</button>
          </div>
        </section>
      )}
      {stored && (
        <p role="status" data-testid="futures-import-done">
          {stored.merged
            ? `Stored in ${stored.quality.series}: ${int(stored.merged.replaced_bars)} bars replaced, ${int(stored.merged.added_bars)} added. It now holds ${int(stored.merged.bars_now)} bars; it held ${int(stored.merged.stored_before)}.`
            : `Stored ${int(stored.bars)} bars of ${stored.quality.series} as a series of its own.`}
          {" "}No other stored series was changed. It is listed under “What is stored”.
        </p>
      )}
    </div>
  );
}

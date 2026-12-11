// V13: importing the user's own futures bars (CSV or Parquet). The file is read and its quality report shown first; nothing is
// stored until the user commits that preview.
import { useId, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Problem } from "@/pages/v12/ui";
import { date as fmtDate, int } from "@/pages/v12/format";
import { commitImport, previewImport, type ImportPreview, type Instrument } from "./api";

const ZONES = ["America/Chicago", "America/New_York", "UTC", "Europe/London", "Asia/Tokyo"];

export function ImportForm({ instruments }: { instruments: Instrument[] }) {
  const id = useId();
  const qc = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [root, setRoot] = useState("NQ");
  const [kind, setKind] = useState("contract");
  const [contract, setContract] = useState("");
  const [tz, setTz] = useState("America/Chicago");
  const [stamp, setStamp] = useState("start");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const [pre, setPre] = useState<ImportPreview | null>(null);
  const [done, setDone] = useState<ImportPreview | null>(null);
  // S2-3: storing into a series that is already stored replaces its bars at the file's times; only after this box is ticked
  const [replaceOk, setReplaceOk] = useState(false);

  const preview = async () => {
    if (!file) return;
    setBusy(true); setErr(null); setPre(null); setDone(null); setReplaceOk(false);
    const f = new FormData();
    f.append("file", file); f.append("root", root); f.append("kind", kind); f.append("tz", tz); f.append("stamp", stamp);
    if (kind === "contract" && contract.trim()) f.append("contract", contract.trim());
    try { setPre(await previewImport(f)); } catch (e) { setErr(e); } finally { setBusy(false); }
  };
  const commit = async () => {
    if (!pre?.token) return;
    setBusy(true); setErr(null);
    try { setDone(await commitImport(pre.token, !!pre.existing && replaceOk)); setPre(null); qc.invalidateQueries({ queryKey: ["v13-futures"] }); } catch (e) { setErr(e); } finally { setBusy(false); }
  };
  const q = pre?.quality;
  return (
    <div data-testid="futures-import">
      <div className="fut-form">
        <label htmlFor={`${id}-file`}>File (CSV with a header, or Parquet)
          <input id={`${id}-file`} type="file" accept=".csv,.parquet,.txt" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setPre(null); setDone(null); }} data-testid="futures-import-file" />
        </label>
        <label htmlFor={`${id}-root`}>Instrument
          <select id={`${id}-root`} value={root} onChange={(e) => setRoot(e.target.value)}>
            {instruments.map((i) => <option key={i.root} value={i.root}>{i.root} — {i.name}</option>)}
          </select>
        </label>
        <label htmlFor={`${id}-kind`}>What the file holds
          <select id={`${id}-kind`} value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="contract">One contract month (such as December 2026)</option>
            <option value="provider_continuous">A continuous price history (months joined together)</option>
          </select>
          <small style={{ display: "block", color: "var(--mute)" }}>Not sure? An ordinary download of prices over many months is a continuous history.</small>
        </label>
        {kind === "contract" && (
          <label htmlFor={`${id}-contract`}>Contract month (required: {root}, a month letter, the year, such as {root}Z2026 for December 2026)
            <input id={`${id}-contract`} value={contract} onChange={(e) => setContract(e.target.value)} placeholder={`type it, for example ${root}Z2026`} />
          </label>
        )}
        <label htmlFor={`${id}-tz`}>Time zone of the file's times
          <select id={`${id}-tz`} value={tz} onChange={(e) => setTz(e.target.value)}>{ZONES.map((z) => <option key={z}>{z}</option>)}</select>
        </label>
        <label htmlFor={`${id}-stamp`}>A bar's time is its
          <select id={`${id}-stamp`} value={stamp} onChange={(e) => setStamp(e.target.value)}>
            <option value="start">start (the 09:30 bar covers 09:30–09:31)</option>
            <option value="end">end (the 09:31 bar covers 09:30–09:31)</option>
          </select>
        </label>
      </div>
      <div className="fut-actions">
        <button className="fut-btn" onClick={preview} disabled={!file || busy} data-testid="futures-import-preview">{busy && !pre ? "Reading the file…" : "Read the file and check it"}</button>
        <span className="v12-chart-note" style={{ marginTop: 0 }}>Reading stores nothing: you see what Strata found first.</span>
      </div>
      {err ? <Problem error={err} what="Nothing was stored. Correct the choices above or the file, then read it again." testid="futures-import-problem" /> : null}
      {pre && q && (
        <div className="fut-confirm" data-testid="futures-import-report">
          <p>
            Strata read {int(pre.bars)} bars of {q.series} ({q.res}) over {int(q.trade_dates)} trade dates, {fmtDate(q.first_trade_date)} to {fmtDate(q.last_trade_date)}.
            {q.duplicates_dropped ? ` ${int(q.duplicates_dropped)} repeated times were dropped (the last copy kept).` : ""}
            {q.timezone_check?.busiest_ny_hour != null ? ` The busiest New York hour is ${q.timezone_check.busiest_ny_hour}:00${q.timezone_check.ok ? ", as expected for these contracts" : ""}.` : ""}
          </p>
          {q.warnings.length > 0 ? (
            <ul className="fut-findings">{q.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
          ) : <p>The quality check found nothing to warn about.</p>}
          {q.usable_for.length > 0 && <p data-testid="futures-import-usable">Usable for: {q.usable_for.join("; ")}.</p>}
          {q.warnings.length > 0 && <p className="v12-under">Storing keeps these bars exactly as read; the findings above stay listed beside them, and a result that uses them says so. If a finding means the file is not what you chose above, do not store it: correct the choices and read it again.</p>}
          {pre.existing && (
            <div className="v12-under" data-testid="futures-import-existing">
              <p>
                {pre.existing.series_id} ({pre.existing.res}) is already stored from an earlier import: {int(pre.existing.stored_bars)} bars
                {pre.existing.source_file ? `, last from the file ${pre.existing.source_file}` : ""}. Storing this file adds its bars to that series:
                {pre.existing.replaced_bars != null
                  ? ` ${int(pre.existing.replaced_bars)} stored bars would be replaced by this file's bars at the same times, and ${int(pre.existing.added_bars ?? 0)} would be added.`
                  : " the stored bars at every time this file also has would be replaced."}
                {" "}The series would then be described as coming from this file. To keep both, give this file another contract month or kind.
              </p>
              <label>
                <input type="checkbox" checked={replaceOk} onChange={(e) => setReplaceOk(e.target.checked)} data-testid="futures-import-replace" />
                {" "}Replace those stored bars with this file's
              </label>
            </div>
          )}
          <div className="fut-actions">
            <button className="fut-btn go" onClick={commit} disabled={busy || (!!pre.existing && !replaceOk)} data-testid="futures-import-commit">
              {pre.existing ? "Store these bars into the stored series" : "Store these bars"}
            </button>
            <button className="v12-quiet" onClick={() => setPre(null)}>Do not store them</button>
          </div>
        </div>
      )}
      {done && (
        <p className="v12-under" role="status" data-testid="futures-import-done">
          {done.merged
            ? `Stored your file into ${done.quality.series} (provider “import”): ${int(done.merged.replaced_bars)} stored bars were replaced by the file's and ${int(done.merged.added_bars)} added; the series now holds ${int(done.merged.bars_now)} bars (it held ${int(done.merged.stored_before)}). No other stored series was changed.`
            : `Stored ${int(done.bars)} bars of ${done.quality.series} from your file, as their own series (provider “import”). No other stored series was changed.`}
          {" "}They are listed under “Which bars are stored” above{done.quality.usable_for.length ? `; usable for: ${done.quality.usable_for.join("; ")}` : ""}.
        </p>
      )}
    </div>
  );
}

export default ImportForm;

// V13: /futures, what a trader needs before trusting a futures answer here: the contracts, the stored bars and what they can
// support, loading the collected sample (only on an explicit confirmation), importing a file, the sessions on a clock, and
// example questions for the assistant. Every number comes from /api/futures/overview.
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Page, Prose, Section, Table, Problem, Loading, type Column } from "@/pages/v12/ui";
import { date as fmtDate, dateRange, int, moneyTrade, num, plural } from "@/pages/v12/format";
import { askClaudeCode, askStatus } from "@/pages/v12/api";
import { useLoadSample, useOverview, type Instrument, type Overview, type StoredSeries } from "./futures/api";
import { ClockStrip } from "./futures/ClockStrip";
import { ZonePicker } from "./futures/common";
import { ImportForm } from "./futures/ImportForm";
import { RunStudy } from "./futures/RunStudy";
import "./futures/futures.css";

const RES_WORD: Record<string, string> = { "1m": "1-minute", "5m": "5-minute", "10m": "10-minute", "15m": "15-minute", "30m": "30-minute", "60m": "hourly", "1d": "daily" };
const KIND_WORD: Record<string, string> = { contract: "dated contract", provider_continuous: "continuous, rolled by its provider", spot: "spot" };
// an imported continuous file was rolled by whoever made it, not by a provider Strata knows: said as the user's own file (F-158, F-162)
const kindWord = (s: StoredSeries) => (s.provider === "import" ? `${s.kind === "contract" ? "dated contract" : s.kind === "spot" ? "spot" : "continuous"}, from your imported file` : KIND_WORD[s.kind] ?? s.kind);

function lead(o: Overview): string {
  if (!o.loaded) {
    return o.sample.present
      ? "No futures bars are stored yet, so Strata cannot answer a futures question. A sample collected on 11 December 2026 is waiting to be loaded, and you can import your own bars."
      : "No futures bars are stored yet, so Strata cannot answer a futures question. Import bars you have bought or exported to begin.";
  }
  const intraday = o.series.filter((s) => s.res !== "1d" && s.kind === "contract");
  const roots = [...new Set(intraday.map((s) => s.root))].sort();
  const best = [...intraday].sort((a, b) => (b.front_trade_dates ?? 0) - (a.front_trade_dates ?? 0))[0];
  if (!best) {
    // F-146: futures studies and backtests refuse daily bars, so a store of daily series alone answers no futures question
    const intra = o.series.filter((s) => s.res !== "1d");
    return intra.length
      ? `Strata holds ${plural(o.series.length, "futures or spot series", "futures or spot series")} but no intraday bars of a dated contract: questions read the ${plural(intra.length, "intraday series", "intraday series")} listed below.`
      : `Strata holds ${plural(o.series.length, "daily series", "daily series")} and no intraday bars. Futures studies and backtests look inside a trade date and refuse daily bars, so no futures question can be answered yet: import intraday bars below.`;
  }
  const n = best.front_trade_dates ?? best.trade_dates;
  return `Strata holds intraday bars of ${roots.join(", ")}: at most ${int(n)} front-month trade dates (${dateRange(best.front_from ?? best.first_trade_date, best.last_trade_date)}). `
    // the threshold is the server's (strata.futures.run.SHORT_HISTORY_DATES), the count is the store's: nothing here is written by hand
    // users r2 B8: "(under 250 trade dates, about a year)" read as if a year were stored; the count stored is said, the year is the yardstick
    + (n < o.short_history_dates ? `That is a short history: ${int(n)} trade dates, where a year is about ${int(o.short_history_dates)}. It is enough to look at how a rule behaved in these weeks, not to show that it works.` : "Each answer still covers only the dates stored.");
}

type LoadSample = ReturnType<typeof useLoadSample>;

function SampleOffer({ o, load }: { o: Overview; load: LoadSample }) {
  const [asking, setAsking] = useState(false);
  if (!o.sample.present) return <p className="v12-under">No sample is waiting in {o.sample.folder}.</p>;
  return (
    <div data-testid="futures-sample">
      <p className="v12-answer" style={{ fontSize: 17 }}>{o.sample.words}</p>
      <p className="v12-under">{o.sample.files} files wait in {o.sample.folder}. {o.sample.how}</p>
      {!asking && !load.isSuccess && (
        <div className="fut-actions"><button className="fut-btn go" onClick={() => setAsking(true)} data-testid="futures-sample-load">Load the sample</button></div>
      )}
      {asking && !load.isSuccess && (
        <div className="fut-confirm" role="alertdialog" aria-label="Confirm loading the sample">
          <p>Load {o.sample.files} files of {o.sample.roots.join(", ")} into the futures part of the market store? Each becomes its own dataset; no other data
            is changed. CNBC's terms allow personal research use only, and the delay of these prices is unknown.</p>
          <div className="fut-actions">
            <button className="fut-btn go" onClick={() => load.mutate()} disabled={load.isPending} data-testid="futures-sample-confirm" autoFocus>
              {load.isPending ? "Loading…" : "Yes, load it"}
            </button>
            <button className="v12-quiet" onClick={() => setAsking(false)} disabled={load.isPending}>Cancel</button>
          </div>
        </div>
      )}
      {load.isError && <Problem error={load.error} what="Nothing was changed. Try again; if it fails again, the Status page shows the engine's log." />}
    </div>
  );
}

const seriesCols: Column<StoredSeries>[] = [
  { key: "series_id", label: "Series", render: (s) => <>{s.series_id}<small style={{ display: "block", color: "var(--mute)" }}>{kindWord(s)}</small></> },
  { key: "provider", label: "Provider", render: (s) => <>{s.provider}{s.delayed ? <small style={{ display: "block", color: "var(--mute)" }}>delay {s.delayed}</small> : null}</> },
  { key: "res", label: "Bar size", render: (s) => RES_WORD[s.res] ?? s.res },
  { key: "trade_dates", label: "Trade dates", right: true, render: (s) => int(s.trade_dates) },
  { key: "span", label: "From – to", render: (s) => dateRange(s.first_trade_date, s.last_trade_date) },
  { key: "front", label: "Front month", render: (s) => (s.front_from ? <>from {fmtDate(s.front_from)}<small style={{ display: "block", color: "var(--mute)" }}>{int(s.front_trade_dates)} trade dates</small></> : "—") },
  { key: "usable", label: "Can a question use it?", render: (s) => s.usable ?? "—" },
  { key: "warnings", label: "What the quality check found", render: (s) => (s.warnings.length ? <ul className="fut-findings">{s.warnings.map((w) => <li key={w}>{w}</li>)}</ul> : <span style={{ color: "var(--mute)" }}>nothing to warn about</span>) },
];
// the findings column must wrap: the Table's cells do not
const wrapCols = seriesCols.map((c) => (c.key === "warnings" || c.key === "usable" ? { ...c, render: (s: StoredSeries) => <div style={{ whiteSpace: "normal", minWidth: 280 }}>{c.render!(s)}</div> } : c));

const instCols: Column<Instrument>[] = [
  { key: "root", label: "Contract", render: (i) => <>{i.root}<small style={{ display: "block", color: "var(--mute)" }}>{i.name}</small></> },
  { key: "exchange", label: "Exchange" },
  { key: "point_value", label: "One point", right: true, render: (i) => moneyTrade(i.point_value) },
  { key: "tick_size", label: "Tick", right: true, render: (i) => num(i.tick_size, 2) },
  { key: "tick_value", label: "One tick", right: true, render: (i) => moneyTrade(i.tick_value) },
  { key: "commission", label: "Commission assumed a side", right: true, render: (i) => moneyTrade(i.commission_assumed_per_side) },
  // from the store (F-147): a micro with its own stored bars is priced from them; one without is priced from its mini's
  { key: "mini", label: "Priced from", render: (i) => (i.priced_from ? `${i.priced_from} bars, scaled (no ${i.root} bars stored)` : i.own_bars_stored ? "its own stored bars" : i.mini ? `its own bars when stored, else ${i.mini} bars, scaled` : "its own bars") },
];

function examples(o: Overview): string[] {
  const roots = new Set(o.series.filter((s) => s.res !== "1d" && s.kind === "contract").map((s) => s.root));
  const out: string[] = [];
  if (roots.has("NQ")) {
    out.push("On NQ, from a random entry at 06:30 Pacific with a 20-point stop and a 40-point target, how often is the target reached first?");
    out.push("When NQ breaks above the Asia session high, how often does it go 50 points further before falling back to the Asia low?");
    out.push("Which session moves NQ the most: Asia, London, the New York morning or the New York afternoon?");
  }
  if (roots.has("ES")) out.push("Backtest ES: one contract at 09:30 New York, a random side, a 0.1% stop and a 0.2% target, flat by 16:00. What is the net result after costs?");
  if (roots.has("RTY")) out.push("After RTY's first 30 minutes of regular hours, how often does it break both the high and the low of that range before 16:00?");
  return out.slice(0, 5);
}

function Examples({ o }: { o: Overview }) {
  const nav = useNavigate();
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const ask = async (q: string) => {
    setBusy(q); setErr(null);
    try {
      const s = await askStatus();
      if (!s?.chosen || !s.claude_code?.ready) { setErr(new Error("The assistant is not set up to answer yet. Choose who answers on the home page, then come back")); setBusy(null); return; }
      const r = await askClaudeCode(q);
      nav(`/c/${r.conversation}`);
    } catch (e) { setErr(e); setBusy(null); }
  };
  const list = examples(o);
  if (!list.length) return <p className="v12-under">Load intraday bars of NQ, ES or RTY and questions you can run will appear here.</p>;
  return (
    <>
      <div className="qlist" data-testid="futures-examples">
        {list.map((q) => (
          <button key={q} className="qrow" onClick={() => ask(q)} disabled={!!busy} data-testid="futures-example">
            {busy === q ? "Opening a conversation…" : q}
          </button>
        ))}
      </div>
      {err ? <Problem error={err} what="Nothing was sent." /> : null}
    </>
  );
}

// F-157: the confirmation lives on the page, not inside the offer: once the sample is stored the overview reloads, the offer (shown only
// while nothing is stored) goes away, and a message inside it went with it, so the user saw no confirmation at all
function SampleDone({ load }: { load: LoadSample }) {
  if (!load.isSuccess) return null;
  return (
    <p className="v12-under" role="status" data-testid="futures-sample-done">
      Done: the sample is loaded. {plural(load.data.datasets_written, "dataset")} written ({int(load.data.new)} new)
      {load.data.roots?.length ? ` for ${load.data.roots.join(", ")}` : ""}; they are listed under “Which bars are stored” below.
      {load.data.files_note ? ` ${load.data.files_note}` : ""}
    </p>
  );
}

/** Seconds in a bar size ("1m", "5m", "1h", "1d"), to keep the finest stored size of each series. */
const resSeconds = (r: string) => { const m = /^(\d+)([smhd])$/.exec(r || ""); return m ? Number(m[1]) * ({ s: 1, m: 60, h: 3600, d: 86400 } as Record<string, number>)[m[2]] : 1e9; };

/** users r1 #164, #165: 47 rows, each contract five times (1, 5, 10, 30 and 60 minutes), with the user's own import far down. The short
 *  list keeps the finest stored bar size of each series and puts imported series first; every row is one click away. Rows are the
 *  server's, none is changed. */
function StoredTable({ series, cols }: { series: StoredSeries[]; cols: Column<StoredSeries>[] }) {
  const [all, setAll] = useState(false);
  const finest = new Map<string, StoredSeries>();
  for (const s of series) {
    const k = `${s.provider}|${s.series_id}`;
    const cur = finest.get(k);
    if (!cur || resSeconds(s.res) < resSeconds(cur.res)) finest.set(k, s);
  }
  const own = (s: StoredSeries) => (s.provider === "import" ? 0 : 1);
  const short = [...finest.values()].sort((a, b) => own(a) - own(b) || a.root.localeCompare(b.root) || a.series_id.localeCompare(b.series_id));
  const rows = all ? series : short;
  return (
    <>
      {short.length < series.length && (
        <p className="v12-under" data-testid="futures-series-summary">
          {all ? `Every stored bar size: ${int(series.length)} rows.` : `${plural(short.length, "series", "series")}, each at its finest stored bar size${short.some((s) => s.provider === "import") ? ", your imported files first" : ""}; the coarser sizes of the same bars are ${int(series.length - short.length)} more rows.`}{" "}
          <button className="fut-link" onClick={() => setAll(!all)} data-testid="futures-series-toggle">{all ? "Show the short list" : "Show every bar size"}</button>
        </p>
      )}
      <Table columns={cols} rows={rows} maxHeight={null} rowKey={(s) => s.dataset} testid="futures-series-table" />
    </>
  );
}

export default function Futures() {
  const q = useOverview();
  const o = q.data;
  const load = useLoadSample();
  return (
    <Page testid="futures-page">
      <Prose>
        <p className="v12r-asked">Futures</p>
        {q.isError ? (
          <Problem error={q.error} what="The futures overview could not be read. Check that the engine is running (the Status page says), then reload." testid="futures-problem" />
        ) : !o ? (
          <Loading loading text="Reading what futures data is stored…" />
        ) : (
          <h1 className="v12r-lead" data-testid="futures-lead">{lead(o)}</h1>
        )}
        <SampleDone load={load} />
      </Prose>
      {o && (
        <>
          {!o.loaded && (
            <Section q="Where can the bars come from?" lede="Strata does not fetch futures prices by itself. Load the sample collected tonight, or import a file of your own." testid="futures-load">
              <Prose><SampleOffer o={o} load={load} /></Prose>
            </Section>
          )}
          {o.loaded && (
            <Section q="What could I ask?" lede="Each question opens a conversation with the assistant, which writes the plan, runs it on the stored bars and answers with what was calculated." testid="futures-ask">
              <Examples o={o} />
            </Section>
          )}
          {/* fix10: a futures study or backtest started from this page, without the assistant (shown, switched off with its reason,
              while no intraday bars are stored) */}
          <Section q="Run a study now" testid="futures-run-section"
            lede="Without the assistant: choose the contract and the numbers, read what it would calculate, and run it. Each runs only on the intraday bars stored here (listed below; before anything is loaded, none): with the sample, CNBC chart data collected once, with an unknown delay, and a short history, as the first sentence of this page says. A contract with no stored bars is not offered and nothing stands in for it; no ETF is used for a future. The result is a simulation on recorded history and opens on its own page.">
            <RunStudy o={o} />
          </Section>
          {o.loaded && (
            <Section q="Which bars are stored, and how good are they?" lede={`${plural(o.series.length, "series", "series")}. A dated contract is used from the date it became the front month; its earlier bars are thin back-month trading.`} testid="futures-series">
              <StoredTable series={o.series} cols={wrapCols} />
            </Section>
          )}
          <Section q="What can this data support, and what can it not?" testid="futures-limits">
            <Prose>
            {o.can.length > 0 && <ul className="v12-plainlist" data-testid="futures-can">{o.can.map((c) => <li key={c}>It can support {c}.</li>)}</ul>}
            <ul className="v12-plainlist" style={{ marginTop: o.can.length ? 14 : 0 }} data-testid="futures-cannot">
              {o.cannot.map((c) => <li key={c} className="ex">It cannot support {c}.</li>)}
            </ul>
            </Prose>
          </Section>
          <Section q="When does each session trade?" lede="Studies and backtests name windows by these sessions; each is fixed in its own city's time." testid="futures-sessions">
            <ZonePicker />
            <ClockStrip sessions={o.sessions} nowUtc={o.now_utc} />
          </Section>
          <Section q="Which contracts can I ask about?" lede="Contract terms as CME Group publishes them. The commission is Strata's assumption, not a broker's quote: a plan can set its own." testid="futures-instruments">
            <Table columns={instCols} rows={o.instruments} maxHeight={null} rowKey={(i) => i.root} testid="futures-instruments-table" />
          </Section>
          <Section q="How do I add bars of my own?" lede="CSV or Parquet, one row a bar. Strata reads the file and shows its quality check before anything is stored." testid="futures-import-section">
            <ImportForm instruments={o.instruments} />
          </Section>
        </>
      )}
    </Page>
  );
}

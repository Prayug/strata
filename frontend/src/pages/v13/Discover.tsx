// V13 /discover: what Strata's research lab has tried and what survived (strata.lab through /api/lab). The honest summary first,
// in a sentence built from the counts; then every finding, strongest evidence first, rejected ones included; then a box that
// starts a bounded investigation with the assistant, and the investigations already run. One finding opens at ?finding=<id>,
// one investigation at ?investigation=<id>. No class promises profit: a survivor "survived historical validation".
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { ArrowUp, Loader2 } from "lucide-react";
import { Page, Prose, Section, Problem, Loading, Empty } from "@/pages/v12/ui";
import { askClaudeCode, useAskStatus } from "@/pages/v12/api";
import { startNotebook } from "@/pages/v8/data";
import { int, plural, when, duration, moneySigned } from "@/pages/v12/format";
import { CLASSES, useFindings, useInvestigations, useSummary, type FindingRow, type Summary, type LabClass } from "./discover/api";
import { FindingView } from "./discover/FindingView";
import { InvestigationView } from "./discover/InvestigationView";
import { bp, bpRange, pval, ruleWords } from "./discover/words";
import "./discover/discover.css";

/** What the assistant is told before the user's question, so that it works in the lab's bounded discovery mode. */
export const LAB_PREFIX =
  "Investigate this with Strata's research lab, in its bounded discovery mode: read the lab's guide, start an investigation within its limits, " +
  "pre-register each hypothesis family (hypothesis, mechanism, what would refute it) before running it, validate only a configuration whose development " +
  "figures already pass, conclude, and report the conclusion as the lab returns it. Do not spend a holdout. The question: ";

/** Contract C-A (final walk D2/D3): each row carries the unit of its figures ("bp" or "usd") and its validation status. api.ts's type
 * does not have them yet; a server without them leaves them undefined, and the page then reads the older `*_bp` fields as bp. */
type Row = FindingRow & {
  unit?: "bp" | "usd" | null; dev_mean?: number | null; val_mean?: number | null;
  validation?: "ok" | "refused" | "none" | null; validation_reason?: string | null;
};
/** Contract C-B (final walk D4): what the owner can do about a record that can only be read, in plain words. */
type Sum = Summary & { read_only_help?: string | null };

/** What the owner can do when the server does not say it (C-B's `read_only_help` missing): the step docs/V13_REPORT.md gives. */
const READ_ONLY_HELP_FALLBACK =
  "This research record was put together from the research teams' own records: it can be read here, but nothing new can be added to it. To ask questions of your own, quit Strata, then " +
  "move the folder named lab out of Strata's data folder (or rename it, for example to lab-night); Strata then starts an empty record of your own, and the " +
  "findings listed on this page are no longer listed.";

/** Where the list's filter, search and scroll place are kept while a finding is open (final walk D9). FindingView's own back link
 * reads `search` under the same key. */
const LIST_PLACE = "strata.discover.list";

export default function Discover() {
  const [params] = useSearchParams();
  const finding = params.get("finding");
  const inv = params.get("investigation");
  if (finding) return <FindingView id={finding} />;
  if (inv) return <InvestigationView id={inv} />;
  return <Overview />;
}

function Overview() {
  const summary = useSummary();
  const findings = useFindings();
  const s = summary.data as Sum | undefined;
  return (
    <Page testid="discover">
      <Prose>
        <div className="kicker mb-5">Strata · research lab</div>
        <h1 className="display">What has the research tried, and what held up?</h1>
        {summary.isError ? <Problem error={summary.error} what="Check that Strata's engine is running, then reload this page." />
          : <Loading loading={summary.isLoading} text="Counting what the lab has recorded…">{s && <Answer s={s} rows={findings.data?.findings as Row[] | undefined} />}</Loading>}
      </Prose>

      <Section q="Which ideas were tested, and how did each end?" testid="dv-findings" ruled
        lede="Grouped by class, the strongest class first (the protocol's order: an Inconclusive idea lacks evidence, a Rejected one failed a test). The tests come in a fixed order and an idea stops at the first one it fails: an idea is Rejected when it lost money on development after costs, or its own result could not be told from zero, from the market's drift or from random entries (an idea that made money over fewer than 100 development trades is Inconclusive before those tests, and so is one whose random-entry test was not run, unless a reviewer's judgment, shown in the finding's reasons, set another class); only an idea that passed them reaches the family-wise correction for the search, and failing that makes it Inconclusive. So an Inconclusive idea with a large adjusted p passed tests that a Rejected idea with a small p did not. An idea whose validation went the other way from development is listed after every idea that did not, whatever its class; within a class, one with fewer than 100 development trades comes after the rest. A rejected idea is kept: it is something learned. Open one for its full record.">
        {findings.data && <NotesKey rows={findings.data.findings} />}
        {findings.isError ? <Problem error={findings.error} what="Reload the page; if it persists, the lab's folder may be unreadable." />
          : <Loading loading={findings.isLoading} text="Reading the findings…">{findings.data && <FindingList rows={findings.data.findings as Row[]} />}</Loading>}
      </Section>

      <Investigate s={summary.data} />
      <Investigations anyFindings={(findings.data?.findings.length ?? 0) > 0} />
    </Page>
  );
}

/** The honest summary: one sentence from the counts, then each class. When nothing survived, that is said plainly. */
function Answer({ s, rows }: { s: Sum; rows?: Row[] }) {
  if (!s.configurations && !s.findings) {
    return <>
      <p className="lede mt-4" data-testid="dv-summary">The lab has recorded nothing yet{s.read_only ? "." : ". Ask for an investigation below, and every configuration it tries, rejected or not, will be listed here."}</p>
      <ReadOnlyTop s={s} />
    </>;
  }
  const top = (["Awaiting prospective validation", "Survived historical validation"] as const).reduce((n, c) => n + (s.by_class[c] ?? 0), 0);
  const best = CLASSES.find((c) => (s.by_class[c] ?? 0) > 0);
  const waiting = s.by_class["Promising but unvalidated"] ?? 0;
  return (
    <>
      <p className="lede mt-4" data-testid="dv-summary">
        {top === 0 ? "Nothing has survived historical validation. " : `${plural(top, "finding")} survived historical validation. `}
        The lab has tried {plural(s.families, "hypothesis family", "hypothesis families")} and {plural(s.configurations, "configuration")} (distinct rule settings), took {plural(s.candidates, "candidate")} forward
        ({int(s.validated)} evaluated on validation) and {s.holdouts_spent ? `spent ${plural(s.holdouts_spent, "holdout")}` : "has spent no holdout"}.
        {best ? ` Of its ${plural(s.findings, "finding")}, the strongest class reached is ${best}.` : ""}
        {s.findings > 0 ? (waiting ? ` ${plural(waiting, "finding")} could have its holdout evaluated.` : " No finding is waiting for a holdout evaluation.") : ""}
      </p>
      <ReadOnlyTop s={s} />
      {/* final walk D13: the list never said its figures are simulated, and never said what bp is */}
      <p className="dv-small mt-3" data-testid="dv-units-note">
        Every figure on this page is from simulated trades: each rule applied to recorded prices of the past, after costs; nothing was traded.
        A figure in bp is per trade, in basis points (hundredths of a percent) of what the trade put on: 1 bp is $1 on $10,000.
        {(rows ?? []).some((r) => r.unit === "usd") ? " An options finding's figures are in dollars per trade, as its record gives them." : ""}
      </p>
      <CountNote s={s} />
      {top === 0 && s.findings > 0 && (
        <p className="dv-small mt-3">That is a result, not a gap: every idea below was tested under the same protocol (development, then validation seen once, then an untouched holdout), with
          the number of things tried counted against it. What did not hold up is listed with why.</p>
      )}
      <ul className="dv-classes" aria-label="Findings by class">
        {CLASSES.map((c) => <li key={c}><span className="n">{int(s.by_class[c] ?? 0)}</span> {c}</li>)}
      </ul>
    </>
  );
}

/** Final walk D4: that this record cannot be added to was said only at the question box, after 177 rows, in jargon. Said here, right
 * under the answer, with what the owner can do (contract C-B: the server's `read_only_help`). */
function ReadOnlyTop({ s }: { s: Sum }) {
  if (!s.read_only) return null;
  return (
    <p className="dv-read-only mt-4" role="note" data-testid="dv-read-only-top">
      <b>Read only.</b> {s.read_only_help || READ_ONLY_HELP_FALLBACK}
    </p>
  );
}

/** What the counts count: the record may hold families that are not hypotheses (a superseded copy of a team's registry kept for the
 * record, a one-evaluation smoke or probe check); they are named, and their configurations stay in the number of things tried. */
function CountNote({ s }: { s: Summary }) {
  const left = s.families_not_counted ?? [];
  if (!left.length && s.rows == null) return null;
  const sup = left.filter((f) => f.reason === "superseded").length;
  const chk = left.filter((f) => f.reason === "no_finding");
  const parts = [sup ? `${plural(sup, "family", "families")} of a superseded copy of one team's registry (the current copy is counted under the team's own name)` : "",
                 chk.length ? `${plural(chk.length, "family", "families")} with no finding (${chk.map((f) => f.family).join(", ")}: checks of the harness, not hypotheses)` : ""].filter(Boolean);
  return (
    <p className="dv-small mt-3" data-testid="dv-count-note">
      {s.rows != null ? `${int(s.rows)} evaluations are recorded (a configuration evaluated on two parts of the history, or again, is one configuration and two rows). ` : ""}
      {parts.length ? `The record names ${int(s.families_recorded ?? s.families)} families; not counted as hypothesis families: ${parts.join("; ")}. Every configuration they tried still counts in the ${int(s.configurations)} above.` : ""}
      {s.candidates_recorded != null && s.candidates_recorded !== s.candidates ? ` ${plural(s.candidates_recorded - s.candidates, "candidate")} of the superseded copy ${s.candidates_recorded - s.candidates === 1 ? "is" : "are"} not counted.` : ""}
      {s.findings_recorded != null && s.findings_recorded > s.findings ? ` The record holds ${int(s.findings_recorded)} finding files; ${plural(s.findings_recorded - s.findings, "of them records", "of them record")} the same configuration, class and figures as another (a candidate's finding and its family's) and ${s.findings_recorded - s.findings === 1 ? "is" : "are"} shown as one row, so ${plural(s.findings, "finding")} are counted.` : ""}
    </p>
  );
}

/** The rows in the server's order (lab_api.listing): a row whose validation reversed its sign after every other, then class, then rows
 * under the protocol's 100 development trades. The page does not reorder them. */
function FindingList({ rows }: { rows: Row[] }) {
  // final walk D9: Back from a finding lost the class filter, the search and the place in the list. Filter and search live in the
  // address (?class=, ?q=), so Back and a shared address bring them back; the scroll place is kept for the tab while a finding is open.
  const [params, setParams] = useSearchParams();
  const loc = useLocation();
  const cls = (CLASSES as readonly string[]).includes(params.get("class") ?? "") ? (params.get("class") as LabClass) : "";
  const q = params.get("q") ?? "";
  const set = (k: "class" | "q", v: string) => setParams((p) => { const n = new URLSearchParams(p); if (v) n.set(k, v); else n.delete(k); return n; }, { replace: true });
  const setCls = (v: LabClass | "") => set("class", v);
  const setQ = (v: string) => set("q", v);
  const scroller = () => document.getElementById("main");
  const remember = () => {
    try { sessionStorage.setItem(LIST_PLACE, JSON.stringify({ search: loc.search, top: scroller()?.scrollTop ?? window.scrollY })); } catch { /* storage refused: Back starts at the top */ }
  };
  useEffect(() => {
    let saved: { search?: string; top?: number } = {};
    try { saved = JSON.parse(sessionStorage.getItem(LIST_PLACE) ?? "{}"); } catch { return; }
    if (saved.top == null || saved.search !== loc.search) return;
    const top = saved.top;
    // once: the place is given back on the way back from the finding it was left for, not on every later visit
    sessionStorage.setItem(LIST_PLACE, JSON.stringify({ search: saved.search }));
    requestAnimationFrame(() => { const el = scroller(); if (el) el.scrollTop = top; else window.scrollTo(0, top); });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const shown = useMemo(() => {
    const words = q.toLowerCase().split(/\s+/).filter(Boolean);
    return rows.filter((r) => (!cls || r.class === cls) && words.every((w) => `${r.title} ${r.family} ${r.team ?? ""} ${r.symbol ?? ""}`.toLowerCase().includes(w)));
  }, [rows, cls, q]);
  if (!rows.length) return <Empty testid="dv-findings-empty">No findings yet. A finding is written when an investigation concludes; start one below.</Empty>;
  const present = CLASSES.filter((c) => rows.some((r) => r.class === c));
  const seen = new Map<string, number>();
  for (const r of rows) seen.set(r.title, (seen.get(r.title) ?? 0) + 1);
  return (
    <>
      <div className="dv-filter">
        <label>Show <select value={cls} onChange={(e) => setCls(e.target.value as LabClass | "")} data-testid="dv-class-filter">
          <option value="">every class ({int(rows.length)})</option>
          {present.map((c) => <option key={c} value={c}>{c} ({int(rows.filter((r) => r.class === c).length)})</option>)}
        </select></label>
        <label>Search <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="gap, VWAP, QQQ…" data-testid="dv-search" /></label>
      </div>
      {!shown.length ? <Empty>No finding matches. Clear the search or choose every class.</Empty> : (
        <ol className="dv-rows" data-testid="dv-finding-rows">
          {shown.map((r) => (
            <li key={r.id} data-testid="dv-finding-row">
              <span className="c">{r.class}{r.synthetic_data ? " · synthetic data" : ""}{r.one_leg ? <b className="dv-leg" data-testid="dv-one-leg"> · figures shown are one leg</b> : null}</span>
              <span className="t">
                {r.reversed_in_validation && <b className="dv-leg" data-testid="dv-reversed">Reversed in validation: </b>}
                <Link to={`/discover?finding=${encodeURIComponent(r.id)}`} onClick={remember}>{r.title || r.family}</Link>
                {(r.also_recorded_as ?? []).length > 0 && <small className="dv-which" data-testid="dv-also">The same configuration and figures are also recorded as {r.also_recorded_as!.join(", ")} (one row here).</small>}
                {(seen.get(r.title) ?? 0) > 1 && <small className="dv-which" data-testid="dv-which">Same hypothesis as another row; this row's configuration: {whichWords(r)}</small>}
                <small>{rowWords(r)}</small>
              </span>
            </li>
          ))}
        </ol>
      )}
    </>
  );
}

/** Final walk D7: the reasons are the research teams' and their reviewers' notes, shown as written (the record is not rewritten). A
 * short key to the terms in them, each only where the term occurs in the list, and only terms whose meaning docs/LAB.md,
 * docs/v13_evidence/lab/RESEARCH_REPORT.md or the lab's code states: anything else in the notes is left undefined. */
const NOTE_TERMS: { re: RegExp; term: string; means: string }[] = [
  { re: /\bharness\b/i, term: "harness", means: "the lab's own testing code in Strata, which evaluates each rule and gives it its class by the protocol's rules" },
  { re: /\bfirst officer|OFFICER JUDGMENT/i, term: "first officer, OFFICER JUDGMENT", means: "the reviewer who merged the teams' records and checked their figures; a class marked OFFICER JUDGMENT was set by that reviewer's judgment, not by the harness's rules" },
  { re: /\bskeptic/i, term: "skeptic", means: "a reviewer who looked for objections to a team's findings" },
  { re: /\bPROVISIONAL\b/, term: "PROVISIONAL", means: "an options team's figures, made with an earlier options engine (7.1.0) and not run again after that engine's corrections" },
  { re: /\bSPA\b|reality check/i, term: "SPA, reality check", means: "Hansen's SPA test and White's reality check: family-wise tests of whether the best of the configurations a family tried is better than luck of the search" },
  { re: /\bBH\b|Benjamini/, term: "BH", means: "Benjamini-Hochberg, a correction of each candidate's validation p-value for the number of candidates evaluated on validation in the whole program" },
  { re: /\bplacebo\b/i, term: "placebo", means: "the random-entry test: the real trades, at the same times of day and in the same direction, moved to sessions drawn at random" },
  { re: /\bregistry\b/i, term: "registry", means: "the lab's append-only record of every evaluation" },
  { re: /\b(?:review )?[HM]\d\b|\bE1\b/, term: "H1 to H5, M1, E1", means: "numbered items of the reviews of the lab's code (H, M) and of the backtest engine (E1)" },
  { re: /[\w/-]+\.md\b/, term: "file names ending in .md", means: "notes of the night's research and reviews; they are not part of this application" },
];

function NotesKey({ rows }: { rows: FindingRow[] }) {
  const text = useMemo(() => rows.map((r) => (r.reasons ?? []).join(" ")).join(" "), [rows]);
  const terms = NOTE_TERMS.filter((t) => t.re.test(text));
  if (!rows.some((r) => r.team && !r.investigation)) return null;
  return (
    <div className="dv-small dv-notes-key" data-testid="dv-notes-key">
      On a research team's finding, the reason given first is that team's or its reviewers' own note, shown as written.
      {terms.length ? (
        <details className="dv-details">
          <summary>What the terms in these notes mean</summary>
          <dl>{terms.map((t) => <div key={t.term}><dt>{t.term}</dt><dd>{t.means}</dd></div>)}</dl>
        </details>
      ) : null}
    </div>
  );
}

/** Tells apart two findings of one hypothesis: the configuration in words where the page can write it, and the finding's id. */
function whichWords(r: FindingRow): string {
  const w = r.rules && (!r.rules.kind || r.rules.kind === "intraday") && r.rules.entry?.type !== "custom" ? ruleWords(r.rules) : "";
  return `${w ? `${w} ` : ""}(finding ${r.id}${r.symbol ? `, ${r.symbol}` : ""})`;
}

/** A row's per-trade figure in the unit the server gives (contract C-A): never a dollar figure labelled bp. */
export function rowFigure(x: number | null | undefined, unit: string | null | undefined): string {
  if (x == null) return "—";
  return unit === "usd" ? moneySigned(x, true) : bp(x, 2);  // recheck C: the server sends bp to 2 decimals; printing 1 rounded twice
}

/** Final walk D3/D6: validated options candidates read "not validated" (only `val_mean_bp` was read, which an options row never has),
 * and a validation that was attempted and refused read the same. The status is the server's (`validation`); a server without it
 * gives the older fields, where a validation's trade count alone still says it was evaluated. */
export function rowWords(r: Row): string {
  const why = (r.reasons ?? [])[0];
  const unit = r.unit ?? "bp";
  const devMean = r.dev_mean !== undefined ? r.dev_mean : r.dev_mean_bp;
  const valMean = r.val_mean !== undefined ? r.val_mean : r.val_mean_bp;
  const dev = devMean != null ? `development ${rowFigure(devMean, unit)} per trade over ${int(r.dev_trades)} trades${unit === "bp" && r.dev_ci_bp ? ` (${bpRange(r.dev_ci_bp, 2)})` : ""}`
    : r.dev_trades != null ? `development ${plural(r.dev_trades, "trade")} (its per-trade figure is on the finding's page)` : "";
  const status = r.validation ?? (valMean != null || r.val_trades != null ? "ok" : "none");
  const val = status === "refused" ? `validation refused${r.validation_reason ? `: ${r.validation_reason}` : ""}`
    : status === "ok" ? (valMean != null ? `validation ${rowFigure(valMean, unit)} per trade over ${int(r.val_trades)}` : `validated${r.val_trades != null ? ` over ${plural(r.val_trades, "trade")}` : ""} (its per-trade figure is on the finding's page)`)
    : "not validated";
  const ho = r.holdout_mean_bp != null ? (unit === "bp" ? `holdout ${bp(r.holdout_mean_bp, 2)}` : "holdout evaluated (its figure is on the finding's page)") : "";
  const leg = r.one_leg ? `figures shown are one leg of a market-neutral pair${r.pair_dev_mean_bp != null ? `; the pair itself: development ${bp(r.pair_dev_mean_bp, 2)} per trade over ${int(r.pair_dev_trades)} trades` : ""}` : "";
  const fig = [dev, val, ho].filter(Boolean).join("; ");
  return [why ? why.replace(/(p\s*=\s*)(\d\.\d{4,})/g, (_, a: string, b: string) => `${a}${pval(Number(b))}`) : "", leg, leg ? `one leg: ${fig}` : fig, `family ${r.family}, ${plural(r.trials_family ?? 0, "configuration")}${r.team && !r.investigation ? `, ${r.team}` : ""}`]
    .filter(Boolean).join(" · ");
}

/** The question box: the question goes to the same conversation route the home page uses, prefixed so the assistant uses the lab. */
function Investigate({ s }: { s?: Sum }) {
  const nav = useNavigate();
  const status = useAskStatus();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  const cc = status.data?.claude_code;
  // users r2 A16: on a record that cannot be added to (the server's `read_only` reason) every evaluation is refused, so the box is
  // disabled and says why instead of starting an investigation that can never run
  const readOnly = s?.read_only ?? null;
  const blocked = (!!status.data?.chosen && !cc?.ready) || !!readOnly;
  const lim = s?.investigation_limits?.defaults;
  const ask = async () => {
    const t = text.trim();
    if (!t || busy || blocked) return;
    setBusy(true); setErr(null);
    try {
      const full = LAB_PREFIX + t;
      if (status.data?.chosen && cc?.ready) { const r = await askClaudeCode(full); nav(`/c/${r.conversation}`); return; }
      nav(await startNotebook(full));
    } catch (e: any) {
      setErr(e?.message ?? String(e)); setBusy(false);
    }
  };
  return (
    <Section q="Is there something you want investigated?" testid="dv-investigate" ruled
      // final walk D4: the invitation is printed only where a question can be sent
      lede={readOnly ? <span data-testid="dv-ask-lede-read-only">Not on this record: it can be read but not added to (what you can do is below the box).</span>
        : <>Describe an idea or a question about intraday behaviour of SPY, QQQ or IWM. The assistant turns it into pre-registered hypotheses and tests them under the same protocol
        {lim ? <>, within {plural(lim.families, "family", "families")}, {int(lim.configurations)} configurations and {duration(lim.seconds)} of calculation</> : null}. It cannot spend a holdout; you decide that here, per finding.</>}>
      <Prose>
        <div className="ask">
          <textarea ref={box} rows={2} value={text} disabled={!!readOnly} onChange={(e) => setText(e.target.value)} aria-label="What should the lab investigate?" data-testid="dv-ask"
            placeholder={readOnly ? "This record cannot be added to" : "Do SPY's opening-range breaks hold better after a quiet previous day?"}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(); } }} />
          <button className="send" onClick={ask} disabled={!text.trim() || busy || blocked} aria-label="Start the investigation">{busy ? <Loader2 size={16} className="animate-spin" /> : <ArrowUp size={16} />}</button>
        </div>
        {readOnly ? (
          <div data-testid="dv-ask-read-only" role="note">
            <p className="dv-small"><b>Nothing can be investigated on this record.</b> {s?.read_only_help || READ_ONLY_HELP_FALLBACK}</p>
            {/* the server's reason in its own words only where it gives no plain-words help (C-B): "merged program record" is not for the owner */}
            {!s?.read_only_help && <p className="dv-small">Strata's own reason, as it gives it: {readOnly}.</p>}
          </div>
        ) : blocked && <Problem>{[cc?.problem || "The assistant chosen to answer is not ready.", cc?.what_to_do].filter(Boolean).join(" ")}</Problem>}
        {err && <Problem error={err} what="Nothing was started. Try again, or ask from the home page." />}
        {!readOnly && <p className="dv-small mt-2">Every configuration it tries is recorded and counted, including the ones that fail. An investigation can end with nothing above Inconclusive; that is an answer.</p>}
      </Prose>
    </Section>
  );
}

function Investigations({ anyFindings }: { anyFindings: boolean }) {
  const q = useInvestigations();
  const list = q.data?.investigations ?? [];
  return (
    <Section q="What has been investigated before?" testid="dv-investigations">
      {q.isError ? <Problem error={q.error} what="Reload the page to try again." />
        : <Loading loading={q.isLoading} text="Reading the investigations…">
          {!list.length ? <Empty testid="dv-investigations-empty">No investigation has been run from the application yet.{anyFindings ? " The findings above came from the lab's own research teams." : ""}</Empty> : (
            <ol className="dv-rows">
              {[...list].sort((a, b) => (b.started ?? "").localeCompare(a.started ?? "")).map((i) => (
                <li key={i.id} data-testid="dv-investigation-row">
                  <span className="c">{when(i.started)}{i.synthetic ? " · synthetic data" : ""}</span>
                  <span className="t">
                    <Link to={`/discover?investigation=${encodeURIComponent(i.id)}`}>{i.question || i.title}</Link>
                    <small>{plural(i.families, "family", "families")}, {i.configurations != null ? `${plural(i.configurations, "configuration")} (${plural(i.evaluations ?? i.configurations_used, "evaluation")})` : plural(i.configurations_used, "evaluation")}, {duration(i.seconds_used)} of calculation · {i.refused && !i.concluded ? <span data-testid="dv-investigation-refused">refused: {i.refused}</span> : conclusionWords(i.classes, i.concluded)}</small>
                  </span>
                </li>
              ))}
            </ol>
          )}
        </Loading>}
    </Section>
  );
}

function conclusionWords(classes: Record<string, string> | null, concluded: boolean): string {
  if (!concluded) return "not concluded yet";
  const v = Object.values(classes ?? {});
  if (!v.length) return "concluded with nothing tested";
  const best = CLASSES.find((c) => v.includes(c));
  return `concluded: best ${best?.toLowerCase()}${v.length > 1 ? ` (${v.map((c) => c.toLowerCase()).join(", ")})` : ""}`;
}

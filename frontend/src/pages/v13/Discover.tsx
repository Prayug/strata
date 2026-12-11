// V13 /discover: what Strata's research lab has tried and what survived (strata.lab through /api/lab). The honest summary first,
// in a sentence built from the counts; then every finding, strongest evidence first, rejected ones included; then a box that
// starts a bounded investigation with the assistant, and the investigations already run. One finding opens at ?finding=<id>,
// one investigation at ?investigation=<id>. No class promises profit: a survivor "survived historical validation".
import { useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ArrowUp, Loader2 } from "lucide-react";
import { Page, Prose, Section, Problem, Loading, Empty } from "@/pages/v12/ui";
import { askClaudeCode, useAskStatus } from "@/pages/v12/api";
import { startNotebook } from "@/pages/v8/data";
import { int, plural, when, duration } from "@/pages/v12/format";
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
  return (
    <Page testid="discover">
      <Prose>
        <div className="kicker mb-5">Strata · research lab</div>
        <h1 className="display">What has the research tried, and what held up?</h1>
        {summary.isError ? <Problem error={summary.error} what="Check that Strata's engine is running, then reload this page." />
          : <Loading loading={summary.isLoading} text="Counting what the lab has recorded…">{summary.data && <Answer s={summary.data} />}</Loading>}
      </Prose>

      <Section q="Which ideas were tested, and how did each end?" testid="dv-findings" ruled
        lede="Grouped by class, the strongest class first (the protocol's order: an Inconclusive idea lacks evidence, a Rejected one failed a test). The tests come in a fixed order and an idea stops at the first one it fails: an idea is Rejected when it lost money on development after costs, or its own result could not be told from zero, from the market's drift or from random entries (an idea that made money over fewer than 100 development trades is Inconclusive before those tests, and so is one whose random-entry test was not run); only an idea that passed them reaches the family-wise correction for the search, and failing that makes it Inconclusive. So an Inconclusive idea with a large adjusted p passed tests that a Rejected idea with a small p did not. An idea whose validation went the other way from development is listed after every idea that did not, whatever its class; within a class, one with fewer than 100 development trades comes after the rest. A rejected idea is kept: it is something learned. Open one for its full record.">
        {findings.isError ? <Problem error={findings.error} what="Reload the page; if it persists, the lab's folder may be unreadable." />
          : <Loading loading={findings.isLoading} text="Reading the findings…">{findings.data && <FindingList rows={findings.data.findings} />}</Loading>}
      </Section>

      <Investigate s={summary.data} />
      <Investigations anyFindings={(findings.data?.findings.length ?? 0) > 0} />
    </Page>
  );
}

/** The honest summary: one sentence from the counts, then each class. When nothing survived, that is said plainly. */
function Answer({ s }: { s: Summary }) {
  if (!s.configurations && !s.findings) {
    return <p className="lede mt-4" data-testid="dv-summary">The lab has recorded nothing yet. Ask for an investigation below, and every configuration it tries, rejected or not, will be listed here.</p>;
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
function FindingList({ rows }: { rows: FindingRow[] }) {
  const [cls, setCls] = useState<LabClass | "">("");
  const [q, setQ] = useState("");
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
                <Link to={`/discover?finding=${encodeURIComponent(r.id)}`}>{r.title || r.family}</Link>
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

/** Tells apart two findings of one hypothesis: the configuration in words where the page can write it, and the finding's id. */
function whichWords(r: FindingRow): string {
  const w = r.rules && (!r.rules.kind || r.rules.kind === "intraday") && r.rules.entry?.type !== "custom" ? ruleWords(r.rules) : "";
  return `${w ? `${w} ` : ""}(finding ${r.id}${r.symbol ? `, ${r.symbol}` : ""})`;
}

function rowWords(r: FindingRow): string {
  const why = (r.reasons ?? [])[0];
  const dev = r.dev_mean_bp != null ? `development ${bp(r.dev_mean_bp)} per trade over ${int(r.dev_trades)} trades${r.dev_ci_bp ? ` (${bpRange(r.dev_ci_bp)})` : ""}` : "";
  const val = r.val_mean_bp != null ? `validation ${bp(r.val_mean_bp)} over ${int(r.val_trades)}` : "not validated";
  const ho = r.holdout_mean_bp != null ? `holdout ${bp(r.holdout_mean_bp)}` : "";
  const leg = r.one_leg ? `figures shown are one leg of a market-neutral pair${r.pair_dev_mean_bp != null ? `; the pair itself: development ${bp(r.pair_dev_mean_bp)} per trade over ${int(r.pair_dev_trades)} trades` : ""}` : "";
  const fig = [dev, val, ho].filter(Boolean).join("; ");
  return [why ? why.replace(/(p\s*=\s*)(\d\.\d{4,})/g, (_, a: string, b: string) => `${a}${pval(Number(b))}`) : "", leg, leg ? `one leg: ${fig}` : fig, `family ${r.family}, ${plural(r.trials_family ?? 0, "configuration")}${r.team && !r.investigation ? `, ${r.team}` : ""}`]
    .filter(Boolean).join(" · ");
}

/** The question box: the question goes to the same conversation route the home page uses, prefixed so the assistant uses the lab. */
function Investigate({ s }: { s?: Summary }) {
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
      lede={<>Describe an idea or a question about intraday behaviour of SPY, QQQ or IWM. The assistant turns it into pre-registered hypotheses and tests them under the same protocol
        {lim ? <>, within {plural(lim.families, "family", "families")}, {int(lim.configurations)} configurations and {duration(lim.seconds)} of calculation</> : null}. It cannot spend a holdout; you decide that here, per finding.</>}>
      <Prose>
        <div className="ask">
          <textarea ref={box} rows={2} value={text} disabled={!!readOnly} onChange={(e) => setText(e.target.value)} aria-label="What should the lab investigate?" data-testid="dv-ask"
            placeholder="Do SPY's opening-range breaks hold better after a quiet previous day?"
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(); } }} />
          <button className="send" onClick={ask} disabled={!text.trim() || busy || blocked} aria-label="Start the investigation">{busy ? <Loader2 size={16} className="animate-spin" /> : <ArrowUp size={16} />}</button>
        </div>
        {readOnly ? <p className="dv-small" data-testid="dv-ask-read-only" role="note"><b>Nothing can be investigated here:</b> {readOnly}. The findings and investigations below can be read.</p>
          : blocked && <Problem>{[cc?.problem || "The assistant chosen to answer is not ready.", cc?.what_to_do].filter(Boolean).join(" ")}</Problem>}
        {err && <Problem error={err} what="Nothing was started. Try again, or ask from the home page." />}
        <p className="dv-small mt-2">Every configuration it tries is recorded and counted, including the ones that fail. An investigation can end with nothing above Inconclusive; that is an answer.</p>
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

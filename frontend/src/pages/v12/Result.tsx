/* One result, study or backtest (route /r/:id; data GET /api/lib/results/{id}). In this order:
   1. the question as the owner asked it (small, muted), then the answer. A backtest: the lead as the page's serif
      headline and the supporting points as a short list. A study: its figure ("50.9%", "1,385 of 2,720 sessions"), one to
      three short serif sentences with the comparison, and the exact wording of what was counted, once, clamped to two
      lines (older records without these fall back to the lead);
   1b. V13: "Ask about this result" (AskAbout.tsx), only when Claude Code is chosen and ready;
   2. the study's or the backtest's own view (StudyView / BacktestView);
   2b. V13: "What if it were another symbol or period?" (RunAgain.tsx): change the plan, check it, run it again;
   3. "What exactly was calculated": the reading part by part, the assumptions and conventions, behind one quiet
      disclosure, and the plan as JSON behind a second one;
   4. one small line: "Checked: ..." (for a withheld result, why it is withheld; then no figure anywhere on the page:
      its stored, unconfirmed values are never drawn, not even as raw JSON);
   5. where it came from and what it is linked to: source and date, its group, the results before and after it, what it
      was built on and what used it, its id, and "Compare with..." for a backtest.
   A result that does not exist: one sentence and a link to the library.
   V13: a futures result (the view says asset_class "future") is drawn by pages/v13/FuturesResult.tsx, then RunAgain. */
import { useLayoutEffect, useRef, useState } from "react";
import { Link, Navigate, useLocation, useParams } from "react-router-dom";
import { ApiError } from "@/lib/api";
import FuturesResult from "@/pages/v13/FuturesResult";
import { useLabPageOf } from "@/pages/v13/discover/api";
import { refId, useResult, type Entry, type ResultView } from "./api";
import AskAbout from "./AskAbout";
import BacktestView from "./BacktestView";
import MissingPrices from "./MissingPrices";
import RunAgain from "./RunAgain";
import { int, makerWords, moneySigned, when } from "./format";
import StudyView, { Disclosure } from "./StudyView";
import { Hero, Loading, Page, Problem, Prose, Section, StaleNote } from "./ui";

const hasDigit = (s: string | null | undefined) => !!s && /\d/.test(s);
const cap = (s: string) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);

export function Result() {
  const { id } = useParams();
  const r = useResult(id);
  const v = r.data;
  const missing = r.isError && r.error instanceof ApiError && (r.error.status === 404 || r.error.status === 422);
  // a lab id (a finding, an investigation, an evaluation) is not a result id: its page is under /discover (users r1 A12)
  const lab = useLabPageOf(id, missing);
  if (missing && lab.data) return <Navigate replace to={lab.data} />;
  return (
    <Page testid="result">
      {missing && !lab.isFetching && (
        <Prose>
          <p className="v12-empty" data-testid="result-missing">
            There is no saved result with the id <span className="font-mono">{id}</span>.{" "}
            <Link className="v12-action" to="/library">Open the research library</Link>
          </p>
        </Prose>
      )}
      {r.isError && !missing && (
        <Problem error={r.error}
          what={<>Try again in a moment, or <Link className="v12-action" to="/library">open the library</Link>.</>} />
      )}
      <Loading loading={r.isLoading} text="Reading the result…">
        {v && <ResultBody v={v} />}
      </Loading>
    </Page>
  );
}

function ResultBody({ v }: { v: ResultView & { asset_class?: string | null } }) {
  // V13: a futures study or backtest has a page of its own; changing and running it again works the same way
  if (v.asset_class === "future") {
    return (
      <>
        {/* V13: a futures result out of date says so too (its own page does not read `stale`) */}
        <Prose>
          {v.subtitle && <p className="v12r-subtitle" data-testid="result-subtitle">{v.subtitle}</p>}
          <Lineage v={v} />
          <StaleNote stale={v.stale} />
        </Prose>
        <FuturesResult view={v} />
        <AskAbout key={`ask-${v.id}`} v={v} />
        <RunAgain key={v.id} v={v} />
        <AskedAgainNote v={v} />
      </>
    );
  }
  const confirmed = v.status === "confirmed";
  // a withheld result shows no figure: its answer is written without numbers by the server; checked again here
  const lead = confirmed ? v.answer?.lead : hasDigit(v.answer?.lead) ? "" : v.answer?.lead;
  // a confirmed backtest's page shows every one of these figures further down, so the list under its lead is left out
  const points = confirmed && v.kind !== "backtest" ? (v.answer?.points ?? []) : [];
  // a confirmed study answers with its figure, a few short sentences and the exact wording counted (insight.answer);
  // the lead (which spells out the plan's whole condition) is then not shown
  const studyShort = confirmed && v.kind === "study" && (!!v.answer?.figure || (v.answer?.short ?? []).length > 0);
  return (
    <>
      <Prose>
        <p className="v12r-asked" data-testid="result-question">{v.question || "(no question was recorded)"}</p>
        {v.subtitle && <p className="v12r-subtitle" data-testid="result-subtitle">{v.subtitle}</p>}
        <Lineage v={v} />
        {studyShort ? <StudyAnswerHead v={v} /> : (
          <>
            <h1 className="v12r-lead" data-testid="result-lead">
              {lead || (confirmed ? v.headline : "This result is withheld: it was not confirmed, so no figures are shown.")}
            </h1>
            {points.length > 0 && (
              <ul className="v12r-points" data-testid="result-points">
                {points.slice(0, 4).map((p, i) => <li key={i}>{p}</li>)}
              </ul>
            )}
          </>
        )}
      </Prose>

      <AskAbout key={`ask-${v.id}`} v={v} />

      {confirmed && v.kind === "study" && <StudyView view={v} />}
      {confirmed && v.kind === "backtest" && <BacktestView view={v} />}

      <RunAgain key={v.id} v={v} />

      <Calculated v={v} />

      <AskedAgainNote v={v} />

      <Prose>
        {confirmed ? (
          <p className="v12r-check" data-testid="check-line">
            {/^checked\b/i.test(v.check?.line ?? "") || /^not\b/i.test(v.check?.line ?? "")
              ? v.check.line : `Checked: ${v.check?.line ?? ""}`}
          </p>
        ) : (
          <Withheld v={v} said={lead || ""} />
        )}
      </Prose>

      <Provenance v={v} />
    </>
  );
}

/* ------------------------------------------------------------------------------------------------ 1. a study's answer */

/** The figure the eye lands on, the comparison in one to three short serif sentences, then what was counted, once. */
function StudyAnswerHead({ v }: { v: ResultView }) {
  const a = v.answer;
  const short = a.short ?? [];
  return (
    <div className="v12r-answer" data-testid="study-answer">
      {a.figure && <div className="mt-5"><Hero value={a.figure.value} label={a.figure.caption} testid="hero" /></div>}
      {short.length > 0 && <h1 className="v12r-short" data-testid="result-lead">{short.join(" ")}</h1>}
      {a.counted && <Counted text={a.counted} />}
    </div>
  );
}

/** The exact wording of what was counted: small and quiet, two lines, with a way to read all of it. */
function Counted({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  const [long, setLong] = useState(false);
  const box = useRef<HTMLParagraphElement>(null);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const measure = () => setLong(open || el.scrollHeight > el.clientHeight + 1);
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [text, open]);
  return (
    <div className="v12r-counted" data-testid="counted">
      <span className="k">What was counted</span>
      <p ref={box} className={open ? "" : "clamp"} title={open ? undefined : text}>{text}</p>
      {long && (
        <button className="v12-quiet v12r-more-btn" aria-expanded={open} onClick={() => setOpen(!open)} data-testid="counted-toggle">
          {open ? "Show less" : "Show all of it"}
        </button>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------ 3. what was calculated */

/** V13: the later identical requests that were answered from this saved result without calculating it again (the record is
    unchanged by them). The five most recent are listed. */
function AskedAgainNote({ v }: { v: ResultView }) {
  const list = v.asked_again ?? [];
  if (list.length === 0) return null;
  return (
    <Prose>
      <div className="v12r-check" data-testid="asked-again">
        <p>
          The same question was asked again {list.length === 1 ? "once" : `${list.length} times`} on the same stored data and answered from
          this saved result, without calculating it again:
        </p>
        <ul>
          {list.slice(-5).reverse().map((a, i) => (
            <li key={i}>
              {when(a.created)}{a.source_label ? `, ${a.source_label}` : ""}{a.question ? `: “${a.question}”` : ""}
            </li>
          ))}
        </ul>
      </div>
    </Prose>
  );
}

function Calculated({ v }: { v: ResultView }) {
  const parts = v.parts ?? [];
  const as = v.assumptions ?? [];
  const cs = v.conventions ?? [];
  return (
    <Section q="What exactly was calculated?" ruled testid="calculated">
      <Disclosure label="Show the plan part by part, with its assumptions" testid="calculated-open">
        <div className="v12-prose">
          {v.reading && <p className="v12r-reading">{v.reading}</p>}
          {parts.length > 0 && (
            <dl className="plan-parts mt-6" data-testid="parts">
              {parts.map((p, i) => (
                <div className="plan-part" key={`${p.path}-${i}`}>
                  <dt className="v12r-role">{p.role || p.path}</dt>
                  <dd>{p.text}</dd>
                </div>
              ))}
            </dl>
          )}
          {as.length > 0 && (
            <>
              <h3 className="v12r-h3">Assumptions</h3>
              <ul className="v12r-list">{as.map((a, i) => <li key={i}>{cap(a)}</li>)}</ul>
            </>
          )}
          {cs.length > 0 && (
            <>
              <h3 className="v12r-h3">Conventions</h3>
              <ul className="v12r-list">{cs.map((c, i) => <li key={i}>{c}</li>)}</ul>
            </>
          )}
        </div>
        <div className="mt-6">
          <Disclosure label="Show the plan as JSON" testid="plan-json">
            <pre className="v12r-json">{JSON.stringify(v.plan ?? {}, null, 2)}</pre>
          </Disclosure>
        </div>
      </Disclosure>
    </Section>
  );
}

/* ------------------------------------------------------------------------------------------------ 4. a withheld result */

/** How many contract-and-session pairs the backtest needed and did not find, as the server counted them (0 when it says nothing). */
const missingPairs = (v: ResultView): number => {
  const c = v.coverage ?? v.backtest?.coverage ?? null;
  return c && typeof c.pairs_missing === "number" ? c.pairs_missing : 0;
};

function Withheld({ v, said }: { v: ResultView; said: string }) {
  const missing = v.kind === "backtest" && missingPairs(v) > 0;
  // each failed check by its name, once (two checks can share a name). The check of missing prices is not listed when the
  // panel below says what is missing and offers to fetch it: a bare "Coverage" tells the reader nothing.
  const seen = new Set<string>();
  const failed = (v.check?.failed ?? []).filter((f) => {
    if (!f.name || hasDigit(f.name) || seen.has(f.name) || (missing && f.name === "coverage")) return false;
    seen.add(f.name);
    return true;
  });
  const line = hasDigit(v.check?.line) ? "A check of this result failed, so no figure is given." : v.check?.line;
  return (
    <div data-testid="withheld">
      {/* V13: a withheld record out of date says so too (a confirmed one says it from StudyView or BacktestView) */}
      <StaleNote stale={v.stale} />
      {/* the reason is said once: the headline above usually holds it already */}
      {line && !said.includes(line) && !(missing && failed.length === 0) && <p className="v12r-check">{line}</p>}
      {failed.length > 0 && (
        <ul className="v12r-list small">
          {failed.map((f, i) => <li key={i}>{cap(f.name)}{f.detail && !hasDigit(f.detail) ? `: ${f.detail}` : ""}</li>)}
        </ul>
      )}
      {(v.notes ?? []).filter((n) => !hasDigit(n)).map((n, i) => <p key={i} className="v12r-check">{n}</p>)}
      {/* withheld because recorded prices were never downloaded: say what is missing and offer to fetch exactly that */}
      {missing && <MissingPrices id={v.id} />}
      {/* the unconfirmed values of a withheld result are never drawn, not even as raw JSON (round r1, triage rank 10): a figure
          on a result page is read as its answer, whatever the note above it says. The reason it is withheld is said above. */}
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------ run again: both ways
   At the top of the page, so that an older record says at once that a newer result was run from it, and the newer one where
   it came from (the server's lineage: neighbours.run_again_from / run_again_as). The full list stays under "Where did this come from?". */
function Lineage({ v }: { v: ResultView }) {
  const from = v.neighbours?.run_again_from ?? null;
  const as = v.neighbours?.run_again_as ?? [];
  const reused = useReused(v);
  if (!from && as.length === 0) return reused;
  return (
    <div className="v12r-lineage" data-testid="result-lineage">
      {reused}
      {as.length > 0 && (
        <p data-testid="lineage-newer">
          {as.length === 1 ? "This was run again: " : `This was run again ${as.length} times; the latest: `}
          <EntryLink e={as[0]} />
          {/* users r2 A9: who ran it again, from the entry's own source */}
          <span className="mute" data-testid="lineage-newer-who"> ({[makerWords(as[0].source), as[0].created ? when(as[0].created) : ""].filter(Boolean).join(", ")})</span>
        </p>
      )}
      {from && (
        <p data-testid="lineage-source">
          Run again from <EntryLink e={from} />{from.created ? <span className="mute"> ({when(from.created)})</span> : null}
          {isResult(from) && <SamePlan v={v} fromId={refId(from.ref)} />}
        </p>
      )}
      {from && isResult(from) && <BothFigures v={v} fromId={refId(from.ref)} />}
    </div>
  );
}

/** Contract C-E (final walk): "Run it again" or "Change and run again" on a question whose identical current record is stored is
    answered by that record (`reused: true`, nothing calculated or stored); RunAgain opens it with that in the address's state, and
    the page says so in one line, with when it was answered (the record's own date). */
function useReused(v: ResultView) {
  const st = useLocation().state as { reused?: boolean; id?: string } | null;
  if (!st?.reused || st.id !== v.id) return null;
  return (
    <p className="v12r-note" data-testid="result-reused">
      This exact question was already answered on {when(v.created)}: this is that stored result, opened instead of calculating and saving it again.
    </p>
  );
}

/** The main figures of a run-again result and of the one it was run from, side by side, from the two stored records as the server
    gives them (final walk, results-shell D7: 706 -> 709 trades and $5,988.00 -> $5,868.00 were said nowhere). Nothing is worked out:
    each figure is the record's own; why they differ is the earlier record's "What changed" (when the server says it is out of date). */
function mainFigures(x: ResultView): string[] {
  if (x.status !== "confirmed") return [];
  if (x.kind === "backtest" && x.backtest) {
    const f = x.backtest.figures ?? {};
    const net = typeof x.backtest.costs?.net === "number" ? x.backtest.costs.net : f.net_pnl;
    return [
      typeof f.trades === "number" ? `${int(f.trades)} ${f.trades === 1 ? "trade" : "trades"}` : "",
      typeof net === "number" ? `${moneySigned(net, true)} after costs` : "",
    ].filter(Boolean);
  }
  if (x.kind === "study" && x.study) {
    const fig = x.answer?.figure;
    return [
      typeof x.study.selected === "number" ? `${int(x.study.selected)} ${x.study.selected === 1 ? "session" : "sessions"} selected` : "",
      fig?.value ? `${fig.value}${fig.caption ? ` ${fig.caption}` : ""}` : "",
    ].filter(Boolean);
  }
  return [];
}

/** The same JSON whatever the order of its keys, to compare two stored plans. */
function canonical(x: unknown): string {
  if (Array.isArray(x)) return `[${x.map(canonical).join(",")}]`;
  if (x && typeof x === "object") return `{${Object.keys(x as object).sort().map((k) => `${JSON.stringify(k)}:${canonical((x as any)[k])}`).join(",")}}`;
  return JSON.stringify(x ?? null);
}

/** Recheck J: a result run again with a plan identical to the earlier record's ( /r/30babe0c4459: the earlier title ends "(changed: ...)",
    which read as this run's change). The two records' plans are compared; when they are the same the line says that nothing was
    changed. Why it was calculated again is not claimed: only a difference of engine version, which both records state, is named. */
function SamePlan({ v, fromId }: { v: ResultView; fromId: string }) {
  const old = useResult(fromId).data;
  if (!old || !old.plan || !v.plan || canonical(old.plan) !== canonical(v.plan)) return null;
  const engines = old.engine_version && v.engine_version && old.engine_version !== v.engine_version
    ? ` That result was made with engine ${old.engine_version}, this one with engine ${v.engine_version}.` : "";
  return (
    <span data-testid="lineage-same-plan">
      . Nothing was changed: the plan is the same as that result's, and it was calculated again.{engines}
    </span>
  );
}

function BothFigures({ v, fromId }: { v: ResultView; fromId: string }) {
  const r = useResult(fromId);
  const old = r.data;
  if (!old || old.kind !== v.kind) return null;
  const before = mainFigures(old), now = mainFigures(v);
  if (!before.length || !now.length) return null;
  return (
    <p className="mute" data-testid="lineage-figures">
      The earlier result: {before.join(", ")}. This one: {now.join(", ")}.
      {old.stale ? <> Why they can differ is under “What changed” on <Link className="v12r-link" to={`/r/${fromId}`}>the earlier result</Link>.</> : null}
    </p>
  );
}

/* ------------------------------------------------------------------------------------------------ 5. where it came from */

const isResult = (e: Entry | null | undefined) => !!e && e.ref.startsWith("result:");

function EntryLink({ e }: { e: Entry }) {
  const href = isResult(e) ? `/r/${refId(e.ref)}` : e.href;
  return <Link className="v12r-link" to={href}>{e.title || refId(e.ref)}</Link>;
}

function Provenance({ v }: { v: ResultView }) {
  const nb = v.neighbours ?? { group: null, previous: null, next: null, uses: [], used_by: [] };
  const prev = nb.previous;
  const prevBacktest = isResult(prev) && prev!.kind === "backtest" && prev!.status === "confirmed";
  const canCompare = v.kind === "backtest" && v.status === "confirmed";
  return (
    <Section q="Where did this come from?" ruled testid="provenance">
      <div className="v12r-prov v12-prose">
        <p>
          {/* users r2 B9: who made it in plain words first; the server's own label (which names the programs) after it */}
          {v.source && v.source !== "not_recorded"
            ? <>{cap(makerWords(v.source))}{v.source_label ? ` (${v.source_label})` : ""}, {when(v.created)}</>
            : <>{cap(v.source_label || "Where this came from was not recorded")}. Made {when(v.created)}</>}
          {v.engine_version ? `, engine ${v.engine_version}` : ""}.
        </p>
        {nb.group && (
          <p data-testid="group-link">
            {nb.group.how === "time" ? "Saved with " : "Part of "}
            <Link className="v12r-link" to={`/i/${nb.group.id}`}>
              {nb.group.how === "time"
                ? `${Math.max(0, nb.group.count - 1)} other result${nb.group.count - 1 === 1 ? "" : "s"} on ${nb.group.title ?? nb.group.label}`
                : (nb.group.title ?? nb.group.label)}
            </Link>
          </p>
        )}
        <dl className="v12r-links">
          {prev && <><dt>Before this</dt><dd><EntryLink e={prev} /></dd></>}
          {nb.next && <><dt>After this</dt><dd><EntryLink e={nb.next} /></dd></>}
          {(nb.uses ?? []).length > 0 && <><dt>Built on</dt><dd>{nb.uses.map((e) => <div key={e.ref}><EntryLink e={e} /></div>)}</dd></>}
          {(nb.used_by ?? []).length > 0 && (
            <><dt>Used by</dt><dd>{nb.used_by.map((e) => <div key={e.ref}><EntryLink e={e} /></div>)}</dd></>
          )}
          {nb.run_again_from && <><dt>Run again from</dt><dd data-testid="run-again-from"><EntryLink e={nb.run_again_from} /></dd></>}
          {(nb.run_again_as ?? []).length > 0 && (
            <><dt>Run again as</dt><dd data-testid="run-again-as">{nb.run_again_as!.map((e) => <div key={e.ref}><EntryLink e={e} /></div>)}</dd></>
          )}
          <dt>Id</dt><dd><span className="font-mono" data-testid="result-id">{v.id}</span></dd>
        </dl>
        {canCompare && (
          <p className="mt-5" data-testid="compare-action">
            {prevBacktest
              ? <Link className="v12-action" to={`/compare?ids=${v.id},${refId(prev!.ref)}`}>Compare with the backtest before this</Link>
              : (
                <>
                  <Link className="v12-action" to="/library">Compare with...</Link>{" "}
                  <span className="mute">tick this and the other backtests in the library, then choose Compare.</span>
                </>
              )}
          </p>
        )}
      </div>
    </Section>
  );
}

export default Result;

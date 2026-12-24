/* One answer, at three depths (V8 brief section 6):
     Answer     the conclusion, a few numbers, one picture, the limits, where to go next. A beginner reads it in 15 seconds.
     Explore    the observations themselves: days, trades, classifications, filters, replays.
     Technical  intervals, tests, adjustments, provenance, configuration: the full report the engine produced.
   The level is remembered. Nothing is removed between levels; it is moved. */
import { useState } from "react";
import { Link } from "react-router-dom";
import { Loader2 } from "lucide-react";
import type { AiMessage } from "@/lib/lab";
import { against, staleLine } from "@/app/stale";
import { Report } from "@/pages/lab/Report";
import { InvestigationView, SweepView } from "@/pages/lab/Views";
import { type Level, fmtDate, useLevel, useObservations } from "./data";
import { BeforeAfter, CandleOverlay, PayoffViz, Viz } from "./Viz";

type Open = (spec: any) => void;

/* How far the answer was verified by a second, separately written calculation (V10): fully, partly (what was not is said),
   or not at all. A disagreement is shown above the answer instead (AnswerView). A plan answer (V11) carries its own label in
   `check.title`, which says what was checked for its kind of result (strata.ai.toolagent._check); an answer that rests on
   several results whose checks say different things carries each result's check in `check.parts`, and each is shown on its own
   line (a withheld one is said above the answer instead). */
function CheckLine({ check, plan }: { check: any; plan?: boolean }) {
  const parts = plan ? (check.parts || []).filter((p: any) => p.status !== "differs") : [];
  if (parts.length)
    return (
      <div className="mt-3" data-testid="check" data-status={check.status} title={check.method}>
        {parts.map((p: any, i: number) => <CheckRow key={i} check={p} label={`${p.label}: ${p.title}`} part />)}
      </div>
    );
  const st = check.status;
  const label = plan && check.title ? check.title : st === "same" ? "Fully verified" : st === "partly" ? "Partly verified" : "Not independently verified";
  return <CheckRow check={check} label={label} />;
}

function CheckRow({ check, label, part }: { check: any; label: string; part?: boolean }) {
  const st = check.status;
  const color = st === "same" ? "var(--up)" : st === "partly" ? "var(--amber)" : "var(--faint)";
  return (
    <p className={part ? "tiny mute mb-1" : "tiny mt-3 mute"} data-testid={part ? "check-part" : "check"} data-status={st} title={check.method}>
      <span className="kicker mr-2" style={{ color }}>{st === "same" ? "✓ " : ""}{label}</span>{String(check.text || "").replace(/^Partly verified:\s*/, "")}
    </p>
  );
}

/* The server's text of a withheld result begins with "Withheld:"; where a label already says so, the rest is shown. */
const withoutWithheld = (t: string) => { const s = String(t || "").replace(/^Withheld:\s*/, ""); return s.charAt(0).toUpperCase() + s.slice(1); };
const lower = (t: string) => t.charAt(0).toLowerCase() + t.slice(1);

/* A plan answer with a withheld result (V11): no figure of that result is given. The label and the text are the server's, which
   say what failed for the kind of result; an answer resting on several results names each withheld one. */
function WithheldAlert({ a }: { a: any }) {
  const ch = a.check;
  const parts = (ch.parts || []).filter((p: any) => p.status === "differs");
  const shown = (a.numbers || []).length > 0;
  return (
    <div className="mb-5 p-3" style={{ border: "1px solid var(--down)" }} data-testid="check-disagrees" role="alert">
      <div className="kicker mb-1" style={{ color: "var(--down)" }}>{parts.length ? ch.title : `Withheld: ${lower(ch.title || "A check failed")}`}</div>
      {parts.length ? parts.map((p: any, i: number) => (
        <p key={i} className="small soft mb-1" data-testid="check-withheld-part"><span className="kicker mr-2">{p.label}: {p.title}</span>{withoutWithheld(p.text)}</p>
      )) : <p className="small soft">{withoutWithheld(ch.text)}</p>}
      <p className="tiny mute mt-1.5">{shown ? "The figures below are from the other results of this answer only; none is from a withheld one." : parts.length > 1 ? "No figure is shown for these results." : "No figure is shown for this result."} The method of the check is under Technical details.</p>
    </div>
  );
}

function Figure({ n, onOpen }: { n: any; onOpen: Open }) {
  // a value written with its unit in words ("+48.7 percentage points") is set smaller, so that it stays on one or two lines
  const body = (<><span className="v" style={String(n.value || "").length > 14 ? { fontSize: 17, lineHeight: 1.3 } : undefined}>{n.value}</span><span className="l">{n.label}{n.detail ? <span className="faint"> · {n.detail}</span> : null}</span></>);
  return n.explore ? <button className="figure" onClick={() => onOpen(n.explore)} data-testid="figure">{body}</button> : <div className="figure">{body}</div>;
}

function ExploreLevel({ a, onOpen }: { a: any; onOpen: Open }) {
  const specs = (a.numbers || []).filter((n: any) => n.explore && n.explore.kind !== "replay");
  const [i, setI] = useState(0);
  const spec = specs[i]?.explore || null;
  const q = useObservations(spec && !["timing", "group", "dates"].includes(spec.kind) ? spec : null);
  if (!specs.length) return <div className="small mute">This answer has no list of observations behind it.</div>;
  return (
    <div data-testid="content-explore">
      <div className="seg mb-4 flex-wrap">{specs.map((n: any, k: number) => <button key={k} aria-pressed={k === i} onClick={() => setI(k)}>{n.label} <span className="num faint">{n.value}</span></button>)}</div>
      {q.isLoading && <div className="small mute flex items-center gap-2"><Loader2 className="size-4 animate-spin" />Reading the observations…</div>}
      {/* V11, after the evaluation: the server's own sentence when it lists none (a withheld result's table is refused), as the sheet says it */}
      {q.isError && <div className="small down" data-testid="explore-error">{String((q.error as any)?.message)}</div>}
      {q.data && (
        <>
          <div className="small soft mb-2">{q.data.title}: <span className="num amber">{q.data.count.toLocaleString()}</span> {q.data.caption}</div>
          <div className="max-h-[420px] overflow-auto">
            <table className="obs"><thead><tr>{q.data.columns.slice(0, 7).map((c) => <th key={c.key} className={c.unit ? "r" : ""}>{c.label}</th>)}</tr></thead>
              <tbody>{q.data.rows.slice(0, 60).map((r: any, k: number) => <tr key={k}>{q.data!.columns.slice(0, 7).map((c) => <td key={c.key} className={c.unit ? "r num" : ""}>{c.key === "date" ? fmtDate(r.date) : r[c.key] == null ? "—" : typeof r[c.key] === "number" ? (c.unit === "%" ? `${r[c.key] > 0 ? "+" : ""}${r[c.key].toFixed(2)}%` : c.unit === "$" ? `${r[c.key] < 0 ? "−" : ""}$${Math.abs(r[c.key]).toFixed(2)}` : r[c.key].toLocaleString()) : String(r[c.key])}</td>)}</tr>)}</tbody>
            </table>
          </div>
        </>
      )}
      <button className="act mt-4" onClick={() => onOpen(spec)}>Open all {specs[i]?.value} with filters, selection and replay</button>
    </div>
  );
}

function TechnicalLevel({ m, a, sid }: { m: AiMessage; a: any; sid: string }) {
  const c = m.content || {};
  const [tab, setTab] = useState("overview");
  const [which, setWhich] = useState("all");
  const [day, setDay] = useState<string | null>(null);
  const kinds = (c.plans && c.plans.length ? c.plans : c.plan ? [c.plan] : []).map((p: any) => p?.kind);
  const onlyBacktests = a?.kind === "plan" && kinds.length > 0 && kinds.every((k: string) => k === "backtest");
  return (
    <div data-testid="content-technical">
      {Array.isArray(a?.details) && a.details.length > 0 && (
        <dl className="mb-6 grid gap-x-8 gap-y-2 small" style={{ gridTemplateColumns: "minmax(160px, 260px) 1fr" }}>
          {a.details.map((d: any, i: number) => <div key={i} className="contents"><dt className="mute">{d.label}</dt><dd className="num soft">{d.value}</dd></div>)}
        </dl>
      )}
      {a?.check && (
        <div className="mb-6 small" data-testid="check-technical">
          <div className="kicker mb-1">Independent check</div>
          <p className="soft">{a.check.text}</p>
          {/* the open and close of a session are what a study measures; a plan answer of backtests only says its own method */}
          <p className="tiny mute">Method: {String(a.check.method || "").replace(/\.$/, "")}.{onlyBacktests ? "" : <> The open of a session is its first regular-hours trade (the 9:30 one-minute bar) where minute bars are stored, the daily record's open before that; the close is the official closing print.</>}</p>
          {(a.check.dates || []).length > 0 && <p className="tiny mute">Sessions that differ: {a.check.dates.slice(0, 20).join(", ")}</p>}
        </div>
      )}
      {/* the unconfirmed values of a withheld result are never drawn, not even here (round r1, triage rank 10): a figure on a page
          is read as an answer, whatever the note beside it says */}
      {(a?.terms || []).length > 0 && (
        <div className="mb-6">
          <div className="kicker mb-2">The words used, and their technical names</div>
          <dl className="grid gap-x-8 gap-y-2 small" style={{ gridTemplateColumns: "minmax(160px, 260px) 1fr" }}>
            {a.terms.map((t: any, i: number) => <div key={i} className="contents"><dt><span className="soft">{t.plain}</span><br /><span className="faint tiny">{t.technical}</span></dt><dd className="soft">{t.meaning}</dd></div>)}
          </dl>
        </div>
      )}
      {c.view === "single" && c.run_id && (
        <div className="lab h-[720px] border" style={{ borderColor: "var(--rule)" }}>
          <Report runId={c.run_id} sid={sid} trials={1} tab={tab} setTab={setTab} which={which} setWhich={setWhich} onDay={setDay} day={day} onAsk={() => {}} onPin={() => {}} pinned={false} />
        </div>
      )}
      {c.view === "investigation" && <div className="lab"><InvestigationView c={c} onOpen={() => {}} onPin={() => {}} pinned={[]} /></div>}
      {(c.view === "sweep" || c.view === "compare") && c.table && <div className="lab"><SweepView c={c} onOpen={() => {}} onPin={() => {}} pinned={[]} /></div>}
      {c.view === "fills" && c.fills && (
        <div className="max-h-[520px] overflow-auto" data-testid="fills-table">
          <table className="obs"><thead><tr>{["Day", "Contract", "Side", "In at", "Price in", "Out at", "Price out", "Priced from"].map((h) => <th key={h}>{h}</th>)}</tr></thead>
            <tbody>{c.fills.rows.map((r: any, i: number) => <tr key={i}><td className="num">{fmtDate(r.date)}</td><td>{r.contract}</td><td>{r.side}</td><td className="num">{r.entry_time}</td><td className="num r">${Number(r.entry_price).toFixed(2)}</td><td className="num">{r.exit_time}</td><td className="num r">${Number(r.exit_price).toFixed(2)}</td><td className="mute">{r.source_text}</td></tr>)}</tbody>
          </table>
        </div>
      )}
      {!["single", "investigation", "sweep", "compare", "fills"].includes(c.view) && c.text && <p className="small soft whitespace-pre-line">{c.text}</p>}
      <div className="tiny mute mt-4">Everything here is also in the <Link className="link" to={`/lab/${sid}`}>full research workspace</Link>, with the method, the data used and the raw configuration.</div>
    </div>
  );
}

export function AnswerView({ m, sid, onOpen, onAsk, onTrade, prev }: { m: AiMessage; sid: string; onOpen: Open; onAsk: (t: string) => void; onTrade: (runId: string, id: number) => void; prev?: any }) {
  const [level, setLevel] = useLevel();
  const c = m.content || {};
  const a = c.answer;
  if (!a) {
    return (
      <div data-testid="answer-plain">
        <p className="lede whitespace-pre-line">{c.text}</p>
        {c.view && c.view !== "failed" && <div className="mt-6"><TechnicalLevel m={m} a={null} sid={sid} /></div>}
      </div>
    );
  }
  const runId = a.viz?.run_id || c.run_id;
  // an answer (not a plan answer) whose two calculations disagree is withheld: none of its figures is drawn, in words or charts
  const held = a.check?.status === "differs" && a.kind !== "plan";
  const levels: [Level, string][] = [["answer", "Answer"], ["explore", "Explore"], ["technical", "Technical details"]];
  return (
    <article data-testid="answer" data-kind={a.kind}>
      <div className="seg mb-6" role="tablist" aria-label="Detail">{levels.map(([k, l]) => <button key={k} aria-pressed={level === k} onClick={() => setLevel(k)} data-testid={`level-${k}`}>{l}</button>)}</div>
      {level === "answer" && (
        <div data-testid="content-answer">
          {/* a second calculation that does not agree is said before the answer itself, not under it */}
          {a.check?.status === "differs" && a.kind === "plan" && <WithheldAlert a={a} />}
          {a.check?.status === "differs" && a.kind !== "plan" && (
            <div className="mb-5 p-3" style={{ border: "1px solid var(--down)" }} data-testid="check-disagrees" role="alert">
              <div className="kicker mb-1" style={{ color: "var(--down)" }}>The independent check disagrees with this answer</div>
              <p className="small soft">{a.check.text}</p>
              <p className="tiny mute mt-1.5">Two separate calculations from the same stored files should agree. Until this is traced, no figure of this answer is shown{(a.check.dates || []).length ? "; the sessions listed under Technical details are where to look first" : ""}. The method of the check is under Technical details.</p>
            </div>
          )}
          {m.stale != null && (
            <p className="small soft mb-4" role="note" data-testid="notebook-stale">{staleLine(m.stale)}. {against(m.stale).join(" ")}{" "}
              {runId && <Link className="link" to={`/results/${runId}`}>Open the run, where it can be calculated again</Link>}</p>
          )}
          <h2 className="headline" data-testid="headline">{held && /\d/.test(String(a.headline || "")) ? "This answer is withheld: two calculations disagree, so no figure is shown." : a.headline}</h2>
          {!held && (a.happened || []).length > 0 && <div className="mt-4 flex flex-col gap-2.5">{a.happened.map((h: string, i: number) => <p key={i} className="lede">{h}</p>)}</div>}
          {a.matters && <p className="lede mt-4"><span className="kicker mr-2" style={{ color: "var(--paper-2)" }}>Why it matters</span>{a.matters}</p>}
          {/* an answer whose two calculations disagree shows none of its figures (a plan answer's figures are its other results only) */}
          {(a.numbers || []).length > 0 && !held && (
            <div className="mt-8 grid gap-x-8 gap-y-5 rule pt-5" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(150px, 1fr))" }} data-testid="figures">
              {(a.kind === "plan" ? a.numbers : a.numbers.slice(0, 5)).map((n: any, i: number) => <Figure key={i} n={n} onOpen={onOpen} />)}
            </div>
          )}
          {a.check && (a.check.status !== "differs" || (a.kind === "plan" && (a.check.parts || []).some((p: any) => p.status !== "differs"))) && <CheckLine check={a.check} plan={a.kind === "plan"} />}
          {!held && a.viz && <div className="mt-8"><Viz a={a} onOpen={onOpen} onTrade={(id) => onTrade(runId, id)} /></div>}
          {!held && a.overlay && <CandleOverlay o={a.overlay} />}
          {prev && <BeforeAfter before={prev} after={a} />}
          {a.illustration && <div className="mt-8"><PayoffViz ill={a.illustration} /></div>}
          {(a.sizing?.lines || []).length > 2 && (
            <div className="mt-8 rule pt-5" data-testid="sizing">
              <div className="kicker mb-2">The money at risk</div>
              {a.sizing.lines.map((l: string, i: number) => <p key={i} className="small soft mb-1.5">{l}</p>)}
            </div>
          )}
          {!held && (a.story?.lines || []).length > 0 && <div className="mt-6 flex flex-col gap-2">{a.story.lines.map((l: string, i: number) => <p key={i} className="lede">{l}</p>)}</div>}
          {(a.trade || c.trade_id != null) && <button className="link small mt-3" onClick={() => onTrade(a.trade?.run_id || c.run_id, a.trade?.trade_id ?? c.trade_id)}>Replay this trade</button>}
          {a.example && (
            <div className="mt-8 rule pt-5">
              <div className="kicker mb-2">One actual trade</div>
              {(a.example.lines || []).map((l: string, i: number) => <p key={i} className="small soft mb-1.5">{l}</p>)}
              {a.example.trade != null && <button className="link small" onClick={() => onTrade(a.example.run_id || runId, a.example.trade)}>Replay this trade</button>}
            </div>
          )}
          {(a.limits || []).filter(Boolean).length > 0 && (
            <div className="mt-8 aside-rule" data-testid="limits">
              <div className="kicker mb-1.5">What this cannot tell you</div>
              {a.limits.filter(Boolean).map((l: string, i: number) => <p key={i} className="small soft mb-1">{l}</p>)}
            </div>
          )}
          {(a.followups || []).length > 0 && (
            <div className="mt-9" data-testid="followups">
              <div className="kicker mb-1">Where to go next</div>
              <div className="qlist">
                {a.followups.slice(0, 6).map((f: any, i: number) => (
                  <button key={i} className="qrow" onClick={() => onAsk(f.text)} data-testid="followup">
                    <span className="q" style={{ fontSize: 16.5 }}>{f.text}</span>
                    <span className="tiny faint text-right">{f.why}</span>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
      {level === "explore" && <ExploreLevel a={a} onOpen={onOpen} />}
      {level === "technical" && <TechnicalLevel m={m} a={a} sid={sid} />}
    </article>
  );
}

/* The top of a result: what was tested, on what, and the conclusion in one sentence; then what it is compared with and how far to
   trust it. A record that is out of date, or that was changed from another, says so right here. */
import { useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { refId, useResult, type Entry, type ResultView } from "@/pages/v12/api";
import { date, when } from "@/pages/v12/format";
import { staleOf, staleWords } from "@/pages/v12/ui";
import { typedQuestion } from "../plan/edit";
import { useRun } from "../run";
import { Said } from "../Said";
import { against, bySource, levelOf, staleNotice } from "../stale";
import { Difference } from "../recheck/Difference";
import { basis, changesFrom, mainFigure } from "./words";

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const hasDigit = (s: string | null | undefined) => !!s && /\d/.test(s);
const plain = (s: string) => s.toLowerCase().replace(/[^a-z0-9%.]+/g, " ").trim();

export function Answer({ v }: { v: ResultView }) {
  const confirmed = v.status === "confirmed";
  const c = confirmed ? v.conclusion : null;
  // a withheld result shows no figure: its sentence is written without numbers by the server, and checked again here
  const lead = c?.lead ?? (confirmed ? v.answer?.short?.[0] ?? v.answer?.lead ?? v.headline
    : hasDigit(v.answer?.lead) || !v.answer?.lead ? "This result is withheld: its two calculations did not agree, so no figure is shown." : v.answer.lead);
  const more = c ? null : confirmed ? (v.answer?.short ?? []).slice(1).join(" ") || null : null;
  const asked = typedQuestion(v.question);
  const title = v.title || asked || "Untitled";
  return (
    <header className="ans">
      <p className="ans-top"><b className="name" data-testid="result-title">{title}</b>{basis(v).map((x) => <span key={x}>{x}</span>)}</p>
      <h1 data-testid="result-lead"><Said text={lead ?? ""} /></h1>
      {(c?.second || more) && <p className="ans-second" data-testid="result-second"><Said text={c?.second ?? more ?? ""} /></p>}
      {c?.why && <p className="ans-why" data-testid="result-why"><Said text={c.why} /></p>}
      {asked && plain(asked) !== plain(title) && <p className="ans-asked" data-testid="result-question">You asked: “{asked}”</p>}
      <OutOfDate v={v} />
      <Lineage v={v} />
    </header>
  );
}

/* ------------------------------------------------------------------------------------------------ out of date */
/** One line on a stored result that is not current, the way to calculate it again, and the exact reasons behind one click. */
function OutOfDate({ v }: { v: ResultView }) {
  const run = useRun();
  const st = staleOf(v.stale);
  if (!st) return null;
  const words = staleWords(st), why = against(v.stale), newer = v.newer ?? null;
  const plan = v.plan && Object.keys(v.plan).length ? v.plan : null;
  return (
    <div className="old" data-testid="stale-note" data-level={levelOf(v.stale) ?? ""} role="note">
      <p>
        {staleNotice(v.stale)}{" "}
        {newer ? <><span className="q">{newer.text}</span> <Difference now={newer.id} than={v.id} /> <Link className="lnk" to={newer.href} data-testid="stale-newer">Open the newer calculation</Link></>
          : st.can_rerun && plan
          ? <><span className="q">A new calculation is saved beside this one.</span> <button className="lnk" disabled={run.running !== null} data-testid="stale-run-again"
              onClick={() => void run.start("again", () => ({ plans: [plan], question: typedQuestion(v.question) || "", from: v.id }))}>{run.running ? "Running it again…" : "Run it again"}</button></>
          : bySource(v.stale) ? "Run again as it stands, it would say the same." : "It cannot be calculated again here, so it is kept as it was."}
      </p>
      {run.error && <p role="alert">{run.error} Nothing was saved.</p>}
      {why.length === 1 ? <p className="old-why" data-testid="stale-why">{why[0]}</p>
        : words && <details data-testid="stale-why"><summary>What changed since</summary>{why.length > 1 ? <ul>{why.map((w) => <li key={w}>{w}</li>)}</ul> : <p>{words}</p>}</details>}
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------ changed from, and run again as */
const isResult = (e: Entry | null | undefined) => !!e && e.ref.startsWith("result:");
export const entryHref = (e: Entry) => (isResult(e) ? `/r/${refId(e.ref)}` : e.href);

function Lineage({ v }: { v: ResultView }) {
  const from = v.neighbours?.run_again_from ?? null;
  // the newer calculation the notice above already leads to is not said a second time
  const later = (v.neighbours?.run_again_as ?? []).filter((e) => !(staleOf(v.stale) && isResult(e) && refId(e.ref) === v.newer?.id));
  const st = useLocation().state as { reused?: boolean; id?: string } | null;
  const reused = !!st?.reused && st.id === v.id, ideas = v.followed ?? [];
  if (!from && !later.length && !reused && !ideas.length) return null;
  return (
    <div className="lin" data-testid="result-lineage">
      {reused && <p data-testid="result-reused">This exact question was calculated on {when(v.created)}, and nothing it rests on has changed since. This is that saved result.</p>}
      {from && isResult(from) && <ChangedFrom v={v} from={from} />}
      {later.length > 0 && <Later v={v} later={later} />}
      {ideas.map((i) => <p key={i.id} data-testid="result-followed" data-of={i.of}>
        {i.of === "days" ? <>These are the days since “{i.idea}” was frozen.</> : <>Followed forward: only days from {date(i.first_session)} on count. {i.lead}</>}{" "}
        <Link className="lnk" to={`/forward/${i.id}`}>{i.of === "days" ? "Open the idea" : "See where it stands"}</Link></p>)}
    </div>
  );
}

function ChangedFrom({ v, from }: { v: ResultView; from: Entry }) {
  const old = useResult(refId(from.ref)).data;
  const changes = old ? changesFrom(old, v) : null;
  const then = old && mainFigure(old), now = mainFigure(v);
  const engines = old && old.engine_version && v.engine_version && old.engine_version !== v.engine_version;
  const compare = v.kind === "backtest" && v.status === "confirmed" && old?.status === "confirmed" && old.kind === "backtest";
  const counts = (r?: ResultView) => r?.kind === "study" && r.status === "confirmed" && r.study?.measures?.[0]?.type === "frequency";
  // of the same days another outcome was counted: another market, or another question. With other days only, both would say the same of the days they share
  const days = counts(v) && counts(old) && (old!.symbol !== v.symbol || JSON.stringify(old!.plan?.measure) !== JSON.stringify(v.plan?.measure));
  return (
    <p data-testid="lineage-source">
      {changes === null ? "Changed from an earlier result." : changes.length ? <>Changed: <b>{changes.map(cap).join("; ")}</b>.</> : "The same plan as an earlier result, calculated again."}
      {then && now && <span data-testid="lineage-figures"> Before: {then}. Now: {now}.</span>}{" "}
      {changes && !changes.length && <Difference now={v.id} than={refId(from.ref)} />}
      {changes && !changes.length && engines && <span> The calculation went from version {old!.engine_version} to {v.engine_version}.</span>}{" "}
      <Link className="lnk" to={entryHref(from)} title={from.title || refId(from.ref)}>Open the earlier one</Link>
      {(compare || days) && <> <span className="q">·</span> <Link className="lnk" to={`/compare?ids=${refId(from.ref)},${v.id}`} data-testid="lineage-compare">{days ? "Compare them on the days both counted" : "Compare the two"}</Link></>}
    </p>
  );
}

function Later({ v, later }: { v: ResultView; later: Entry[] }) {
  const [all, setAll] = useState(false);
  const list = all ? later : later.slice(0, 1);
  return (
    <div data-testid="lineage-newer">
      {list.map((e, i) => <OneLater key={e.ref} v={v} e={e} first={i === 0} many={later.length} />)}
      {later.length > 1 && <button className="lnk quiet" onClick={() => setAll(!all)}>{all ? "Show only the latest" : `Show all ${later.length}`}</button>}
    </div>
  );
}

function OneLater({ v, e, first, many }: { v: ResultView; e: Entry; first: boolean; many: number }) {
  const now = useResult(isResult(e) ? refId(e.ref) : undefined).data;
  const changes = now ? changesFrom(v, now) : null;
  return (
    <p>{first ? (many > 1 ? "Run again since, most recently with " : "Run again since with ") : "Also with "}
      {changes === null ? "another plan" : changes.length ? <b>{changes.join("; ")}</b> : "the same plan"}{e.created ? <span className="q">, {when(e.created)}</span> : null}.{" "}
      <Link className="lnk" to={entryHref(e)} title={e.title || refId(e.ref)}>Open {many > 1 && !first ? "it" : "the later one"}</Link></p>
  );
}

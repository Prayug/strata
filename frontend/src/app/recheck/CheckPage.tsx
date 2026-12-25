/* Check the numbers (/check). Which saved answers can have changed, and what came out differently when they were calculated again;
   and questions whose answers are known, asked on the prices stored here. The server does the work one answer after the other
   (backend/strata/plan/checkup.py); this page starts it, shows it going, and goes on showing it when it is opened again. */
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Failed } from "@/components/common";
import { date, duration, int, whenShort } from "@/pages/v12/format";
import { Fold } from "../Fold";
import { against, bySource, staleLine } from "../stale";
import { stopWork } from "../work";
import { knownLead, olderLead, startCheck, useCheckup, type Checkup, type KnownRow, type Older, type OlderRow } from "./api";
import { Difference } from "./Difference";
import "./recheck.css";

export default function CheckPage() {
  const q = useCheckup();
  const c = q.data;
  return (
    <div className="pg chk" data-testid="check">
      <h1 className="pg-h">Check the numbers</h1>
      <p className="pg-sub">Strata calculates answers again and says what came out differently, day by day and trade by trade. The earlier ones stay as they are; each new one is kept beside its old one.</p>
      {q.isError && !c && <Failed what="Your saved answers" error={q.error} again={() => void q.refetch()} />}
      {c?.running && <Going r={c.running} />}
      {c && <Earlier o={c.older} busy={!!c.running} />}
      {c && <KnownOnes c={c} />}
    </div>
  );
}

function Going({ r }: { r: NonNullable<Checkup["running"]> }) {
  return (
    <p className="ready-run" role="status" data-testid="check-running">
      <i className="beat" aria-hidden /> {r.stopping ? "Stopping…" : <>{int(r.done)} of {int(r.total)} done. {r.now}</>}{" "}
      {!r.stopping && <button className="lnk" onClick={() => void stopWork(r.id)} data-testid="check-stop">Stop</button>}
    </p>
  );
}

/** A button that starts a check, and what stands in its way when it could not start. */
function Start({ what, scope, main, busy, testid, children }: { what: "older" | "known"; scope?: "all"; main?: boolean; busy: boolean; testid: string; children: ReactNode }) {
  const [on, setOn] = useState(false), [error, setError] = useState<string | null>(null);
  const go = async () => { setOn(true); setError(await startCheck(what, scope)); setOn(false); };
  return (
    <>
      <button className={main ? "btn2 main" : "lnk quiet"} disabled={busy || on} onClick={() => void go()} data-testid={testid}>{children}</button>
      {error && <span role="alert" className="chk-bad">{error}</span>}
    </>
  );
}

/* ------------------------------------------------------------------------------------------------ the owner's own answers */
function Earlier({ o, busy }: { o: Older; busy: boolean }) {
  const other = o.rows.filter((r) => r.state === "done" && r.differs !== false), same = o.rows.filter((r) => r.state === "done" && r.differs === false);
  const open = o.rows.filter((r) => r.state === "open"), first = open.filter((r) => r.can_rerun !== false);
  const most = o.can_change || first.length;
  return (
    <section aria-labelledby="chk-older" data-testid="check-older">
      <h2 id="chk-older">Your earlier answers</h2>
      <p data-testid="check-older-lead">{olderLead(o)}</p>
      {first.length > 0 && (
        <p className="chk-go">
          <Start what="older" scope={o.can_change ? undefined : "all"} main busy={busy} testid="check-older-run">{most === 1 ? "Calculate it again" : `Calculate ${o.can_change && o.can_change < o.open ? `those ${int(most)}` : most === 2 ? "both" : `all ${int(most)}`} again`}</Start>{" "}
          {o.can_change > 0 && o.can_change < first.length && <Start what="older" scope="all" busy={busy} testid="check-older-all">All {int(first.length)} that are out of date</Start>}{" "}
          {o.seconds >= 1 && <span className="q">When they were first calculated, all of them together took {duration(o.seconds)}.</span>}
        </p>
      )}
      {other.length > 0 && <Table rows={other} testid="check-differs" />}
      {same.length > 0 && <Fold plain q={`${same.length === 1 ? "1 came out the same" : `${int(same.length)} came out the same`}`} testid="check-same"><Table rows={same} testid="check-same-rows" /></Fold>}
      {open.length > 0 && (other.length || same.length
        ? <Fold plain open={!other.length} q={`${int(open.length)} not calculated again yet`} testid="check-open"><Table rows={open} testid="check-open-rows" /></Fold>
        : <Table rows={open} testid="check-open-rows" />)}
    </section>
  );
}

const FIRST = 40;
function Table({ rows, testid }: { rows: OlderRow[]; testid: string }) {
  const [all, setAll] = useState(false);
  const done = rows[0].state === "done";
  return (
    <>
      <div className="chk-t" data-done={done || undefined} role="table" aria-label={done ? "Calculated again" : "Out of date"} data-testid={testid}>
        <div role="row" className="chk-h"><span role="columnheader">Question</span><span role="columnheader">{done ? "Earlier" : "It said"}</span>{done && <span role="columnheader">Now</span>}<span role="columnheader">{done ? "What came out differently" : "Why it may change"}</span></div>
        {(all ? rows : rows.slice(0, FIRST)).map((r) => (
          <div role="row" key={r.id} data-testid="check-row" data-id={r.id} data-level={r.level}>
            <span role="cell" className="chk-q"><Link to={(r.now ?? r).href}>{r.title}</Link><small>{done && r.now ? <>calculated {whenShort(r.created)}, again {whenShort(r.now.created)}</> : <>calculated {whenShort(r.created)}</>}</small></span>
            <span role="cell" data-as={done ? "Earlier" : undefined}>{done ? <Link className="plain" to={r.href}>{r.said || "open it"}</Link> : r.said}</span>
            {done && r.now && <span role="cell" data-as="Now"><Link className="plain" to={r.now.href}>{r.now.said || "open it"}</Link></span>}
            <span role="cell">{done && r.now ? <Difference now={r.now.id} than={r.id} words={r.words ?? "…"} listed={!!r.listed} /> : <Why r={r} />}</span>
          </div>
        ))}
      </div>
      {rows.length > FIRST && <button className="lnk quiet" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${int(rows.length)}`}</button>}
    </>
  );
}

function Why({ r }: { r: OlderRow }) {
  const why = against(r.stale);
  return (
    <>
      {r.failed && <b className="chk-bad">It could not be calculated again: {r.failed}</b>}
      {r.can_rerun === false && !bySource(r.stale) && "It cannot be calculated again here, so it is kept as it was. "}
      {!r.failed && (why[0] ?? `${staleLine(r.stale)}.`)}{" "}
      {!r.failed && why.length > 1 && <details><summary>{int(why.length - 1)} more</summary><ul>{why.slice(1).map((w) => <li key={w}>{w}</li>)}</ul></details>}
    </>
  );
}

/* ------------------------------------------------------------------------------------------------ the questions with a known answer */
const GROUPS: [KnownRow["group"], string][] = [["odds", "How often"], ["options", "Option trades"], ["futures", "Futures"]];
const MARK: Record<KnownRow["state"], string> = { same: "as it should", differs: "differs", withheld: "withheld", open: "not asked yet", lacking: "cannot be asked here" };

function KnownOnes({ c }: { c: Checkup }) {
  const k = c.known, none = k.lacking === k.rows.length;
  const list = (
    <div className="chk-t chk-known" role="table" aria-label="Questions with a known answer" data-testid="known-rows">
      <div role="row" className="chk-h"><span role="columnheader">Question</span><span role="columnheader">Should be</span><span role="columnheader">Here</span></div>
      {GROUPS.map(([g, label]) => (
        <div role="rowgroup" key={g}>
          <div role="row" className="chk-g"><span role="cell">{label}</span></div>
          {k.rows.filter((r) => r.group === g).map((r) => (
            <div role="row" key={r.id} data-testid="known-row" data-id={r.id} data-state={r.state}>
              <span role="cell" className="chk-q">{r.result ? <Link to={r.result.href}>{r.question}</Link> : r.question}</span>
              <span role="cell" data-as="Should be">{r.should}{r.was && <details className="q" data-testid="known-moved"><summary>Until version 15: {r.was}</summary>{r.moved}</details>}</span>
              <span role="cell">{r.is ? <><b className="chk-mark" data-state={r.state}>{MARK[r.state]}</b>{r.state === "same" ? "" : <> {r.is}</>}</>
                : r.failed ? <b className="chk-bad">It could not be calculated: {r.failed}</b> : <span className="q">{r.lacks ?? MARK[r.state]}</span>}</span>
            </div>
          ))}
        </div>
      ))}
    </div>
  );
  return (
    <section aria-labelledby="chk-known" data-testid="check-known">
      <h2 id="chk-known">Questions with a known answer</h2>
      <p>Strata 13 answered these {int(k.rows.length)} questions on {date(k.recorded)}, and a separate program worked each one out again from the raw price files. The few days on which the two differed were found and explained. The dates asked about are fixed, so on the same prices the same numbers must come out.{k.rows.some((r) => r.was) && ` ${int(k.rows.filter((r) => r.was).length)} of the answers moved with a correction of the calculation since; the earlier one stands beside each, with the reason.`}</p>
      <p data-testid="check-known-lead">{knownLead(k)}</p>
      {k.open > 0 && <p className="chk-go"><Start what="known" main={!c.older.open} busy={!!c.running} testid="check-known-run">{k.open === 1 ? "Ask it" : `Ask ${k.open === k.rows.length ? "all" : "these"} ${int(k.open)}`}</Start></p>}
      {(k.differs > 0 || k.withheld > 0) && <p className="q">A number that differs has a cause: stored prices that were corrected since, or a mistake in Strata. Open its result to see the days it counted.</p>}
      {none ? <Fold plain q={`The ${int(k.rows.length)} questions, and what they need`} testid="known-lacking">{list}</Fold> : list}
    </section>
  );
}

/* What can be done with a result, in one row; what is chosen opens right under it, and the choice is in the address. */
import { useMemo } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { askClaudeCode, refId, type Entry, type ResultView } from "@/pages/v12/api";
import { followUpText } from "../plan/edit";
import { AskBox } from "../AskBox";
import { Picker } from "../compare/Picker";
import { Change } from "./Change";
import { FollowPanel } from "../follow/FollowPanel";
import { patch } from "../choice";

type Do = "change" | "ask" | "compare" | "follow";

/** The things a study can measure that have a day by day list: a count and a course over the day have none. */
const LISTED = ["frequency", "statistics", "time_distribution", "rows", "race"];

export function Actions({ v }: { v: ResultView }) {
  const [params, setParams] = useSearchParams();
  const confirmed = v.status === "confirmed", trades = v.kind === "backtest" && confirmed && !v.empty;
  const raw = params.get("do"), follows = confirmed && !v.empty && (v as { asset_class?: string | null }).asset_class !== "future";
  const open: Do | null = raw === "change" || raw === "ask" || (raw === "compare" && trades) || (raw === "follow" && follows) ? raw : null;
  const toggle = (d: Do) => setParams(patch(params, { do: open === d ? null : d }), { replace: true, state: history.state?.usr });
  const but = (d: Do, label: string) => (
    <button className="btn2" aria-expanded={open === d} aria-controls="result-do" onClick={() => toggle(d)} data-testid={`do-${d}`}>{label}</button>
  );
  const file = v.kind === "backtest" ? "trades" : "sessions";
  const future = (v as { asset_class?: string }).asset_class === "future";
  const listed = v.kind === "backtest" || future || LISTED.includes(v.study?.measures?.[0]?.type ?? "");      // a futures study always has its rows
  return (
    <div className="acts">
      <div className="acts-row">
        {but("change", "Change and run again")}
        {but("ask", "Ask about this")}
        {trades && but("compare", "Compare with…")}
        {trades && <Link className="btn2" to={`/account?backtest=${v.id}`} data-testid="do-account">Check against account rules</Link>}
        {follows && but("follow", "Follow it forward")}
        {confirmed && !v.empty && listed && <a className="lnk quiet" href={`/api/lib/results/${v.id}/${file}.csv`} download data-testid="do-csv">{v.kind === "backtest" ? "Trades" : "Days"} as CSV</a>}
        {confirmed && !v.empty && <a className="lnk quiet" href={`/api/lib/results/${v.id}/about.txt`} download data-testid="do-about" title="What was calculated, on which stored prices, and the exact plan">How it was made</a>}
      </div>
      {open && (
        <section className="acts-open" id="result-do" data-testid={`panel-${open}`} aria-label={open === "change" ? "Change and run again" : open === "ask" ? "Ask about this result" : open === "follow" ? "Follow it forward" : "Compare with"}>
          {open === "change" ? <Change v={v} /> : open === "ask" ? <Ask v={v} /> : open === "follow" ? <FollowPanel rid={v.id} /> : <Compare v={v} />}
        </section>
      )}
    </div>
  );
}

function Ask({ v }: { v: ResultView }) {
  const nav = useNavigate();
  const conversation = v.origin?.conversation ?? null;
  return (
    <>
      <AskBox draft={`about.${v.id}`} rows={2} autoFocus testid="ask-about-input" placeholder={v.kind === "backtest" ? "Why did it lose? Which days did that? The same with a 50% stop?" : "Which days did that? The same on QQQ? Is this only drift?"}
        onClaude={async (t, request) => { const r = await askClaudeCode(followUpText(v, t, !!conversation), conversation, request); nav(`/c/${r.conversation}`); }} />
      <p className="note">{conversation ? <>It goes on in <Link to={`/c/${conversation}`}>the conversation this came from</Link>.</> : "It starts a conversation about this result."}{" "}
        {v.status === "confirmed" ? "For another symbol, date, time or cost no assistant is needed: use Change and run again." : "The assistant is told that this result is withheld."}</p>
    </>
  );
}

/** The backtests nearest to this one first: what it was changed from, what was made from it. */
function Compare({ v }: { v: ResultView }) {
  const nav = useNavigate();
  const near = useMemo(() => {
    const n = v.neighbours, xs: [Entry | null | undefined, string][] = [[n?.run_again_from, "this was changed from it"], ...(n?.run_again_as ?? []).map((e): [Entry, string] => [e, "changed from this"])];
    return xs.filter(([e]) => e && e.kind === "backtest" && (e.status === "confirmed" || e.status === "empty")).map(([e, why]) => ({ e: e!, why }));
  }, [v]);
  return (
    <>
      {v.batch?.compare && v.batch.stored > 1 && <p className="note first"><Link className="lnk" to={v.batch.compare} data-testid="compare-batch">Compare all {v.batch.stored} that were run together</Link></p>}
      <Picker own={[v.id]} futures={(v as { asset_class?: string }).asset_class === "future"} near={near} start={near.slice(0, 1).map(({ e }) => refId(e.ref))} label={(n) => (n > 1 ? `Compare the ${n + 1}` : "Compare the two")} go={(ids) => nav(`/compare?ids=${[v.id, ...ids].join(",")}`)} />
    </>
  );
}

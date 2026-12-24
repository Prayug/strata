/* Forward tests (/forward, /forward/:id): ideas that were frozen on one day and are judged only on the days after it. Those made from a saved
   answer are shown here; runs of the older tools keep the page they had. */
import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { Failed } from "@/components/common";
import { api } from "@/lib/api";
import { useQuery } from "@tanstack/react-query";
import { date, int, listed, moneyTrade, moneyWhole, pct, plural, whenShort } from "@/pages/v12/format";
import OlderRuns from "@/pages/validate/Forward";
import { Fold } from "../Fold";
import { look, stopFollowing, useIdea, useIdeas, type FullIdea, type Idea } from "./api";
import { Ahead } from "./Ahead";
import "./follow.css";

const STATE: Record<Idea["state"], string> = { waiting: "Waiting for its first day", counting: "Being counted", passed: "It held up", failed: "It failed" };

export default function ForwardPage() {
  const { id } = useParams(), [params] = useSearchParams(), all = useIdeas();
  if (params.has("older")) return <OlderRuns />;
  if (id && !all.data?.some((i) => i.id === id)) return all.isLoading ? <div className="pg flw" /> : all.isError ? <div className="pg flw"><Failed what="The ideas you follow" error={all.error} again={() => void all.refetch()} /></div> : <OlderRuns />;
  return id ? <One key={id} id={id} /> : <List q={all} />;
}

function List({ q }: { q: ReturnType<typeof useIdeas> }) {
  const older = useQuery({ queryKey: ["forward", "list"], queryFn: () => api.get<{ experiments: { kind: string }[] }>("/api/forward"), retry: false }).data?.experiments.filter((e) => e.kind !== "plan").length ?? 0;
  const ideas = q.data ?? [];
  return (
    <div className="pg flw" data-testid="forward-tests">
      <h1 className="pg-h">Forward tests</h1>
      <p className="pg-sub">An idea is frozen on one day and judged only on the days after it, so nobody can have shaped it to fit them. Nothing is traded.</p>
      {q.isError && !q.data && <Failed what="The ideas you follow" error={q.error} again={() => void q.refetch()} />}
      {q.data && !ideas.length && <p className="flw-none" data-testid="follow-none">No idea is being followed yet. Open an answer in the <Link to="/library">Library</Link> and choose “Follow it forward”.</p>}
      {ideas.length > 0 && (
        <ul className="flw-list">
          {ideas.map((i) => (
            <li key={i.id} data-testid="follow-row" data-id={i.id} data-state={i.state}>
              <Link to={`/forward/${i.id}`}><b>{i.idea}</b><span>{i.lead}</span></Link>
              <span className="flw-n"><Bar n={i.tally.n} of={i.judge.after} />{int(i.tally.n)} of {int(i.judge.after)} {i.judge.of}</span>
              <span className="flw-s" data-state={i.state}>{i.active || i.state === "passed" || i.state === "failed" ? STATE[i.state] : "Stopped"}</span>
            </li>
          ))}
        </ul>
      )}
      <p className="note"><Link to="/forward?older=1" data-testid="forward-older">{older ? `${plural(older, "run")} of the older tools ${older === 1 ? "is" : "are"} followed on a page of their own` : "Freeze a run of the builder or the older notebook"}</Link></p>
    </div>
  );
}

const Bar = ({ n, of }: { n: number; of: number }) => <i className="flw-bar" aria-hidden><i style={{ width: `${Math.min(100, (100 * n) / of)}%` }} /></i>;

function One({ id }: { id: string }) {
  const q = useIdea(id), i = q.data;
  const [busy, setBusy] = useState(false), [error, setError] = useState<string | null>(null), [ask, setAsk] = useState(false);
  if (!i) return <div className="pg flw">{q.isError && <Failed what="This idea" error={q.error} again={() => void q.refetch()} />}</div>;
  const act = async (f: typeof look) => { setBusy(true); setError(null); const r = await f(id); if ("error" in r) setError(r.error); setBusy(false); setAsk(false); };
  const other = [...new Set(i.revisions.map((r) => r.session))].filter((d) => !i.late?.includes(d));   // a day whose prices came later is said beside the verdict
  const done = i.state === "passed" || i.state === "failed", since = i.last ? `since ${date(i.last)}` : "since it was frozen";
  return (
    <div className="pg flw" data-testid="followed" data-id={i.id} data-state={i.state}>
      <p className="flw-back"><Link to="/forward">Forward tests</Link></p>
      <h1 className="pg-h">{i.idea}</h1>
      <p className="pg-sub">{i.title && i.title !== i.idea ? `${i.title}. ` : ""}Frozen {whenShort(i.frozen)} from <Link to={`/r/${i.source}`} data-testid="follow-source">an answer about {past(i)}</Link>.</p>
      <p className="flw-lead" data-testid="follow-lead">{i.lead}</p>
      {i.second && <p className="flw-second">{i.second}</p>}
      {i.aside && <p className="flw-aside" data-testid="follow-left-out">{i.aside}</p>}
      {i.why && <p className="flw-why">{i.why}</p>}
      {i.updated && <p className="flw-why" data-testid="follow-updated">Strata’s calculation was updated while the idea was followed: the days from {date(i.updated)} on are counted by the new version, those before by the one it was frozen with.</p>}
      <Ahead days={i.days} judge={i.judge} against={i.against} />
      <p className="flw-do">
        {i.active && i.ready > 0 && <button className="btn2 main" disabled={busy} onClick={() => void act(look)} data-testid="follow-look">{busy ? "Calculating…" : `Count the ${i.ready === 1 ? "session" : `${int(i.ready)} sessions`} ${since}`}</button>}
        {i.result && <Link className="btn2" to={`/r/${i.result}`} data-testid="follow-result">Open these days as a result</Link>}
        {i.active && !done && (ask
          ? <span className="flw-ask">Stop following it? Its record is kept. <button className="lnk" disabled={busy} onClick={() => void act(stopFollowing)} data-testid="follow-stop-yes">Stop</button> <button className="lnk quiet" onClick={() => setAsk(false)}>Go on</button></span>
          : <button className="lnk quiet" onClick={() => setAsk(true)} data-testid="follow-stop">Stop following it</button>)}
      </p>
      {error && <p role="alert" className="warn">{error}</p>}
      {i.failed && <p className="warn" data-testid="follow-failed">The last days could not be counted: {i.failed}</p>}
      {i.active && i.to_write > i.ready && <p className="note" data-testid="follow-waiting">{lacking(i)} The collector brings them and then counts each day by itself; you can also download them <Link to="/data">under Data</Link> and count them here.</p>}
      <dl className="flw-facts">
        <dt>The rule</dt><dd data-testid="follow-rule">{i.rule}</dd>
        <dt>Before it was frozen</dt><dd>{before(i)}</dd>
        {i.costs && <><dt>Costs, frozen with it</dt><dd>{i.costs}</dd></>}
        <dt>The first day that can count</dt><dd>{date(i.first_session)}{i.last ? `. Counted up to ${date(i.last)}, ${plural(i.sessions, "session")}` : ""}.</dd>
        {!!i.not_taken?.length && <><dt>Entries that were not taken</dt><dd data-testid="follow-not-taken">{i.not_taken.length > 6 ? int(i.not_taken.length) : listed(i.not_taken.map((x) => date(x.date)))}. {i.result ? <Link to={`/r/${i.result}`}>The calculated days say why</Link> : "The plan did not allow them"}.</dd></>}
        <dt>The record</dt><dd data-testid="follow-record">{i.sound ? `${plural(i.entries, "entry", "entries")}, each chained to the one before; none was changed.` : "It was changed after it was written, so nothing more is added to it and its numbers should not be relied on."}</dd>
      </dl>
      {i.days.length > 0 && <Fold plain q={i.judge.of === "trades" ? "Every trade that was counted" : "Every day that was counted"} testid="follow-days"><Days i={i} /></Fold>}
      {other.length > 0 && <Fold plain q={`${i.updated ? "What would come out otherwise now" : "Prices corrected afterwards"}: ${plural(other.length, "day")}`} testid="follow-revisions">
        <p className="note">{i.updated ? "With the calculation as it is now, on the prices stored now," : "On the prices stored now"} {listed(other.slice(0, 12).map(date))}{other.length > 12 ? ` and ${plural(other.length - 12, "more day", "more days")}` : ""} would come out otherwise. What was written down stands: it is what could be known on the day.</p></Fold>}
      <Fold plain q="The exact plan" testid="follow-plan"><pre className="flw-plan">{JSON.stringify(i.plan, null, 2)}</pre><p className="note">Fingerprint {i.hash}; engine {i.engine}.</p></Fold>
    </div>
  );
}

function Days({ i }: { i: FullIdea }) {
  const trades = i.judge.of === "trades", rest = i.days.some((d) => !d.judged), done = i.state === "passed" || i.state === "failed";
  return (
    <div className="flw-days"><table>
      <thead><tr><th>#</th><th>{trades ? "Closed" : "Day"}</th>{trades ? <><th>Entered</th><th className="r">After costs</th></> : <><th>The idea</th>{i.against && <th>{i.against}</th>}</>}{rest && <th />}</tr></thead>
      <tbody>{i.days.map((d, k) => (
        <tr key={k} data-testid="follow-day" data-rest={!d.judged || undefined}>
          <td>{int(k + 1)}</td><td>{!trades && i.result ? <Link to={`/r/${i.result}?day=${d.date}`}>{date(d.date)}</Link> : date(d.date)}</td>
          {trades ? <><td>{date(d.entered)}</td><td className={`r ${(d.pnl ?? 0) > 0 ? "up" : (d.pnl ?? 0) < 0 ? "down" : ""}`}>{(d.pnl ?? 0) > 0 ? "+" : ""}{moneyTrade(d.pnl)}</td></>
            : <><td className={d.right ? "up" : "down"}>{d.right ? "right" : "wrong"}</td>{i.against && <td>{d.against == null ? "" : d.against ? "right" : "wrong"}</td>}</>}
          {rest && <td>{d.judged ? "" : done ? "after it was judged" : "counts once those before it are decided"}</td>}
        </tr>
      ))}</tbody>
    </table></div>
  );
}

function lacking(i: FullIdea): string {
  const n = i.to_write - i.ready, one = n === 1, held = i.held_back;
  if (held && !i.ready) return `${date(held.date)} ${one ? "is" : "and the days after it are"} not counted yet: ${held.why}.${held.soon ? "" : " If that stays so, it is left out by name once five later sessions are stored here."}`;
  return i.ready ? `The prices of ${plural(n, "later session")} are not stored here yet.`
    : `${plural(n, "session")} since ${i.last ? date(i.last) : "it was frozen"} ${one ? "is" : "are"} not counted: ${one ? "its" : "their"} prices are not stored here yet.`;
}
const past = (i: Idea) => (i.past.first && i.past.last ? `${date(i.past.first)} to ${date(i.past.last)}` : "earlier days");
function before(i: Idea): string {
  const p = i.past;
  if (p.of === "trades") return `${plural(p.n, "trade")} ${(p.net ?? 0) < 0 ? "lost" : "made"} ${moneyWhole(Math.abs(p.net ?? 0))} after costs, ${moneyTrade(Math.abs(p.average ?? 0))} each on average.`;
  const b = p.against;
  return `Right on ${int(p.k ?? 0)} of ${plural(p.n, "day")} (${pct(p.percent)})${b ? `; “${b.label}” on ${int(b.k)} (${pct(b.percent)})` : p.others ? `; on the other days it happened ${pct(p.others.percent)} of the time` : ""}.`;
}

/* The panel of a result that freezes it: from the next trading day on it is judged on days nobody has seen. What it is judged on is chosen
   here, before there is anything to choose by. */
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Failed } from "@/components/common";
import { date } from "@/pages/v12/format";
import { FieldBox } from "../Fields";
import { chanceWords, freeze, useOffer, type Offer } from "./api";
import "./follow.css";

export function FollowPanel({ rid }: { rid: string }) {
  const nav = useNavigate();
  const [idea, setIdea] = useState<string | null>(null), [after, setAfter] = useState(""), [than, setThan] = useState(""), [above, setAbove] = useState("");
  const [busy, setBusy] = useState(false), [error, setError] = useState<string | null>(null);
  const num = (s: string) => s.replace(/[,$%\s]/g, "");
  const asked = { after: num(after), than, above: than === "other" ? "" : num(above) }, now = JSON.stringify(asked);
  const [rested, setRested] = useState(now);   // what is asked about: the fields once the typing has paused
  useEffect(() => { const t = setTimeout(() => setRested(now), 200); return () => clearTimeout(t); }, [now]);
  const q = useOffer(rid, JSON.parse(rested)), last = useRef<Offer | null>(null);
  if (q.data) last.current = q.data;
  const o = last.current;   // a number that is refused is said below the fields; the fields stay
  if (!o) return q.isError ? <Failed what="What this answer can be judged on" error={q.error} again={() => void q.refetch()} /> : <p className="note">Looking at the answer…</p>;
  if (!o.can) return <p className="note" data-testid="follow-cannot">{o.why}</p>;
  if (o.held) return <p className="note" data-testid="follow-held">This answer is being followed already. <Link to={`/forward/${o.held}`}>See where it stands</Link></p>;
  const j = o.judge, trades = j.of === "trades", other = o.past.against, settled = rested === now && !!q.data && !q.isPlaceholderData;
  const go = async () => {
    setBusy(true); setError(null);
    const r = await freeze({ result: rid, idea: idea ?? o.idea, after: j.after, than: j.than, ...(j.above != null ? { above: j.above } : {}) });
    if ("ok" in r) nav(`/forward/${r.ok.id}`); else { setError(r.error); setBusy(false); }
  };
  return (
    <div className="flw-new" data-testid="follow-new">
      <p>Strata freezes this idea today and judges it only on trading days from {date(o.first)} on. They have not happened yet, so the rule cannot have been chosen to fit them. Nothing is traded.</p>
      <div className="flds">
        <FieldBox label="The idea, in your words" type="text" value={idea ?? o.idea} onChange={setIdea} testid="follow-idea" />
        <FieldBox label="Judge it after" type="int" value={after || String(o.judge.after)} onChange={setAfter} after={j.of} testid="follow-after" />
        {other && <FieldBox label="It has to beat" type="choice" value={than || o.usual.than} onChange={setThan} choices={[["other", `“${other.label}” on the same days`], ["level", "a share of days"]]} testid="follow-than" />}
        {j.than === "level" && <FieldBox label={trades ? "Average a trade, after costs, above" : "Right on more than"} type={trades ? "dollars" : "percent"} before={trades ? "$" : undefined} after={trades ? undefined : "%"}
          value={above || String(j.above ?? o.usual.above)} onChange={setAbove} testid="follow-above" />}
      </div>
      <p className="flw-rule" data-testid="follow-new-rule">{q.isError ? (q.error as Error).message : o.rule}</p>
      {!q.isError && <p data-testid="follow-chance">{chanceWords(o)}{o.weeks ? ` That many come together in about ${o.weeks} weeks.` : ""}{o.costs ? ` Its costs are frozen with it: ${o.costs}.` : ""}</p>}
      <p className="flw-do"><button className="btn2 main" disabled={busy || !settled} onClick={() => void go()} data-testid="follow-go">{busy ? "Freezing…" : "Freeze it today"}</button>
        {error && <span role="alert" className="warn">{error}</span>}</p>
    </div>
  );
}

/* One round: the session up to its moment, a decision that cannot be taken back, then the rest of the day bar by bar.
     /practice/<set>            the round that waits for a decision; once none does, the set's review
     /practice/<set>/<n>        a decided round, whole
     /practice/<set>/<n>?at=12  a decided round of which 12 bars have been shown so far (so that a restart goes on there) */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Failed } from "@/components/common";
import { ApiError } from "@/lib/api";
import { date as longDate, money, moneySigned } from "@/pages/v12/format";
import { useRound, usePracticeActions, useSet, type Choice, type Decided, type Deciding, type PracticeSet, type Side } from "./api";
import { EndSet } from "./EndSet";
import { after, clockAt, endOf, keyOf, openWorth, outcomeAt, plannedLines, SPEEDS, upTo, type Key } from "./play";
import { ReviewPage } from "./Review";
import { SessionChart, type Line, type Mark } from "./SessionChart";
import "./practice.css";

const DO: Record<Choice, string> = { long: "Go long", short: "Go short", skip: "Skip this day" };
const points = (x: number) => x.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const signed = (x: number) => `${x > 0 ? "+" : x < 0 ? "-" : ""}${Math.abs(x).toLocaleString("en-US", { maximumFractionDigits: 2 })}`;

export default function PracticeSetPage() {
  const { id = "", n } = useParams();
  const set = useSet(id);
  const which = n ? Number(n) : set.data?.current ?? null;
  if (set.isError) return <div className="pg"><Failed what="This practice set could not be opened." error={set.error} again={() => set.refetch()} /><p><Link to="/practice">All practice sets</Link></p></div>;
  if (!set.data) return <div className="pg"><p className="find-none" role="status">Opening the set…</p></div>;
  if (which === null) return <ReviewPage key={id} set={set.data} />;
  return <RoundView key={`${id}-${which}`} set={set.data} n={which} />;
}

function RoundView({ set, n }: { set: PracticeSet; n: number }) {
  const q = useRound(set.id, n), nav = useNavigate();
  const refused = q.error instanceof ApiError && q.error.status === 409, kind = refused ? ((q.error as ApiError).detail as { kind?: string } | undefined)?.kind : undefined;
  const here = useRef(false);     // decided on this very page: its day starts at the first bar, whatever the address says at that instant
  const r = q.data;
  return (
    <div className="prac" data-testid="practice-round" data-round={n} data-state={r?.state}>
      <header>
        <p><Link to="/practice">Practice</Link> <b>{set.symbol}, {set.session_name} {set.settings.at}</b></p>
        <Steps set={set} n={n} />
      </header>
      {q.isError ? (
        <div className="prac-fail">
          {/* a refusal says itself what is the matter: not reached yet, ended early, or its prices are gone */}
          <Failed what={refused ? "" : "This round could not be read."} error={q.error} again={() => q.refetch()} />
          {kind === "no_data" && <p><EndSet id={set.id} decided={set.rounds.length} count={set.count} onEnd={() => nav(`/practice/${set.id}`)} /></p>}
          {(kind === "stopped" || kind === "not_yet") && <p><Link to={`/practice/${set.id}`}>{kind === "stopped" ? "See how the set went" : "Go to the day that waits for you"}</Link></p>}
        </div>
      )
        : !r ? <p className="find-none" role="status">Reading the session…</p>
        : r.state === "deciding" ? <Decide set={set} r={r} onSend={() => { here.current = true; }} /> : <Watch set={set} r={r} fresh={here.current} />}
    </div>
  );
}

/** The set as a row of small numbers: the decided ones can be opened again. */
function Steps({ set, n }: { set: PracticeSet; n: number }) {
  const done = new Map(set.rounds.map((x) => [x.n, x]));
  return (
    <ol className="prac-steps" aria-label={`Day ${n} of ${set.count}`}>
      {Array.from({ length: set.count }, (_, i) => i + 1).map((k) => (
        <li key={k} aria-current={k === n ? "step" : undefined}>
          {done.has(k) && k !== n ? <Link to={`/practice/${set.id}/${k}`} title={`Day ${k}, decided`}>{k}</Link> : k === set.current && k !== n ? <Link to={`/practice/${set.id}`} title="The day that waits for your decision">{k}</Link> : <span>{k}</span>}
        </li>
      ))}
    </ol>
  );
}

function useKeys(on: (k: Key) => void) {
  const now = useRef(on);
  now.current = on;
  useEffect(() => {
    const h = (e: KeyboardEvent) => { const k = keyOf(e); if (k) { e.preventDefault(); now.current(k); } };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);
}

/* ------------------------------------------------------------------------------------------------ before the decision */
function Decide({ set, r, onSend }: { set: PracticeSet; r: Deciding; onSend: () => void }) {
  const nav = useNavigate(), { decide } = usePracticeActions(set.id);
  const draft = `strata.practice.${set.id}.${r.n}`;
  const [choice, setChoice] = useState<Choice | null>(null);
  const [thesis, setThesis] = useState(() => localStorage.getItem(draft) ?? "");
  const [sure, setSure] = useState<number | null>(null);
  const request = useRef(crypto.randomUUID());
  const commit = () => {
    if (!choice || decide.isPending || decide.isSuccess) return;
    onSend();
    // a promise and not a callback: this part of the page is gone as soon as the answer is there
    decide.mutateAsync({ n: r.n, choice, thesis: thesis.trim(), confidence: sure, request_id: request.current })
      .then(() => { localStorage.removeItem(draft); nav(`/practice/${set.id}/${r.n}?at=0`, { replace: true }); }, () => { /* said under the buttons */ });
  };
  useKeys((k) => { if (k === "long" || k === "short" || k === "skip") setChoice(k); else if (k === "commit") commit(); });
  const far = Math.max(r.stop_points, r.target_points);
  const lines: Line[] = [...plannedLines(choice, r.price, r.stop_points, r.target_points), { price: r.price, label: "", tone: "quiet" }];
  const err = decide.error as ApiError | null;
  return (
    <>
      <SessionChart bars={r.bars} at={r.at} lines={lines} marks={[]} keep={[r.price - far, r.price + far]} veil="Hidden until you decide" label={`${r.name}, one bar a minute, up to ${r.at} ${r.zone_name}. What came after is hidden.`} />
      <div className="prac-bar" data-testid="practice-decide">
        <div className="prac-pick" role="radiogroup" aria-label="Your decision">
          {(["long", "short", "skip"] as Choice[]).map((c) => (
            <button key={c} role="radio" aria-checked={choice === c} data-choice={c} onClick={() => setChoice(c)} data-testid={`pick-${c}`}>{c === "long" ? "Long" : c === "short" ? "Short" : "Skip"}<kbd>{c === "long" ? "L" : c === "short" ? "S" : "X"}</kbd></button>
          ))}
        </div>
        <label className="prac-why"><span>Why? You can leave this out</span>
          <input value={thesis} maxLength={2000} onChange={(e) => { setThesis(e.target.value); localStorage.setItem(draft, e.target.value); }} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); (e.target as HTMLElement).blur(); } }} data-testid="practice-thesis" /></label>
        <div className="prac-sure" role="radiogroup" aria-label="How sure are you, from 1 to 5">
          <span>How sure?</span>
          {[1, 2, 3, 4, 5].map((v) => <button key={v} role="radio" aria-checked={sure === v} aria-label={`${v} of 5`} onClick={() => setSure(sure === v ? null : v)} data-testid={`sure-${v}`}>{v}</button>)}
        </div>
        <button className="btn2 main" disabled={!choice || decide.isPending} onClick={commit} data-testid="practice-commit">{decide.isPending ? "Saving your decision…" : choice ? DO[choice] : "Choose first"}</button>
      </div>
      <p className="prac-say" role={err ? "alert" : undefined} data-warn={err ? "" : undefined} data-testid="practice-say">
        {err ? err.message : choice === "skip" ? "Nothing is traded and the day counts as $0. You can still watch what it did." : r.money.words}
        {!err && <span> Flat by {r.flat_at}, {r.zone_name}. A decision cannot be taken back.</span>}
      </p>
    </>
  );
}

/* ------------------------------------------------------------------------------------------------ after it */
function Watch({ set, r, fresh }: { set: PracticeSet; r: Decided; fresh: boolean }) {
  const nav = useNavigate(), [params, setParams] = useSearchParams();
  const all = after(r.bars), end = outcomeAt(r), over = endOf(r.bars, r.trade);
  const given = params.get("at"), start = fresh ? 0 : given === null ? all : Math.max(0, Math.min(all, Math.round(Number(given)) || 0));
  const [step, setStep] = useState(start);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const at = useRef(step);
  at.current = step;
  const told = step >= end;
  // the address says how far the day was shown; written when it rests, for a browser takes only so many changes a minute
  const write = useCallback((k: number) => setParams(k >= all ? {} : { at: String(k) }, { replace: true, preventScrollReset: true }), [all, setParams]);
  useEffect(() => { if (playing) return; const t = setTimeout(() => { if ((params.get("at") ?? String(all)) !== String(step)) write(step); }, 250); return () => clearTimeout(t); }, [playing, step]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!playing) return;
    const t = setInterval(() => {
      const k = at.current + 1;
      setStep(Math.min(k, all));
      if (k >= all || k === end) setPlaying(false);          // it stops by itself where the trade is over, and at the last bar
    }, 1000 / SPEEDS[speed][0]);
    return () => clearInterval(t);
  }, [playing, speed, all, end]);
  const play = () => { if (!playing && at.current >= all) setStep(0); setPlaying(!playing); };
  const one = () => { setPlaying(false); setStep((s) => Math.min(all, s + 1)); };
  const jump = () => { setPlaying(false); setStep(told ? all : end); };
  const next = () => { if (told) nav(`/practice/${set.id}`); };
  useKeys((k) => {
    if (k === "play") play();
    else if (k === "one") one();
    else if (k === "jump") jump();
    else if ((k === "next" || k === "commit") && told) next();
  });

  const bars = useMemo(() => upTo(r.bars, step), [r.bars, step]);
  const t = r.trade, last = bars[bars.length - 1];
  const lines: Line[] = t && step > 0 ? [{ price: t.target, label: "Target", tone: "gain" }, { price: t.stop, label: "Stop", tone: "loss" }, { price: t.entry.price, label: "In", tone: "quiet" }]
    : t && r.price !== null ? [...plannedLines(t.side, r.price, r.stop_points, r.target_points)] : [];
  const marks: Mark[] = [];
  if (t && step > 0) marks.push({ minute: t.entry.minute, price: t.entry.price, label: "", tone: "in" });
  if (t && over !== null && step >= over) marks.push({ minute: t.decisive.minute, price: t.exit.price, label: "", tone: t.net > 0 ? "gain" : "loss" });
  const far = Math.max(r.stop_points, r.target_points), mid = t?.entry.price ?? r.price ?? last?.[4] ?? 0;
  const worth = t && step > 0 && !told && last ? openWorth(t, last[4], r.point_value, r.contracts) : null;
  const finished = set.current === null;
  return (
    <>
      <SessionChart bars={bars} at={r.at} lines={lines} marks={marks} keep={t || step === 0 ? [mid - far, mid + far] : []} veil={step < all ? (step === 0 ? "Press play" : "") : null}
        label={`${r.name}, one bar a minute, from before ${r.at} to ${clockAt(r.at, (last?.[0] ?? 0) + 1)} ${r.zone_name}.`} />
      <div className="prac-bar" data-testid="practice-watch">
        <div className="prac-play" role="group" aria-label="Show the day">
          <button className="btn2" onClick={play} data-testid="practice-play">{playing ? "Pause" : step >= all ? "Watch it again" : "Play"}<kbd>space</kbd></button>
          {step < all && <button className="btn2" onClick={one} data-testid="practice-one">One bar<kbd>→</kbd></button>}
          {step < all && <button className="btn2" onClick={jump} data-testid="practice-jump">{told ? "Rest of the day" : "Outcome"}<kbd>J</kbd></button>}
          <span className="prac-speed" role="radiogroup" aria-label="Speed">{SPEEDS.map(([, words], i) => <button key={words} role="radio" aria-checked={speed === i} onClick={() => setSpeed(i)}>{words}</button>)}</span>
        </div>
        <p className="prac-now" aria-live="off" data-testid="practice-now">
          {!told && (t ? step === 0 ? `You are ${t.side}. The fill is the next bar’s open.` : <>{t.side === "long" ? "Long" : "Short"} from {points(t.entry.price)}: <b data-tone={worth!.dollars > 0 ? "up" : worth!.dollars < 0 ? "down" : undefined}>{signed(worth!.points)} points, {moneySigned(worth!.dollars)}</b> before costs</> : "You skipped this day.")}
        </p>
        {told && <button className="btn2 main" onClick={next} data-testid="practice-next">{finished ? "See how the set went" : "Next day"}<kbd>N</kbd></button>}
      </div>
      {told ? <Outcome set={set} r={r} /> : <p className="prac-say" data-testid="practice-say">{t ? "The date and the result are told when the trade is over." : `The date, and what long and short would have made, are told at ${set.settings.flat_at}.`}</p>}
    </>
  );
}

/** made $310.00, lost $42.50, come out even */
const did = (x: number) => (x === 0 ? "come out even" : `${x > 0 ? "made" : "lost"} ${money(Math.abs(x))}`);
const how = (s: Side) => `${s.exit.reason === "target" ? "The target was reached" : s.exit.reason === "stop" ? "The stop was hit" : s.exit.reason === "bars_end" ? "The stored prices ended" : "You were out at the flat time"} at ${s.exit.clock}`;

function Outcome({ set, r }: { set: PracticeSet; r: Decided }) {
  const t = r.trade, other = t ? (t.side === "long" ? r.short : r.long) : null, mean = r.long && r.short ? (r.long.net + r.short.net) / 2 : null;
  return (
    <section className="prac-end" data-testid="practice-outcome" data-status={r.status}>
      {t ? <p className="lead" data-tone={t.net > 0 ? "up" : t.net < 0 ? "down" : undefined}>{moneySigned(t.net)}</p> : <p className="lead">{r.status === "no_result" ? "No result" : "Skipped, $0"}</p>}
      <div>
        <p data-testid="practice-told">
          {t && <>{how(t)}, {signed(t.points)} points. </>}
          {!t && r.status !== "no_result" && r.long && r.short && <>Long would have {did(r.long.net)}, short would have {did(r.short.net)}. </>}
          {t && other && <>{other.side === "long" ? "Long" : "Short"} would have {did(other.net)}. </>}
          {mean !== null && <>A coin flip averages {moneySigned(mean)} on this day.</>}
        </p>
        {r.words && <p className="warn">{r.words}</p>}
        {r.prices_changed && <p className="warn">{r.prices_changed}</p>}
        <p className="note"><b data-testid="practice-date">{r.weekday}, {longDate(r.date)}</b>{r.contract ? `, ${r.contract}` : ""}. {r.repeat_words}{t ? ` ${points(t.entry.price)} to ${points(t.exit.price)}: ${moneySigned(t.gross)} before costs, $${t.commission.toFixed(2)} commission, $${t.slippage.toFixed(2)} slippage.` : ""}</p>
        {r.decision.thesis && <p className="note">You wrote: “{r.decision.thesis}”{r.decision.confidence ? ` Sure: ${r.decision.confidence} of 5.` : ""}</p>}
        {!r.decision.thesis && r.decision.confidence ? <p className="note">Sure: {r.decision.confidence} of 5.</p> : null}
        <Note set={set} r={r} />
      </div>
    </section>
  );
}

function Note({ set, r }: { set: PracticeSet; r: Decided }) {
  const { note } = usePracticeActions(set.id);
  const [open, setOpen] = useState(false), [text, setText] = useState(r.note?.note ?? "");
  if (!open) return <p className="note">{r.note && <>Your note: “{r.note.note}” </>}<button className="lnk quiet" onClick={() => setOpen(true)} data-testid="practice-note">{r.note ? "Change the note" : "Add a note"}</button></p>;
  return (
    <form className="prac-note" onSubmit={(e) => { e.preventDefault(); note.mutate({ n: r.n, note: text.trim() }, { onSuccess: () => setOpen(false) }); }}>
      <textarea autoFocus rows={2} maxLength={4000} value={text} onChange={(e) => setText(e.target.value)} aria-label="Your note" data-testid="practice-note-text" />
      <button className="btn2" disabled={note.isPending || !text.trim()} data-testid="practice-note-save">Save the note</button>
      {note.isError && <span className="note warn" role="alert">{(note.error as Error).message}</span>}
    </form>
  );
}

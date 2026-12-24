/* One question and its answer: what was asked, the answer as text, what it calculated, and in one quiet line what the check of its
   figures found, what it rests on and who wrote it. While it is written: what is being done now, for how long, and Stop. */
import { useState } from "react";
import { useAskStatus } from "@/pages/v12/api";
import { duration, plural, whenShort } from "@/pages/v12/format";
import Markdown from "@/pages/v12/Markdown";
import { SignInClaude } from "@/pages/v12/SignIn";
import { useWho } from "../who";
import { elapsed, useNow } from "../work";
import type { ShownStep, ShownTurn } from "./live";
import { Named, Results } from "./Results";
import { checkWords, conclusionOf, modelName, stepSaid, stepState, usageLine } from "./words";

const ID = /\b[0-9a-f]{12}\b/;
/** A question asked from a result's page is sent with that result's id before it. */
const ABOUT = /^About result ([0-9a-f]{12})(?: \("[\s\S]*?"\))?(?: \(withheld:[^)]*\))?: ([\s\S]+)$/;
/** The results a question names. */
export const namedIn = (question: string): string[] => question.match(new RegExp(ID, "g")) ?? [];

/** Words of the engine that name a result by its id, with its name in the place of the id. */
function WithNames({ text }: { text: string }) {
  const m = ID.exec(text);
  return m ? <>{text.slice(0, m.index)}<Named id={m[0]} /><WithNames text={text.slice(m.index + m[0].length)} /></> : <>{text}</>;
}

function Asked({ turn }: { turn: ShownTurn }) {
  const about = ABOUT.exec(turn.question), text = about ? about[2] : turn.question;
  const [all, setAll] = useState(text.length <= 700);
  return (
    <header className="turn-ask">
      <p className="turn-top"><span>You asked{about && <> about <Named id={about[1]} /></>}</span><time dateTime={turn.started}>{whenShort(turn.started)}</time></p>
      <h2 className="turn-q" data-cut={!all || undefined} data-testid="turn-question">{text}</h2>
      {!all && <button className="lnk quiet" onClick={() => setAll(true)}>Show the whole question</button>}
    </header>
  );
}

/** The answer. Its first sentence stands as the conclusion when it is a short one; an answer that is still being written is plain text. */
function Text({ turn, results }: { turn: ShownTurn; results: string[] }) {
  const c = turn.status === "done" ? conclusionOf(turn.text) : null;
  return (
    <div className="turn-a" data-testid="turn-answer">
      {c && <div className="turn-lead" data-testid="turn-lead"><Markdown text={c.lead} results={results} /></div>}
      {(!c || c.rest) && <Markdown text={c ? c.rest : turn.text} results={results} />}
    </div>
  );
}

function Steps({ steps }: { steps: ShownStep[] }) {
  return (
    <ol className="turn-steps">
      {steps.map((s) => (
        <li key={s.id} data-testid="turn-step" data-status={s.status}>
          <span><WithNames text={s.label || s.tool} /></span> <span className="st" data-testid="turn-step-state">{stepState(s)}</span>
        </li>
      ))}
    </ol>
  );
}

/** What is being done now, for how long, and the way to stop it. Every step is one click away. */
function Now({ turn, stopping, onStop }: { turn: ShownTurn; stopping: boolean; onStop: () => void }) {
  const now = useNow(true), t0 = Date.parse(turn.started) / 1000;
  const step = turn.steps.find((s) => s.status === "running"), far = step ? stepSaid(step) : null;
  const usage = usageLine(turn.usage);
  return (
    <div className="turn-now" data-testid="turn-progress">
      <p className="turn-doing">
        <i className="beat" aria-hidden />
        <span role="status" data-testid="turn-now"><WithNames text={turn.now ?? ""} />{far && <span className="q">, {far}</span>}</span>
        {Number.isFinite(t0) && <span className="turn-clock" data-testid="turn-elapsed">{elapsed(now - t0)}</span>}
        <button className="btn2" onClick={onStop} disabled={stopping} data-testid="turn-stop">{stopping ? "Stopping…" : "Stop"}</button>
      </p>
      {turn.steps.length > 0 && (
        <details className="more" data-testid="turn-how">
          <summary>{plural(turn.steps.length, "step")} so far<span data-testid="turn-results-count">, {turn.results.length ? plural(turn.results.length, "result") : "no result yet"}</span></summary>
          <Steps steps={turn.steps} />
        </details>
      )}
      {usage && <p className="note" data-testid="turn-usage">{usage}</p>}
    </div>
  );
}

/** Why there is no complete answer, and what can be done about it. */
function Ended({ turn, askAgain, busy, last, later }: { turn: ShownTurn; askAgain: () => void; busy: boolean; last: boolean; later: boolean }) {
  const e = turn.error, stopped = turn.status === "stopped";
  const status = useAskStatus().data, { who } = useWho();
  if (!stopped && !e) return null;
  // the line under the box says how to sign in and offers it. Not when the program takes itself for signed in and its login was refused: then it stands here
  const signIn = e?.kind === "not_signed_in", here = signIn && last && !(who.state === "blocked" && who.signIn);
  return (
    <div className={stopped ? "turn-end" : "turn-end bad"} role={stopped ? undefined : "alert"}>
      <p data-testid={stopped ? "turn-stopped" : "turn-error"}><span>{e?.message || (stopped ? "This answer was stopped before it was finished." : "The answer could not be finished.")}</span>{e?.what_to_do && (here || !signIn) ? ` ${e.what_to_do}` : ""}</p>
      {here && <div className="v12"><SignInClaude status={status} /></div>}
      {later ? <p className="q">You asked it again below.</p> : <button className="btn2" onClick={askAgain} disabled={busy} data-testid="turn-retry">Ask it again</button>}
    </div>
  );
}

/** What stands under an answer: what the check of its figures found, what it rests on, and how it was made. */
function Foot({ turn, last }: { turn: ShownTurn; last: boolean }) {
  const c = checkWords(turn.figures_check, turn.figures_rule), rests = turn.rests_on ?? [], where = turn.figures_check?.in ?? [];
  const usage = last && turn.error?.kind !== "usage_limit" ? usageLine(turn.usage, turn.started) : null;
  const took = turn.status === "done" && typeof turn.seconds === "number" ? `Answered in ${turn.seconds < 1 ? "under a second" : duration(turn.seconds)} by Claude Code${turn.model ? ` (${modelName(turn.model)})` : ""}.` : null;
  const n = turn.steps.length;
  return (
    <footer className="turn-foot" data-testid="turn-foot">
      {c.warn.map((w) => <p key={w.id} className="note warn" data-testid={w.id === "withheld" ? "figures-check-withheld" : w.id === "missing" ? "figures-check" : `figures-check-${w.id}`}>{w.text}</p>)}
      {(c.ok || c.open || rests.length > 0) && (
        <p className="note">
          {c.ok && <span data-testid={c.warn.some((w) => w.id === "missing") ? "figures-check-others" : "figures-check"}>{c.ok} </span>}
          {c.open && <span data-testid="figures-not-checked">{c.open} </span>}
          {rests.length > 0 && <span data-testid="turn-rests-on">This answer rests on {rests.map((id, i) => <span key={id}>{i > 0 && (i === rests.length - 1 ? " and " : ", ")}<Named id={id} /></span>)}, calculated earlier.</span>}
        </p>
      )}
      {n > 0 || where.length > 0 ? (
        <details className="more" data-testid="turn-how">
          <summary>{took} {turn.status === "done" ? "How it was worked out" : "What had been done"}{n > 0 ? `: ${plural(n, "step")}` : ""}</summary>
          {n > 0 && <Steps steps={turn.steps} />}
          {where.length > 0 && (
            <div data-testid="figures-where">
              <p>Where its figures stand:</p>
              <ul>{where.map((w) => <li key={w.id}><Named id={w.id} />: {w.figures.join(", ")}</li>)}</ul>
              <p>The check looks for each figure in the results, with its sign and its unit, and sees when it is said of the opposite: of what lost instead of what won. Whether the rest of the sentence is right, it cannot tell.</p>
            </div>
          )}
        </details>
      ) : took && <p className="more">{took}</p>}
      {usage && <p className="note" data-testid="turn-usage">{usage}</p>}
    </footer>
  );
}

export function TurnView({ turn, last, results, earlier, later, busy, stopping, onStop, onAgain }: {
  turn: ShownTurn; last: boolean;
  /** the results of the whole conversation: an answer that names one links to it */
  results: string[];
  /** those before this question */
  earlier: string[];
  /** the same question stands again further down */
  later: boolean;
  busy: boolean; stopping: boolean; onStop: () => void; onAgain: () => void;
}) {
  const running = turn.status === "running", written = !!turn.text.trim();
  // an answer written without the tools states figures that nothing holds: it is not kept as an answer, and can still be looked at
  const refused = turn.error?.kind === "tools_unavailable";
  return (
    <article className="turn" data-testid="turn" data-status={turn.status} data-n={turn.n}>
      <Asked turn={turn} />
      {!running && <Ended turn={turn} askAgain={onAgain} busy={busy} last={last} later={later} />}
      {written && (refused
        ? <details className="more" data-testid="turn-refused"><summary>Not kept: written before the tools were ready</summary><Text turn={turn} results={results} /></details>
        : <Text turn={turn} results={results} />)}
      {!written && turn.status === "done" && <p className="note">The answer has no text.</p>}
      {running && <Now turn={turn} stopping={stopping} onStop={onStop} />}
      <Results turn={turn} earlier={earlier} running={running} />
      {!running && <Foot turn={turn} last={last} />}
    </article>
  );
}

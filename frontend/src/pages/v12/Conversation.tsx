/* A conversation answered by Claude Code (route /c/:sid). Data: GET /api/ask/{sid} (useConversation, polled every 3 s
   while a turn runs, as a fallback) and the event stream GET /api/ask/{sid}/stream (CONTRACT G, QA1 section 6), which
   replays the running turn from its "start" and then sends live events; so a page opened or reloaded in the middle of a
   turn picks it up again. The stream is opened only while a turn runs; when it ends without "done" (the server stopped,
   or the turn ended meanwhile) the page reads the conversation again and opens the stream again only if a turn still runs.

   A turn, answer first: the question; the answer (Markdown, as it streams; when "done" arrives the turn's own text
   replaces what was streamed); while it runs, a quiet block of its steps in plain words ("3 of 15 backtests finished"),
   the time elapsed, the plan's usage in one line and "Stop"; the results of the turn as ResultCards, one per result id
   (a "result" event may come early and twice), compact while it runs; when the turn made two or more checked backtests,
   one line linking to the comparison. Once finished, the steps fold into one line that can be opened. A stopped or failed
   turn says what happened and what to do. At the bottom, the box for a follow-up question: the conversation continues
   and ids of earlier results stay linked in later answers. The page follows new text only while the reader is at the
   bottom. */
import { useQueries } from "@tanstack/react-query";
import { ArrowUp, Loader2 } from "lucide-react";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, queryClient } from "@/lib/api";
import {
  askClaudeCode, stopConversation, subscribeConversation, useAskStatus, useConversation, useOffer,
  type Card, type Conversation as Conv, type ConversationEvent, type ResultView, type Step, type Turn, type Usage,
} from "./api";
import { duration, int, moneySigned, moneyTrade, pct, plural, when } from "./format";
import Markdown from "./Markdown";
import ResultCard from "./ResultCard";
import { SignInClaude } from "./SignIn";
import { Loading, Page, Problem } from "./ui";

/** A question longer than this many characters is set in the smaller size. */
const LONG_QUESTION = 180;
/** A finished turn with more results than this shows them as one table. */
const MANY_RESULTS = 4;

/* ------------------------------------------------------------------------------------------------ the live turn */
type Progress = { done: number; total: number; label: string | null };
interface Live {
  n: number | null;            // the turn the events belong to (null until a "start" event names it)
  sawStart: boolean;           // the stream began this turn from its start, so `text` is the whole answer so far
  text: string;
  steps: Step[];
  progress: Record<string, Progress>;   // step id -> the last "progress" event of that step
  results: string[];
  error: Turn["error"];
  usage: Usage | null;
  model: string | null;
  seen: string;                // when this page first heard of the turn (ISO), the start of the clock for a turn not stored yet
}
const emptyLive = (n: number | null, sawStart: boolean, model: string | null = null): Live =>
  ({ n, sawStart, text: "", steps: [], progress: {}, results: [], error: null, usage: null, model, seen: new Date().toISOString() });

type ShownStep = Step & { progressLabel?: string | null };
type ShownTurn = Omit<Turn, "steps"> & { steps: ShownStep[] };

function upsertStep<S extends Step>(steps: S[], s: S): S[] {
  const i = steps.findIndex((x) => x.id === s.id);
  if (i < 0) return [...steps, s];
  const next = steps.slice();
  next[i] = { ...steps[i], ...s };
  return next;
}
const blankTurn = (n: number, question: string, started: string, model: string | null = null): ShownTurn =>
  ({ n, question, status: "running", text: "", steps: [], results: [], error: null, figures_check: null, seconds: null, started, model,
    usage: null });
const union = (a: string[], b: string[]) => {
  const out = a.slice();
  for (const x of b) if (!out.includes(x)) out.push(x);
  return out;
};
const dedupe = (a: string[] | undefined) => union([], a ?? []);

/** A turn of the conversation with what the stream has said about it laid over it. */
function mergeTurn(base: Turn | undefined, live: Live, n: number, question: string, started: string): ShownTurn {
  const b: Turn = base ?? blankTurn(n, question, started, live.model);
  let steps: ShownStep[] = b.steps ?? [];
  for (const s of live.steps) steps = upsertStep(steps, s);
  steps = steps.map((s) => {
    const p = live.progress[s.id];
    return p ? { ...s, done: p.done, total: p.total, progressLabel: p.label } : s;
  });
  const bt = b.text ?? "";
  // both are the answer so far; the longer one is the more recent (a reload may have read the turn before the replay caught up)
  const text = live.text.length >= bt.length || (!bt && live.sawStart) ? live.text : bt;
  const status: Turn["status"] = live.error ? (live.error.kind === "stopped" ? "stopped" : "failed") : "running";
  return {
    ...b, status, text, steps, results: union(dedupe(b.results), live.results), error: live.error ?? b.error,
    model: b.model ?? live.model, usage: live.usage ?? b.usage ?? null,
  };
}

/* ------------------------------------------------------------------------------------------------ words */
const WINDOW_WORDS: Record<string, string> = {
  five_hour: "five-hour", seven_day: "seven-day", seven_day_opus: "seven-day Opus", seven_day_sonnet: "seven-day Sonnet",
};
const windowWords = (name: string) => WINDOW_WORDS[name] ?? name.replace(/_/g, " ");

/** "6:00 PM" today, "8 Dec, 6:00 PM" another day (in this computer's own time zone). */
function resetWords(iso: string | null | undefined, withDate = false): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  if (!Number.isFinite(d.getTime())) return null;
  const time = d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
  const today = new Date();
  if (!withDate && d.toDateString() === today.toDateString()) return time;
  return `${d.getDate()} ${d.toLocaleString("en-US", { month: "short" })}, ${time}`;
}

/** One quiet line from the program's last rate-limit report: "42% of this plan's five-hour allowance used; resets 6:00 PM."
    V13 final walk: the report stored with a turn of an earlier day read as today's usage ("18% ... used; resets 1:00 PM"). For a
    turn that did not start today (`asOf`, its start), the line says it was so at the time of that answer, with dates. */
export function usageLine(u: Usage | null | undefined, asOf?: string | null, now: Date = new Date()): string | null {
  if (!u) return null;
  const at = asOf ? new Date(asOf) : null;
  const past = !!at && Number.isFinite(at.getTime()) && at.toDateString() !== now.toDateString();
  const parts: string[] = [];
  for (const w of u.windows ?? []) {
    if (typeof w?.percent !== "number" || !Number.isFinite(w.percent)) continue;
    const r = resetWords(w.resets, past);
    const whose = parts.length ? "the" : "this plan's";
    parts.push(past ? `${Math.round(w.percent)}% of ${whose} ${windowWords(w.name)} allowance was used${r ? ` (it was to reset ${r})` : ""}`
      : `${Math.round(w.percent)}% of ${whose} ${windowWords(w.name)} allowance used${r ? `; resets ${r}` : ""}`);
  }
  if (u.status === "rejected" && !parts.length) parts.push(past ? "the plan's usage limit had been reached" : "The plan's usage limit has been reached");
  if (u.extra_usage) parts.push(past ? "usage beyond the plan was being used" : "usage beyond the plan is being used");
  if (!parts.length) return null;
  const s = parts.join(". ");
  if (past) return `At the time of this answer (${resetWords(asOf, true)}): ${s}.`;
  return `${s.charAt(0).toUpperCase()}${s.slice(1)}.`;
}

/** What a step that runs several tests has done so far: the server's own words, or "3 of 15 backtests finished". */
function stepProgress(s: ShownStep): string | null {
  if (s.progressLabel) return s.progressLabel;
  if (typeof s.total !== "number" || !s.total || typeof s.done !== "number") return null;
  const what = /backtest/i.test(s.tool) ? "backtests" : "tests";
  return `${int(s.done)} of ${int(s.total)} ${what} finished`;
}

function stepState(s: ShownStep): string {
  const p = stepProgress(s);
  const secs = typeof s.seconds === "number" ? duration(s.seconds) : null;
  if (s.status === "running") return p ?? "running";
  if (s.status === "failed") return p ? `failed, ${p}` : "failed";
  return [p, secs].filter(Boolean).join(", ") || "done";
}

/* ------------------------------------------------------------------------------------------------ small hooks */
/** The current time, every second while `on`. */
function useNow(on: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!on) return;
    setNow(Date.now());
    const h = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(h);
  }, [on]);
  return now;
}

/** The element that scrolls this page (the shell's content box), or null for the window itself. */
function scrollParent(el: HTMLElement | null): HTMLElement | null {
  for (let p = el?.parentElement ?? null; p; p = p.parentElement) {
    const o = getComputedStyle(p).overflowY;
    if ((o === "auto" || o === "scroll") && p.scrollHeight > p.clientHeight + 1) return p;
  }
  return null;
}

const NEAR_BOTTOM = 120;

/** Keeps the page at its bottom while `on`, but only while the reader is there (within 120 px of the bottom). */
function useFollow(root: React.RefObject<HTMLElement | null>, on: boolean, signal: unknown) {
  const atBottom = useRef(true);
  useEffect(() => {
    if (!on) return;
    const el = scrollParent(root.current);
    const target: HTMLElement | Window = el ?? window;
    const measure = () => {
      const top = el ? el.scrollTop : window.scrollY;
      const height = el ? el.scrollHeight : document.documentElement.scrollHeight;
      const view = el ? el.clientHeight : window.innerHeight;
      atBottom.current = height - top - view < NEAR_BOTTOM;
    };
    measure();
    target.addEventListener("scroll", measure, { passive: true });
    return () => target.removeEventListener("scroll", measure);
  }, [on, root]);
  useLayoutEffect(() => {
    if (!on || !atBottom.current) return;
    const el = scrollParent(root.current);
    if (el) el.scrollTop = el.scrollHeight;
    else window.scrollTo({ top: document.documentElement.scrollHeight });
  }, [on, signal, root]);
}

/** A result reported early ("result" may come before its file is complete) that failed to load is asked for again. */
function refreshFailed(ids: string[]) {
  for (const id of ids) {
    const st = queryClient.getQueryState(["v12", "result", id]);
    if (st?.status === "error") queryClient.invalidateQueries({ queryKey: ["v12", "result", id] });
  }
}

/* ------------------------------------------------------------------------------------------------ pieces */
function StepList({ steps }: { steps: ShownStep[] }) {
  return (
    <ol className="v12-steps">
      {steps.map((s) => (
        <li key={s.id} className={s.status} data-testid="turn-step" data-status={s.status}>
          <span className="dot" aria-hidden="true" />
          <span className="lbl">{s.label || s.tool}</span>
          <span className="st" data-testid="turn-step-state">
            {stepState(s)}
            {s.result_id && <> · <Link className="v12-action" to={`/r/${s.result_id}`}>result</Link></>}
          </span>
        </li>
      ))}
    </ol>
  );
}

/** The quiet block under a running turn: its steps, the results so far, the time elapsed, the plan's usage and Stop. */
function Running({ turn, now, onStop, stopping }: { turn: ShownTurn; now: number; onStop: () => void; stopping: boolean }) {
  const started = Date.parse(turn.started);
  const elapsed = Number.isFinite(started) ? Math.max(0, (now - started) / 1000) : null;
  const nres = turn.results?.length ?? 0;
  const usage = usageLine(turn.usage);
  return (
    <div className="v12-progress" data-testid="turn-progress" aria-live="polite">
      {turn.steps.length > 0 ? <StepList steps={turn.steps} /> : <p className="v12-steps-none">Claude Code is reading the question…</p>}
      <div className="v12-progress-line">
        <span data-testid="turn-results-count">{nres ? `${plural(nres, "result")} so far` : "No result yet"}</span>
        {elapsed !== null && <span data-testid="turn-elapsed">{duration(elapsed)}</span>}
        <button className="v12-action" onClick={onStop} disabled={stopping} data-testid="turn-stop">
          {stopping ? "Stopping…" : "Stop"}
        </button>
      </div>
      {usage && <p className="v12-turn-meta" data-testid="turn-usage">{usage}</p>}
    </div>
  );
}

/** The results of a finished turn in reading order: backtests run at once come in the order they were asked for ("A 0%",
    "A 1%", "A 3%", "B 0%", ...) and not in the order they happened to finish. A result outside a batch keeps its place.
    While a turn runs the order of arrival is kept, so nothing on the page jumps. */
function useReadingOrder(ids: string[], on: boolean): string[] {
  const qs = useQueries({
    queries: ids.map((id) => ({ queryKey: ["v12", "card", id], queryFn: () => api.get<Card>(`/api/lib/results/${id}/card`), enabled: on, retry: false })),
  });
  const batches = qs.map((q) => (q.data?.batch ? `${q.data.batch.id}:${q.data.batch.index ?? ""}` : "")).join("|");
  return useMemo(() => {
    if (!on) return ids;
    const of = batches.split("|");
    const first = new Map<string, number>();
    const key = ids.map((_, i): [number, number] => {
      const [bid, index] = (of[i] || "").split(":");
      if (!bid) return [i, 0];
      if (!first.has(bid)) first.set(bid, i);
      return [first.get(bid) as number, index === "" || index === undefined ? i : Number(index)];
    });
    return ids.map((id, i) => ({ id, k: key[i], i })).sort((a, b) => a.k[0] - b.k[0] || a.k[1] - b.k[1] || a.i - b.i).map((x) => x.id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ids.join(","), batches, on]);
}

/** Many results of one answer (a batch of backtests) as one table: a row a backtest, named by what it was called when it
    was run ("A 1%") or by its question, with the figures a reader compares at a glance. Every figure is the server's
    (library.card_of). A result that is not a checked backtest with trades keeps its short card under the table. */
function ResultRows({ ids }: { ids: string[] }) {
  const qs = useQueries({
    queries: ids.map((id) => ({ queryKey: ["v12", "card", id], queryFn: () => api.get<Card>(`/api/lib/results/${id}/card`), retry: false })),
  });
  const cards = new Map(ids.map((id, i) => [id, qs[i]?.data ?? null]));
  const inTable = (id: string) => { const c = cards.get(id); return !!c && c.status === "confirmed" && c.kind === "backtest" && !!c.row; };
  const rows = ids.filter(inTable);
  const rest = ids.filter((id) => !inTable(id));
  const tone = (x: number) => (Math.round(x * 100) > 0 ? "gain" : Math.round(x * 100) < 0 ? "loss" : "");
  // a name that occurs more than once in the table (two batches both labelled "A" to "E") is told apart by its cost setting
  const nameOf = (id: string) => { const c = cards.get(id) as Card; return c.batch?.label || c.question; };
  const seen = new Map<string, number>();
  for (const id of rows) seen.set(nameOf(id), (seen.get(nameOf(id)) ?? 0) + 1);
  return (
    <>
      {rows.length > 0 && (
        <div className="v12-tbox v12-turn-table" data-testid="turn-table">
          <table className="v12-table">
            <thead>
              <tr>
                <th>Backtest</th><th className="r">Trades</th><th className="r">Before costs</th><th className="r">Costs</th>
                <th className="r">After costs</th><th className="r">Trades that made money</th><th />
              </tr>
            </thead>
            <tbody>
              {rows.map((id) => {
                const c = cards.get(id) as Card;
                const r = c.row as NonNullable<Card["row"]>;
                return (
                  <tr key={id} data-testid="turn-row">
                    <td className="name" title={c.question}>
                      {nameOf(id)}
                      {(seen.get(nameOf(id)) ?? 0) > 1 && r.costs_words && <span className="costs" data-testid="turn-row-costs"> {r.costs_words}</span>}
                    </td>
                    <td className="r">{int(r.trades)}</td>
                    <td className="r">{moneySigned(r.before_costs, true)}</td>
                    <td className="r">{moneyTrade(r.costs)}</td>
                    <td className="r"><span className={tone(r.after_costs) || undefined}>{moneySigned(r.after_costs, true)}</span></td>
                    <td className="r">{pct(r.made_money_percent)}</td>
                    <td className="r"><Link className="v12-action" to={`/r/${id}`} data-testid="card-open">Open</Link></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {rest.map((id) => <ResultCard key={id} id={id} compact titled />)}
    </>
  );
}

/** One line linking to the comparison, when the results hold two or more checked backtests. The server chooses what to
    compare (library.offer_for): different rules at one cost setting, so five strategies run at three slippage settings
    are offered as the five strategies, and the comparison page recalculates the other costs itself. Without such a set
    (the backtests share no symbol and period, or are one rule at several costs) the backtests themselves are linked,
    twelve at most. */
function CompareLine({ ids }: { ids: string[] }) {
  const offered = useOffer(ids);
  // the backtests themselves are read only when the offer request has settled without an offer (one full result view each)
  const fallback = !offered.isPending && !offered.data?.offer;
  const qs = useQueries({
    queries: ids.map((id) => ({
      queryKey: ["v12", "result", id], queryFn: () => api.get<ResultView>(`/api/lib/results/${id}`), staleTime: 5 * 60_000, retry: false,
      enabled: fallback,
    })),
  });
  if (offered.isLoading) return null;
  const offer = offered.data?.offer ?? null;
  if (offer) {
    return (
      <p className="v12-turn-compare" data-testid="turn-compare" data-chosen="offer">
        <Link className="v12-action" to={`/compare?ids=${offer.ids.join(",")}`}>Compare {offer.what}</Link>
        {offer.note && <span className="mute"> {offer.note}</span>}
      </p>
    );
  }
  const bt = ids.filter((_, i) => qs[i]?.data?.kind === "backtest" && qs[i]?.data?.status === "confirmed");
  if (bt.length < 2) return null;
  const take = bt.slice(0, 12);
  return (
    <p className="v12-turn-compare" data-testid="turn-compare" data-chosen="all">
      <Link className="v12-action" to={`/compare?ids=${take.join(",")}`}>Compare these {int(bt.length)} backtests</Link>
      {bt.length > 12 && <span className="mute"> (the first 12; at most 12 can be compared at once)</span>}
    </p>
  );
}

/** The server's figures check (claude_code.figures_check): which figures of the answer occur in the calculated results. It
    matches a figure by value, kind (a percentage among percentages) and stated sign, not by which result or quantity it belongs
    to, so it is worded as "found", never as "checked". `withheld` (turns stored since V13): figures found only among the
    values of a withheld result, which failed a check and are not a result. */
function FiguresCheck({ fc }: { fc: Turn["figures_check"] }) {
  if (!fc) return null;
  const wh = ((fc as { withheld?: string[] }).withheld ?? []).filter((x) => String(x).trim());
  const nf = (fc.not_found ?? []).filter((x) => String(x).trim() && !wh.includes(x));
  if (wh.length || nf.length) {
    return (
      <>
        {wh.length > 0 && (
          <p className="v12-turn-check warn" data-testid="figures-check-withheld">
            {plural(wh.length, "figure")} in this answer {wh.length === 1 ? "is" : "are"} taken from a withheld result, which failed a check
            and has no confirmed figures: {wh.join(", ")}.
          </p>
        )}
        {nf.length > 0 && (
          <p className="v12-turn-check warn" data-testid="figures-check">
            {plural(nf.length, "figure")} in this answer {nf.length === 1 ? "is" : "are"} not in a calculated result, so Claude worked{" "}
            {nf.length === 1 ? "it" : "them"} out or stated {nf.length === 1 ? "it" : "them"} unchecked: {nf.join(", ")}.
          </p>
        )}
      </>
    );
  }
  if (!fc.checked) return null;
  return (
    <p className="v12-turn-check" data-testid="figures-check">
      {plural(fc.checked, "figure")} of this answer {fc.checked === 1 ? "occurs" : "occur"} in the calculated results (matched by value and
      sign, not by which result {fc.checked === 1 ? "it comes" : "they come"} from).
    </p>
  );
}

/** Under a finished turn: how long it took and by whom, its steps folded into one line, and (last turn) the plan's usage. */
function TurnFoot({ turn, showUsage }: { turn: ShownTurn; showUsage: boolean }) {
  const usage = showUsage ? usageLine(turn.usage, turn.started) : null;
  const by = turn.model ? `Claude Code (${turn.model})` : "Claude Code";
  const took = turn.status === "done" && typeof turn.seconds === "number" ? `Answered in ${duration(turn.seconds)} by ${by}.` : null;
  if (!took && !turn.steps.length && !usage) return null;
  return (
    <div className="v12-turn-foot" data-testid="turn-foot">
      {turn.steps.length > 0 ? (
        <details className="v12-turn-how" data-testid="turn-how">
          <summary>{took ? `${took} ` : ""}How it was worked out: {plural(turn.steps.length, "step")}.</summary>
          <StepList steps={turn.steps} />
        </details>
      ) : took ? <p className="v12-turn-meta">{took}</p> : null}
      {usage && <p className="v12-turn-meta" data-testid="turn-usage">{usage}</p>}
    </div>
  );
}

/** Under a turn that failed because Claude Code is not signed in: the way to sign in again, when the server can open it. */
function SignInAgain() {
  const status = useAskStatus();
  return <SignInClaude status={status.data} />;
}

function TurnView({ turn, last, results, now, onStop, stopping, onRetry, canRetry }: {
  turn: ShownTurn; last: boolean; results: string[]; now: number; onStop: () => void; stopping: boolean;
  onRetry: (q: string) => void; canRetry: boolean;
}) {
  const running = turn.status === "running";
  const ids = dedupe(turn.results);
  const ordered = useReadingOrder(ids, !running && ids.length > 1);
  const many = !running && ids.length > MANY_RESULTS;
  const err = turn.error;
  return (
    <article className="v12-turn" data-testid="turn" data-status={turn.status}>
      {/* a long question is set smaller, so that the answer still begins on the first screen */}
      <h2 className={turn.question.length > LONG_QUESTION ? "v12-turn-q long" : "v12-turn-q"} data-testid="turn-question">{turn.question}</h2>
      {(turn.text || "").trim() ? (
        <div className="v12-turn-a" data-testid="turn-answer"><Markdown text={turn.text} results={results} /></div>
      ) : turn.status === "done" ? (
        <p className="v12-empty mt-4">The answer has no text.</p>
      ) : null}
      {running && <Running turn={turn} now={now} onStop={onStop} stopping={stopping} />}
      {turn.status === "stopped" && (
        <p className="v12-turn-check" data-testid="turn-stopped">
          {[err?.message || "This answer was stopped before it was finished.", err?.what_to_do].filter(Boolean).join(" ")}
        </p>
      )}
      {turn.status !== "stopped" && err && (
        <div className="v12-turn-error" data-testid="turn-error">
          <Problem what={err.what_to_do || undefined}>{err.message || "The answer could not be finished."}</Problem>
          {err.kind === "not_signed_in" && <SignInAgain />}
        </div>
      )}
      {!running && (turn.status === "stopped" || err) && (
        <button className="v12-action mt-2" onClick={() => onRetry(turn.question)} disabled={!canRetry} data-testid="turn-retry">
          Ask it again
        </button>
      )}
      {/* many results (a batch of backtests): what to compare first, then one table, never a page of fifteen charts */}
      {many && <CompareLine ids={ids} />}
      {ids.length > 0 && (
        <div className={running || many ? "v12-turn-results compact" : "v12-turn-results"} data-testid="turn-results">
          {many ? <ResultRows ids={ordered} /> : ordered.map((id) => <ResultCard key={id} id={id} compact={running} titled={ids.length > 1} />)}
        </div>
      )}
      {!running && !many && ids.length > 1 && <CompareLine ids={ids} />}
      {!running && <FiguresCheck fc={turn.figures_check} />}
      {!running && <TurnFoot turn={turn} showUsage={last} />}
    </article>
  );
}

/* ------------------------------------------------------------------------------------------------ the page */
export default function Conversation() {
  const { sid } = useParams();
  const root = useRef<HTMLDivElement>(null);
  const c = useConversation(sid, true);
  const [live, setLive] = useState<Live | null>(null);
  // the follow-up just sent: shown at once, with the time it was sent, until the conversation itself holds that turn
  const [pending, setPending] = useState<{ n: number | null; question: string; started: string } | null>(null);
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState<string | null>(null);
  const [stopping, setStopping] = useState(false);
  const [streamKey, setStreamKey] = useState(0);
  const key = useMemo(() => ["v12", "conversation", sid], [sid]);

  const data = c.data;
  const serverRunning = !!data?.running;
  const lastServer = data?.turns?.[data.turns.length - 1];

  useEffect(() => { setLive(null); setPending(null); setStopping(false); }, [sid]);

  // the follow-up just sent is dropped once the conversation itself holds that turn
  useEffect(() => {
    if (!pending || !data) return;
    if (pending.n !== null && data.turns.some((t) => t.n === pending.n)) setPending(null);
  }, [data, pending]);

  // a live overlay of a turn the conversation reports finished is no longer needed (e.g. after the server restarted)
  useEffect(() => {
    if (!live || !data || live.n === null) return;
    const t = data.turns.find((x) => x.n === live.n);
    if (t && t.status !== "running") setLive(null);
  }, [data, live]);
  useEffect(() => { if (!serverRunning) setStopping(false); }, [serverRunning]);

  const onEvent = useCallback((e: ConversationEvent) => {
    switch (e.type) {
      case "start":
        setLive(emptyLive(e.turn, true, e.model ?? null));
        break;
      case "text":
        setLive((l) => ({ ...(l ?? emptyLive(null, false)), text: (l?.text ?? "") + (e.delta ?? "") }));
        break;
      case "step":
        if (e.step?.id) {
          setLive((l) => {
            const x = l ?? emptyLive(null, false);
            return { ...x, steps: upsertStep(x.steps, e.step) };
          });
          if (e.step.status !== "running" && e.step.result_id) refreshFailed([e.step.result_id]);
        }
        break;
      case "progress":
        if (e.step) setLive((l) => {
          const x = l ?? emptyLive(null, false);
          return { ...x, progress: { ...x.progress, [e.step]: { done: e.done, total: e.total, label: e.label ?? null } } };
        });
        break;
      case "usage":
        setLive((l) => ({
          ...(l ?? emptyLive(null, false)), usage: { windows: e.windows ?? [], status: e.status, extra_usage: !!e.extra_usage },
        }));
        break;
      case "result":
        if (e.result_id) setLive((l) => {
          const x = l ?? emptyLive(null, false);
          return x.results.includes(e.result_id) ? x : { ...x, results: [...x.results, e.result_id] };
        });
        break;
      case "error":
        setLive((l) => ({ ...(l ?? emptyLive(null, false)), error: e.error }));
        break;
      case "done":
        if (e.turn) {
          // the turn as stored: its text replaces whatever was streamed
          queryClient.setQueryData<Conv>(key, (old) => {
            if (!old) return old;
            const has = old.turns.some((t) => t.n === e.turn.n);
            return { ...old, running: false, turns: has ? old.turns.map((t) => (t.n === e.turn.n ? e.turn : t)) : [...old.turns, e.turn] };
          });
          refreshFailed(e.turn.results ?? []);
        }
        setLive(null);
        setStopping(false);
        queryClient.invalidateQueries({ queryKey: key });
        queryClient.invalidateQueries({ queryKey: ["v12", "entries"] });
        break;
    }
  }, [key]);

  // follow the running turn through the stream. When the stream ends without "done" (the server stopped, or the turn ended
  // between two reads), read the conversation again and open the stream again only if a turn still runs there.
  const wantStream = serverRunning || pending?.n != null;
  const attempts = useRef(0);
  const refetch = c.refetch;
  useEffect(() => {
    if (!sid || !wantStream) return;
    let gone = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const stop = subscribeConversation(sid, (e) => { attempts.current = 0; onEvent(e); }, {
      closeOn: (e) => e?.type === "done",
      onError: () => {
        stop();
        if (gone || timer) return;
        const wait = Math.min(2000 * 2 ** attempts.current, 30_000);
        attempts.current += 1;
        timer = setTimeout(async () => {
          const r = await refetch();
          if (gone) return;
          if (r.data?.running || (r.isError && r.data?.running !== false)) setStreamKey((k) => k + 1);
        }, attempts.current === 1 ? 300 : wait);
      },
    });
    return () => { gone = true; if (timer) clearTimeout(timer); stop(); };
  }, [sid, wantStream, streamKey, onEvent, refetch]);

  // the turns on screen: the conversation's, with the live one laid over its turn (or added after them)
  const turns = useMemo<ShownTurn[]>(() => {
    const base: ShownTurn[] = (data?.turns ?? []).map((t) => ({ ...t, results: dedupe(t.results) }));
    const out = base.slice();
    const nextN = (base[base.length - 1]?.n ?? 0) + 1;
    if (live) {
      const n: number = live.n ?? (serverRunning && lastServer ? lastServer.n : null) ?? pending?.n ?? nextN;
      const i = out.findIndex((t) => t.n === n);
      if (i >= 0) {
        if (out[i].status === "running") out[i] = mergeTurn(out[i], live, n, out[i].question, out[i].started);
      } else {
        out.push(mergeTurn(undefined, live, n, pending?.question ?? "", pending?.started ?? live.seen));
      }
    }
    if (pending && !out.some((t) => t.n === (pending.n ?? nextN) && (pending.n !== null || t.question === pending.question))) {
      out.push(blankTurn(pending.n ?? nextN, pending.question, pending.started));
    }
    return out;
  }, [data, live, pending, serverRunning, lastServer]);
  const allResults = useMemo(() => dedupe(turns.flatMap((t) => t.results ?? [])), [turns]);

  const anyRunning = turns.some((t) => t.status === "running") || serverRunning || sending;
  const now = useNow(anyRunning);
  const last = turns[turns.length - 1];
  const growth = [turns.length, last?.text?.length ?? 0, last?.steps?.length ?? 0, last?.results?.length ?? 0, !!last?.error].join(":");
  useFollow(root, anyRunning, growth);

  const send = async (q: string) => {
    const t = q.trim();
    if (!t || !sid || anyRunning) return;
    setSending(true);
    setSendError(null);
    const started = new Date().toISOString();
    setPending({ n: null, question: t, started });
    try {
      const r = await askClaudeCode(t, sid);
      setPending({ n: r.turn, question: t, started });
      setText("");
      setLive(null);
      attempts.current = 0;
      setStreamKey((k) => k + 1);
      queryClient.invalidateQueries({ queryKey: key });
    } catch (e: any) {
      setPending(null);
      setSendError(e?.message ?? String(e));
    } finally {
      setSending(false);
    }
  };

  const stop = async () => {
    if (!sid) return;
    setStopping(true);
    try {
      await stopConversation(sid);
    } catch (e: any) {
      setSendError(`It could not be stopped: ${e?.message ?? String(e)}`);
      setStopping(false);
    } finally {
      queryClient.invalidateQueries({ queryKey: key });
    }
  };

  const unreachable = c.isError && !!data;
  return (
    <Page testid="conversation">
      <div ref={root} className="v12-conv">
        {c.isError && !data && (
          <Problem error={c.error}
            what={<>Open the <Link className="v12-action" to="/library">library</Link> and choose the conversation again.</>} />
        )}
        <Loading loading={c.isLoading} text="Reading the conversation…">
          {data && (
            <>
              <p className="v12-conv-meta" data-testid="conversation-meta">
                A conversation with Claude Code on this computer{data.created ? `, started ${when(data.created)}` : ""}.
              </p>
              {unreachable && (
                <p className="v12-turn-check warn" data-testid="conversation-unreachable">
                  Strata is not answering at the moment. This page keeps what it has and looks again every few seconds.
                </p>
              )}
              {turns.length === 0 && <p className="v12-empty mt-6">Nothing has been asked in this conversation yet.</p>}
              {turns.map((t, i) => (
                <TurnView key={`${t.n}-${i}`} turn={t} last={i === turns.length - 1}
                  results={allResults} now={now} onStop={stop} stopping={stopping}
                  onRetry={send} canRetry={!anyRunning} />
              ))}
            </>
          )}
        </Loading>

        {sid && data && (
          <div className="v12-follow" data-testid="follow-up">
            <div className="ask compact">
              <textarea rows={1} value={text} onChange={(e) => setText(e.target.value)} disabled={anyRunning}
                placeholder={anyRunning ? "Wait for the answer, or stop it, to ask again." : "Ask a follow-up question"}
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(text); } }}
                aria-label="Your follow-up question" data-testid="follow-up-ask" />
              <button className="send" onClick={() => send(text)} disabled={!text.trim() || anyRunning} aria-label="Ask"
                data-testid="follow-up-send">
                {sending ? <Loader2 size={16} className="animate-spin" /> : <ArrowUp size={16} />}
              </button>
            </div>
            {sendError && <div className="mt-2"><Problem testid="follow-up-problem">{sendError}</Problem></div>}
          </div>
        )}
      </div>
    </Page>
  );
}

export { Conversation };

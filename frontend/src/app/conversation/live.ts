/* A conversation as it stands now: what the engine has stored (read again every few seconds while an answer is written) with what
   its stream has said since laid over it. The stream tells the running answer again from its beginning, so a page opened or
   reloaded in the middle of one shows all of it. */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, queryClient, UNREACHABLE } from "@/lib/api";
import {
  askClaudeCode, stopConversation, subscribeConversation, useConversation, type Conversation, type ConversationEvent, type Step, type Turn,
} from "@/pages/v12/api";
import { WORK_KEY } from "../work";

export type ShownStep = Step & { said?: string | null };
/** `now`: what is being done, in words; only while the answer is written. */
export type ShownTurn = Omit<Turn, "steps"> & { steps: ShownStep[]; now?: string };

interface Live {
  n: number | null;       // the turn the stream speaks of; null until its "start" names it
  whole: boolean;         // the stream began this answer from its beginning, so `text` is all of it so far
  writing: boolean;       // the last thing heard was text
  text: string;
  steps: Step[];
  said: Record<string, { done: number; total: number; label?: string | null }>;   // how far a step has come
  results: string[];
  error: Turn["error"];
  usage: Turn["usage"];
  model: string | null;
  since: string;
}
const heard = (n: number | null, whole: boolean, model: string | null = null): Live =>
  ({ n, whole, writing: false, text: "", steps: [], said: {}, results: [], error: null, usage: null, model, since: new Date().toISOString() });

const NONE: Turn[] = [];
const once = (...lists: (string[] | undefined)[]) => [...new Set(lists.flatMap((x) => x ?? []))];
const withStep = (steps: Step[], s: Step): Step[] => (steps.some((x) => x.id === s.id) ? steps.map((x) => (x.id === s.id ? { ...x, ...s } : x)) : [...steps, s]);

/** What is known of the running answer after one more event of its stream. */
function after(was: Live | null, e: ConversationEvent): Live | null {
  if (e.type === "start") return heard(e.turn, true, e.model ?? null);
  if (e.type === "done") return null;
  const l = was ?? heard(null, false);
  switch (e.type) {
    case "text": return { ...l, writing: true, text: l.text + (e.delta ?? "") };
    case "step": return e.step?.id ? { ...l, writing: false, steps: withStep(l.steps, e.step) } : l;
    case "progress": return e.step ? { ...l, said: { ...l.said, [e.step]: { done: e.done, total: e.total, label: e.label } } } : l;
    case "result": return e.result_id ? { ...l, results: once(l.results, [e.result_id]) } : l;
    case "usage": return { ...l, usage: { windows: e.windows ?? [], status: e.status, extra_usage: !!e.extra_usage } };
    case "error": return { ...l, error: e.error };
    default: return l;
  }
}

const begun = (n: number, question: string, started: string): Turn =>
  ({ n, question, status: "running", text: "", steps: [], results: [], error: null, figures_check: null, seconds: null, started, model: null, usage: null });

function nowWords(l: Live | null, steps: Step[]): string {
  const step = [...steps].reverse().find((s) => s.status === "running");
  if (step) return step.label || step.tool;
  if (l?.writing) return "Writing the answer";
  return steps.length ? "Deciding what to do next" : "Reading the question";
}

/** A turn with what the stream has said of it. */
function laid(t: Turn, l: Live | null): ShownTurn {
  if (t.status !== "running") return t;
  if (!l) return { ...t, now: nowWords(null, t.steps ?? []) };
  let steps: ShownStep[] = t.steps ?? [];
  for (const s of l.steps) steps = withStep(steps, s);
  steps = steps.map((s) => { const p = l.said[s.id]; return p ? { ...s, done: p.done, total: p.total, said: p.label } : s; });
  return {
    ...t, steps, now: nowWords(l, steps), results: once(t.results, l.results), usage: l.usage ?? t.usage, model: t.model ?? l.model, error: l.error ?? t.error,
    // both are the answer so far. The longer one is the later: a reload may have read the conversation before the stream caught up
    text: l.text.length >= (t.text ?? "").length || (!t.text && l.whole) ? l.text : t.text,
    status: l.error ? (l.error.kind === "stopped" ? "stopped" : "failed") : "running",
  };
}

/** A result that was reported before its file was complete, and could not be read then, is asked for again. */
function askFailedAgain(ids: string[]) {
  for (const id of ids) for (const kind of ["result", "card"]) {
    if (queryClient.getQueryState(["v12", kind, id])?.status === "error") void queryClient.invalidateQueries({ queryKey: ["v12", kind, id] });
  }
}

export interface Talk {
  data: Conversation | undefined;
  /** the conversation could not be read; with `data`: it could be before */
  problem: Error | null;
  turns: ShownTurn[];
  running: boolean;
  stopping: boolean;
  /** asks a question here; ends when it has been accepted, and fails in words when it was not */
  ask: (text: string, request: string) => Promise<void>;
  stop: () => Promise<void>;
}

export function useTalk(sid: string | undefined): Talk {
  const c = useConversation(sid, true);
  const { data, refetch } = c;
  const key = useMemo(() => ["v12", "conversation", sid], [sid]);
  const [live, setLive] = useState<Live | null>(null);
  // the question just sent is shown at once, until the conversation itself holds it
  const [sent, setSent] = useState<{ n: number | null; question: string; started: string } | null>(null);
  const [stopping, setStopping] = useState(false);
  const [again, setAgain] = useState(0);          // opens the stream anew
  const tries = useRef(0);
  const sending = useRef(false);
  const stored = data?.turns ?? NONE;
  const last = stored[stored.length - 1];
  const written = !!data?.running;                // the engine says that an answer is being written

  useEffect(() => { setLive(null); setSent(null); setStopping(false); }, [sid]);
  useEffect(() => { if (sent?.n != null && stored.some((t) => t.n === sent.n)) setSent(null); }, [stored, sent]);
  // the engine may have finished, or been started again, without the stream saying so
  useEffect(() => { if (live?.n != null && stored.some((t) => t.n === live.n && t.status !== "running")) setLive(null); }, [stored, live]);
  useEffect(() => { if (!written) setStopping(false); }, [written]);
  useEffect(() => { void queryClient.invalidateQueries({ queryKey: WORK_KEY }); }, [written]);   // the sidebar's list says so at the same moment

  const hear = useCallback((e: ConversationEvent) => {
    tries.current = 0;
    setLive((l) => after(l, e));
    if (e.type === "step" && e.step?.status !== "running" && e.step?.result_id) askFailedAgain([e.step.result_id]);
    if (e.type !== "done") return;
    if (e.turn) {   // the answer as it is stored takes the place of what was streamed
      queryClient.setQueryData<Conversation>(key, (old) => old && {
        ...old, running: false, turns: old.turns.some((t) => t.n === e.turn.n) ? old.turns.map((t) => (t.n === e.turn.n ? e.turn : t)) : [...old.turns, e.turn],
      });
      askFailedAgain(e.turn.results ?? []);
    }
    setStopping(false);
    void queryClient.invalidateQueries({ queryKey: key });
    void queryClient.invalidateQueries({ queryKey: ["v12", "entries"] });
  }, [key]);

  // the stream is open while an answer is written. When it breaks off without a "done", the conversation is read again, and the stream
  // is opened again only if the answer is still being written
  const wanted = written || sent?.n != null;
  useEffect(() => {
    if (!sid || !wanted) return;
    let gone = false, timer: ReturnType<typeof setTimeout> | undefined;
    const close = subscribeConversation(sid, hear, {
      closeOn: (e) => e?.type === "done",
      onError: () => {
        close();
        if (gone || timer) return;
        const wait = tries.current++ === 0 ? 300 : Math.min(2000 * 2 ** (tries.current - 1), 30_000);
        timer = setTimeout(async () => {
          const r = await refetch();
          if (!gone && (r.data?.running || (r.isError && r.data?.running !== false))) setAgain((k) => k + 1);
        }, wait);
      },
    });
    return () => { gone = true; clearTimeout(timer); close(); };
  }, [sid, wanted, again, hear, refetch]);

  const turns = useMemo<ShownTurn[]>(() => {
    const n = live?.n ?? (written ? last?.n : null) ?? sent?.n ?? null;
    const out = stored.map((t) => laid({ ...t, results: once(t.results) }, t.n === n ? live : null));
    const next = (last?.n ?? 0) + 1;
    if (sent && !stored.some((t) => t.n === (sent.n ?? next))) out.push(laid(begun(sent.n ?? next, sent.question, sent.started), sent.n === n ? live : null));
    else if (live && n !== null && !stored.some((t) => t.n === n)) out.push(laid(begun(n, "", live.since), live));
    return out;
  }, [stored, live, sent, written, last]);
  const running = written || turns.some((t) => t.status === "running");

  const ask = async (text: string, request: string) => {
    if (!sid) return;
    if (running || sending.current) throw new Error("It was not sent: an answer was still being written. Press Enter again when it is there, or stop it first.");
    sending.current = true;
    const before = last?.n ?? 0, started = new Date().toISOString();
    setSent({ n: null, question: text, started });
    try {
      const r = await askClaudeCode(text, sid, request);
      setLive(null);
      tries.current = 0;
      setSent({ n: r.turn, question: text, started });
      setAgain((k) => k + 1);
      void queryClient.invalidateQueries({ queryKey: key });
    } catch (e) {
      // only the reply may have been lost: then the question is there, and is being answered
      const there = (await refetch()).data?.turns.some((t) => t.n > before && t.question === text);
      setSent(null);
      if (there) return;
      setTimeout(() => void refetch(), 3000);   // it may still be on its way in
      throw e instanceof ApiError ? e : new Error(UNREACHABLE);
    } finally {
      sending.current = false;
    }
  };

  const stop = async () => {
    if (!sid) return;
    setStopping(true);
    try { await stopConversation(sid); }
    catch (e) { setStopping(false); throw e; }
    finally { void queryClient.invalidateQueries({ queryKey: key }); }
  };

  return { data, problem: (c.error as Error) ?? null, turns, running, stopping, ask, stop };
}

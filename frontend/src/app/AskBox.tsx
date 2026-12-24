/* The box a question is typed in, with who answers named under it. The text is kept (also when Strata is quit) until the
   question has really been sent. */
import { ArrowUp, Loader2 } from "lucide-react";
import { useEffect, useImperativeHandle, useLayoutEffect, useRef, useState, type Ref } from "react";
import { toast } from "sonner";
import { useChooseClaudeCode } from "@/pages/v12/api";
import { SignInClaude } from "@/pages/v12/SignIn";
import { useAskStatus } from "@/pages/v12/api";
import { routeOf, useWho, type Who } from "./who";

export interface AskBoxHandle { fill: (text: string) => void }

const saved = (key: string) => { try { return localStorage.getItem(key) ?? ""; } catch { return ""; } };
const keep = (key: string, text: string) => { try { if (text.trim()) localStorage.setItem(key, text); else localStorage.removeItem(key); } catch { /* private mode: the text lives as long as the page */ } };

/** A question's own name, given when it is sent. The engine takes the same question under the same name for one question. */
export const newRequest = (): string => Array.from(crypto.getRandomValues(new Uint8Array(12)), (b) => b.toString(16).padStart(2, "0")).join("");

/** The name these words were sent under before, if they were never accepted: the reply may have been lost on the way, so sending them
    again (also after Strata was quit) must not ask twice. Other words are another question. */
function requestFor(key: string, text: string): string {
  try { const was = JSON.parse(saved(`${key}.sent`) || "null"); if (was?.text === text && typeof was.id === "string") return was.id; } catch { /* not readable: a new name */ }
  const id = newRequest();
  keep(`${key}.sent`, JSON.stringify({ id, text }));
  return id;
}

export function AskBox({ draft, placeholder, onClaude, onOther, rows = 2, big = false, autoFocus = false, testid, ref }: {
  /** the name the unsent text is kept under */
  draft: string;
  placeholder: string;
  /** sends the question to the chosen assistant; the promise ends when it has been accepted. `request` is the question's own name (askClaudeCode) */
  onClaude: (text: string, request: string) => Promise<void>;
  /** gives it to whoever reads questions when no assistant is chosen; left out: such a question cannot be asked here */
  onOther?: (text: string) => Promise<void>;
  rows?: number; big?: boolean; autoFocus?: boolean; testid: string; ref?: Ref<AskBoxHandle>;
}) {
  const key = `strata.draft.${draft}`;
  const [text, setText] = useState(() => saved(key));
  const [state, setState] = useState<"idle" | "waiting" | "sending">("idle");
  const [note, setNote] = useState<string | null>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  const busy = useRef(false);
  const { who, again } = useWho();
  // saved with every key: an answer that is ready opens its own page, also between two keys of the next question
  const write = (t: string) => { keep(key, t); if (!t.trim()) keep(`${key}.sent`, ""); setText(t); setNote(null); };
  useImperativeHandle(ref, () => ({
    fill: (t) => { write(t); requestAnimationFrame(() => { box.current?.focus(); box.current?.setSelectionRange(t.length, t.length); }); },
  }), [key]);

  // the box grows with what is typed, up to about eight lines; more scrolls inside it
  const long = useRef(0);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    if (text.length < long.current) el.style.height = "";
    long.current = text.length;
    if (el.scrollHeight > el.clientHeight) el.style.height = `${Math.min(el.scrollHeight, 236)}px`;
  }, [text]);

  const send = async (to: "claude" | "other") => {
    if (busy.current) return;      // Enter twice asks once
    busy.current = true;
    const sent = text.trim();
    setState("sending"); setNote(null);
    try {
      if (to === "claude") { await onClaude(sent, requestFor(key, sent)); keep(`${key}.sent`, ""); } else await onOther!(sent);
      // being accepted can take as long as a calculation, and the next question may have been typed meanwhile: only what was sent is cleared
      if (saved(key).trim() === sent) keep(key, "");
      setText((now) => (now.trim() === sent ? "" : now));
    } catch (e) {
      // the box may hold other words by now: then the ones that were not sent are said, not that they are still there
      const cut = sent.length > 160 ? `${sent.slice(0, 160)}…` : sent;
      setNote(`${(e as Error)?.message || e} ${saved(key).trim() === sent || !saved(key) ? "Your question is still here." : `Not sent: “${cut}”`}`);
    } finally {
      busy.current = false;
      setState("idle");
    }
  };
  const submit = () => {
    if (!text.trim() || state !== "idle") return;
    if (who.state === "checking") { setState("waiting"); return; }
    const to = routeOf(who);
    if (to === "claude" || (to === "other" && onOther)) void send(to);
  };
  // a question sent before the answerer was known: only the chosen assistant gets it by itself, anything else is said first
  useEffect(() => {
    if (state !== "waiting" || who.state === "checking") return;
    setState("idle");
    if (routeOf(who, true) === "claude") void send("claude");
    else if (who.state === "other") setNote(`Nothing was sent yet: ${who.name} would answer this. Press Enter again to ask it.`);
  }, [state, who]); // eslint-disable-line react-hooks/exhaustive-deps

  const can = who.state === "checking" || who.state === "claude" || (who.state === "other" && !!onOther);
  return (
    <div className={big ? "askbox big" : "askbox"}>
      <div className="askbox-in">
        <textarea ref={box} autoFocus={autoFocus} rows={rows} value={text} placeholder={placeholder} aria-label="Your question" data-testid={testid}
          onChange={(e) => write(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit(); } }} />
        <button className="askbox-go" onClick={submit} disabled={!text.trim() || state !== "idle" || !can} aria-label="Ask">
          {state === "idle" ? <ArrowUp size={16} aria-hidden /> : <Loader2 size={16} className="animate-spin" aria-hidden />}
        </button>
      </div>
      <WhoAnswers who={who} again={again} waiting={state === "waiting"} asks={!!onOther}
        instead={onOther && text.trim() && state === "idle" ? () => void send("other") : undefined} />
      {note && <p className="askbox-note" role="alert" data-testid="ask-note">{note}</p>}
    </div>
  );
}

/** One line: who answers what is typed above, and the one thing to do when nobody can. */
export function WhoAnswers({ who, again, waiting = false, asks = true, instead }: {
  who: Who; again: () => void; waiting?: boolean; asks?: boolean;
  /** gives this one question to Strata's own reader, which runs on this Mac: offered while the chosen assistant cannot answer, never done by itself */
  instead?: () => void;
}) {
  const choose = useChooseClaudeCode();
  const status = useAskStatus();
  const pick = (
    <button className="lnk" onClick={() => choose.mutate(undefined, { onError: (e: any) => toast.error(e?.message ?? String(e)) })} disabled={choose.isPending} data-testid="choose-claude-code">
      {choose.isPending ? "Choosing…" : "Answer with Claude Code"}
    </button>
  );
  const other = instead && <button className="lnk" onClick={instead} data-testid="ask-own-reader">Let Strata's own reader try this question</button>;
  if (who.state === "checking") return <p className="who" data-testid="who-checking">{waiting ? "Checking who answers, then sending…" : "Checking who answers…"}</p>;
  if (who.state === "unknown") {
    return <p className="who warn" role="alert" data-testid="who-unknown">{who.why} Nothing was sent. <button className="lnk" onClick={again} data-testid="who-again">Try again</button>{other && <> or {other}</>}</p>;
  }
  if (who.state === "claude") return <p className="who" data-testid="answered-by">Answered by {who.name} on this Mac, with your own login. It counts toward your Claude plan.</p>;
  if (who.state === "blocked") {
    return (
      <div className="who warn" data-testid="ask-problem">
        <span>{[who.why, who.next].filter(Boolean).join(" ")}</span>
        {who.signIn ? <SignInClaude status={status.data} /> : <> <button className="lnk" onClick={again} data-testid="check-claude-again">Check again</button></>}
        {other && <p className="who-or">Or without it: {other}.</p>}
      </div>
    );
  }
  const by = !asks && who.kind !== "built_in" ? <>Only Claude Code answers here, and {who.name} is chosen.</>
    : who.kind === "provider" ? <>Answered by {who.name} through your own key, which that provider bills.</>
    : who.kind === "local" ? <>Answered by {who.name}, a model on this Mac.</>
    : asks ? <>No assistant is chosen, so Strata's own reader answers. It knows the ready questions and many plain ones, and says so when it cannot read one.</>
    : <>No assistant is chosen, so a question cannot be asked here.</>;
  return <p className="who" data-testid={who.claudeFound ? "claude-code-offer" : "answered-by-reader"}>{by}{who.claudeFound && <> <span className="q">Claude Code is on this Mac too: it uses your own login and counts toward your Claude plan.</span> {pick}</>}</p>;
}

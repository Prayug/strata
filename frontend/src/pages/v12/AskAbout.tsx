/* "Ask about this result" (V13): a follow-up question typed on the result page itself.
   Shown only when Claude Code is the chosen engine and ready (GET /api/ask/status, as the home page reads it); otherwise
   nothing is shown, because nothing could be sent. A result made inside a conversation (origin.conversation) gets the
   question as the next turn of that conversation; any other result starts a new conversation that names it. Either way the
   page then opens /c/<conversation>. When the conversation is already answering, the engine's refusal is shown in its own
   words with a link to the conversation. A withheld result says first that it is unconfirmed, and the text sent says so too.
   The first time, the same note as the home page: questions go through Claude Code and count toward the Claude plan. */
import { ArrowUp, Loader2 } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError } from "@/lib/api";
import { askClaudeCode, useAskStatus, type ResultView } from "./api";
import { followUpText, markPlanNoteSeen, planNoteSeen } from "./resultActions";
import { Problem, Prose } from "./ui";

export default function AskAbout({ v }: { v: ResultView }) {
  const status = useAskStatus();
  const nav = useNavigate();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState<{ message: string; conversation: string | null } | null>(null);
  const [noteSeen] = useState(planNoteSeen);
  const st = status.data;
  if (!st?.chosen || !st.claude_code?.ready) return null;

  const conversation = v.origin?.conversation ?? null;
  const confirmed = v.status === "confirmed";

  const send = async () => {
    const t = text.trim();
    if (!t || busy) return;
    setBusy(true);
    setRefused(null);
    try {
      const r = await askClaudeCode(followUpText(v, t, !!conversation), conversation);
      markPlanNoteSeen();
      nav(`/c/${r.conversation}`);
    } catch (e: any) {
      const message = e instanceof ApiError || e instanceof Error ? e.message : String(e);
      setRefused({ message, conversation: e instanceof ApiError && e.status === 409 ? conversation : null });
      setBusy(false);
    }
  };

  return (
    <Prose>
      <div className="v12-ask-about" style={{ marginTop: 40 }} data-testid="ask-about">
        {!confirmed && (
          <p className="v12r-note" style={{ marginTop: 0, marginBottom: 8 }} data-testid="ask-about-unconfirmed">
            This result is unconfirmed: its check failed, so it has no figures. Claude Code is told so with your question.
          </p>
        )}
        <div className="ask compact">
          <textarea rows={1} value={text} onChange={(e) => setText(e.target.value)} disabled={busy}
            placeholder={conversation ? "Ask a follow-up in this result's conversation" : "Ask Claude Code about this result"}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
            aria-label="Ask about this result" data-testid="ask-about-input" />
          <button className="send" onClick={send} disabled={!text.trim() || busy} aria-label="Send the question">
            {busy ? <Loader2 size={16} className="animate-spin" /> : <ArrowUp size={16} />}
          </button>
        </div>
        <p className="v12-under" data-testid="ask-about-where">
          {conversation
            ? <>It goes to <Link className="v12-action" to={`/c/${conversation}`}>the conversation this result came from</Link>, answered by Claude Code.</>
            : "It starts a new conversation with Claude Code that names this result."}
          {!noteSeen && <small data-testid="ask-about-plan-note">Questions go through Claude Code with your own login and count toward your Claude plan.</small>}
        </p>
        {refused && (
          <div data-testid="ask-about-refused">
            <Problem what={refused.conversation
              ? <Link className="v12-action" to={`/c/${refused.conversation}`}>Open the conversation</Link>
              : "Try again in a moment."}>{refused.message}</Problem>
          </div>
        )}
      </div>
    </Prose>
  );
}

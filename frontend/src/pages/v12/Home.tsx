/* The first screen (route "/"): one question box and the newest research, one line each.
   Who answers a question: GET /api/ask/status. When Claude Code is the chosen engine and ready, Enter starts a
   conversation with it (POST /api/ask, then /c/<conversation>). When it is chosen but not ready, the page says what is
   wrong and what to do, and sends nothing. Otherwise (not chosen, the status route failing, or no answer within 1.5 s)
   Enter does exactly what the V8 home page did: a notebook (startNotebook), then /ask/<id>. Browser tests rely on that.
   V12.1: when what is wrong is that Claude Code is not signed in, and the server can open its sign-in here, the problem
   line offers "Sign in to Claude" and "Check again" (SignIn.tsx). */
import { useQuery } from "@tanstack/react-query";
import { ArrowUp, Loader2 } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { api, queryClient } from "@/lib/api";
import { startNotebook } from "@/pages/v8/data";
import { askClaudeCode, askStatus, useAskStatus, useChooseClaudeCode, useEntries, useLibraryLive, type AskStatus } from "./api";
import { SignInClaude } from "./SignIn";
import { EntryRow, Loading, Problem } from "./ui";

/** "2.1.339 (Claude Code)" as reported by the program, written "2.1.339". */
const bare = (v: string | null | undefined) => (v || "").replace(/\s*\(claude code\)\s*$/i, "").trim();

/** The status if it is known or arrives within 1.5 s; otherwise undefined, which means "as before". */
async function whoAnswers(known: AskStatus | undefined, failed: boolean): Promise<AskStatus | undefined> {
  if (known) return known;
  if (failed) return undefined;
  try {
    return await Promise.race([
      queryClient.ensureQueryData({ queryKey: ["v12", "ask-status"], queryFn: askStatus }),
      new Promise<undefined>((r) => setTimeout(() => r(undefined), 1500)),
    ]);
  } catch {
    return undefined;
  }
}

export function Home() {
  const nav = useNavigate();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const status = useAskStatus();
  const choose = useChooseClaudeCode();
  const entries = useEntries({ limit: 12 });
  const fresh = useLibraryLive();
  const list = (entries.data?.entries ?? []).slice(0, 12);
  const firstUse = entries.isError || (entries.isSuccess && list.length === 0);
  const starters = useQuery({ queryKey: ["v8-starters"], queryFn: () => api.get<any[]>("/api/v8/starters"), staleTime: 300_000, enabled: firstUse });

  const st = status.data;
  const cc = st?.claude_code;
  const blocked = !!st?.chosen && !cc?.ready;
  const saysWho = !!st && !!cc && (st.chosen || cc.found);

  const ask = async (q: string) => {
    const t = q.trim();
    if (!t || busy) return;
    setBusy(true);
    try {
      const s = await whoAnswers(status.data, status.isError);
      if (s?.chosen && !s.claude_code?.ready) {
        setBusy(false);     // the sentence under the box says why; nothing is sent
        return;
      }
      if (s?.chosen && s.claude_code?.ready) {
        const r = await askClaudeCode(t);
        nav(`/c/${r.conversation}`);
        return;
      }
      nav(await startNotebook(t));
    } catch (e: any) {
      toast.error(e?.message ?? String(e));
      setBusy(false);
    }
  };

  return (
    <div className="v8 v12 v12-page v12-home" data-testid="home">
      <div className="v12-narrow">
        <div className="kicker mb-5">Strata · historical market research</div>
        <h1 className="display">Ask what the market has done before.</h1>
        <p className="lede mt-4 max-w-[620px]">Questions are answered from stored history: every trading day of SPY, QQQ and IWM, minute by minute since 2016, and real option trades since 2024.</p>
        <div className="ask mt-9">
          <textarea autoFocus rows={2} value={text} onChange={(e) => setText(e.target.value)} placeholder="How often does SPY recover after a 1% down day?"
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(text); } }} aria-label="Your question" data-testid="home-ask" />
          <button className="send" onClick={() => ask(text)} disabled={!text.trim() || busy || blocked} aria-label="Ask">{busy ? <Loader2 size={16} className="animate-spin" /> : <ArrowUp size={16} />}</button>
        </div>

        {st && cc && st.chosen && cc.ready && (
          <p className="v12-under" data-testid="answered-by">Answered by Claude Code{bare(cc.version) ? ` ${bare(cc.version)}` : ""} on this computer, with your own login.</p>
        )}
        {st && cc && blocked && (
          <div className="v12-under" data-testid="ask-problem">
            <Problem>{[cc.problem || "Claude Code is chosen to answer, but it is not ready.", cc.what_to_do].filter(Boolean).join(" ")}</Problem>
            {cc.found && cc.signed_in === false && <SignInClaude status={st} />}
          </div>
        )}
        {st && cc && !st.chosen && cc.found && (
          <p className="v12-under" data-testid="claude-code-offer">
            Claude Code{bare(cc.version) ? ` ${bare(cc.version)}` : ""} is installed on this computer.{" "}
            <button className="v12-action" onClick={() => choose.mutate(undefined, { onError: (e: any) => toast.error(e?.message ?? String(e)) })} disabled={choose.isPending} data-testid="choose-claude-code">
              {choose.isPending ? "Choosing…" : "Answer with Claude Code"}
            </button>
            <small>Questions then go through it with your own login and count toward your Claude plan.</small>
          </p>
        )}
        {!saysWho && <div className="tiny mute mt-2">Plain words are fine: "spy dump 2% before noon?", "what if I bought calls at the open instead".</div>}

        <section className="mt-14" data-testid="recent">
          <div className="mb-2 flex items-baseline justify-between gap-4">
            <h2 className="kicker">Recent research</h2>
            {list.length > 0 && <Link className="link tiny" to="/library" data-testid="all-research">All research</Link>}
          </div>
          {entries.isError && <Problem>The research library could not be read ({(entries.error as Error)?.message}). Questions can still be asked.</Problem>}
          <Loading loading={entries.isLoading || (entries.isFetching && entries.isPlaceholderData)} text="Reading the research library…">
            {list.length > 0 && (
              <div className="v12-rows">
                {list.map((e) => <EntryRow key={e.ref} e={e} fresh={fresh.has(e.ref)} />)}
              </div>
            )}
          </Loading>
          {entries.isSuccess && list.length === 0 && <p className="v12-empty">Nothing has been researched yet. Ask a question above, or try one of these.</p>}
          {firstUse && (starters.data || []).length > 0 && (
            <div className="qlist mt-3" data-testid="starters">
              {(starters.data || []).slice(0, 3).map((s) => (
                <button key={s.text} className="qrow" onClick={() => ask(s.text)} disabled={busy || blocked} data-testid="starter">
                  <span className="q">{s.text}</span>
                </button>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}

export default Home;

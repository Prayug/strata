/* The first screen (route "/"): one question box and the newest research, one line each.
   Who answers a question: GET /api/ask/status. When Claude Code is the chosen engine and ready, Enter starts a
   conversation with it (POST /api/ask, then /c/<conversation>). When it is chosen but not ready, the page says what is
   wrong and what to do, and sends nothing. Otherwise (not chosen, the status route failing, or no answer within 1.5 s)
   Enter does exactly what the V8 home page did: a notebook (startNotebook), then /ask/<id>. Browser tests rely on that.
   V12.1: when what is wrong is that Claude Code is not signed in, and the server can open its sign-in here, the problem
   line offers "Sign in to Claude" and "Check again" (SignIn.tsx).
   V13: under the box, "What can I ask?": one line for each thing Strata can do, each with a question that can be run as it
   is (a click puts it in the box; Enter asks it) and, where there is one, the page that does it without a conversation.
   The futures question fits the stored sample (current NQ, ES, RTY and YM contracts, one recent quarter of trade dates). */
import { useQuery } from "@tanstack/react-query";
import { ArrowUp, Loader2 } from "lucide-react";
import { useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { api, queryClient } from "@/lib/api";
import { startNotebook } from "@/pages/v8/data";
import { askClaudeCode, askStatus, useAskStatus, useChooseClaudeCode, useEntries, useLibraryLive, type AskStatus } from "./api";
import { SignInClaude } from "./SignIn";
import { EntryRow, Loading, Problem } from "./ui";

/** What Strata can do, each with a question it can answer as written. Kept short: the page must stay calm. The futures line
    is shown only when the futures sample is stored (r1 triage B4: a first launch promised futures it did not have). */
const CAN: { what: string; q: string; page?: { to: string; label: string } }[] = [
  { what: "Ask how the price behaved", q: "How often does SPY close above its open after a gap down of 0.5% or more?" },
  { what: "Test an options strategy", q: "Backtest buying a 0DTE SPY call at the money at 10:00 and selling it at 15:30." },
  { what: "Look at the long run", q: "How often did SPY finish a calendar year higher than it began?" },
  { what: "Test a futures strategy on the stored sample",
    q: "Test NQ: trade a break of the 09:30 to 10:00 opening range either way, 20-point stop, 40-point target, out by 16:00.",
    page: { to: "/futures", label: "Futures page" } },
  { what: "Check a strategy against account rules",
    q: "Buy ES at 09:30 with a 6-point stop and a 12-point target: would its trades have passed a $50,000 account with a $3,000 target and a $2,000 trailing drawdown?",
    page: { to: "/account", label: "Account rules page" } },
  { what: "See what the research lab tried", q: "What has the research lab tested so far, and did anything hold up?",
    page: { to: "/discover", label: "Lab findings page" } },
];

type Cov = { symbol: string; synthetic: boolean; options?: { resolution?: string } | null; daily?: { first?: string } | null; intraday?: Record<string, { first?: string }> | null; option_trades?: { first?: string } | null };
const year = (d?: string | null) => (d && /^\d{4}/.test(d) ? d.slice(0, 4) : null);
const and = (xs: string[]) => (xs.length <= 1 ? xs.join("") : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`);

/** What history is stored, in one sentence, from the data folder itself (GET /api/data/coverage): how far back each symbol's
    daily prices go (SPY 1993, QQQ 1999, IWM 2000 in the full store), since when minute bars and option trades are stored, and
    the futures sample only when it is loaded. Until the coverage is known nothing about years is claimed. */
export function storedHistory(cov: Cov[] | undefined, futuresLoaded: boolean | undefined, futuresRoots?: string[]): string {
  const real = (cov ?? []).filter((r) => !r.synthetic && ["SPY", "QQQ", "IWM"].includes(r.symbol))
    .sort((a, b) => ["SPY", "QQQ", "IWM"].indexOf(a.symbol) - ["SPY", "QQQ", "IWM"].indexOf(b.symbol));
  const parts: string[] = [];
  const daily = real.filter((r) => year(r.daily?.first)).map((r) => `${r.symbol} since ${year(r.daily?.first)}`);
  if (daily.length) parts.push(`daily prices of ${and(daily)}`);
  const minute = real.map((r) => year(r.intraday?.["1m"]?.first)).filter(Boolean).sort()[0];
  if (minute) parts.push(`minute by minute since ${minute}`);
  const trades = real.map((r) => year(r.option_trades?.first)).filter(Boolean).sort()[0];
  if (trades) parts.push(`real option trades since ${trades}`);
  // V13 final walk: the list was fixed text and left out MYM, which was stored; it is now the roots of the futures contracts stored
  // (the server's overview), and without that list it names none
  if (futuresLoaded) parts.push(futuresRoots?.length ? `a short recent sample of ${and(futuresRoots)} futures` : "a short recent sample of futures");
  if (!parts.length) return "Questions are answered from the market history stored on this computer.";
  return `Questions are answered from stored history: ${and(parts)}.`;
}

/** The roots of the futures contracts stored (not the spot crypto series), in the server's order of instruments. */
export function futuresRoots(o: { instruments?: { root: string }[]; series?: { root?: string; kind?: string }[] } | undefined): string[] {
  const held = new Set((o?.series ?? []).filter((x) => x.kind === "contract" && x.root).map((x) => x.root as string));
  const order = (o?.instruments ?? []).map((i) => i.root);
  return [...order.filter((r) => held.has(r)), ...[...held].filter((r) => !order.includes(r)).sort()];
}

/** True when intraday option prices can only come from recorded trades: option trades are stored, and the stored option
    quotes (bid and ask) are end-of-day only or absent. A 0DTE backtest then cannot know the spread it would have paid. */
export function intradayWithoutQuotes(cov: Cov[] | undefined): boolean {
  const real = (cov ?? []).filter((r) => !r.synthetic && r.option_trades?.first);
  return real.length > 0 && real.every((r) => !r.options || String(r.options.resolution || "").toUpperCase() === "EOD");
}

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
  const box = useRef<HTMLTextAreaElement>(null);
  // a starting question goes into the box rather than straight to the assistant: it can be read and changed first
  const fill = (q: string) => {
    setText(q);
    requestAnimationFrame(() => { const el = box.current; if (el) { el.focus(); el.setSelectionRange(q.length, q.length); } });
  };
  const status = useAskStatus();
  const choose = useChooseClaudeCode();
  const entries = useEntries({ limit: 12 });
  // whether the futures sample is stored (the same request and key as the Futures page); no answer means nothing is said
  const futures = useQuery({ queryKey: ["v13-futures", "overview"], queryFn: () => api.get<{ loaded: boolean; instruments?: { root: string }[]; series?: { root?: string; kind?: string }[] }>("/api/futures/overview"), retry: false, staleTime: 30_000 });
  const cov = useQuery({ queryKey: ["coverage"], queryFn: () => api.get<Cov[]>("/api/data/coverage"), staleTime: 60_000 });
  const fresh = useLibraryLive();
  const list = (entries.data?.entries ?? []).slice(0, 12);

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
        <p className="lede mt-4 max-w-[620px]" data-testid="stored-history">{storedHistory(cov.data, futures.data?.loaded, futuresRoots(futures.data))}</p>
        <div className="ask mt-9">
          <textarea ref={box} autoFocus rows={2} value={text} onChange={(e) => setText(e.target.value)} placeholder="How often does SPY recover after a 1% down day?"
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

        <section className="mt-12" data-testid="can" aria-labelledby="can-h">
          <h2 className="kicker mb-2" id="can-h">What can I ask?</h2>
          <ul className="v12-can">
            {CAN.filter((c) => c.page?.to !== "/futures" || futures.data?.loaded).map((c) => (
              <li key={c.what} data-testid="can-row">
                <span className="w">{c.what}</span>
                <button className="q" onClick={() => fill(c.q)} aria-label={`Put this question in the box: ${c.q}`} data-testid="can-question">{c.q}</button>
                {c.page ? <Link className="p" to={c.page.to} data-testid="can-page">{c.page.label}</Link> : <span className="p" />}
              </li>
            ))}
          </ul>
          <p className="tiny mute mt-2" data-testid="can-note">
            A question goes into the box above; press Enter to ask it, or change it first.
            {intradayWithoutQuotes(cov.data) && " Intraday option prices are recorded trades, with no bid and ask, so the spread a 0DTE fill would have paid is not known: a backtest charges the slippage it is given instead."}
            {futures.data && (futures.data.loaded
              ? " The futures sample is short, so a futures answer says what happened in those few sessions, not what usually happens."
              : <> No futures are stored in this data folder yet: the <Link className="link" to="/futures">Futures page</Link> loads a short sample.</>)}
          </p>
        </section>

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
          {entries.isSuccess && list.length === 0 && <p className="v12-empty">Nothing has been researched yet. Ask a question above, or start from one of the questions under it.</p>}
        </section>
      </div>
    </div>
  );
}

export default Home;

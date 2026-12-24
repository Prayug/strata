/* A conversation with Claude Code (/c/:sid): each question, its answer and what it calculated, and at the bottom, always in reach,
   the box for the next question. */
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { askAgainWhoAnswers, checkClaudeAgain } from "@/pages/v12/api";
import { plural, when } from "@/pages/v12/format";
import { AskBox, newRequest } from "../AskBox";
import { useTalk } from "./live";
import { useStand } from "./stand";
import { namedIn, TurnView } from "./Turn";
import "./conversation.css";

export default function Conversation() {
  const { sid } = useParams();
  return <Talk key={sid} sid={sid} />;
}

function Talk({ sid }: { sid: string | undefined }) {
  const talk = useTalk(sid);
  const { data, turns, running } = talk;
  const page = useRef<HTMLDivElement>(null);
  const { away, toEnd } = useStand(page, sid, !!data, running);
  const [problem, setProblem] = useState<string | null>(null);
  const results = useMemo(() => [...new Set(turns.flatMap((t) => [...(t.rests_on ?? []), ...namedIn(t.question), ...t.results]))], [turns]);
  // what stood in the conversation before each question
  const before = useMemo(() => { const seen: string[] = []; return turns.map((t) => { const was = [...new Set([...seen, ...namedIn(t.question)])]; seen.push(...was, ...t.results); return was; }); }, [turns]);

  // an answer that failed because the program is gone or signed out: the line under the box is to say so at once
  const lost = turns[turns.length - 1]?.error?.kind;
  useEffect(() => { if (lost === "not_signed_in" || lost === "not_found") checkClaudeAgain().catch(() => {}); }, [lost, turns.length]);

  // a refused question may have been refused because another reader was chosen meanwhile, in another window: who answers is read again
  const ask = async (text: string, request: string) => { setProblem(null); toEnd(); try { await talk.ask(text, request); } catch (e) { void askAgainWhoAnswers(); throw e; } toEnd(); };
  const again = async (question: string) => { try { await ask(question, newRequest()); } catch (e) { setProblem((e as Error).message); } };
  const stop = async () => { setProblem(null); try { await talk.stop(); } catch (e) { setProblem(`It could not be stopped. ${(e as Error).message}`); } };

  if (!data) {
    return (
      <div className="pg" data-testid="conversation">
        {talk.problem ? <><h1 className="pg-h">This conversation could not be read</h1><p className="pg-sub" role="alert">{talk.problem.message} Every conversation is in <Link to="/library?kind=conversation">the Library</Link>.</p></>
          : <p className="note" aria-busy>Reading the conversation…</p>}
      </div>
    );
  }
  return (
    <div className="pg cv" data-testid="conversation" ref={page}>
      <h1 className="cv-top" data-testid="conversation-meta">A conversation with Claude Code{data.created && <span>started {when(data.created)}</span>}{turns.length > 1 && <span>{plural(turns.length, "question")}</span>}</h1>
      {/* the heading has the focus when the page opens: the next stop leads past the whole conversation */}
      <a href="#next-question" className="skip-link" onClick={(e) => { e.preventDefault(); page.current?.querySelector("textarea")?.focus(); }}>Write the next question</a>
      {turns.length === 0 && <p className="note">Nothing has been asked here yet.</p>}
      {turns.map((t, i) => (
        <TurnView key={t.n} turn={t} last={i === turns.length - 1} results={results} earlier={before[i]} later={turns.slice(i + 1).some((x) => x.question === t.question)}
          busy={running} stopping={talk.stopping} onStop={stop} onAgain={() => void again(t.question)} />
      ))}
      <div className="cv-ask" data-testid="follow-up">
        {talk.problem && <p className="note warn" role="alert" data-testid="conversation-unreachable">Strata's engine is not answering. What stands here is kept, and it is asked again every few seconds.</p>}
        {problem && <p className="note warn" role="alert" data-testid="follow-up-problem">{problem}</p>}
        {running && away && <p className="note"><button className="lnk" onClick={toEnd} data-testid="to-the-end">Go to the answer that is being written</button></p>}
        <AskBox draft={`c:${sid}`} testid="follow-up-ask" onClaude={ask} placeholder={turns.length ? "Ask the next question: why, on which days, the same with one thing changed" : "Ask a question"} />
      </div>
    </div>
  );
}

/* The first page: where to type, what the stored history can answer, how to go on with the last investigation, and questions
   that are ready to run. The ready ones are plans the server writes from what is stored (GET /api/plan/starters): they need no
   assistant, and each can be changed before it runs. */
import { useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "@/lib/api";
import { ago } from "@/lib/format";
import { noNumber, typedNumber } from "@/lib/typed";
import { askClaudeCode, useAskStatus, useEntries, useLibraryLive, type Entry } from "@/pages/v12/api";
import { date, listed } from "@/pages/v12/format";
import { Problem } from "@/pages/v12/ui";
import { startNotebook } from "@/pages/v8/data";
import { AskBox, type AskBoxHandle } from "./AskBox";
import { useOverview, type Overview } from "./futures/api";
import { aboutFutures, futuresPlan } from "./futures/read";
import { Fields, type Field } from "./Fields";
import { accountOf, accountRow, futuresRow, opens } from "./ready";
import { useRun } from "./run";
import { Running } from "./Running";
import "./home.css";

export interface Starter { id: string; question: string; fields: Field[]; plans: number; ready: boolean; why_not: string | null; from: string | null; to: string | null; sessions: number | null }
type Span = [string, string, number | null];
export interface Starters { groups: { id: string; label: string; items: Starter[] }[]; stored: Record<string, { daily?: Span; minutes?: Span; options?: Span }> }
export interface BuiltStarter { id: string | null; question: string; plans: any[]; labels: string[] | null; values: Record<string, any> }


/** What is stored, one fact a line: "SPY by the minute since 3 Jan 2023; option trades since 2 Jan 2025". */
export function storedLines(stored: Starters["stored"] | undefined, futures: string[]): string[] {
  const out: string[] = [];
  for (const [sym, h] of Object.entries(stored ?? {})) {
    const parts = [h.daily && (!h.minutes || h.daily[0] < h.minutes[0]) ? `daily since ${date(h.daily[0])}` : "", h.minutes ? `by the minute since ${date(h.minutes[0])}` : "",
      h.options ? `option trades since ${date(h.options[0])}` : ""].filter(Boolean);
    if (parts.length) out.push(`${sym} ${listed(parts)}`);
  }
  if (futures.length) out.push(`${listed(futures)} futures, one short sample`);
  return out;
}

const roots = (o?: Overview) => {
  const held = new Set((o?.series ?? []).filter((x) => x.kind === "contract" && x.root).map((x) => x.root as string));
  return (o?.instruments ?? []).map((i) => i.root).filter((r) => held.has(r));
};

export default function Home() {
  const nav = useNavigate();
  const box = useRef<AskBoxHandle>(null);
  const starters = useQuery({ queryKey: ["starters"], queryFn: () => api.get<Starters>("/api/plan/starters"), staleTime: 60_000 });
  const futures = useOverview();
  const entries = useEntries({ limit: 12, recent: true });
  const strategies = useEntries({ kind: "backtest", limit: 12, recent: true });      // the newest one can be older than the newest answers of other kinds
  const fresh = useLibraryLive();
  const run = useRun();
  const chosen = useAskStatus().data?.chosen;
  const [unread, setUnread] = useState<string | null>(null);
  const has = futures.data?.loaded ? roots(futures.data) : [];
  const lines = storedLines(starters.data?.stored, has);
  const none = starters.isSuccess && futures.isFetched && lines.length === 0;
  const recent = (entries.data?.entries ?? []).slice(0, 3);
  const tested = (strategies.data?.entries ?? []).filter((e) => e.kind === "backtest" && e.status === "confirmed"), last = tested[0], row = futuresRow(has[0]);

  const ask = async (text: string, request: string) => { const r = await askClaudeCode(text, null, request); nav(`/c/${r.conversation}`); };
  // without an assistant a question is read as one of the ready ones, or not at all: where else it could go is the owner's choice
  const read = async (text: string) => {
    setUnread(null);
    const page = opens(text, tested, has[0]);
    if (page) { nav(page); return; }
    if (run.running) throw new Error("The question before this one is still being calculated. This one was not started.");
    const b = await api.post<BuiltStarter>("/api/plan/read", { question: text });
    const plan = b.id ? null : futuresPlan(text, futures.data ?? (await futures.refetch()).data);      // or one of the Futures page's own questions
    if (!b.id && !plan) { setUnread(text); throw new Error("Strata's own reader knows its ready questions and those of the Futures page, also with other numbers in them, but not this one."); }
    if (!(await run.start("typed", () => ({ plans: plan ? [plan] : b.plans, labels: b.labels, question: text })))) throw new Error("It was not answered.");
  };

  return (
    <div className="pg home" data-testid="home">
      <h1 className="home-h">What do you want to know?</h1>
      <AskBox ref={box} big autoFocus draft="home" testid="home-ask" onClaude={ask} onOther={read}
        placeholder="How often did SPY's opening five-minute candle predict the rest of the day?" />
      {run.running === "typed" && <Running />}
      {unread && <p className="who" data-testid="unread">{aboutFutures(unread, futures.data) && (has.length ? <>On <Link to="/futures">Futures</Link> you can ask about {listed(has)} by filling in fields: levels, sessions, breakouts and single trades. </> : <>No futures prices are stored on this Mac yet: <Link to="/futures">Futures</Link> says how to add them. </>)}Others may read it as it is: Claude Code, {chosen ? "once it is signed in and ready" : "if you choose it above"}, or <button className="lnk" onClick={async () => nav(await startNotebook(unread))} data-testid="ask-notebook">an older notebook</button>, which searches for patterns by itself.</p>}
      {run.at === "typed" && <Problem testid="home-run-error">{run.error}</Problem>}

      {none ? <NoData sample={!!futures.data?.sample?.files} /> : lines.length > 0 && (
        <p className="home-data" data-testid="stored-history"><b>Stored on this Mac</b> {lines.join(" · ")}. <Link to="/data">See the data</Link></p>
      )}

      {recent.length > 0 && (
        <section data-testid="recent">
          <h2 className="home-sec">Continue <Link to="/library" data-testid="all-research">Everything in the Library</Link></h2>
          <ul className="goon">{recent.map((e) => <GoOn key={e.ref} e={e} fresh={fresh.has(e.ref)} />)}</ul>
        </section>
      )}
      {entries.isError && <Problem>The Library could not be read ({(entries.error as Error)?.message}). Questions can still be asked.</Problem>}

      {starters.isError && <Problem error={starters.error} what="The ready questions could not be read." />}
      {!none && starters.data && (
        <section data-testid="ready">
          <h2 className="home-sec">Ready questions <span>They run on this Mac and need no assistant.</span></h2>
          {starters.data.groups.map((g) => (
            <div key={g.id} className="ready" data-testid={`ready-${g.id}`}>
              <h3>{g.label}</h3>
              <ul>{g.items.map((s) => <Ready key={s.id} s={s} run={run} />)}</ul>
            </div>
          ))}
          <div className="ready" data-testid="ready-futures">
            <h3>Trade futures history</h3>
            <ul>
              <li className="ready-row">
                <Link className="q" to="/futures">{row.question}{row.more && <small>{row.more}</small>}</Link>
                <Link className="go2" to="/futures">Open Futures</Link>
              </li>
            </ul>
          </div>
          <div className="ready" data-testid="ready-account">
            <h3>Check an account</h3>
            <ul>
              <li className="ready-row">
                {last
                  ? <><Link className="q" to={accountOf(last)}>{accountRow(last.title)}</Link><Link className="go2" to={accountOf(last)}>Open Account rules</Link></>
                  : <><span className="q off">Test a strategy first; its trades can then be checked against an account's profit target, drawdown and daily limit.</span><span /></>}
              </li>
            </ul>
          </div>
        </section>
      )}
    </div>
  );
}

/** The last things asked, each with the one line that says how it came out. */
function GoOn({ e, fresh }: { e: Entry; fresh: boolean }) {
  const said = e.status === "withheld" ? "Withheld: its two calculations did not agree, so no figure is given." : e.figure || e.headline;
  return (
    <li data-testid="entry" data-fresh={fresh || undefined}>
      <Link to={e.href}><b>{e.title || "(no question recorded)"}</b><time>{ago(e.created)}</time>{said && <span>{said}</span>}</Link>
    </li>
  );
}

/** One ready question: Run answers it as written, "Change it first" opens its fields in place. */
function Ready({ s, run }: { s: Starter; run: ReturnType<typeof useRun> }) {
  const [open, setOpen] = useState(false);
  const [values, setValues] = useState<Record<string, any>>({});
  const [question, setQuestion] = useState(s.question);
  const [problem, setProblem] = useState<string | null>(null);
  const seq = useRef(0);
  const mine = run.running === s.id;
  const number = (f: Field) => ["percent", "dollars", "points", "int", "number"].includes(f.type);
  const build = (v: Record<string, any>) => api.post<BuiltStarter>(`/api/plan/starters/${s.id}`, { values: Object.fromEntries(Object.entries(v).map(([k, x]) => [k, s.fields.some((f) => f.key === k && number(f)) ? typedNumber(String(x)) ?? x : x])) });
  const change = async (key: string, value: any) => {
    const v = { ...values, [key]: value };
    setValues(v);
    if (run.at === s.id) run.clear();
    const n = ++seq.current;       // the answer of an older change never replaces a newer one
    const off = s.fields.find((f) => number(f) && String(v[f.key] ?? "").trim() && typedNumber(String(v[f.key])) === null);
    if (off) { setProblem(`${off.label}: ${noNumber(String(v[off.key]))}`); return; }
    try { const b = await build(v); if (n === seq.current) { setQuestion(b.question); setProblem(null); } }
    catch (e) { if (n === seq.current) setProblem((e as Error).message); }
  };
  const go = () => run.start(s.id, async () => { const b = await build(values); return { plans: b.plans, labels: b.labels, question: b.question }; });
  return (
    <li className="ready-row" data-testid="ready-row" data-id={s.id} data-open={open || undefined}>
      <span className={s.ready ? "q" : "q off"} data-testid="ready-question">{question}{!s.ready && <small>{s.why_not}</small>}</span>
      {s.ready && (
        <span className="ready-do">
          <button className="lnk quiet" onClick={() => setOpen(!open)} aria-expanded={open} data-testid="ready-change">{open ? "Close" : "Change it first"}</button>
          <button className="btn2" onClick={go} disabled={!!run.running || !!problem} data-testid="ready-run">{mine ? "Running…" : s.plans > 1 ? `Run all ${s.plans}` : "Run"}</button>
        </span>
      )}
      {run.at === s.id && <p className="fld-problem ready-why" role="alert" data-testid="ready-run-error">{run.error}</p>}
      {open && (
        <div className="ready-edit" data-testid="ready-edit">
          <Fields fields={s.fields} values={values} onChange={change} disabled={mine} />
          {problem && <p className="fld-problem" role="alert" data-testid="ready-problem">{problem}</p>}
          <p className="mute">Times are New York time.{s.from && s.to && ` Stored history: ${date(s.from)} to ${date(s.to)}.`}</p>
        </div>
      )}
      {mine && <Running />}
    </li>
  );
}

function NoData({ sample }: { sample: boolean }) {
  return (
    <section className="nodata" data-testid="no-data">
      <h2>There is no market history on this Mac yet</h2>
      <p>Strata answers only from prices stored here, so nothing can be calculated until some are. Choose one:</p>
      <ul>
        {sample && <li><Link className="btn2" to="/futures">Load the futures sample</Link><span>A few months of index futures by the minute, already in your data folder. Nothing is downloaded.</span></li>}
        <li><Link className="btn2" to="/data?tab=free">Get free price history</Link><span>Daily prices, and recent minute bars, of SPY and others from a free source. You see what will be fetched first.</span></li>
        <li><Link className="btn2" to="/data?tab=import">Import your own files</Link><span>Files you already have. They stay on this Mac.</span></li>
      </ul>
    </section>
  );
}


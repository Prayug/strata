/* Futures (/futures): four questions that need no assistant, their numbers as fields and in the address, what a distance is in
   dollars, and what the engine would calculate; then the same in one's own words, and what is stored. A question is checked by the
   engine while it is written (POST /api/plan/check) and answered on a result page like any other. */
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Failed } from "@/components/common";
import { ago } from "@/lib/format";
import { askClaudeCode, useEntries } from "@/pages/v12/api";
import { date, dateRange, int, moneySigned, plural, moneyEach } from "@/pages/v12/format";
import { AskBox, type AskBoxHandle } from "../AskBox";
import { useChoice, useRested } from "../choice";
import { FieldBox } from "../Fields";
import { Fold } from "../Fold";
import { checkPlan, type CheckAnswer } from "../plan/send";
import { useRun } from "../run";
import { useLoadSample, useOverview, type Overview } from "./api";
import { Import } from "./Import";
import { Running } from "../Running";
import { useWho } from "../who";
import { askedOf, BACK, barSizes, besideDays, CLOCKS, defaultsOf, dollarsOf, fieldOf, FORMS, inAddress, inSteps, keysOf, num, NY, otherClock, RANGES, sentence, SESSIONS, SIDES, spanOf, symbolsOf, unread, valuesOf, WEEKDAYS, type FormId } from "./forms";
import { ASK_LIKE, futuresPlan, ownExamples } from "./read";
import { Clocks, Contracts, Limits, Stored } from "./Stored";
import "./futures.css";

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

export default function FuturesPage() {
  const q = useOverview(), o = q.data;
  return (
    <div className="pg fut" data-testid="futures-page">
      <h1 className="pg-h">Futures</h1>
      {q.isError ? <Failed what="What is stored of futures could not be read." error={q.error} again={() => q.refetch()} />
        : !o ? <p className="pg-sub" role="status">Reading what is stored…</p>
        : <Page o={o} />}
    </div>
  );
}

function Page({ o }: { o: Overview }) {
  const load = useLoadSample();
  const roots = symbolsOf(o);
  return (
    <>
      {roots.length ? <Lead o={o} /> : <NothingStored o={o} load={load} />}
      {load.isSuccess && (
        <p className="fut-done" role="status" data-testid="futures-sample-done">
          The sample is loaded: {plural(load.data.datasets_written, "series", "series")} written ({int(load.data.new)} new){load.data.roots?.length ? `, of ${load.data.roots.join(", ")}` : ""}. Nothing else was changed.
        </p>
      )}
      <Ask o={o} off={roots.length ? null : o.sample.present ? "Load the sample first; then this can run." : "There are no bars to run it on yet."} />
      {roots.length > 0 && <><OwnWords o={o} /><Practise /><Earlier roots={o.instruments.map((i) => i.root)} /></>}
      <div className="folds">
        <Fold plain q="When Asia, London and New York trade, on your clock" testid="futures-sessions"><Clocks o={o} /></Fold>
        {o.series.length > 0 && <Fold plain q={`What is stored (${plural(o.series.length, "series", "series")}), and what was found in it`} testid="futures-stored"><Stored o={o} /></Fold>}
        <Fold plain q="What these bars can answer, and what they cannot" testid="futures-limits"><Limits o={o} /></Fold>
        <Fold plain q="What a point is worth on each contract" testid="futures-instruments"><Contracts o={o} /></Fold>
        <Fold q="Add bars of your own" testid="futures-import-section" id="import" open={!roots.length && !o.sample.present}><Import o={o} /></Fold>
      </div>
    </>
  );
}

/** What there is to ask, in one sentence, and how much it can prove. */
function Lead({ o }: { o: Overview }) {
  const held = symbolsOf(o).filter((s) => !s.from).map((s) => s.root), s = spanOf(o, held[0]);
  if (!s) return null;
  const short = s.dates < o.short_history_dates;
  return (
    <p className="pg-sub" data-testid="futures-lead">
      {held.join(", ").replace(/, ([^,]*)$/, " and $1")} by the minute, {dateRange(s.first, s.last)}: {int(s.dates)} trading days.
      {short && " That is one stretch of one market. It shows how a rule behaved in these weeks, not that it works."}
    </p>
  );
}

/** The way to Blind Replay from the page a futures trader is on. */
const Practise = () => (
  <section className="fut-practice" data-testid="futures-practice">
    <p><b>Practice a hidden session</b><span>See one past day up to a moment, decide, then watch what happened. Afterwards your picks are held against a coin flip.</span></p>
    <Link className="btn2" to="/practice">Practice</Link>
  </section>
);

function NothingStored({ o, load }: { o: Overview; load: ReturnType<typeof useLoadSample> }) {
  const s = o.sample;
  return (
    <section className="fut-none" data-testid="futures-sample">
      <h2>No futures prices are stored on this Mac yet</h2>
      {s.present ? (
        <>
          <p>A sample is in your data folder: {s.roots.join(" and ")} by the minute, collected once from CNBC’s charts on 11 December 2026 for personal research.</p>
          <p className="fut-what">Loading it reads those {plural(s.files, "file")} and adds their bars to your market history as series of their own. Nothing is downloaded and nothing you have is changed.</p>
          <button className="btn2 main" onClick={() => load.mutate()} disabled={load.isPending} data-testid="futures-sample-load">{load.isPending ? "Loading…" : "Load the sample"}</button>
          {load.isError && <p className="fld-problem" role="alert">{(load.error as Error).message} Nothing was changed.</p>}
        </>
      ) : <p title={`A sample would be looked for in ${s.folder}`}>Strata does not fetch futures prices by itself. Bars by the minute that you have bought, or exported from your trading program, can be added below: any table with a time, open, high, low and close.</p>}
    </section>
  );
}

/* ------------------------------------------------------------------------------------------------ the four questions */
function Ask({ o, off }: { o: Overview; off: string | null }) {
  const { params, set, later, resting } = useChoice();
  const form = (FORMS.find(([f]) => f === params.get("do"))?.[0] ?? "first") as FormId;
  const v = valuesOf(form, params, o);
  const run = useRun();
  const [check, setCheck] = useState<{ of: string; answer: CheckAnswer } | null>(null);
  const bad = unread(form, v), wrong = Object.keys(bad).length > 0;
  const span = spanOf(o, v.symbol, v.bars);
  const plan = useMemo(() => (wrong ? null : askedOf(form, v, o)), [form, JSON.stringify(v), wrong, span?.first]); // eslint-disable-line react-hooks/exhaustive-deps
  const now = JSON.stringify(plan), rested = useRested(now, resting);
  useEffect(() => {
    if (off || !plan || rested !== now) return;
    let live = true;
    const t = setTimeout(() => { checkPlan(plan).then((answer) => live && setCheck({ of: now, answer })).catch(() => { /* Run says it, in the engine's words */ }); }, 250);
    return () => { live = false; clearTimeout(t); };
  }, [rested, now, off]); // eslint-disable-line react-hooks/exhaustive-deps

  const answer = check?.of === now ? check.answer : null;
  const refused = answer?.valid === false ? (answer.problems.length ? answer.problems : [{ path: "", message: answer.message }]) : [];
  const about = new Set(refused.map((p) => fieldOf(form, p.path)).filter(Boolean));
  const base = defaultsOf(form, o), i = o.instruments.find((x) => x.root === v.symbol), d = dollarsOf(form, v, i);
  const busy = run.running !== null;
  const put = (k: string, x: string) => { run.clear(); later({ [k]: inAddress(form, o, k, x) }); };
  const pick = (k: string, x: string) => { run.clear(); set({ [k]: inAddress(form, o, k, x) }); };
  const start = () => plan && void run.start(form, () => ({ plans: [plan], question: sentence(form, v) }));

  const field = (k: string, label: string, type: "number" | "int" | "time" | "date" | "dollars", more: { after?: string; note?: React.ReactNode; placeholder?: string } = {}) => (
    <FieldBox key={k} label={label} type={type} value={v[k]} onChange={(x) => put(k, x)} before={type === "dollars" ? "$" : undefined} after={more.after} placeholder={more.placeholder}
      note={bad[k] ?? more.note} problem={!!bad[k] || about.has(k)} testid={`futures-${k}`} dataPath={k} />
  );
  const choice = (k: string, label: string, choices: [string, string][], note?: React.ReactNode) => (
    <FieldBox key={k} label={label} type="choice" value={v[k]} onChange={(x) => pick(k, x)} choices={choices} note={bad[k] ?? note} problem={about.has(k)} testid={`futures-${k}`} dataPath={k} />
  );
  // the dates start at what is stored; put back there, or emptied, they mean every stored day again
  const day = (k: "from" | "to", label: string) => {
    const edge = span ? (k === "from" ? span.first : span.last) : "";
    return <FieldBox key={k} label={label} type="date" value={v[k] || edge} onChange={(x) => put(k, x === edge ? "" : x)} note={v[k] && edge ? `stored ${k === "from" ? "from" : "to"} ${date(edge)}` : null} problem={about.has(k)} testid={`futures-${k}`} dataPath={k} />;
  };
  const several = (k: string, label: string, choices: [string, string][], all: boolean, note?: string | null) => {
    const on = v[k] ? v[k].split(",") : all ? choices.map(([c]) => c) : [];
    const flip = (c: string) => { const next = choices.map(([x]) => x).filter((x) => (x === c ? !on.includes(x) : on.includes(x))); pick(k, all && next.length === choices.length ? "" : next.join(",")); };
    return (
      <div className="fld" role="group" aria-label={label} data-path={k}>
        <span className="fld-l">{label}</span>
        <span className="opts">{choices.map(([c, w]) => <button key={c} type="button" aria-pressed={on.includes(c)} onClick={() => flip(c)} disabled={all && on.length === 1 && on.includes(c)}>{w}</button>)}</span>
        {(bad[k] ?? note) && <small data-testid={`futures-${k}-note`}>{bad[k] ?? note}</small>}
      </div>
    );
  };
  const contract = choice("symbol", "Contract", (off ? [{ root: v.symbol, from: null }] : symbolsOf(o)).map((s) => [s.root, s.from ? `${s.root} (${s.from}’s prices)` : s.root]), i ? `${moneyEach(i.point_value)} a point` : null);
  const entry = <span className="fut-at" key="at">{field("at", "Enter at", "time", { note: span && otherClock(v.at, v.clock, v.from || span.first, v.to || span.last) })}{choice("clock", "Clock", CLOCKS)}</span>;
  const side = [choice("side", "Side", form === "first" ? [...SIDES.slice(0, 2), ["both", "Each by itself"], SIDES[2]] : SIDES), v.side === "random" && field("seed", "Seed", "int", { note: "the same seed, the same coin" })];
  /** what a distance is worth, and the distance itself where the contract cannot have the one typed */
  const worth = (k: string, dollars: number | null | undefined) => {
    if (dollars == null || !i) return form === "test" ? "none" : null;
    const typed = num(v[k])!, had = inSteps(typed, i.tick_size);
    return `${moneyEach(dollars)}${form === "test" ? "" : " a contract"}${had === typed ? "" : typed < i.tick_size ? `, less than one step of ${v.symbol}, ${i.tick_size}` : `, taken as ${had}: ${v.symbol} moves in steps of ${i.tick_size}`}`;
  };
  const levels = [
    field("target", "Target", "number", { after: "points", placeholder: "none", note: worth("target", d?.target) }),
    field("stop", "Stop", "number", { after: "points", placeholder: "none", note: worth("stop", d?.stop) }),
  ];
  const until = (label: string) => field("until", label, "time", { note: span && otherClock(v.until, NY, span.last, span.last) });

  return (
    <section className="fut-ask" data-testid="futures-run" data-form={form}>
      <div className="opts big" role="tablist" aria-label="What to ask">
        {FORMS.map(([f, label]) => <button key={f} role="tab" aria-selected={form === f} aria-pressed={form === f} onClick={() => { run.clear(); set({ do: f === "first" ? null : f }); }} data-testid={`futures-form-${f}`}>{label}</button>)}
      </div>
      <h2 className="fut-q" data-testid="futures-question">{sentence(form, v)}</h2>

      <div className="flds" data-testid="futures-fields">
        {form === "sessions" && several("windows", "Sessions", SESSIONS, false)}
        {contract}
        {form === "first" && <>{entry}{side}{levels}{until("Followed until")}</>}
        {form === "test" && <>{field("contracts", "Contracts", "int")}{entry}{side}{levels}{until("Flat by")}</>}
        {form === "break" && <>
          {choice("range", "The range of", RANGES)}
          {v.range === "ny" && field("mins", "Minutes from 09:30", "int")}
          {choice("breaks", "Broken at", [["either", "Either end"], ["high", "Its high"], ["low", "Its low"]])}
          {field("go", "Goes on by", "number", { after: "points", note: i && (num(v.go) ?? 0) > 0 ? `${moneyEach(inSteps(num(v.go)!, i.tick_size) * i.point_value)} a contract` : null })}
          {choice("back", "Before it is back at", BACK)}
          {v.back === "distance" && field("backby", "Back by", "number", { after: "points" })}
          {choice("begin", "Counting from", [["break_bar", "The bar that breaks it"], ["after_break_bar", "The bar after it"]], v.begin === "break_bar" ? null : "what the breaking bar itself did is not looked at")}
          {until("Watched until")}
        </>}
      </div>
      <div className="flds fut-more">
        {form === "test" && <>
          {field("fee", "Commission a side", "dollars", { placeholder: i ? i.commission_assumed_per_side.toFixed(2) : "", note: v.fee.trim() === "" ? "assumed, not a broker’s quote" : null })}
          {field("slip", "Slippage", "int", { after: "ticks", note: i ? `${moneyEach(i.tick_value)} a tick, on the entry and on a stop` : null })}
        </>}
        {day("from", "From")}
        {day("to", "To")}
        {choice("bars", "Bars", (off ? [1] : barSizes(o, v.symbol)).map((n) => [String(n), n === 60 ? "1 hour" : `${n} min`]))}
        {several("days", "Weekdays", WEEKDAYS, true, besideDays(form, v))}
      </div>

      <div className="fut-go">
        <button className="btn2 main" onClick={start} disabled={busy || !!off || wrong || refused.length > 0} data-testid="futures-run-go">{busy ? "Running…" : "Run it"}</button>
        <p data-testid="futures-money">{off ?? (wrong ? "First put right what is marked above." : d?.won != null && d.won <= 0 ? <>After costs even the target {d.won < -0.004 ? <>loses <b className="down">{moneyEach(-d.won)}</b></> : "pays nothing"}: this trade has nothing to win.</> : d?.even == null ? null : form === "test"
          ? <>After costs a stop is <b className="down">{moneySigned(-d.lost!, true)}</b> and a target <b className="up">{moneySigned(d.won, true)}</b>: the target has to come first {d.even.toFixed(1)}% of the time to break even.</>
          : <>A price without any drift would reach the target first {d.even.toFixed(1)}% of the time.</>)}</p>
        {keysOf(form).some((k) => k !== "symbol" && v[k] !== base[k]) && !busy && <button className="lnk quiet" onClick={() => set(Object.fromEntries(keysOf(form).map((k) => [k, null])))} data-testid="futures-run-reset">Start over</button>}
      </div>
      {refused.length > 0 && <div className="fld-problem" role="alert" data-testid="futures-run-problems">{refused.slice(0, 4).map((p, n) => <p key={n}>{cap(p.message)}</p>)}</div>}
      {run.error && <p className="fld-problem" role="alert" data-testid="futures-run-failure">{run.error} Nothing was saved.</p>}
      {busy && <Running />}
      {answer?.valid && <details className="more fut-reading" data-testid="futures-run-reading"><summary>What exactly it would calculate</summary><p>{answer.reading}</p></details>}
    </section>
  );
}

/* ------------------------------------------------------------------------------------------------ in one's own words */
function examples(o: Overview): string[] {
  const has = new Set(symbolsOf(o).map((s) => s.root)), out: string[] = [];
  if (has.has("NQ")) out.push("When NQ breaks above the Asia high, how often does it go 50 points further before it falls back to the Asia low?", "After a strong London session on NQ, what does New York usually do?");
  if (has.has("ES")) out.push("How long does ES usually take to move 10 points after 09:30?");
  return out.slice(0, 3);
}

function OwnWords({ o }: { o: Overview }) {
  const nav = useNavigate(), box = useRef<AskBoxHandle>(null), run = useRun(), { params } = useChoice(), { who } = useWho();
  // without an assistant: the questions of the forms above, in words. The contract chosen there is the one meant when none is named
  const read = async (text: string) => {
    run.clear();
    if (run.running) throw new Error("The question before this one is still being calculated. This one was not started.");
    const plan = futuresPlan(text, o, params.get("symbol") ?? defaultsOf("first", o).symbol);
    if (!plan) throw new Error("Strata's own reader knows the questions of the four forms above, also with other numbers in them, but not this one.");
    if (!(await run.start("typed", () => ({ plans: [plan], question: text })))) throw new Error("It was not answered.");
  };
  return (
    <section className="fut-words" data-testid="futures-ask">
      <h2 className="home-sec">Or ask in your own words</h2>
      <AskBox ref={box} draft="futures" testid="futures-ask-input" rows={2} placeholder={ASK_LIKE}
        onClaude={async (t, request) => { const r = await askClaudeCode(t, null, request); nav(`/c/${r.conversation}`); }} onOther={read} />
      {run.running && <Running />}
      {run.error && <p className="fld-problem" role="alert" data-testid="futures-typed-failure">{cap(run.error)}</p>}
      <ul className="fut-try" data-testid="futures-examples" aria-label="Examples">{(who.state === "claude" ? examples(o) : ownExamples(o)).map((e) => <li key={e}><button className="lnk quiet" onClick={() => box.current?.fill(e)} data-testid="futures-example">{e}</button></li>)}</ul>
    </section>
  );
}

/** What was asked of futures before, newest first. */
function Earlier({ roots }: { roots: string[] }) {
  const all = useEntries({ limit: 60 }).data?.entries ?? [];
  const mine = all.filter((e) => e.symbol && roots.includes(e.symbol) && e.kind !== "conversation").slice(0, 4);
  if (!mine.length) return null;
  return (
    <section data-testid="futures-earlier">
      <h2 className="home-sec">What you asked before</h2>
      <ul className="goon">{mine.map((e) => <li key={e.ref}><Link to={e.href}><b>{e.title}</b><time>{ago(e.created)}</time><span>{e.figure || e.headline}</span></Link></li>)}</ul>
    </section>
  );
}

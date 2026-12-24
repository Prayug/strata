/* "Change and run again": the plan's own numbers, each with its present value. Only what is changed is sent changed; the list of
   changes is worked out from the two plans, so it is also the proof that everything else stayed as it was. What the plan now
   says is checked while it is edited; Run saves a new result beside this one and opens it. */
import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import type { ResultView } from "@/pages/v12/api";
import { date } from "@/pages/v12/format";
import { useOverview } from "@/app/futures/api";
import { noNumber, typedNumber } from "@/lib/typed";
import { FieldBox, pacific } from "../Fields";
import type { Starters } from "../Home";
import { symbolsOf } from "../futures/forms";
import { changesBetween, groupsWithOwnPeriod, isFutures, periodOf, planFields, refusals, sayValue, symbolsFor, typedQuestion, valueOf, withField, withPeriod, withSymbol, type PlanField } from "../plan/edit";
import { checkPlan, type CheckAnswer, type Plan } from "../plan/send";
import { useRun } from "../run";
import { daysRun, heldOf, openDays } from "./days";

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const canon = (x: unknown) => JSON.stringify(x);

/** What was typed, as the plan's own kind of value: undefined while it does not read as one, null for "none". */
function read(f: PlanField, raw: string): number | string | null | undefined {
  const s = raw.trim();
  if (f.kind === "choice") return raw === "" && f.drop ? null : raw;
  if (f.kind === "clock") { const m = /^(\d{1,2}):(\d{2})$/.exec(s); return m && +m[1] < 24 && +m[2] < 60 ? `${m[1].padStart(2, "0")}:${m[2]}` : undefined; }
  if (s === "") return f.drop ? null : undefined;
  return typedNumber(s) ?? undefined;
}
/** The other coast's clock beside a time of day. */
function otherClock(f: PlanField, shown: string): string | null {
  if (f.kind !== "clock") return null;
  if (!f.zone || f.zone === "America/New_York") { const p = pacific(shown); return p && `New York, ${p}`; }
  const m = /^(\d{1,2}):(\d{2})$/.exec(shown.trim());
  return f.zone === "America/Los_Angeles" && m ? `Pacific, ${String((+m[1] + 3) % 24).padStart(2, "0")}:${m[2]} New York` : f.zone.split("/").pop()!.replace(/_/g, " ");
}

export function Change({ v }: { v: ResultView & { asset_class?: string | null } }) {
  const stored = v.plan && typeof v.plan === "object" && Object.keys(v.plan).length ? (v.plan as Plan) : null;
  const [plan, setPlan] = useState<Plan>(stored ?? {});
  const [typed, setTyped] = useState<Record<string, string>>({});   // exactly what is in a box, while it differs from the plan's own writing
  const [json, setJson] = useState<string | null>(null);             // the plan as text while it is edited as text
  const [bad, setBad] = useState<string | null>(null);
  const [check, setCheck] = useState<{ of: string; answer: CheckAnswer } | null>(null);
  const run = useRun(), overview = useOverview(isFutures(v)).data;
  const held = useQuery({ queryKey: ["starters"], queryFn: () => api.get<Starters>("/api/plan/starters"), staleTime: 60_000, enabled: !isFutures(v) }).data?.stored;
  const fields = useMemo(() => planFields(stored), [stored]);
  const changes = useMemo(() => (stored ? changesBetween(stored, plan) : []), [stored, plan]);
  const now = canon(plan), running = run.running !== null;

  useEffect(() => {
    if (!stored || bad) return;
    let live = true;
    const t = setTimeout(() => { checkPlan(plan).then((answer) => live && setCheck({ of: now, answer })).catch(() => { /* Run says it, with the engine's words */ }); }, 350);
    return () => { live = false; clearTimeout(t); };
  }, [now, bad]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!stored) return <p className="note">This result was saved without its plan, so it cannot be changed here.</p>;
  const answer = check?.of === now ? check.answer : null;
  const edit = (p: Plan) => { setPlan(p); run.clear(); if (json !== null) setJson(JSON.stringify(p, null, 2)); };
  const type = (f: PlanField, raw: string) => {
    setTyped((d) => ({ ...d, [f.key]: raw }));
    const x = read(f, raw);
    if (x !== undefined) edit(withField(plan, f, x));
  };
  const unread = fields.filter((f) => typed[f.key] !== undefined && read(f, typed[f.key]) === undefined);
  const symbols = symbolsFor(isFutures(v), String(plan.symbol ?? stored.symbol ?? ""), overview && symbolsOf(overview).map((s) => s.root));
  const period = periodOf(plan), own = groupsWithOwnPeriod(plan);
  const open = openDays(daysRun(v), isFutures(v) ? heldOf((v as { series?: any }).series, overview?.series) : held?.[String(stored.symbol ?? "")]);
  const start = () => void run.start("change", () => ({ plans: [plan], question: typedQuestion(v.question) || "", from: v.id, changes }));
  const said = answer?.valid === false ? refusals(fields, answer.problems.length ? answer.problems : [{ path: "", message: answer.message }]) : null;
  const blocked = !!bad || unread.length > 0 || answer?.valid === false;
  const off = running || !!bad;
  const box = (f: PlanField) => {
    const cur = valueOf(plan, f), shown = typed[f.key] ?? (cur === null ? "" : String(cur)), wrong = unread.includes(f), changed = canon(cur) !== canon(f.value);
    return (
      <FieldBox key={f.key} dataPath={f.key} testid="run-again-field" label={f.label} type={f.kind === "clock" ? "time" : f.kind} value={shown} onChange={(x) => type(f, x)} choices={f.options} before={f.before} after={f.after}
        placeholder={f.drop ? "none" : undefined} disabled={off} changed={changed} problem={wrong || said?.about.has(f.key)}
        note={wrong ? (f.kind === "clock" ? "Write a time such as 09:35" : shown.trim() ? cap(noNumber(shown)) : "Write a number") : changed ? `was ${sayValue(f, f.value)}` : otherClock(f, shown)} />
    );
  };
  const more = fields.filter((f) => !f.main);

  return (
    <div data-testid="run-again-body">
      <div className="flds" data-testid="run-again-fields">
        <FieldBox label="Symbol" type="choice" value={String(plan.symbol ?? "")} choices={symbols.map((s) => [s, s])} onChange={(s) => edit(withSymbol(plan, s))} disabled={off} testid="run-again-symbol" problem={said?.about.has("symbol")}
          changed={plan.symbol !== stored.symbol} note={plan.symbol !== stored.symbol ? `was ${stored.symbol}` : null} />
        {own === 0 && (["start", "end"] as const).map((k) => {
          const was = periodOf(stored)[k], changed = period[k] !== was, words = k === "start" ? "the first stored day" : "the last stored day";
          const edge = plan.symbol === stored.symbol ? open[k] : "";      // a plan without dates runs over all that is stored: those days are shown
          return <FieldBox key={k} label={k === "start" ? "From" : "To"} type="date" value={period[k] || edge} placeholder={words.replace("the ", "")} onChange={(d) => edit(withPeriod(plan, { ...period, [k]: d === edge && d !== was ? "" : d }))} disabled={off} testid={k === "start" ? "run-again-from" : "run-again-to"}
            problem={said?.about.has(`period.${k}`)} changed={changed} note={changed ? `was ${was ? date(was) : words}` : period[k] || !edge ? null : words} />;
        })}
        {fields.filter((f) => f.main).map(box)}
      </div>
      {own > 0 && <p className="note">Its groups have dates of their own: change those in the plan's text below.</p>}
      {more.length > 0 && (
        <details className="more" data-testid="run-again-more"><summary>{more.length === 1 ? "One more number in the plan" : `${more.length} more numbers in the plan`}</summary><div className="flds">{more.map(box)}</div></details>
      )}
      <div className="chg-what" data-testid="run-again-changes">
        {changes.length > 0
          ? <><b>Changed:</b> {changes.map(cap).join("; ")}. Everything else stays as it was.</>
          : "Nothing is changed yet. Run as it is: if the data and the calculation are as they were you get this same result, otherwise a new one is saved beside it."}
      </div>
      {bad && <p className="fld-problem" role="alert" data-testid="run-again-json-error">{bad}</p>}
      {said && <div className="fld-problem" role="alert" data-testid="run-again-problems">{said.lines.slice(0, 4).map((x) => <p key={x}>{cap(x)}</p>)}</div>}
      {run.error && <p className="fld-problem" role="alert" data-testid="run-again-failure">{run.error} Nothing was saved; this result is unchanged.</p>}
      <div className="chg-do">
        <button className="btn2 main" onClick={start} disabled={running || blocked} data-testid="run-again-run">{running ? "Running…" : changes.length ? "Run it" : "Run it again"}</button>
        {(changes.length > 0 || unread.length > 0) && !running && <button className="lnk quiet" onClick={() => { edit(stored); setTyped({}); setBad(null); }} data-testid="run-again-reset">Undo the changes</button>}
        {running && <span role="status" data-testid="run-again-running"><i className="beat" aria-hidden /> Calculating it twice and comparing. You can leave this page; Stop is in the sidebar.</span>}
      </div>
      <details className="more" data-testid="run-again-reading-open">
        <summary>What it would calculate, in words and as text you can edit</summary>
        {answer?.valid && <p data-testid="run-again-reading">{answer.reading}</p>}
        <textarea aria-label="The plan as text" spellCheck={false} value={json ?? JSON.stringify(plan, null, 2)} disabled={running} rows={14} data-testid="run-again-json"
          onChange={(e) => {
            setJson(e.target.value);
            try {
              const p = JSON.parse(e.target.value);
              if (!p || typeof p !== "object" || Array.isArray(p)) throw new Error("it must be one object, written between { and }");
              setBad(null); setTyped({}); setPlan(p); run.clear();
            } catch (x) { setBad(`The text does not read yet: ${(x as Error).message}.`); }
          }} />
      </details>
    </div>
  );
}

/* "Change and run again" on a result page (V13): the same plan with another symbol, another period, or edits of its own,
   checked and run straight through the engine's plan routes, with no assistant turn.
   1. The stored plan is the starting point; the symbol and the period controls rewrite its JSON, and the JSON can be edited.
   2. "Check" posts the plan to /api/plan/check and shows what it would calculate (its reading) or the engine's own words
      about what is wrong. "Run" stays disabled until the plan as it stands now has passed the check.
   3. "Run" (once something is changed, or unchanged when the result is out of date: the engine's id includes its version and
      code, so an unchanged plan of an older engine gets a new id; with nothing changed and nothing out of date it is the same id) posts {plan, question} to /api/plan/run (the question is the old one with what changed), shows how long it has
      been running, then opens the new result. The engine gives the same plan on the same data the same id: when the id is
      this result's own, the page says nothing changed and stays.
   A study whose groups carry their own periods: the period is changed in the JSON only (a note says why). */
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { queryClient } from "@/lib/api";
import type { ResultView } from "./api";
import { duration } from "./format";
import {
  changedQuestion, changesBetween, checkPlan, getAt, groupsWithOwnPeriod, isFutures, PlanRefusal, periodOf, planFields, runPlan, SECTION_ORDER, setAt,
  symbolsFor, withPeriod, withSymbol, type CheckAnswer, type Plan, type PlanField,
} from "./resultActions";
import { Disclosure } from "./StudyView";
import { Problem, Section, staleOf } from "./ui";

const field: React.CSSProperties = {
  background: "var(--ink-1)", color: "var(--paper)", border: 0, borderBottom: "1px solid var(--rule-2)", padding: "6px 6px",
  font: "inherit", fontSize: 14, height: 34, boxSizing: "border-box", colorScheme: "dark",
};
const labelStyle: React.CSSProperties = { display: "block", fontSize: 12, color: "var(--mute)", marginBottom: 4 };

const pretty = (p: unknown) => JSON.stringify(p ?? {}, null, 2);

function parse(text: string): { plan: Plan | null; error: string | null } {
  try {
    const p = JSON.parse(text);
    if (!p || typeof p !== "object" || Array.isArray(p)) return { plan: null, error: "The plan is one JSON object, written between { and }." };
    return { plan: p, error: null };
  } catch (e: any) {
    return { plan: null, error: `The JSON does not read: ${e?.message ?? String(e)}` };
  }
}

export default function RunAgain({ v }: { v: ResultView & { asset_class?: string | null } }) {
  const nav = useNavigate();
  const stored: Plan | null = v.plan && typeof v.plan === "object" && Object.keys(v.plan).length > 0 ? v.plan : null;
  const [text, setText] = useState(() => pretty(stored));
  const [dropped, setDropped] = useState<string[]>([]);
  const [check, setCheck] = useState<{ text: string; answer: CheckAnswer } | null>(null);
  const [checking, setChecking] = useState(false);
  const [failure, setFailure] = useState<PlanRefusal | Error | null>(null);
  const [started, setStarted] = useState<number | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [same, setSame] = useState(false);
  // what is typed in a field that does not read as a number yet ("", "1."): shown as typed, the plan keeps its last value
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;            // set again on mount: React's development double mount runs the clean-up once in between
    return () => { alive.current = false; };
  }, []);

  useEffect(() => {
    if (started === null) return;
    const t = setInterval(() => setElapsed((Date.now() - started) / 1000), 1000);
    return () => clearInterval(t);
  }, [started]);

  const { plan, error: jsonError } = useMemo(() => parse(text), [text]);
  const futures = isFutures(v);
  const symbols = symbolsFor(futures, plan?.symbol ?? stored?.symbol);
  const ownPeriods = plan ? groupsWithOwnPeriod(plan) : 0;
  const period = plan ? periodOf(plan) : { start: "", end: "" };
  const changes = useMemo(() => (stored && plan ? changesBetween(stored, plan) : []), [stored, plan]);
  // the fields are those of the STORED plan, so each keeps its present value beside it whatever is typed
  const { fields, kept } = useMemo(() => planFields(stored), [stored]);
  // an out-of-date result can be run again unchanged: the engine's id includes its version and code, so the same plan gets a
  // new id and is stored beside this one (never over it); this is what the stale note's "Run it again" opens this section for
  const rerunAsIs = !!staleOf(v.stale)?.can_rerun;
  const canRunNow = changes.length > 0 || rerunAsIs;
  const running = started !== null;
  const checkedNow = check && check.text === text ? check.answer : null;

  if (!stored) {
    return (
      <Section q="What if it were another symbol or period?" ruled testid="run-again">
        <p className="v12r-note">This result was saved without its plan, so it cannot be changed and run again from here.</p>
      </Section>
    );
  }

  const edit = (next: Plan, why: string[] = []) => {
    setText(pretty(next));
    if (why.length) setDropped((d) => [...d, ...why.filter((w) => !d.includes(w))]);
    setFailure(null);
    setSame(false);
  };
  const setPeriod = (start: string, end: string) => {
    if (!plan) return;
    const r = withPeriod(plan, { start, end });
    edit(r.plan, r.dropped);
  };
  const setField = (f: PlanField, raw: string) => {
    if (!plan) return;
    if (f.kind === "clock") {
      if (/^\d\d:\d\d$/.test(raw)) { setDrafts(({ [f.key]: _x, ...d }) => d); edit(setAt(plan, f.path, raw)); }
      else setDrafts((d) => ({ ...d, [f.key]: raw }));
      return;
    }
    const n = raw.trim() === "" ? NaN : Number(raw);
    if (Number.isFinite(n)) {
      setDrafts(({ [f.key]: _x, ...d }) => d);
      edit(setAt(plan, f.path, n));
    } else setDrafts((d) => ({ ...d, [f.key]: raw }));
  };
  const reset = () => {
    setDrafts({});
    setText(pretty(stored));
    setDropped([]);
    setCheck(null);
    setFailure(null);
    setSame(false);
  };

  const doCheck = async () => {
    if (!plan || checking || running) return;
    setChecking(true);
    setFailure(null);
    setSame(false);
    const asked = text;
    try {
      const answer = await checkPlan(plan);
      if (alive.current) setCheck({ text: asked, answer });
    } catch (e: any) {
      if (alive.current) setFailure(e);
    } finally {
      if (alive.current) setChecking(false);
    }
  };

  const doRun = async () => {
    if (!plan || !checkedNow?.valid || running || !canRunNow) return;
    setFailure(null);
    setSame(false);
    setElapsed(0);
    setStarted(Date.now());
    try {
      const r = await runPlan(plan, changedQuestion(v.question, changes), v.id);
      if (!alive.current) return;
      queryClient.invalidateQueries({ queryKey: ["v12", "entries"] });
      if (r.result_id === v.id) {
        setSame(true);
        setStarted(null);
        return;
      }
      // C-E: an identical current record answered it (nothing calculated or stored): the page it opens says so
      nav(`/r/${r.result_id}`, r.reused ? { state: { reused: true, id: r.result_id } } : undefined);
    } catch (e: any) {
      if (alive.current) {
        setFailure(e);
        setStarted(null);
      }
    }
  };

  return (
    <Section q="What if it were another symbol or period?" ruled testid="run-again"
      // users r2 B6: a study has no strikes, target, stop, costs or size: its lede names only what a study has
      lede={`Change the symbol, the period, any of the plan's numbers (${v.kind === "study" ? "times and thresholds" : "times, target, stop, strikes, costs, size, thresholds"}) or the plan itself, check what would be calculated, then run it. The engine calculates and checks it the same way and saves it as a new result; this one is not changed.`}>
      <Disclosure label="Change and run again" testid="run-again-open">
        <div className="v12-prose" data-testid="run-again-body">
          <div style={{ display: "flex", flexWrap: "wrap", gap: "18px 28px", alignItems: "flex-end" }}>
            <div>
              <label style={labelStyle} htmlFor={`ra-symbol-${v.id}`}>Symbol</label>
              <select id={`ra-symbol-${v.id}`} style={field} value={String(plan?.symbol ?? "")} disabled={!plan || running}
                onChange={(e) => plan && edit(withSymbol(plan, e.target.value))} data-testid="run-again-symbol">
                {symbols.map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            </div>
            <div>
              <label style={labelStyle} htmlFor={`ra-from-${v.id}`}>From</label>
              <input id={`ra-from-${v.id}`} type="date" style={field} value={period.start} disabled={!plan || running || ownPeriods > 0}
                onChange={(e) => setPeriod(e.target.value, period.end)} data-testid="run-again-from" />
            </div>
            <div>
              <label style={labelStyle} htmlFor={`ra-to-${v.id}`}>To</label>
              <input id={`ra-to-${v.id}`} type="date" style={field} value={period.end} disabled={!plan || running || ownPeriods > 0}
                onChange={(e) => setPeriod(period.start, e.target.value)} data-testid="run-again-to" />
            </div>
            {(period.start || period.end) && ownPeriods === 0 && (
              <button type="button" className="v12-quiet" style={{ paddingBottom: 8 }} disabled={running} onClick={() => setPeriod("", "")} data-testid="run-again-whole">
                Use the whole stored history
              </button>
            )}
          </div>
          <p className="v12r-note">
            {ownPeriods > 0
              ? `${ownPeriods === 1 ? "One group" : `${ownPeriods} groups`} of this study ${ownPeriods === 1 ? "has its" : "have their"} own period, so the period is changed in the plan below, not here.`
              : "An empty date means as far as the stored history goes."}
          </p>

          {fields.length > 0 && (
            <div className="mt-6" data-testid="run-again-fields">
              <h3 className="v12r-h3">The plan's numbers</h3>
              <p className="v12r-note" style={{ marginTop: 0 }}>Each one as the stored plan has it; change any of them here. Only what is changed is sent changed.</p>
              {SECTION_ORDER.filter((sec) => fields.some((f) => f.section === sec)).map((sec) => (
                <div key={sec} className="mt-4">
                  <div style={labelStyle}>{sec}</div>
                  <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(260px, 1fr))", gap: "12px 24px" }}>
                    {fields.filter((f) => f.section === sec).map((f) => {
                      const now = plan ? getAt(plan, f.path) : undefined;
                      const shown = drafts[f.key] ?? (now === undefined || now === null ? "" : String(now));
                      const changed = now !== f.value;
                      const id = `ra-f-${v.id}-${f.key}`;
                      return (
                        <div key={f.key} data-testid="run-again-field" data-path={f.key}>
                          <label style={{ ...labelStyle, color: changed ? "var(--paper)" : labelStyle.color }} htmlFor={id}>{f.label}</label>
                          <input id={id} style={{ ...field, width: f.kind === "clock" ? 120 : 140 }} type={f.kind === "clock" ? "time" : "text"}
                            inputMode={f.kind === "clock" ? undefined : "decimal"} value={shown} disabled={!plan || running}
                            onChange={(e) => setField(f, e.target.value)} />
                          <span className="v12r-note" style={{ marginLeft: 10 }}>
                            {drafts[f.key] !== undefined ? "not a number yet: the plan keeps " + String(now) : changed ? `was ${String(f.value)}` : ""}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>
          )}
          {kept.length > 0 && (
            <div className="mt-4" data-testid="run-again-kept">
              <Disclosure label={`Kept as it was (${kept.length} part${kept.length === 1 ? "" : "s"} of the plan this page does not change)`} testid="run-again-kept-open">
                <p className="v12r-note" style={{ marginTop: 0 }}>Sent exactly as stored. They can be changed in the JSON below.</p>
                <ul className="v12r-list small">{kept.map((k) => <li key={k}>{k}</li>)}</ul>
              </Disclosure>
            </div>
          )}

          <div className="mt-6">
            <Disclosure label="Edit the plan as JSON" testid="run-again-json-open">
              <textarea aria-label="The plan as JSON" spellCheck={false} value={text} disabled={running}
                onChange={(e) => { setText(e.target.value); setDrafts({}); setFailure(null); setSame(false); }}
                className="v12r-json" style={{ width: "100%", minHeight: 320, border: 0, resize: "vertical", outline: "none" }}
                data-testid="run-again-json" />
            </Disclosure>
          </div>
          {jsonError && <Problem testid="run-again-json-error">{`${jsonError}. Correct it, or choose "Start again from the stored plan".`}</Problem>}

          <h3 className="v12r-h3">What changes</h3>
          {changes.length > 0 ? (
            <ul className="v12r-list" data-testid="run-again-changes">{changes.map((c) => <li key={c}>{c.charAt(0).toUpperCase() + c.slice(1)}</li>)}</ul>
          ) : (
            <p className="v12r-note" style={{ marginTop: 0 }} data-testid="run-again-changes">
              {/* users r2 A9: on a result marked out of date the unchanged plan is calculated by the present engine, which may give
                  other figures: never "would only give this result again" there (that contradicted the page's own note) */}
              {!plan ? "Nothing can be compared while the JSON does not read."
                : staleOf(v.stale) ? (rerunAsIs
                  ? "Nothing in the plan is changed. This result is marked out of date, so running it as it is calculates it with the present engine and data, which may change its figures; the new result is saved beside this one, which stays as it is."
                  : "Nothing in the plan is changed. This result is marked out of date, but it cannot be calculated again here.")
                : "Nothing yet: the plan is the stored one, so running it would only give this result again."}
            </p>
          )}
          {dropped.length > 0 && plan && (plan.period?.start || plan.period?.end) && (
            <p className="v12r-note" data-testid="run-again-dropped">
              Taken out of the assumptions, because a period is now written: {dropped.map((d) => `"${d}"`).join("; ")}.
            </p>
          )}

          <div style={{ display: "flex", flexWrap: "wrap", gap: 24, marginTop: 22 }}>
            <button type="button" className="v12-action" onClick={doCheck} disabled={!plan || checking || running} data-testid="run-again-check">
              {checking ? "Checking…" : "Check what it would calculate"}
            </button>
            <button type="button" className="v12-action" onClick={doRun} disabled={!checkedNow?.valid || running || !canRunNow} data-testid="run-again-run"
              title={!canRunNow ? "Nothing is changed yet." : checkedNow?.valid ? undefined : "Check the plan first: Run is possible once the plan as it stands has passed the check."}>
              {running ? "Running…" : "Run it"}
            </button>
            <button type="button" className="v12-quiet" onClick={reset} disabled={running} data-testid="run-again-reset">Start again from the stored plan</button>
          </div>
          {/* said in words, not only in the button's tooltip (r1 #260: "Run it" stayed grey with no hint why) */}
          {!running && !(checkedNow?.valid && canRunNow) && !(!checkedNow && check) && (
            <p className="v12r-note" data-testid="run-again-why-not">
              {!canRunNow ? "Run it becomes possible once something above is changed and the plan has been checked."
                : "Run it becomes possible once the plan as it stands has passed “Check what it would calculate”."}
            </p>
          )}
          {!checkedNow && !running && check && <p className="v12r-note" data-testid="run-again-stale">The plan changed after it was checked: check it again before running it.</p>}

          <div aria-live="polite">
            {running && (
              <p className="v12r-note" data-testid="run-again-running">
                Running for {duration(elapsed)}. A study usually takes seconds, a backtest can take minutes; the new result opens here when it is done.
              </p>
            )}
            {same && (
              <p className="v12r-note" data-testid="run-again-same">
                Same calculation, nothing changed: the engine gave this result's own id ({v.id}). Change the symbol, the period or the plan to get a new result.
              </p>
            )}
            {failure && (
              <div className="mt-4" data-testid="run-again-failure">
                <Problem>{failure.message}</Problem>
                {failure instanceof PlanRefusal && failure.problems.length > 0 && (
                  <ul className="v12r-list small">{failure.problems.map((p, i) => <li key={i}><span className="font-mono">{p.path}</span>: {p.message}</li>)}</ul>
                )}
                <p className="v12r-note">Change the plan and check it again, or start again from the stored plan.</p>
              </div>
            )}
            {checkedNow?.valid && (
              <div className="mt-6" data-testid="run-again-reading">
                <p className="v12r-note" style={{ marginTop: 0 }}>It would calculate:</p>
                <p className="v12r-reading">{checkedNow.reading}</p>
              </div>
            )}
            {checkedNow && !checkedNow.valid && (
              <div className="mt-6" data-testid="run-again-problems">
                <Problem>{checkedNow.message}</Problem>
                {checkedNow.problems.length > 0 && (
                  <ul className="v12r-list small">{checkedNow.problems.map((p, i) => <li key={i}><span className="font-mono">{p.path}</span>: {p.message}</li>)}</ul>
                )}
              </div>
            )}
          </div>
        </div>
      </Disclosure>
    </Section>
  );
}

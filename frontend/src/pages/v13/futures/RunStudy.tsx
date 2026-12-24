/* V13 /futures, "Run a study now": a few ready plans of the plan language whose numbers are fields, checked by the engine after
   every change (POST /api/plan/check) and run straight through it (POST /api/plan/run), with no assistant turn; the new result
   opens on its own result page. The check, the run and the plan edits are the ones of "Change and run again" (v12/resultActions);
   that section itself is not reused because it starts from a stored result (its plan, its id, "nothing changed"), and its
   automatic list of a plan's numbers does not know a futures study's target, stop or a bare "09:30". So each ready plan names its
   own fields here. Nothing on this page works out a figure: the reading shown before the run and every number after it are the
   engine's. A contract with no stored intraday bars is not offered, and nothing stands in for it. */
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { queryClient } from "@/lib/api";
import { Problem } from "@/pages/v12/ui";
import { duration } from "@/pages/v12/format";
import { getAt, setAt, type PathKey } from "@/app/plan/edit";
import { checkPlan, PlanRefusal, runPlan, type CheckAnswer, type Plan } from "@/app/plan/send";
import type { Overview } from "./api";

interface ReadyField { path: PathKey; label: string; kind: "number" | "clock" | "choice"; choices?: string[] }
interface Ready { key: string; title: string; plan: (root: string) => Plan; fields: ReadyField[]; question: (p: Plan) => string }

const BAR: ReadyField = { path: ["bar_minutes"], label: "Bar size (minutes)", kind: "number" };
const FROM = " (asked on the Futures page)";

/** The ready plans, written as the plan guide (GET /api/plan/guide?topic=futures) writes them. 1-minute bars: the finest the sample
    stores, so fewer bars reach both levels (the guide's advice for stops and targets of a few points). */
export const READY: Ready[] = [
  {
    key: "first_touch",
    title: "How often did the price go up one distance before it went down another, from a time of day?",
    plan: (root) => ({ kind: "futures_study", symbol: root, bar_minutes: 1,
      measure: { type: "first_passage", entries: { type: "at_time", at: "09:30" }, target: 40, stop: 20, side: "long", horizon: { until: "16:00" } } }),
    fields: [
      { path: ["measure", "target"], label: "Up (points)", kind: "number" },
      { path: ["measure", "stop"], label: "Before down (points)", kind: "number" },
      { path: ["measure", "entries", "at"], label: "From (New York time)", kind: "clock" },
      { path: ["measure", "horizon", "until"], label: "Followed until (New York time)", kind: "clock" },
      BAR,
    ],
    question: (p) => `On ${p.symbol}, how often did the price go up ${getAt(p, ["measure", "target"])} points before it went down ${getAt(p, ["measure", "stop"])} points, `
      + `starting at ${getAt(p, ["measure", "entries", "at"])} New York time and followed until ${getAt(p, ["measure", "horizon", "until"])}?${FROM}`,
  },
  {
    key: "sessions",
    title: "How large is the range of each session: Asia, London, the New York morning and the New York afternoon?",
    plan: (root) => ({ kind: "futures_study", symbol: root, bar_minutes: 1, measure: { type: "sessions", windows: ["asia", "london", "ny_morning", "ny_afternoon"] } }),
    fields: [BAR],
    question: (p) => `On ${p.symbol}, which session moves the most: Asia, London, the New York morning or the New York afternoon (the range of each)?${FROM}`,
  },
  {
    key: "backtest",
    title: "A simulated trade every day at a time of day, with a stop and a target, closed by a set time",
    plan: (root) => ({ kind: "futures_backtest", symbol: root, bar_minutes: 1, entry: { type: "at_time", at: "09:30" }, direction: "long",
      exits: { stop: 20, targets: [{ distance: 40 }], flat_at: "16:00" }, size: { contracts: 1 } }),
    fields: [
      { path: ["direction"], label: "Side", kind: "choice", choices: ["long", "short"] },
      { path: ["size", "contracts"], label: "Contracts", kind: "number" },
      { path: ["entry", "at"], label: "Entry (New York time)", kind: "clock" },
      { path: ["exits", "stop"], label: "Stop (points)", kind: "number" },
      { path: ["exits", "targets", 0, "distance"], label: "Target (points)", kind: "number" },
      { path: ["exits", "flat_at"], label: "Flat by (New York time)", kind: "clock" },
      BAR,
    ],
    question: (p) => `Backtest ${p.symbol}: ${getAt(p, ["size", "contracts"])} contract${getAt(p, ["size", "contracts"]) === 1 ? "" : "s"} ${p.direction} at `
      + `${getAt(p, ["entry", "at"])} New York time every trade date, a ${getAt(p, ["exits", "stop"])}-point stop and a ${getAt(p, ["exits", "targets", 0, "distance"])}-point target, `
      + `flat by ${getAt(p, ["exits", "flat_at"])}. What is the net result after costs?${FROM}`,
  },
];

/** The roots with intraday bars of a dated contract stored: the only ones a ready plan offers (a micro priced from its mini is left out). */
export const storedRoots = (o: Overview): string[] =>
  [...new Set(o.series.filter((s) => s.res !== "1d" && s.kind === "contract").map((s) => s.root))].sort();

const fieldStyle: React.CSSProperties = {
  background: "var(--ink-1)", color: "var(--paper)", border: 0, borderBottom: "1px solid var(--rule-2)", padding: "6px 6px",
  font: "inherit", fontSize: 14, height: 34, boxSizing: "border-box", colorScheme: "dark",
};
const labelStyle: React.CSSProperties = { display: "block", fontSize: 12, color: "var(--mute)", marginBottom: 4 };

function ReadyPlan({ r, roots, off }: { r: Ready; roots: string[]; off: string | null }) {
  const nav = useNavigate();
  const first = roots.includes("NQ") ? "NQ" : roots[0] ?? "NQ";
  const [plan, setPlan] = useState<Plan>(() => r.plan(first));
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [check, setCheck] = useState<{ text: string; answer: CheckAnswer } | null>(null);
  const [failure, setFailure] = useState<Error | null>(null);
  const [started, setStarted] = useState<number | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  useEffect(() => {
    if (started === null) return;
    const t = setInterval(() => setElapsed((Date.now() - started) / 1000), 1000);
    return () => clearInterval(t);
  }, [started]);

  const text = useMemo(() => JSON.stringify(plan), [plan]);
  // the plan as it stands is checked after every change (a short pause first, so typing "40" asks once, not twice)
  useEffect(() => {
    if (off) return;
    const t = setTimeout(async () => {
      try {
        const answer = await checkPlan(plan);
        if (alive.current) setCheck({ text, answer });
      } catch (e: any) {
        if (alive.current) { setCheck(null); setFailure(e); }
      }
    }, 350);
    return () => clearTimeout(t);
  }, [text, off]);   // eslint-disable-line react-hooks/exhaustive-deps

  const checkedNow = check && check.text === text ? check.answer : null;
  const running = started !== null;
  const hasDrafts = Object.keys(drafts).length > 0;
  const key = (f: ReadyField) => f.path.join(".");

  const edit = (f: ReadyField, raw: string) => {
    setFailure(null);
    if (f.kind === "choice") { setPlan(setAt(plan, f.path, raw)); return; }
    const ok = f.kind === "clock" ? /^\d\d:\d\d$/.test(raw) : raw.trim() !== "" && Number.isFinite(Number(raw));
    if (ok) {
      setDrafts(({ [key(f)]: _x, ...d }) => d);
      setPlan(setAt(plan, f.path, f.kind === "clock" ? raw : Number(raw)));
    } else setDrafts((d) => ({ ...d, [key(f)]: raw }));
  };

  const run = async () => {
    if (off || !checkedNow?.valid || running || hasDrafts) return;
    setFailure(null);
    setElapsed(0);
    setStarted(Date.now());
    try {
      const res = await runPlan(plan, r.question(plan));
      if (!alive.current) return;
      queryClient.invalidateQueries({ queryKey: ["v12", "entries"] });
      nav(`/r/${res.result_id}`, res.reused ? { state: { reused: true, id: res.result_id } } : undefined);
    } catch (e: any) {
      if (alive.current) { setFailure(e); setStarted(null); }
    }
  };

  return (
    <div className="mt-6" data-testid="futures-run-plan" data-plan={r.key} style={{ borderTop: "1px solid var(--rule-1, var(--rule-2))", paddingTop: 16 }}>
      <h3 className="v12r-h3" style={{ marginTop: 0 }}>{r.title}</h3>
      <div style={{ display: "flex", flexWrap: "wrap", gap: "14px 24px", alignItems: "flex-end" }}>
        <div>
          <label style={labelStyle} htmlFor={`fr-${r.key}-symbol`}>Contract</label>
          <select id={`fr-${r.key}-symbol`} style={fieldStyle} value={String(plan.symbol)} disabled={!!off || running}
            onChange={(e) => { setFailure(null); setPlan({ ...plan, symbol: e.target.value }); }} data-testid="futures-run-symbol">
            {(roots.length ? roots : [first]).map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </div>
        {r.fields.map((f) => {
          const id = `fr-${r.key}-${key(f).replace(/\./g, "-")}`;
          const now = getAt(plan, f.path);
          const shown = drafts[key(f)] ?? (now == null ? "" : String(now));
          return (
            <div key={key(f)} data-testid="futures-run-field" data-path={key(f)}>
              <label style={labelStyle} htmlFor={id}>{f.label}</label>
              {f.kind === "choice" ? (
                <select id={id} style={fieldStyle} value={shown} disabled={!!off || running} onChange={(e) => edit(f, e.target.value)}>
                  {f.choices!.map((c) => <option key={c} value={c}>{c}</option>)}
                </select>
              ) : (
                <input id={id} style={{ ...fieldStyle, width: f.kind === "clock" ? 120 : 100 }} type={f.kind === "clock" ? "time" : "text"}
                  inputMode={f.kind === "clock" ? undefined : "decimal"} value={shown} disabled={!!off || running} onChange={(e) => edit(f, e.target.value)} />
              )}
            </div>
          );
        })}
      </div>
      {hasDrafts && <p className="v12r-note" data-testid="futures-run-draft">A field does not read as a number or a time yet: the plan keeps its last value, and it cannot be run until the field is corrected.</p>}

      <div aria-live="polite">
        {!off && !checkedNow && !failure && <p className="v12r-note" data-testid="futures-run-checking">Checking what it would calculate…</p>}
        {checkedNow?.valid && (
          <div className="mt-4" data-testid="futures-run-reading">
            <p className="v12r-note" style={{ marginTop: 0 }}>It would calculate:</p>
            <p className="v12r-reading">{checkedNow.reading}</p>
          </div>
        )}
        {checkedNow && !checkedNow.valid && (
          <div className="mt-4" data-testid="futures-run-problems">
            <Problem>{checkedNow.message}</Problem>
            {checkedNow.problems.length > 0 && (
              <ul className="v12r-list small">{checkedNow.problems.map((p, i) => <li key={i}><span className="font-mono">{p.path}</span>: {p.message}</li>)}</ul>
            )}
            <p className="v12r-note">It cannot be run as it stands. Change the fields above; it is checked again after every change.</p>
          </div>
        )}
        {failure && (
          <div className="mt-4" data-testid="futures-run-failure">
            <Problem>{failure.message}</Problem>
            {failure instanceof PlanRefusal && failure.problems.length > 0 && (
              <ul className="v12r-list small">{failure.problems.map((p, i) => <li key={i}><span className="font-mono">{p.path}</span>: {p.message}</li>)}</ul>
            )}
          </div>
        )}
      </div>

      <div style={{ display: "flex", flexWrap: "wrap", gap: 24, marginTop: 14, alignItems: "baseline" }}>
        <button type="button" className="v12-action" onClick={run} disabled={!!off || !checkedNow?.valid || running || hasDrafts} data-testid="futures-run-go">
          {running ? "Running…" : "Run it"}
        </button>
        <button type="button" className="v12-quiet" disabled={!!off || running} onClick={() => { setDrafts({}); setFailure(null); setPlan(r.plan(first)); }} data-testid="futures-run-reset">
          Back to the first numbers
        </button>
        {running && <span className="v12r-note" data-testid="futures-run-running">Running for {duration(elapsed)}; its result page opens here when it is done.</span>}
      </div>
    </div>
  );
}

/** The block itself. `off` is the reason nothing can be run (no intraday futures bars stored), or null. */
export function RunStudy({ o }: { o: Overview }) {
  const roots = storedRoots(o);
  const off = roots.length ? null
    : o.sample.present
      ? "Nothing can be run yet: no intraday futures bars are stored. Load the sample above (or import your own bars below), and these become available."
      : "Nothing can be run yet: no intraday futures bars are stored. Import your own bars below, and these become available.";
  return (
    <div data-testid="futures-run">
      {off && <p className="v12-under" role="status" data-testid="futures-run-off">{off}</p>}
      {READY.map((r) => <ReadyPlan key={`${r.key}|${roots.join(",")}`} r={r} roots={roots} off={off} />)}
    </div>
  );
}

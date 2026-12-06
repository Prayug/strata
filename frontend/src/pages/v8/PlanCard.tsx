/* The plan the tool agent wrote, said back in plain English (V11). Under an answer it says how the question was read and how far
   the result was verified; a plan that waits for the user says why it waits, marks what changed since the plan shown before, and
   offers Run and Discard. Every part can be clicked and rewritten in ordinary words: the words go back to the agent with the
   place in the plan they replace (`plan_edit`), and the agent shows the whole plan again before anything runs.
   The tool trace, the model's usage and the plan's JSON are behind a disclosure: they are for checking, not for reading. */
import { Check, ChevronDown, ChevronRight, Copy, Loader2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { api } from "@/lib/api";

export type PlanPart = { path: string; role: string; text: string };
export type PlanBlock = {
  result_id?: string; kind?: string; status?: string; reading?: string; parts?: PlanPart[]; assumptions?: string[]; conventions?: string[]; json?: any;
  waiting?: boolean; changed?: string[]; source?: string; resolved?: "run" | "discarded" | "replaced" | string;
};
type Edit = (path: string, oldText: string, text: string) => void;

const ROLE: Record<string, string> = {
  instrument: "Instrument", period: "Period", condition: "Only sessions where", measure: "What is measured", split: "Split", group: "Group",
  assumption: "Filled in", entry: "Entry", position: "Position", leg: "Leg", exit: "Exit", exits: "Exits", size: "Size", account: "Account", costs: "Costs",
  prices: "Prices", trigger: "Trigger", premium: "Premium",
};
const RESOLVED: Record<string, string> = {
  run: "You ran this plan; its answer follows.", discarded: "Discarded: nothing was run.", replaced: "Replaced by the changed plan that follows; this one was not run.", set_aside: "Set aside: the next message was read without it, and it was not run.",
};
const roleName = (r: string) => ROLE[r] || (r ? (r[0].toUpperCase() + r.slice(1)).replace(/_/g, " ") : "Part");

/* One part of the plan: its words, and, when clicked, a field prefilled with them to say it differently. */
function Part({ p, changed, canEdit, busy, onEdit }: { p: PlanPart; changed: boolean; canEdit: boolean; busy: boolean; onEdit?: Edit }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState(p.text);
  const box = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { if (open) { setText(p.text); setTimeout(() => { box.current?.focus(); box.current?.select(); }, 0); } }, [open]); // eslint-disable-line
  const submit = () => {
    const t = text.trim();
    if (!t || t === p.text.trim() || !onEdit) return;
    onEdit(p.path, p.text, t);
    setOpen(false);
  };
  return (
    <div className="plan-part" data-testid="plan-part" data-path={p.path} data-changed={changed || undefined}>
      <dt className="tiny mute pt-[3px]">{roleName(p.role)}{changed && <span className="plan-changed ml-2" data-testid="plan-part-changed">changed</span>}</dt>
      <dd className="min-w-0">
        {!open ? (
          canEdit ? (
            <span role="button" tabIndex={0} className="xpart" title="Say this part differently" data-testid="plan-part-text"
              onClick={() => setOpen(true)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setOpen(true); } }}>{p.text}</span>
          ) : <span className="soft" data-testid="plan-part-text">{p.text}</span>
        ) : (
          <div className="flex flex-col gap-2" data-testid="plan-part-editor">
            <textarea ref={box} className="plan-edit" rows={Math.min(4, Math.max(1, Math.ceil(text.length / 70)))} value={text} aria-label={`Say the ${roleName(p.role).toLowerCase()} differently`}
              onChange={(e) => setText(e.target.value)} data-testid="plan-part-input"
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); } if (e.key === "Escape") setOpen(false); }} />
            <div className="flex flex-wrap items-center gap-3">
              <button className="act primary" style={{ height: 28 }} disabled={busy || !text.trim() || text.trim() === p.text.trim()} onClick={submit} data-testid="plan-part-submit">Change this part</button>
              <button className="link tiny" onClick={() => setOpen(false)}>cancel</button>
              <span className="tiny faint">Say it in your own words. The whole plan is shown again before anything runs.</span>
            </div>
          </div>
        )}
      </dd>
    </div>
  );
}

/* How far the result was verified, in the server's words when it sent them (strata.ai.toolagent._check): a study is calculated
   twice and the two calculations compared; a backtest has its entry moments calculated twice, its engine settings read back and
   its trades audited. A plan of a set has the check of its own result when the answer sent one per result (`check.parts`);
   otherwise only its status and kind are known. */
const withoutWithheld = (t: string) => { const s = String(t || "").replace(/^Withheld:\s*/, ""); return s.charAt(0).toUpperCase() + s.slice(1); };

function Verified({ check, status, kind, brief }: { check?: any; status?: string; kind?: string; brief?: boolean }) {
  const backtest = kind === "backtest";
  if (status === "withheld" || check?.status === "differs") {
    // the label says "Withheld", so the server's text is shown without its own "Withheld:"
    const text = check?.text ? withoutWithheld(check.text) : backtest ? "A check of this backtest failed, so no figure is given as the answer." : "The two calculations do not agree, so no figure is given as the answer.";
    return <p className="tiny" data-testid="plan-verified" data-status="differs" title={check?.method}><span className="kicker mr-2" style={{ color: "var(--down)" }}>Withheld</span><span className="soft">{text}</span></p>;
  }
  if (status === "empty") {
    // a backtest is "empty" when every check passed and no trade was opened, which can happen although sessions met the conditions
    if (backtest)
      return check?.title
        ? <p className="tiny mute" data-testid="plan-verified" data-status="empty" title={check.method}><span className="kicker mr-2">{check.title}</span>{!brief && check.text}</p>
        : <p className="tiny mute" data-testid="plan-verified" data-status="empty">No trade was opened, so there was no trade to audit.</p>;
    return <p className="tiny mute" data-testid="plan-verified" data-status="empty">No session met the conditions, so there is nothing to verify.</p>;
  }
  const agreed = backtest ? "All checks passed" : "The two calculations agree";
  // "confirmed" is given only when every check passed, so a plan of a set (no check of its own) says that much
  if (!check) return status === "confirmed" ? <p className="tiny" data-testid="plan-verified" data-status="same"><span className="kicker" style={{ color: "var(--up)" }}>✓ {agreed}</span></p> : null;
  if (check.status === "same")
    return <p className="tiny" data-testid="plan-verified" data-status="same" title={check.method}><span className="kicker mr-2" style={{ color: "var(--up)" }}>✓ {check.title || agreed}</span>{!brief && <span className="mute">{check.text}</span>}</p>;
  return <p className="tiny mute" data-testid="plan-verified" data-status={check.status} title={check.method}><span className="kicker mr-2">{check.title || "Not independently verified"}</span>{check.text}</p>;
}

function Usage({ model, usage }: { model?: string; usage?: any }) {
  if (!model && !usage) return null;
  const u = usage || {};
  const bits: string[] = [];
  if (u.input_tokens != null || u.output_tokens != null) bits.push(`${(u.input_tokens || 0).toLocaleString()} tokens in, ${(u.output_tokens || 0).toLocaleString()} out`);
  bits.push(u.cost_usd == null ? "cost not recorded" : u.cost_usd === 0 ? "no cost" : `about $${u.cost_usd < 0.01 ? u.cost_usd.toFixed(4) : u.cost_usd.toFixed(2)}`);
  if (u.seconds != null) bits.push(`${Number(u.seconds).toFixed(1)} s`);
  if (u.model_calls != null) bits.push(`${u.model_calls} model call${u.model_calls === 1 ? "" : "s"}`);
  if (u.tool_calls != null) bits.push(`${u.tool_calls} tool call${u.tool_calls === 1 ? "" : "s"}`);
  return <p className="small soft" data-testid="plan-usage"><span className="mute">Model </span><span className="num">{model || "unknown"}</span><span className="mute"> · {bits.join(" · ")}</span></p>;
}

/* The advanced material: what each tool did, what the model used, and the plan exactly as it was run. */
function Details({ plans, trace, model, usage }: { plans: PlanBlock[]; trace?: any[]; model?: string; usage?: any }) {
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState<number | null>(null);
  const copy = (i: number, j: any) => {
    const text = JSON.stringify(j, null, 2);
    (navigator.clipboard?.writeText(text) || Promise.reject()).then(() => { setCopied(i); setTimeout(() => setCopied(null), 1600); }).catch(() => toast.error("The browser did not allow copying. Select the text and copy it instead."));
  };
  const withJson = plans.filter((p) => p.json);
  if (!(trace || []).length && !model && !usage && !withJson.length) return null;
  return (
    <div className="mt-4">
      <button className="link tiny inline-flex items-center gap-1" onClick={() => setOpen(!open)} aria-expanded={open} data-testid="plan-details-toggle">
        {open ? <ChevronDown size={13} /> : <ChevronRight size={13} />}How it was worked out: the steps, the model and the plan as data</button>
      {open && (
        <div className="mt-3 flex flex-col gap-4" data-testid="plan-details">
          {(trace || []).length > 0 && (
            <div>
              <div className="kicker mb-1.5">Steps</div>
              <table className="obs" data-testid="plan-trace">
                <tbody>{trace!.map((t, i) => (
                  <tr key={i}><td className="num faint" style={{ width: 24 }}>{i + 1}</td><td className="num mute">{t.tool}</td>
                    <td className="soft" style={{ whiteSpace: "normal" }}>{t.summary}</td>
                    <td className="r">{t.ok === false ? <X size={13} style={{ color: "var(--down)" }} aria-label="failed" /> : <Check size={13} style={{ color: "var(--up)" }} aria-label="done" />}</td>
                    <td className="r num faint">{t.seconds != null ? `${Number(t.seconds).toFixed(1)} s` : ""}</td></tr>
                ))}</tbody>
              </table>
            </div>
          )}
          <Usage model={model} usage={usage} />
          {withJson.map((p, i) => (
            <div key={i}>
              <div className="mb-1.5 flex items-center gap-3">
                <span className="kicker">{withJson.length > 1 ? `Plan ${i + 1} as data` : "The plan as data"}</span>
                <button className="act" style={{ height: 26, fontSize: 12.5 }} onClick={() => copy(i, p.json)} data-testid="plan-copy">{copied === i ? <Check /> : <Copy />}{copied === i ? "Copied" : "Copy"}</button>
              </div>
              <pre className="plan-json" data-testid="plan-json">{JSON.stringify(p.json, null, 2)}</pre>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/** The plan of one result, or a plan waiting for a go-ahead. `canEdit`: the parts can be rewritten (an open answer or a live plan). */
export function PlanCard({ plan, index, count, check, canEdit, busy, onEdit, live, reasons, onRun, onDiscard }: {
  plan: PlanBlock; index?: number; count?: number; check?: any; canEdit: boolean; busy: boolean; onEdit?: Edit;
  live?: boolean; reasons?: string[]; onRun?: () => void; onDiscard?: () => void;
}) {
  // a plan that waited and was since run, discarded or replaced keeps its card, without the buttons
  const waiting = !!plan.waiting || !!plan.resolved;
  const parts = (plan.parts || []).filter((p) => p && p.text);
  const main = parts.filter((p) => p.role !== "assumption");
  const assumed = parts.filter((p) => p.role === "assumption");
  const loose = assumed.length ? [] : (plan.assumptions || []); // assumptions that came without a part of their own
  const changed = new Set(plan.changed || []);
  const isChanged = (path: string) => changed.has(path) || [...changed].some((c) => path.startsWith(c + ".") || path.startsWith(c + "["));
  const title = plan.resolved ? (plan.source === "imported" ? "An imported plan" : "The plan shown before running") : waiting ? (plan.source === "imported" ? "An imported plan, waiting for your go-ahead" : "Before I run this")
    : count && count > 1 ? `How this was read: plan ${(index || 0) + 1} of ${count}` : "How this was read";
  const edit = canEdit && (!waiting || !!live);
  return (
    <section className={waiting ? "aside-rule" : "plan-card"} data-testid={waiting ? "plan-waiting" : "plan-card"} data-kind={plan.kind} data-live={waiting ? String(!!live) : undefined}>
      <div className="kicker mb-2" style={waiting ? { color: "var(--amber)" } : undefined}>{title}</div>
      {waiting && (reasons || []).length > 0 && (
        <ul className="mb-3 flex flex-col gap-1" data-testid="plan-reasons">{reasons!.map((r, i) => <li key={i} className="small soft">{r}</li>)}</ul>
      )}
      {main.length ? (
        <dl className="plan-parts" data-testid="plan-parts">{main.map((p) => <Part key={p.path} p={p} changed={isChanged(p.path)} canEdit={edit} busy={busy} onEdit={onEdit} />)}</dl>
      ) : <p className="lede" data-testid="plan-reading">{plan.reading}</p>}
      {(assumed.length > 0 || loose.length > 0) && (
        <div className="mt-3" data-testid="plan-assumptions">
          <div className="tiny mute mb-1">{plan.source === "imported" ? "The plan states these assumptions:" : "Your request did not say, so this was filled in:"}</div>
          {assumed.length > 0 ? <dl className="plan-parts">{assumed.map((p) => <Part key={p.path} p={{ ...p, role: "assumption" }} changed={isChanged(p.path)} canEdit={edit} busy={busy} onEdit={onEdit} />)}</dl>
            : <ul className="small soft flex flex-col gap-0.5 pl-4" style={{ listStyle: "disc" }}>{loose.map((a, i) => <li key={i}>{a}</li>)}</ul>}
        </div>
      )}
      {(plan.conventions || []).length > 0 && (
        <ul className="tiny mute mt-3 flex flex-col gap-0.5" data-testid="plan-conventions">{plan.conventions!.map((c, i) => <li key={i}>{c}</li>)}</ul>
      )}
      {!waiting && <div className="mt-3"><Verified check={check} status={plan.status} kind={plan.kind} brief={!!check} /></div>}
      {waiting && (live ? (
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <button className="act primary" disabled={busy} onClick={onRun} data-testid="plan-run">{busy ? <Loader2 className="animate-spin" /> : null}Run</button>
          <button className="act" disabled={busy} onClick={onDiscard} data-testid="plan-discard">Discard</button>
          <span className="tiny mute">Nothing has run. Click a part to change it, or say what to change below.</span>
        </div>
      ) : <p className="tiny mute mt-3" data-testid="plan-not-run" data-resolved={plan.resolved}>{RESOLVED[plan.resolved || ""] || "This plan was not run as shown."}</p>)}
    </section>
  );
}

/** Everything the tool agent shows under its answer: one card per plan, then the disclosure with the steps and the data. */
export function PlanCards({ c, canEdit, busy, onEdit }: { c: any; canEdit: boolean; busy: boolean; onEdit?: (path: string, oldText: string, text: string) => void }) {
  const plans: PlanBlock[] = (c.plans && c.plans.length ? c.plans : c.plan ? [c.plan] : []).filter(Boolean);
  if (!plans.length && !(c.trace || []).length) return null;
  const parts: any[] = c.answer?.check?.parts || []; // one check per result, in the order of the plans (strata.ai.toolagent._answer_check)
  return (
    <div className="mt-10 rule pt-6 flex flex-col gap-7" data-testid="plan-cards">
      {plans.map((p, i) => <PlanCard key={p.result_id || i} plan={p} index={i} count={plans.length} check={plans.length === 1 ? c.answer?.check : parts.length === plans.length ? parts[i] : undefined} canEdit={canEdit} busy={busy} onEdit={onEdit} />)}
      <Details plans={plans} trace={c.trace} model={c.model} usage={c.usage} />
    </div>
  );
}

/** A plan waiting for the user, with its reasons, Run and Discard. */
export function WaitingPlan({ c, live, busy, onEdit, onRun, onDiscard }: { c: any; live: boolean; busy: boolean; onEdit: Edit; onRun: () => void; onDiscard: () => void }) {
  const [show, setShow] = useState(false);
  // once run, discarded or replaced, the plan is one line: the answer (or the changed plan) that follows says it in full
  if (c.plan?.resolved && !c.plan?.waiting) {
    return (
      <div className="aside-rule" data-testid="plan-waiting" data-live="false" data-resolved={c.plan.resolved}>
        <p className="small mute" data-testid="plan-not-run">
          <span className="kicker mr-2">{c.plan.source === "imported" ? "Imported plan" : "Plan"}</span>{RESOLVED[c.plan.resolved] || "This plan was not run as shown."}
          <button className="link tiny ml-3" onClick={() => setShow(!show)} aria-expanded={show}>{show ? "hide it" : "show it"}</button>
        </p>
        {show && <div className="mt-3"><PlanCard plan={{ ...c.plan, resolved: undefined, waiting: false, status: undefined }} canEdit={false} busy={busy} /></div>}
      </div>
    );
  }
  return (
    <div data-testid="plan-waiting-message">
      {c.text && <p className="lede mb-4">{c.text}</p>}
      <PlanCard plan={c.plan} canEdit={live} busy={busy} onEdit={onEdit} live={live} reasons={c.confirm?.reasons || []} onRun={onRun} onDiscard={onDiscard} />
      <Details plans={[c.plan]} trace={c.trace} model={c.model} usage={c.usage} />
    </div>
  );
}

/** Import a plan written elsewhere (the advanced surface): paste its JSON, check it, add it to the notebook as a waiting plan. */
export function ImportPlan({ sid, onClose, onAdded }: { sid: string; onClose: () => void; onAdded: () => void }) {
  const [text, setText] = useState("");
  const [checked, setChecked] = useState<any>(null);
  const [busy, setBusy] = useState<"check" | "add" | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  useEffect(() => { setChecked(null); setErr(null); }, [text]);
  // the text goes to the server as written: the server says whether it is JSON and where it is wrong
  const check = async () => {
    setBusy("check");
    try { setChecked(await api.post<any>("/api/plan/check", { plan: text })); } catch (e: any) { setErr(e.message); } finally { setBusy(null); }
  };
  const add = async () => {
    setBusy("add");
    try { await api.post(`/api/ai/sessions/${sid}/plan/import`, { plan: text }); onAdded(); onClose(); } catch (e: any) { setErr(e.message); } finally { setBusy(null); }
  };
  const ok = checked?.valid === true;
  return (
    <>
      <div className="v8-scrim" onClick={onClose} />
      <aside className="v8-sheet v8" role="dialog" aria-label="Import a plan" data-testid="import-plan">
        <div className="flex items-center gap-3 border-b px-5 py-3" style={{ borderColor: "var(--rule)" }}>
          <div className="min-w-0 flex-1">
            <div className="kicker">Advanced</div>
            <div className="text-[15px]">Import a plan</div>
          </div>
          <button className="act" onClick={onClose} aria-label="Close"><X /></button>
        </div>
        <div className="min-h-0 flex-1 overflow-auto px-5 py-4">
          <p className="small soft mb-3">Paste a research plan written elsewhere, for example one copied from another notebook or written by another program. It is checked
            and shown in plain English first, and it waits for your go-ahead in the notebook before anything runs.</p>
          <textarea className="plan-paste" rows={14} value={text} onChange={(e) => setText(e.target.value)} placeholder='{"kind": "study", "symbol": "SPY", "measure": …}' spellCheck={false} aria-label="The plan" data-testid="import-text" />
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <button className="act" disabled={!text.trim() || !!busy} onClick={check} data-testid="import-check">{busy === "check" ? <Loader2 className="animate-spin" /> : null}Check</button>
            <button className="act primary" disabled={!ok || !!busy} onClick={add} data-testid="import-add">{busy === "add" ? <Loader2 className="animate-spin" /> : null}Add to notebook</button>
            {!checked && text.trim() && <span className="tiny mute">Check it first: a plan is added only when it can be calculated as written.</span>}
          </div>
          {err && <p className="small mt-4" style={{ color: "var(--down)" }} data-testid="import-error">{err}</p>}
          {checked && ok && (
            <div className="mt-5" data-testid="import-reading">
              <div className="kicker mb-2" style={{ color: "var(--up)" }}>It can be calculated. This is how it reads:</div>
              <PlanCard plan={{ ...checked, waiting: false }} canEdit={false} busy={false} />
            </div>
          )}
          {checked && !ok && (
            <div className="mt-5" data-testid="import-problems">
              <div className="kicker mb-2" style={{ color: "var(--down)" }}>{checked.message || "The plan cannot be used as written."}</div>
              <ul className="flex flex-col gap-2">{(checked.problems || []).map((p: any, i: number) => (
                <li key={i} className="small"><span className="num amber mr-2">{p.path}</span><span className="soft">{p.message}</span></li>
              ))}</ul>
              {/* the tool's own hint is written for a model; a person is told what to do in plain words */}
              <p className="tiny mute mt-2">Nothing was calculated. Correct the places listed above and check the plan again.</p>
            </div>
          )}
        </div>
      </aside>
    </>
  );
}

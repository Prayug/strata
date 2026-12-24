// V13 /account: "Would this strategy have survived my account's rules?" A stored backtest, the account's rules in the user's own
// numbers, and the historical pass rate over every start date (strata.account through /api/account). Nothing here places an order.
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ApiError } from "@/lib/api";
import { Page, Prose, Section, Problem, Loading, Empty } from "@/pages/v12/ui";
import { num, staleLine3, when } from "@/pages/v12/format";
import { useCard, useEntries, type Entry } from "@/pages/v12/api";
import { usePassRate, useRuleSets, useSaveRuleSet, useDeleteRuleSet, type Rules } from "./account/api";
import { EMPTY, RulesForm, fromRules, readSize, toRules, type Form } from "./account/RulesForm";
import { Outcome } from "./account/Outcome";
import "./account/account.css";

// The address the assistant links to (account_page in strata/account/tools.py): ?backtest=<id>&rules=<the rules object, JSON>&size=<k>.
// The page fills the form from it and runs exactly that question. A link whose rules cannot be read says so and runs nothing.
export function linkedQuestion(params: URLSearchParams): { rules: Rules | null; size: string | null; problem: string | null } {
  const raw = params.get("rules");
  const size = params.get("size");
  if (raw === null) return { rules: null, size, problem: null };
  try {
    const r: unknown = JSON.parse(raw);
    if (r && typeof r === "object" && !Array.isArray(r)) return { rules: r as Rules, size, problem: null };
  } catch { /* the same message as a non-object below */ }
  return { rules: null, size, problem: "The link's rules could not be read (they are not a rules object), so nothing was run. Write the rules below, or ask the assistant for the link again." };
}

/** The source of rules that started from an example and were then changed. */
export const editedSource = (example: string) => `started from the example “${example}”, then changed`;

/** Whether any rule of the form differs from another form (the source and the date it was checked are not rules). */
export function differsFrom(a: Form, b: Form): boolean {
  return (Object.keys(b) as (keyof Form)[]).some((k) => k !== "source" && k !== "checked_on" && String(a[k] ?? "").trim() !== String(b[k] ?? "").trim());
}

// what a form asks, as text to compare; where the rules were read and when they were checked change no figure
const asked = (f: Form) => JSON.stringify({ ...toRules(f), source: undefined, checked_on: undefined });

const SIZE_PROBLEM = "The size is not a number above zero, so nothing was run. Write it as a plain number with a point for decimals, for example 1.5.";

// true when the form cannot hold some value of the link's rules: a key missing from what the form gives back, or a different value
function dropped(a: unknown, b: unknown): boolean {
  if (a === null || a === undefined) return false;
  if (typeof a !== "object") return typeof a === "number" || typeof b === "number" ? Number(a) !== Number(b) : a !== b;
  if (Array.isArray(a)) return !Array.isArray(b) || a.length !== b.length || a.some((x, i) => dropped(x, b[i]));
  if (!b || typeof b !== "object") return true;
  return Object.entries(a as Record<string, unknown>).some(([k, v]) => dropped(v, (b as Record<string, unknown>)[k]));
}

// users r2 D5: "Some of them have no box in this form" did not say which. The link's fields the form would drop, by name
// ("drawdown: stops rising at"); a field inside an object is named under the object's own name
function droppedNames(a: unknown, b: unknown, at = ""): string[] {
  if (a === null || a === undefined || typeof a !== "object" || Array.isArray(a)) return dropped(a, b) ? [at] : [];
  if (!b || typeof b !== "object") return [at];
  return Object.entries(a as Record<string, unknown>).flatMap(([k, v]) => droppedNames(v, (b as Record<string, unknown>)[k], at ? `${at}: ${k}` : k));
}
const fieldWords = (names: string[]) => names.filter(Boolean).map((n) => n.replace(/_/g, " ")).join("; ");

// the library's server-written phrase saying what differs from the closest sibling result (plan/library.py subtitles); may be empty
const subtitleOf = (e: Entry) => ((e as Entry & { subtitle?: string }).subtitle ?? "").trim();
/** A backtest as the list names it: several backtests of one question share its title, and what sets each apart is in the subtitle. */
const nameOf = (e: Entry) => [e.title, subtitleOf(e)].filter(Boolean).join(" · ");

/** A backtest the list does not hold, named by a link: withheld, a study, not stored at all, or only older than the ones listed (then nothing is said).
    Its own card says which: a withheld one used to be called deleted. */
function Unlisted({ id, card }: { id: string; card: ReturnType<typeof useCard> }) {
  const c = card.data;
  const other = <>Choose one from the list, or open the <Link to="/library">Library</Link>.</>;
  if (card.isLoading) return <small>Looking for this backtest…</small>;
  if (c?.status === "withheld" && c.kind === "backtest") {
    return <Problem testid="account-withheld-backtest" what={<><Link to={`/r/${id}`}>Its own page</Link> says why. Choose another one from the list.</>}>
      This backtest is withheld: a check of it failed, so its trades are not an answer and no account is followed on them.</Problem>;
  }
  if (c && c.kind !== "backtest") return <Problem testid="account-unknown-backtest" what={other}>“{id}” is a study, not a backtest, so it has no trades to follow.</Problem>;
  if (c) return null;
  if (card.error instanceof ApiError && card.error.status !== 404) return <Problem error={card.error} what={other} />;
  return <Problem testid="account-unknown-backtest" what={other}>There is no stored backtest called “{id}” in the library: it may have been deleted, or the link is mistyped.</Problem>;
}

export default function Account() {
  const [params, setParams] = useSearchParams();
  // the address names the backtest (?backtest=) and, once a question has been answered, its rules and size (?rules=, ?size=): opening
  // it runs that question again (users r1 #3, #18). ?result= from older links and other pages is still read.
  const resultId = params.get("backtest") ?? params.get("result") ?? "";
  useEffect(() => { window.scrollTo(0, 0); }, []); // users r1 #19: the page opened scrolled to the middle of the form
  const entries = useEntries({ kind: "backtest", limit: 500 });
  const sets = useRuleSets();
  const save = useSaveRuleSet();
  const del = useDeleteRuleSet();
  const run = usePassRate();
  const [form, setForm] = useState<Form>(EMPTY);
  const [chosen, setChosen] = useState("");
  const [saveName, setSaveName] = useState("");
  const [deleting, setDeleting] = useState(false); // Delete was clicked, and the page asks once before it deletes
  const [size, setSize] = useState("1");
  const [ran, setRan] = useState<{ resultId: string; rules: Rules; size: number; form: Form } | null>(null); // what the answer on screen was asked with
  const linked = useMemo(() => linkedQuestion(params), []); // eslint-disable-line react-hooks/exhaustive-deps -- read once, on opening
  const linkedRan = useRef(false);
  const [linkNote, setLinkNote] = useState<string | null>(null);
  const [sizeProblem, setSizeProblem] = useState<string | null>(null);

  const backtests = useMemo(() => (entries.data?.entries ?? []).filter((e) => e.ref.startsWith("result:") && e.status !== "withheld"), [entries.data]);
  const unlisted = !!resultId && !!entries.data && !backtests.some((e) => e.ref === `result:${resultId}`);
  const card = useCard(resultId, unlisted);
  const usable = !unlisted || (card.data?.kind === "backtest" && card.data.status !== "withheld"); // a withheld one, a study or none has no trades to follow
  const answered = backtests.find((e) => e.ref === `result:${ran?.resultId}`); // the backtest the answer on screen is about
  const all = [...(sets.data?.saved ?? []), ...(sets.data?.examples ?? [])];

  // a link from the assistant: fill the form from its rules and size and run that exact question once (the rules object as the link
  // gave it, so a field the form has no box for is still part of the run, and the page says so)
  useEffect(() => {
    if (linkedRan.current || !linked.rules || !resultId) return;
    linkedRan.current = true;
    const rules = linked.rules;
    // a link without a size runs the backtest's own size (1); a size that is there but not a number above zero runs nothing
    const k = linked.size !== null && linked.size.trim() !== "" ? readSize(linked.size) : 1;
    setForm(fromRules(rules));
    setChosen("");
    setSize(linked.size?.trim() ? linked.size : "1"); // the box shows the size that is run
    if (k === null) { setSizeProblem(SIZE_PROBLEM); return; }
    setLinkNote(!dropped(rules, toRules(fromRules(rules)))
      ? "Opened from a link: the rules and the size below are the link's, and the answer under them is for exactly those."
      : `Opened from a link: the answer below is for the link's rules. Some of them have no box in this form (${fieldWords(droppedNames(rules, toRules(fromRules(rules)))) || "a field inside the rules"}), so running it again from the form would leave them out.`);
    setRan({ resultId, rules, size: k, form: fromRules(rules) });
    run.mutate({ result_id: resultId, rules, size: k });
  }, [linked, resultId]); // eslint-disable-line react-hooks/exhaustive-deps

  // a first visit starts from the first example, so the form is never a wall of empty boxes
  useEffect(() => {
    if (!chosen && sets.data && form === EMPTY && !linked.rules) {
      const first = sets.data.saved[0] ?? sets.data.examples[0];
      if (first) { setChosen(first.name); setForm(fromRules(first.rules)); }
    }
  }, [sets.data, chosen, form, linked.rules]);

  const pick = (name: string) => {
    setChosen(name);
    setDeleting(false);
    save.reset(); // an open question about another name is not carried over to this one
    const s = all.find((x) => x.name === name);
    if (s) setForm(fromRules(s.rules));
    if (s && !s.example) setSaveName(s.name);
  };
  const go = () => {
    const rules = toRules(form);
    const k = readSize(size);
    setLinkNote(null);
    if (k === null) {
      // nothing is run, and no earlier answer stays under a question that was refused (a refusal by the server clears it the same way)
      setSizeProblem(SIZE_PROBLEM);
      setRan(null);
      run.reset();
      return;
    }
    setSizeProblem(null);
    setRan({ resultId, rules, size: k, form });
    run.mutate({ result_id: resultId, rules, size: k }, {
      // users r1 #3, #18: the address now names the question that was answered (the backtest, these rules, this size), so reopening
      // or sharing it runs the same question again (the run is deterministic). Only after a run that answered: a refused one keeps the old address.
      // The size written is the number that was run, never the box's text (review 2 S2-2).
      onSuccess: () => setParams({ backtest: resultId, rules: JSON.stringify(rules), size: String(k) }, { replace: true }),
    });
  };
  const chosenSet = all.find((x) => x.name === chosen);
  const saveAs = (replace: boolean) => save.mutate({ name: saveName.trim(), rules: toRules(form), replace }, { onSuccess: (r) => { if (!r.taken) setChosen(r.name); } });
  const taken = save.data?.taken;
  // V13 final walk: after a rule was edited, the form and the answer's readback still named the example as the rules' source. Once any
  // value differs from the example the form started from, the source says so; it goes back if every value is the example's again.
  // A source the owner typed is left alone.
  const changedFromExample = !!chosenSet?.example && differsFrom(form, fromRules(chosenSet.rules));
  useEffect(() => {
    if (!chosenSet?.example) return;
    const own = fromRules(chosenSet.rules).source;
    const edited = editedSource(chosenSet.name);
    if (changedFromExample && form.source === own) setForm((f) => ({ ...f, source: edited }));
    else if (!changedFromExample && form.source === edited) setForm((f) => ({ ...f, source: own }));
  }, [changedFromExample, chosenSet, form.source]);
  // an answer is never left on screen as if it answered the fields as they are now
  const outdated = !!ran && (ran.resultId !== resultId || ran.size !== readSize(size) || asked(ran.form) !== asked(form));
  const answerRef = useRef<HTMLDivElement>(null);
  useEffect(() => { if (run.data && answerRef.current) answerRef.current.scrollIntoView({ behavior: "smooth", block: "start" }); }, [run.data]);

  return (
    <Page testid="account-page">
      <Prose>
        <p className="acc-kicker">Account rules</p>
        <h1 className="v12r-lead">Would this strategy have survived my account's rules?</h1>
        <p className="acc-sub">
          This page is for an evaluation or funded account with rules such as a profit target, a drawdown limit and a daily loss limit; an ordinary brokerage
          account has none of these. Pick a stored backtest and write the account's rules in your own numbers. Strata starts an account on every day the backtest
          entered a trade and follows the trades that really came after it, so you see {form === EMPTY || form.profit_target.trim()
            ? "how often it passed, what ended the failures, and how long passing took." : "how often it survived to the end of the data and what ended the accounts that failed."}
        </p>
      </Prose>

      <Section q="Which backtest?">
        {entries.isLoading && <Loading loading text="Reading the library…" />}
        {entries.error && <Problem error={entries.error} what="Check that Strata's engine is running, then reload this page." />}
        {entries.data && backtests.length === 0 && <Empty>No confirmed backtest is stored yet. Ask Strata to run one from the Ask page, then come back here.</Empty>}
        {backtests.length > 0 && (
          <div className="acc-field">
            <label htmlFor="acc-bt">Stored backtest</label>
            <select id="acc-bt" className="acc-input" value={resultId} data-testid="account-backtest"
              onChange={(e) => { setParams(e.target.value ? { backtest: e.target.value } : {}); run.reset(); }}>
              <option value="">Choose a backtest…</option>
              {unlisted && <option value={resultId}>{card.data?.kind === "backtest" ? `${card.data.question || resultId}${card.data.status === "withheld" ? " · withheld" : ""} · ${resultId}` : resultId}</option>}
              {/* users r1 #21, #22: many entries share one title; the server's subtitle (what differs from the closest sibling), the date and the id tell them apart */}
              {backtests.map((e) => <option key={e.ref} value={e.ref.slice(7)}>{nameOf(e)}{e.symbol ? ` · ${e.symbol}` : ""} · {e.created ? e.created.slice(0, 10) : ""} · {e.ref.slice(7)}{e.stale ? ` · ${staleLine3(e.stale)}` : ""}</option>)}
            </select>
            {unlisted && <Unlisted id={resultId} card={card} />}
            {resultId && entries.data && usable
              && <small><Link to={`/r/${resultId}`}>Open this backtest's own page: what it trades, its entry, exits and contracts</Link></small>}
            <small>
              To test your own strategy, describe it on the <Link to="/">Ask page</Link> (for example the entry, the stop, the target and the contracts); once its backtest
              has run it appears in this list.
            </small>
          </div>
        )}
      </Section>

      <Section q="What are the account's rules?" lede="Write them from your account's current terms. Strata has no firm's rules built in; the examples are round numbers to start from. Allowed trading hours and a flat-by time are not rules Strata can simulate yet, so they are not here.">
        <div className="acc-row">
          <div className="acc-field">
            <label htmlFor="acc-set">Start from</label>
            <select id="acc-set" className="acc-input" value={chosen} onChange={(e) => pick(e.target.value)} data-testid="account-ruleset">
              <option value="">Empty rules</option>
              {(sets.data?.saved.length ?? 0) > 0 && <optgroup label="Your rule sets">{sets.data!.saved.map((s) => <option key={s.name} value={s.name}>{s.name}</option>)}</optgroup>}
              <optgroup label="Examples (not any firm's terms)">{(sets.data?.examples ?? []).map((s) => <option key={s.name} value={s.name}>{s.name}</option>)}</optgroup>
            </select>
            {changedFromExample && <p className="v12-under" data-testid="account-changed-from-example">Changed since: the rules below are as entered, no longer the example's.</p>}
          </div>
        </div>
        {sets.error && <Problem error={sets.error} what="Saved rule sets could not be read; you can still type the rules below." />}
        {/* review 2 S2-1: the file exists but cannot be read; the server names it and refuses to write over it */}
        {sets.data?.unreadable && <Problem testid="account-rulesets-unreadable" what="You can still type the rules below and run them.">{sets.data.unreadable}</Problem>}
        <RulesForm form={form} set={setForm} />
        <div className="acc-row">
          <div className="acc-field">
            <label htmlFor="acc-name">Save these rules as</label>
            <input id="acc-name" className="acc-input" value={saveName} onChange={(e) => { setSaveName(e.target.value); save.reset(); }} placeholder="My evaluation account" />
          </div>
          <button className="acc-button quiet" disabled={!saveName.trim() || save.isPending} onClick={() => saveAs(false)}>
            {save.isPending ? "Saving…" : "Save"}
          </button>
          {chosenSet && !chosenSet.example && (
            <button className="acc-button quiet" disabled={del.isPending || deleting} onClick={() => setDeleting(true)}>Delete “{chosenSet.name}”</button>
          )}
        </div>
        {taken && (
          <Problem testid="account-replace" what={<>
            <button className="acc-button quiet" data-testid="account-replace-yes" disabled={save.isPending} onClick={() => saveAs(true)}>Replace it</button>{" "}
            <button className="acc-button quiet" onClick={() => save.reset()}>Keep it</button>
          </>}>You already have a rule set called “{taken.name}”{taken.saved ? `, saved ${when(taken.saved)}` : ""}. Nothing was saved. Replace it?</Problem>
        )}
        {deleting && chosenSet && !chosenSet.example && (
          <Problem testid="account-delete-ask" what={<>
            <button className="acc-button quiet" data-testid="account-delete-yes" disabled={del.isPending}
              onClick={() => del.mutate(chosenSet.name, { onSuccess: () => { setChosen(""); setDeleting(false); } })}>Delete it</button>{" "}
            <button className="acc-button quiet" onClick={() => setDeleting(false)}>Keep it</button>
          </>}>Delete “{chosenSet.name}”? It cannot be brought back.</Problem>
        )}
        {/* a 409 is the unreadable rule sets file (review 2 S2-1): the server's sentence says what to do; there is no field to correct */}
        {save.error && <Problem error={save.error} testid="account-save-error"
          what={save.error instanceof ApiError && save.error.status === 422 ? "Correct the fields named here and save again." : undefined} />}
        {del.error && <Problem error={del.error} testid="account-delete-error" />}
        {save.data && !save.data.taken && <p className="v12-under" role="status">Saved as “{save.data.name}”. Next time, pick it under “Start from”.</p>}
      </Section>

      <Section q="Run it">
        <div className="acc-row">
          <div className="acc-field">
            <label htmlFor="acc-size">Size: multiply every trade by</label>
            <input id="acc-size" className="acc-input narrow" inputMode="decimal" value={size} aria-invalid={sizeProblem ? true : undefined}
              aria-describedby={sizeProblem ? "acc-size-problem" : undefined} onChange={(e) => { setSize(e.target.value); setSizeProblem(null); }} />
            {sizeProblem && <small id="acc-size-problem" className="acc-size-problem" role="alert" data-testid="account-size-problem">{sizeProblem}</small>}
          </div>
          <button className="acc-button" data-testid="account-run" disabled={!resultId || !usable || run.isPending} onClick={go}>
            {run.isPending ? "Following every start date…" : "Follow an account from every start date"}
          </button>
        </div>
        {!resultId && <p className="v12-under">Choose a backtest above first.</p>}
        {/* users r1 #17: what one trade of the backtest holds, from the server, so the multiple can be chosen knowing it */}
        {run.data?.path?.contracts_per_trade_before_size && ran?.resultId === resultId && (() => {
          const c = run.data.path.contracts_per_trade_before_size, k = readSize(size);
          const held = c.min === c.max ? `${num(c.min, 2)} contract${c.min === 1 ? "" : "s"}` : `${num(c.min, 2)} to ${num(c.max, 2)} contracts (the middle trade ${num(c.median, 2)})`;
          return <p className="v12-under" data-testid="account-contracts">Each trade of this backtest held {held}{k && `; the size ${num(k, 6)} multiplies that`}.</p>;
        })()}
        {linked.problem && <Problem testid="account-link-problem">{linked.problem}</Problem>}
        {linkNote && !outdated && <p className="v12-under" data-testid="account-linked" role="status">{linkNote}</p>}
        {run.error && <Problem error={run.error} testid="account-error"
          what={!usable ? "Choose another backtest." : run.error instanceof ApiError && run.error.status === 422 ? "Correct the fields named here and run it again." : run.error instanceof ApiError && run.error.status === 404 ? "Choose another backtest." : "Check that Strata's engine is running, then try again."} />}
      </Section>

      {run.data && ran && (
        <div className="acc-answer" ref={answerRef} tabIndex={-1}>
          {outdated && (
            <Problem testid="account-changed" what={<button className="acc-button quiet" data-testid="account-rerun" disabled={!resultId || !usable} onClick={go}>Work it out again</button>}>
              These figures are for the settings before your change.</Problem>
          )}
          {run.data.status === "no_trades" ? <Empty>{run.data.note}</Empty> : <Outcome d={run.data} name={answered && nameOf(answered)} rules={ran.rules} size={ran.size} />}
        </div>
      )}
    </Page>
  );
}

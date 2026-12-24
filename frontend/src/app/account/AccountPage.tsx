/* Would this strategy have survived my account's rules? A saved backtest, the account's rules in the reader's own numbers, and what became of
   an account opened on every day the backtest entered a trade (strata.account through /api/account). The address holds the question that is
   answered (?backtest=, ?rules=, ?size=), so reopening it, or a link from the assistant, runs exactly that question. Nothing here places an order. */
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Failed } from "@/components/common";
import { ApiError } from "@/lib/api";
import { useCard, useEntries, type Entry } from "@/pages/v12/api";
import { num, staleLine3, when } from "@/pages/v12/format";
import { Problem } from "@/pages/v12/ui";
import { useChoice } from "../choice";
import { useDeleteRuleSet, usePassRate, useRuleSets, useSaveRuleSet, type RuleSet } from "./api";
import { Answer } from "./Answer";
import { askedOf, differsFrom, dropped, droppedNames, editedSource, EMPTY, fieldWords, fromRules, questionOf, readSize, SIZE_PROBLEM, toRules, type Form } from "./form";
import { RulesForm } from "./RulesForm";
import "../result/result.css";
import "./account.css";

const LAST = "strata.account.rules";   // the rules last worked with, so the next backtest starts from them
const lastRules = () => { try { const r: unknown = JSON.parse(localStorage.getItem(LAST) ?? "null"); return r && typeof r === "object" ? (r as Record<string, unknown>) : null; } catch { return null; } };
const keepLast = (rules: unknown) => { try { localStorage.setItem(LAST, JSON.stringify(rules)); } catch { /* the first example is offered instead */ } };

/** A backtest as the list names it: several backtests of one question share its title, and what sets each apart is in the subtitle. */
const nameOf = (e: Entry) => [e.title, (e.subtitle ?? "").trim()].filter(Boolean).join(" · ");
const idOf = (e: Entry) => e.ref.slice(7);

export default function AccountPage() {
  const { params, set } = useChoice();
  const id = params.get("backtest") ?? params.get("result") ?? "";   // ?result= from older links is still read
  const rulesText = params.get("rules"), sizeText = params.get("size");
  const asked = useMemo(() => questionOf(rulesText, sizeText), [rulesText, sizeText]);
  const entries = useEntries({ kind: "backtest", limit: 500 });
  const sets = useRuleSets();
  const backtests = useMemo(() => (entries.data?.entries ?? []).filter((e) => e.ref.startsWith("result:") && e.status !== "withheld"), [entries.data]);
  const unlisted = !!id && !!entries.data && !backtests.some((e) => idOf(e) === id);
  const card = useCard(id, unlisted);
  const usable = !!id && (!unlisted || (card.data?.kind === "backtest" && card.data.status !== "withheld"));   // a withheld one, a study or none has no trades to follow
  const [form, setForm] = useState<Form | null>(null);
  const [size, setSize] = useState("1");
  const [chosen, setChosen] = useState("");
  const [sizeProblem, setSizeProblem] = useState<string | null>(null);
  const all = useMemo(() => [...(sets.data?.saved ?? []), ...(sets.data?.examples ?? [])], [sets.data]);
  const named = (rules: Record<string, unknown>) => all.find((x) => askedOf(x.rules) === askedOf(rules))?.name ?? "";

  // the form shows the question of the address; without one, the rules last worked with, the first saved ones, or the first example
  const askedText = asked.rules ? askedOf(asked.rules) : null;
  useEffect(() => {
    if (rulesText !== null) {
      if (asked.rules && (!form || askedOf(toRules(form)) !== askedText)) { setForm(fromRules(asked.rules)); setChosen(named(asked.rules)); }
      if (sizeText?.trim()) setSize(sizeText);
      setSizeProblem(asked.rules && asked.size === null ? SIZE_PROBLEM : null);
      if (!asked.rules && !form && sets.data) begin();
    } else if (!form && (sets.data || sets.isError)) begin();
  }, [rulesText, sizeText, sets.data, sets.isError]); // eslint-disable-line react-hooks/exhaustive-deps
  function begin() {
    const kept = lastRules(), first = sets.data?.saved[0] ?? sets.data?.examples[0];
    const rules = kept ?? first?.rules;
    setForm(rules ? fromRules(rules) : EMPTY);
    setChosen(rules ? named(rules) : "");
  }
  // a set chosen by its name once the list of sets is there (a link can arrive before it)
  useEffect(() => { if (form && !chosen && all.length) setChosen(named(toRules(form))); }, [all]); // eslint-disable-line react-hooks/exhaustive-deps

  const run = usePassRate(usable ? id : "", asked.rules, asked.size);
  // opened from a backtest without rules: the rules on the screen are answered at once
  useEffect(() => { if (usable && rulesText === null && form && !sizeProblem) set({ rules: JSON.stringify(toRules(form)), size: "1" }); }, [usable, id, form === null]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (run.data && asked.rules && !run.isPlaceholderData) keepLast(asked.rules); }, [run.data, run.isPlaceholderData]); // eslint-disable-line react-hooks/exhaustive-deps

  const go = () => {
    const k = readSize(size);
    if (k === null || !form) { setSizeProblem(SIZE_PROBLEM); return; }
    setSizeProblem(null);
    const rules = JSON.stringify(toRules(form));
    if (rules === rulesText && String(k) === sizeText) { void run.refetch(); return; }
    set({ backtest: id, result: null, rules, size: String(k), start: null, show: null, by: null, find: null });
  };
  const chosenSet = all.find((x) => x.name === chosen);
  // rules that began as an example say so in their source, and go back to the example's own once every value is the example's again
  const changed = !!form && !!chosenSet?.example && differsFrom(form, fromRules(chosenSet.rules));
  useEffect(() => {
    if (!chosenSet?.example || !form) return;
    const own = fromRules(chosenSet.rules).source, edited = editedSource(chosenSet.name);
    if (changed && form.source === own) setForm({ ...form, source: edited });
    else if (!changed && form.source === edited) setForm({ ...form, source: own });
  }, [changed, chosenSet, form]);
  // an answer is never left on screen as if it answered the fields as they are now
  const outdated = !!run.data && !!form && (askedOf(toRules(form)) !== askedText || readSize(size) !== asked.size);
  const more = asked.rules && dropped(asked.rules, toRules(fromRules(asked.rules))) ? fieldWords(droppedNames(asked.rules, toRules(fromRules(asked.rules)))) || "a field inside the rules" : null;
  const held = run.data?.path?.contracts_per_trade_before_size;
  const answered = backtests.find((e) => idOf(e) === run.data?.backtest?.result_id);

  return (
    <div className="pg acc" data-testid="account-page">
      <h1 className="pg-h">Account rules</h1>
      <p className="pg-sub">Would a strategy have survived your account’s limits? An account is opened on every day the backtest entered a trade and follows the trades that really came after it.</p>

      {!id || (unlisted && !usable) ? <Choose list={backtests} loading={entries.isLoading} error={entries.error} again={() => entries.refetch()} pick={(x) => set({ backtest: x, result: null, start: null, show: null, by: null, find: null })}>{id && <Unlisted id={id} card={card} />}</Choose> : (
        <div className="acc-which">
          <label htmlFor="acc-bt">Backtest</label>
          <select id="acc-bt" value={id} data-testid="account-backtest" onChange={(e) => set({ backtest: e.target.value, result: null, start: null, show: null, by: null, find: null })}>
            {unlisted && <option value={id}>{card.data?.question || id}</option>}
            {!entries.data && <option value={id}>Reading the library…</option>}
            {backtests.map((e) => <option key={e.ref} value={idOf(e)}>{nameOf(e)}, {e.created ? e.created.slice(0, 10) : ""}{e.stale ? `, ${staleLine3(e.stale)}` : ""}</option>)}
          </select>
          <Link to={`/r/${id}`}>Open it</Link>
          <span className="acc-size" data-problem={sizeProblem ? true : undefined}>
            <label htmlFor="acc-size">Size</label>
            <input id="acc-size" inputMode="decimal" value={size} aria-invalid={sizeProblem ? true : undefined} aria-describedby={sizeProblem ? "acc-size-problem" : undefined} data-testid="account-size" autoComplete="off"
              onChange={(e) => { setSize(e.target.value); setSizeProblem(null); }} onKeyDown={(e) => { if (e.key === "Enter") go(); }} />
            <small data-testid="account-contracts">times the backtest’s{held && !outdated ? `: ${heldWords(held, readSize(size))}` : ""}</small>
          </span>
        </div>
      )}
      {sizeProblem && <p className="note warn" id="acc-size-problem" role="alert" data-testid="account-size-problem">{sizeProblem}</p>}

      {asked.problem && !asked.rules && <Problem testid="account-link-problem">{asked.problem}</Problem>}
      <form className="acc-rules" onSubmit={(e) => { e.preventDefault(); if (usable) go(); }}>
        <Sets sets={sets.data?.saved ?? []} examples={sets.data?.examples ?? []} chosen={chosen} changed={changed} form={form}
          pick={(name) => { setChosen(name); const s = all.find((x) => x.name === name); setForm(s ? fromRules(s.rules) : EMPTY); }} onSaved={setChosen} />
        {sets.error && <Problem error={sets.error} what="Saved rules could not be read; you can still type the rules below." />}
        {sets.data?.unreadable && <Problem testid="account-rulesets-unreadable" what="You can still type the rules below and run them.">{sets.data.unreadable}</Problem>}
        {form && <RulesForm form={form} set={setForm}>
          <button className={outdated || !run.data ? "btn2 main" : "btn2"} type="submit" data-testid="account-run" disabled={!usable || run.isFetching}>{run.isFetching ? "Following every start…" : outdated ? "Work it out again" : "Follow every start"}</button>
        </RulesForm>}
        {!id && backtests.length > 0 && <p className="note">Choose a backtest above first.</p>}
        {more && !outdated && <p className="note" data-testid="account-linked">The answer below is for the link’s rules. Some of them have no box here ({more}), so running it again from these boxes would leave them out.</p>}
      </form>

      {run.error ? <Problem error={run.error} testid="account-error" what={run.error instanceof ApiError && run.error.status === 422 ? "Correct the fields named here and run it again." : run.error instanceof ApiError && run.error.status === 404 ? "Choose another backtest." : "Try again in a moment."} />
        : run.data && usable ? (
          <div className="acc-answer" aria-busy={run.isPlaceholderData || undefined} data-old={outdated || undefined}>
            {run.isPlaceholderData ? <p className="note warn" role="status" data-testid="account-changed">Following every start with the new settings. The figures below are still those of the settings before.</p>
              : outdated && <p className="note warn" role="status" data-testid="account-changed">These figures are for the settings before your change. <button className="lnk" onClick={go} data-testid="account-rerun">Work it out again</button></p>}
            {run.data.status === "no_trades" ? <p className="find-none">{run.data.note}</p> : <Answer d={run.data} name={answered && nameOf(answered)} rules={asked.rules!} size={asked.size!} />}
          </div>
        ) : run.isFetching ? <p className="find-none" role="status">Following an account from every start…</p> : null}
    </div>
  );
}

/** What one trade holds at this size, so the size can be chosen knowing it. */
function heldWords(c: { min: number; median: number; max: number }, k: number | null): string {
  const x = (n: number) => num(n * (k ?? 1), 2);
  return c.min === c.max ? `${x(c.min)} contract${c.min * (k ?? 1) === 1 ? "" : "s"} a trade` : `${x(c.min)} to ${x(c.max)} contracts a trade`;
}

/** No backtest is named yet: the newest ones, one press each; none saved yet: the way to the first. */
function Choose({ list, loading, error, again, pick, children }: { list: Entry[]; loading: boolean; error: unknown; again: () => void; pick: (id: string) => void; children?: React.ReactNode }) {
  const [many, setMany] = useState(false);
  if (error) return <Failed what="The library could not be read." error={error} again={again} />;
  if (loading) return <p className="find-none" role="status">Reading the library…</p>;
  if (!list.length) return <>{children}<p className="find-none" data-testid="account-none">No backtest is saved yet. <Link to="/">Run one of the ready strategies on Ask</Link>, then check it here.</p></>;
  return (
    <section className="acc-choose" data-testid="account-choose">
      {children}
      <h2>Which backtest?</h2>
      <ul className="goon">
        {(many ? list : list.slice(0, 6)).map((e) => (
          <li key={e.ref}><a href={`/account?backtest=${idOf(e)}`} onClick={(x) => { if (x.metaKey || x.ctrlKey) return; x.preventDefault(); pick(idOf(e)); }}><b>{e.title}</b><time>{when(e.created)}</time><span>{e.subtitle}</span></a></li>
        ))}
      </ul>
      {list.length > 6 && !many && <button className="lnk" onClick={() => setMany(true)}>Show all {list.length}</button>}
    </section>
  );
}

/** The rules to start from, and keeping them under a name. A name that is taken is asked about before anything is replaced. */
function Sets({ sets, examples, chosen, changed, form, pick, onSaved }: { sets: RuleSet[]; examples: RuleSet[]; chosen: string; changed: boolean; form: Form | null; pick: (name: string) => void; onSaved: (name: string) => void }) {
  const save = useSaveRuleSet(), del = useDeleteRuleSet();
  const [naming, setNaming] = useState(false), [name, setName] = useState(""), [asking, setAsking] = useState(false);
  const box = useRef<HTMLInputElement>(null);
  const own = sets.find((s) => s.name === chosen);
  const saveAs = (replace: boolean) => form && save.mutate({ name: name.trim(), rules: toRules(form), replace }, { onSuccess: (r) => { if (!r.taken) { onSaved(r.name); setNaming(false); } } });
  const taken = save.data?.taken;
  return (
    <>
      <div className="acc-sets">
        <label htmlFor="acc-set">Rules</label>
        <select id="acc-set" value={chosen} onChange={(e) => { setAsking(false); setNaming(false); save.reset(); pick(e.target.value); }} data-testid="account-ruleset">
          <option value="">{form && chosen === "" ? "As typed below" : "Empty rules"}</option>
          {sets.length > 0 && <optgroup label="Your rule sets">{sets.map((s) => <option key={s.name} value={s.name}>{s.name}</option>)}</optgroup>}
          <optgroup label="Examples, not any firm’s terms">{examples.map((s) => <option key={s.name} value={s.name}>{s.name}</option>)}</optgroup>
        </select>
        {changed && <span className="note" data-testid="account-changed-from-example">changed below</span>}
        {!naming && <button type="button" className="lnk quiet" onClick={() => { setNaming(true); setName(own?.name ?? ""); save.reset(); requestAnimationFrame(() => box.current?.focus()); }} data-testid="account-save-open">Save these rules</button>}
        {own && !naming && !asking && <button type="button" className="lnk quiet" onClick={() => setAsking(true)} data-testid="account-delete">Delete “{own.name}”</button>}
        {naming && (
          <span className="acc-name">
            <input ref={box} value={name} onChange={(e) => { setName(e.target.value); save.reset(); }} placeholder="My evaluation account" aria-label="Save these rules as"
              onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); if (name.trim()) saveAs(false); } if (e.key === "Escape") setNaming(false); }} />
            <button type="button" className="btn2" disabled={!name.trim() || save.isPending} onClick={() => saveAs(false)} data-testid="account-save">{save.isPending ? "Saving…" : "Save"}</button>
            <button type="button" className="lnk quiet" onClick={() => { setNaming(false); save.reset(); }}>Cancel</button>
          </span>
        )}
        {save.data && !save.data.taken && !naming && <span className="note" role="status">Saved as “{save.data.name}”.</span>}
      </div>
      {!own && !naming && chosen.startsWith("Example") && !changed && <p className="note acc-hyp">A made-up example with round numbers. Put your account’s own terms in the boxes.</p>}
      {taken && (
        <p className="note warn" role="alert" data-testid="account-replace">You already have rules called “{taken.name}”{taken.saved ? `, saved ${when(taken.saved)}` : ""}. Nothing was saved.{" "}
          <button type="button" className="lnk" data-testid="account-replace-yes" disabled={save.isPending} onClick={() => saveAs(true)}>Replace them</button> or give these another name.</p>
      )}
      {asking && own && (
        <p className="note warn" role="alert" data-testid="account-delete-ask">Delete “{own.name}”? It cannot be brought back.{" "}
          <button type="button" className="lnk" data-testid="account-delete-yes" disabled={del.isPending} onClick={() => del.mutate(own.name, { onSuccess: () => { pick(""); setAsking(false); } })}>Delete it</button>{" "}
          <button type="button" className="lnk quiet" onClick={() => setAsking(false)}>Keep it</button></p>
      )}
      {save.error && <Problem error={save.error} testid="account-save-error" what={save.error instanceof ApiError && save.error.status === 422 ? "Correct the fields named here and save again." : undefined} />}
      {del.error && <Problem error={del.error} testid="account-delete-error" />}
    </>
  );
}

/** A backtest the list does not hold, named by a link: withheld, a study, or not stored at all. Its own card says which. */
function Unlisted({ id, card }: { id: string; card: ReturnType<typeof useCard> }) {
  const c = card.data;
  if (card.isLoading) return <p className="note">Looking for this backtest…</p>;
  if (c?.status === "withheld" && c.kind === "backtest") {
    return <Problem testid="account-withheld-backtest" what={<><Link to={`/r/${id}`}>Its own page</Link> says why. Choose another one below.</>}>This backtest is withheld: a check of it failed, so its trades are not an answer and no account is followed on them.</Problem>;
  }
  if (c && c.kind !== "backtest") return <Problem testid="account-unknown-backtest" what="Choose a backtest below.">“{c.question || id}” is a study of what the market did, not a backtest, so it has no trades to follow.</Problem>;
  if (c) return null;
  if (card.error instanceof ApiError && card.error.status !== 404) return <Problem error={card.error} what="Choose a backtest below." />;
  return <Problem testid="account-unknown-backtest" what="Choose one below.">There is no saved backtest called “{id}”: it may have been deleted, or the link is mistyped.</Problem>;
}

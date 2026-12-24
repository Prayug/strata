/* The same start dates followed again with another size or another kind of drawdown: which of them change their result, and the first rule
   that made the difference. Every figure and every sentence of the answer is the server's (strata/account/compare.py). */
import { useState } from "react";
import { Table, Problem } from "@/pages/v12/ui";
import { date, num, plural } from "@/pages/v12/format";
import { useChoice } from "../choice";
import { FieldBox } from "../Fields";
import { useComparison, type PassRate, type Rules, type Switched } from "./api";
import { DRAWDOWNS, readSize } from "./form";
import { firstRuleWords, resultWords } from "./words";

export function Changes({ d, rules, size }: { d: PassRate; rules: Rules; size: number }) {
  const { set: open } = useChoice();
  const cmp = useComparison();
  const [sizeText, setSizeText] = useState("");
  const [kind, setKind] = useState("");
  const [badSize, setBadSize] = useState(false);
  const dd = rules.drawdown as ({ kind?: string } & Rules) | undefined;
  const now = DRAWDOWNS.find(([k]) => k === dd?.kind);
  // an answer never stays under a field that was changed after it
  const change = (to: (v: string) => void) => (v: string) => { to(v); setBadSize(false); cmp.reset(); };
  const run = () => {
    const other = sizeText.trim() === "" ? undefined : readSize(sizeText);
    if (other === null) { setBadSize(true); return; }
    const { stops_rising_at: _lock, ...fixed } = dd ?? {}; // a static drawdown does not move, so it has no level to stop rising at
    cmp.mutate({ result_id: d.backtest.result_id, rules, size, compare_with: {
      ...(other === undefined ? {} : { size: other }),
      ...(kind ? { rules: { ...rules, drawdown: { ...(kind === "static" ? fixed : dd), kind } } } : {}),
    } });
  };
  const c = cmp.data;
  return (
    <section className="acc-if" data-testid="account-whatif">
      <h2>What changes if…</h2>
      <form className="flds" onSubmit={(e) => { e.preventDefault(); if (kind || sizeText.trim()) run(); }}>
        {now && <FieldBox label="The drawdown is" type="choice" value={kind} onChange={change(setKind)} testid="account-whatif-drawdown"
          choices={[["", `${now[1]}, as now`], ...DRAWDOWNS.filter(([k]) => k !== now[0]).map(([k, name]) => [k, name] as [string, string])]} />}
        <FieldBox label="The size is" type="number" value={sizeText} onChange={change(setSizeText)} placeholder={num(size, 6)} after="× the backtest’s" testid="account-whatif-size" problem={badSize} />
        <button className="btn2" type="submit" disabled={cmp.isPending || (!kind && sizeText.trim() === "")} data-testid="account-whatif-run">{cmp.isPending ? "Following every start again…" : "Show what changes"}</button>
      </form>
      {badSize && <Problem testid="account-whatif-problem">The size is not a number above zero, so nothing was compared. Write it as a plain number with a point for decimals, for example 1.5.</Problem>}
      {cmp.error && <Problem error={cmp.error} testid="account-whatif-problem" />}
      {c && (
        <div data-testid="account-whatif-result">
          <p className="second" data-testid="account-whatif-answer">{c.answer}</p>
          {c.switched.length > 0 && (
            <>
              <Table<Switched> testid="account-switched" label="The start dates whose result changed" maxHeight={330} rowKey={(r) => r.start} rows={c.switched} columns={[
                { key: "start", label: "Opened", render: (r) => <button className="lnk" onClick={() => { open({ start: r.start, show: null, by: null, find: null }); document.getElementById("starts")?.scrollIntoView({ block: "start" }); }}>{date(r.start)}</button> },
                { key: "before", label: "As now", render: (r) => resultWords(r.before) },
                { key: "after", label: "With the change", render: (r) => resultWords(r.after) },
                { key: "first_rule", label: "First rule to make a difference", render: (r) => firstRuleWords(r.first_rule) },
                ...(c.not_certain ? [{ key: "certain", label: "Settled", render: (r: Switched) => (r.certain ? "Yes" : "No") }] : []),
              ]} />
              <p className="note">Both ways are {c.reading === "conservative" ? "the stricter" : "the kinder"} reading. The first rule to make a difference is the first thing a rule did to only one of the two accounts, reaching the profit
                target included; that account may have ended later, by another rule.{c.not_certain ? ` ${plural(c.not_certain, "change")} ${c.not_certain === 1 ? "is" : "are"} not settled: what happened inside a trade decides ${c.not_certain === 1 ? "it" : "them"}, and that is only partly known.` : ""}</p>
            </>
          )}
        </div>
      )}
    </section>
  );
}

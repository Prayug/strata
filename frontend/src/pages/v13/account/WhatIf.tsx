// V14 /account: the same start dates followed again with another size or another kind of drawdown: which of them change their result, and the
// first rule that made the difference. Every figure and every sentence of the answer is the server's (strata/account/compare.py).
import { useState } from "react";
import { Section, Table, Problem } from "@/pages/v12/ui";
import { date, num } from "@/pages/v12/format";
import { useComparison, type PassRate, type Rules, type Switched } from "./api";
import { DRAWDOWNS, readSize } from "./RulesForm";
import { firstRuleWords, resultWords } from "./words";

export function WhatIf({ d, rules, size }: { d: PassRate; rules: Rules; size: number }) {
  const cmp = useComparison();
  const [sizeText, setSizeText] = useState("");
  const [kind, setKind] = useState("");
  const [badSize, setBadSize] = useState(false);
  const dd = rules.drawdown as ({ kind?: string } & Rules) | undefined;
  const now = DRAWDOWNS.find(([k]) => k === dd?.kind);
  // an answer never stays under a field that was changed after it
  const change = (set: (v: string) => void) => (e: { target: { value: string } }) => { set(e.target.value); setBadSize(false); cmp.reset(); };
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
    <Section q="What changes if…" testid="account-whatif" lede={`The same start dates, followed again with another size${now ? ", another kind of drawdown of the same amount, or both" : ""}.`}>
      <div className="acc-row">
        <label className="acc-inline">
          <span>The size is</span>
          <input className="acc-input narrow" inputMode="decimal" value={sizeText} placeholder={`${num(size, 6)} now`} onChange={change(setSizeText)} data-testid="account-whatif-size" />
        </label>
        {now && (
          <label className="acc-inline">
            <span>The drawdown is</span>
            <select className="acc-input" value={kind} onChange={change(setKind)} data-testid="account-whatif-drawdown">
              <option value="">{now[1]}, as now</option>
              {DRAWDOWNS.filter(([k]) => k !== now[0]).map(([k, name, what]) => <option key={k} value={k}>{name}: {what}</option>)}
            </select>
          </label>
        )}
        <button className="acc-button" onClick={run} disabled={cmp.isPending || (!kind && sizeText.trim() === "")} data-testid="account-whatif-run">
          {cmp.isPending ? "Following every start again…" : "Show what changes"}
        </button>
      </div>
      {badSize && <Problem testid="account-whatif-problem">The size is not a number above zero, so nothing was compared. Write it as a plain number with a point for decimals, for example 1.5.</Problem>}
      {cmp.error && <Problem error={cmp.error} testid="account-whatif-problem" />}
      {c && (
        <div data-testid="account-whatif-result">
          <p className="acc-sub" data-testid="account-whatif-answer">{c.answer}</p>
          {c.switched.length > 0 && (
            <Table<Switched> testid="account-switched" label="The start dates whose result changed" rowKey={(r) => r.start} rows={c.switched} columns={[
              { key: "start", label: "Start", render: (r) => date(r.start) },
              { key: "before", label: "Without the change", render: (r) => resultWords(r.before) },
              { key: "after", label: "With the change", render: (r) => resultWords(r.after) },
              { key: "first_rule", label: "First rule to make a difference", render: (r) => firstRuleWords(r.first_rule) },
              ...(c.not_certain ? [{ key: "certain", label: "Certain", render: (r: Switched) => (r.certain ? "Yes" : "No") }] : []),
            ]} />
          )}
          {c.switched.length > 0 && (
            <p className="v12-under"><small>
              Both ways are the {c.reading === "conservative" ? "stricter" : "kinder"} reading. The first rule to make a difference is the first thing a rule did to only one of the two accounts; the
              account may have ended later, by another rule.
            </small></p>
          )}
        </div>
      )}
    </Section>
  );
}

/* The account's rules in the reader's own numbers: the six nearly every evaluation has, and the others in a part that opens and
   says, closed, which of them are set. */
import { useState, type ReactNode } from "react";
import { FieldBox } from "../Fields";
import { DRAWDOWNS, type Form } from "./form";

const has = (s: string) => s.trim() !== "";
const dollars = (s: string) => (/^\d+(\.\d+)?$/.test(s.trim()) ? `$${Number(s).toLocaleString("en-US")}` : s.trim());

/** The rules that are not among the six boxes, as the closed part names them. */
export function moreWords(f: Form): string {
  return [
    f.dd_kind && f.dd_kind !== "static" && has(f.dd_stops) ? `the drawdown level stops rising ${Number(f.dd_stops) === 0 ? "at the starting balance" : `${dollars(f.dd_stops)} above the start`}` : "",
    has(f.min_days) ? `at least ${f.min_days} trading days` : "",
    has(f.max_days) ? `at most ${f.max_days} trading days` : "",
    has(f.max_calendar) ? `at most ${f.max_calendar} calendar days` : "",
    has(f.pos_contracts) ? `at most ${f.pos_contracts} contracts open` : "",
    has(f.consistency) ? `no day over ${f.consistency}% of the profit` : "",
    has(f.commission) ? `${dollars(f.commission)} more commission a contract` : "",
    [f.eval_fee, f.reset, f.activation].some(has) ? "fees" : "",
    [f.payout_split, f.payout_threshold, f.payout_between, f.payout_buffer].some(has) ? "payouts" : "",
  ].filter(Boolean).join(", ");
}

export function RulesForm({ form, set, children }: { form: Form; set: (f: Form) => void; children?: ReactNode }) {
  const box = (k: keyof Form, label: string, o: Partial<Parameters<typeof FieldBox>[0]> = {}) => (
    <FieldBox key={k} label={label} type={o.type ?? "dollars"} before={(o.type ?? "dollars") === "dollars" ? "$" : undefined} value={form[k]} onChange={(v) => set({ ...form, [k]: v })} dataPath={k} {...o} />
  );
  const kind = DRAWDOWNS.find(([k]) => k === form.dd_kind);
  const more = moreWords(form);
  const kinds: [string, string][] = [["", "No drawdown rule"], ...DRAWDOWNS.map(([k, name]) => [k, name] as [string, string]), ...(form.dd_kind && !kind ? [[form.dd_kind, "Not a kind Strata knows"] as [string, string]] : [])];
  const [open, setOpen] = useState(false);
  return (
    <div data-testid="account-rules-form">
      <div className="flds acc-six">
        {box("starting_balance", "Starting balance", { placeholder: "50000" })}
        {box("profit_target", "Profit target", { placeholder: "none", note: has(form.profit_target) ? undefined : "No target: how often it survives is counted." })}
        {box("dd_kind", "Maximum drawdown", { type: "choice", choices: kinds, note: kind?.[2] })}
        {form.dd_kind && box("dd_amount", "It may fall by", { placeholder: "2000" })}
        {box("dll_amount", "Daily loss limit", { placeholder: "none" })}
        {has(form.dll_amount) && box("dll_on", "At the daily limit", { type: "choice", choices: [["stop_for_day", "The day ends"], ["fail", "The account fails"]], note: form.dll_on === "fail" ? undefined : "The open trade is closed; trading goes on the next day." })}
        {children}
      </div>
      <details className="more" open={open} onToggle={(e) => setOpen((e.currentTarget as HTMLDetailsElement).open)}>
        <summary data-testid="account-more-rules">{more ? `More rules: ${more}` : "More rules: trading days, position limit, consistency, fees"}</summary>
        <div className="flds">
          {form.dd_kind && form.dd_kind !== "static" && box("dd_stops", "The level stops rising at", { after: "above the start", note: "0 locks it at the starting balance. Empty: it never stops." })}
          {box("min_days", "At least", { type: "int", after: "trading days", note: "Days with a trade." })}
          {box("max_days", "At most", { type: "int", after: "trading days", note: "Days with a trade. Still running after them, it fails." })}
          {box("max_calendar", "At most", { type: "int", after: "calendar days", note: "Weekends count too." })}
          {box("pos_contracts", "Contracts open at once, at most", { type: "int" })}
          {has(form.pos_contracts) && box("pos_over", "A trade over the limit", { type: "choice", choices: [["reject_trade", "Is not taken"], ["fail", "Fails the account"]] })}
          {box("consistency", "Largest share of the profit in one day", { type: "percent", after: "%", note: "Needs a profit target." })}
        </div>
        <div className="flds">
          {box("commission", "More commission, per contract and round trip", { note: "Only what the backtest does not charge already." })}
          {box("eval_fee", "Evaluation fee")}
          {has(form.eval_fee) && box("eval_billing", "It is paid", { type: "choice", choices: [["one_time", "Once"], ["monthly", "At the start and every 30 days"]] })}
          {box("reset", "Reset fee")}
          {box("activation", "Fee on passing")}
        </div>
        <div className="flds">
          {box("payout_split", "Your share of a payout", { type: "percent", after: "%", note: "For a funded account, without a profit target." })}
          {box("payout_threshold", "Least that can be withdrawn")}
          {box("payout_between", "Between payouts", { type: "int", after: "trading days" })}
          {box("payout_buffer", "Kept above the start")}
        </div>
        <div className="flds acc-from">
          {box("source", "Where these rules come from", { type: "text", note: "For your own record. Nothing is looked up." })}
          {box("checked_on", "Last checked against the account’s terms", { type: "date" })}
        </div>
      </details>
    </div>
  );
}

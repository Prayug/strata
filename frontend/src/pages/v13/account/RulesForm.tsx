// V13 /account: the account's rules in the user's own numbers. Only the fields strata.account.rules knows; the server validates.
import { useId, type ReactNode } from "react";
import type { Rules } from "./api";

/** The form's state: text as typed, turned into the rules JSON by `toRules`. */
export interface Form {
  starting_balance: string; profit_target: string;
  dd_kind: "" | "static" | "trailing_end_of_day" | "trailing_intraday"; dd_amount: string; dd_stops: string;
  dll_amount: string; dll_on: "stop_for_day" | "fail";
  pos_contracts: string; pos_over: "reject_trade" | "fail";
  consistency: string; min_days: string; max_days: string; max_calendar: string;
  commission: string; eval_fee: string; eval_billing: "one_time" | "monthly"; reset: string; activation: string;
  payout_split: string; payout_threshold: string; payout_between: string; payout_buffer: string;
  source: string; checked_on: string;
}

/** The kinds of drawdown: the rule's name for it, a short name, and what it does. */
export const DRAWDOWNS: [Exclude<Form["dd_kind"], "">, string, string][] = [
  ["static", "Static", "a fixed floor below the starting balance"],
  ["trailing_end_of_day", "Trailing, end of day", "follows the highest closing balance"],
  ["trailing_intraday", "Trailing, intraday", "follows the highest equity, open profit included"],
];

// The size the page runs: the box read as a number above zero, or null and nothing is run (review 2 S2-2: "1,5" once ran size 1 by
// a fallback, answered a question nobody asked, and put "1,5" in the address, which then refused to run). The server checks the upper bound.
export function readSize(text: string): number | null {
  const t = text.trim();
  if (t === "") return null;
  const k = Number(t);
  return Number.isFinite(k) && k > 0 ? k : null;
}

export const EMPTY: Form = {
  starting_balance: "", profit_target: "", dd_kind: "", dd_amount: "", dd_stops: "", dll_amount: "", dll_on: "stop_for_day", pos_contracts: "", pos_over: "reject_trade",
  consistency: "", min_days: "", max_days: "", max_calendar: "", commission: "", eval_fee: "", eval_billing: "one_time", reset: "", activation: "",
  payout_split: "", payout_threshold: "", payout_between: "", payout_buffer: "", source: "", checked_on: "",
};

// a number as typed; anything that is not a number is sent as typed so the rules module refuses it in its own words
const n = (s: string): number | string => {
  const t = s.replace(/[$,\s]/g, "");
  return t !== "" && Number.isFinite(Number(t)) ? Number(t) : s.trim();
};
const has = (s: string) => s.trim() !== "";

export function toRules(f: Form): Rules {
  const r: Rules = { starting_balance: has(f.starting_balance) ? n(f.starting_balance) : null };
  if (has(f.profit_target)) r.profit_target = n(f.profit_target);
  if (f.dd_kind) r.drawdown = { kind: f.dd_kind, amount: has(f.dd_amount) ? n(f.dd_amount) : null, ...(has(f.dd_stops) && f.dd_kind !== "static" ? { stops_rising_at: n(f.dd_stops) } : {}) };
  if (has(f.dll_amount)) r.daily_loss_limit = { amount: n(f.dll_amount), on_breach: f.dll_on };
  if (has(f.pos_contracts)) r.position_limit = { contracts: n(f.pos_contracts), over_limit: f.pos_over };
  if (has(f.consistency)) r.consistency = { max_day_percent: n(f.consistency) };
  if (has(f.min_days)) r.min_trading_days = n(f.min_days);
  if (has(f.max_days)) r.max_trading_days = n(f.max_days);
  if (has(f.max_calendar)) r.max_calendar_days = n(f.max_calendar);
  const fees: Rules = {};
  if (has(f.commission)) fees.commission_per_contract = n(f.commission);
  if (has(f.eval_fee)) fees.evaluation = { amount: n(f.eval_fee), billing: f.eval_billing };
  if (has(f.reset)) fees.reset = n(f.reset);
  if (has(f.activation)) fees.activation = n(f.activation);
  if (Object.keys(fees).length) r.fees = fees;
  if (has(f.payout_split)) {
    r.payout = { profit_split_percent: n(f.payout_split), ...(has(f.payout_threshold) ? { threshold: n(f.payout_threshold) } : {}),
                 ...(has(f.payout_between) ? { min_trading_days_between: n(f.payout_between) } : {}), ...(has(f.payout_buffer) ? { buffer: n(f.payout_buffer) } : {}) };
  }
  if (has(f.source)) r.source = f.source.trim();
  if (has(f.checked_on)) r.checked_on = f.checked_on;
  return r;
}

const s = (v: unknown) => (v === undefined || v === null ? "" : String(v));

export function fromRules(r: Rules): Form {
  const g = (o: unknown, k: string) => (o && typeof o === "object" ? (o as Record<string, unknown>)[k] : undefined);
  const dd = r.drawdown, dll = r.daily_loss_limit, pos = r.position_limit, fees = r.fees, ev = g(fees, "evaluation"), p = r.payout;
  return {
    ...EMPTY,
    starting_balance: s(r.starting_balance), profit_target: s(r.profit_target),
    dd_kind: (s(g(dd, "kind")) as Form["dd_kind"]) || "", dd_amount: s(g(dd, "amount")), dd_stops: s(g(dd, "stops_rising_at")),
    dll_amount: s(g(dll, "amount")), dll_on: (s(g(dll, "on_breach")) as Form["dll_on"]) || "stop_for_day",
    pos_contracts: s(g(pos, "contracts")), pos_over: (s(g(pos, "over_limit")) as Form["pos_over"]) || "reject_trade",
    consistency: s(g(r.consistency, "max_day_percent")), min_days: r.min_trading_days ? s(r.min_trading_days) : "", max_days: s(r.max_trading_days), max_calendar: s(r.max_calendar_days),
    commission: g(fees, "commission_per_contract") ? s(g(fees, "commission_per_contract")) : "", eval_fee: s(g(ev, "amount")),
    eval_billing: (s(g(ev, "billing")) as Form["eval_billing"]) || "one_time", reset: g(fees, "reset") ? s(g(fees, "reset")) : "",
    activation: g(fees, "activation") ? s(g(fees, "activation")) : "",
    payout_split: s(g(p, "profit_split_percent")), payout_threshold: g(p, "threshold") ? s(g(p, "threshold")) : "",
    payout_between: g(p, "min_trading_days_between") ? s(g(p, "min_trading_days_between")) : "", payout_buffer: g(p, "buffer") ? s(g(p, "buffer")) : "",
    source: s(r.source), checked_on: s(r.checked_on),
  };
}

function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: (id: string) => ReactNode }) {
  const id = useId();
  return (
    <div className="acc-field">
      <label htmlFor={id}>{label}</label>
      {children(id)}
      {hint && <small>{hint}</small>}
    </div>
  );
}

export function RulesForm({ form, set }: { form: Form; set: (f: Form) => void }) {
  const up = <K extends keyof Form>(k: K) => (e: { target: { value: string } }) => set({ ...form, [k]: e.target.value as Form[K] });
  const text = (k: keyof Form, ph = "") => (id: string) => <input id={id} className="acc-input" inputMode="decimal" value={form[k]} placeholder={ph} onChange={up(k)} />;
  const moreOpen = [form.commission, form.eval_fee, form.reset, form.activation, form.payout_split, form.checked_on].some(has);
  return (
    <>
    <div className="acc-form" data-testid="account-rules-form">
      <fieldset>
        <legend>The account</legend>
        <Field label="Starting balance ($)">{text("starting_balance", "50,000")}</Field>
        <Field label="Profit target ($)" hint="Leave empty for a funded account: the answer is then how often it survived.">{text("profit_target", "3,000")}</Field>
        <Field label="Minimum trading days" hint="The target counts only after this many days with a trade.">{text("min_days")}</Field>
        <Field label="Maximum trading days" hint="The account fails if it is still running after this many days with a trade. Days without a trade are not counted.">{text("max_days")}</Field>
        <Field label="Maximum calendar days" hint="The account fails if it is still running after this many days. Every day counts, weekends too.">{text("max_calendar")}</Field>
      </fieldset>
      <fieldset>
        <legend>How much it may lose</legend>
        <Field label="Maximum drawdown">
          {(id) => (
            <select id={id} className="acc-input" value={form.dd_kind} onChange={up("dd_kind")}>
              <option value="">No drawdown rule</option>
              {DRAWDOWNS.map(([k, name, what]) => <option key={k} value={k}>{name}: {what}</option>)}
            </select>
          )}
        </Field>
        {form.dd_kind && <Field label="Drawdown amount ($)">{text("dd_amount", "2,000")}</Field>}
        {form.dd_kind && form.dd_kind !== "static" && (
          <Field label="Threshold stops rising at ($ above the start)" hint="0 locks it at the starting balance. Empty: it trails without limit.">{text("dd_stops")}</Field>
        )}
        <Field label="Daily loss limit ($)">{text("dll_amount")}</Field>
        {has(form.dll_amount) && (
          <Field label="When the daily limit is reached">
            {(id) => (
              <select id={id} className="acc-input" value={form.dll_on} onChange={up("dll_on")}>
                <option value="stop_for_day">The open trade is closed and trading stops for the day</option>
                <option value="fail">The account fails</option>
              </select>
            )}
          </Field>
        )}
        <Field label="Position limit (contracts open at once)">{text("pos_contracts")}</Field>
        {has(form.pos_contracts) && (
          <Field label="A trade over the limit">
            {(id) => (
              <select id={id} className="acc-input" value={form.pos_over} onChange={up("pos_over")}>
                <option value="reject_trade">Is not taken</option>
                <option value="fail">Fails the account</option>
              </select>
            )}
          </Field>
        )}
        <Field label="Consistency: largest share of the profit one day may hold (%)" hint="Needs a profit target.">{text("consistency")}</Field>
      </fieldset>
      </div>
      <details className="acc-more" open={moreOpen || undefined}>
        <summary>Fees, payouts, and where these rules come from</summary>
        <div className="acc-form">
      <fieldset>
        <legend>Fees</legend>
        <Field label="Extra commission per contract, round turn ($)" hint="Only costs the backtest does not already include: its trades are net of their own costs.">{text("commission")}</Field>
        <Field label="Evaluation fee ($)">{text("eval_fee")}</Field>
        {has(form.eval_fee) && (
          <Field label="Evaluation fee is paid">
            {(id) => (
              <select id={id} className="acc-input" value={form.eval_billing} onChange={up("eval_billing")}>
                <option value="one_time">Once</option>
                <option value="monthly">At the start and every 30 days</option>
              </select>
            )}
          </Field>
        )}
        <Field label="Reset fee ($)">{text("reset")}</Field>
        <Field label="Activation fee on passing ($)">{text("activation")}</Field>
      </fieldset>
      <fieldset>
        <legend>Payouts (a funded account, no profit target)</legend>
        <Field label="Your share of a payout (%)">{text("payout_split")}</Field>
        <Field label="Least that can be withdrawn ($)">{text("payout_threshold")}</Field>
        <Field label="Trading days between payouts" hint="Days with a trade.">{text("payout_between")}</Field>
        <Field label="Buffer kept above the start ($)">{text("payout_buffer")}</Field>
      </fieldset>
      <fieldset>
        <legend>Where these rules come from</legend>
        <Field label="Source (for your record)" hint="Nothing is fetched or checked.">{(id) => <input id={id} className="acc-input" value={form.source} onChange={up("source")} />}</Field>
        <Field label="Last checked against the account's terms">{(id) => <input id={id} type="date" className="acc-input" value={form.checked_on} onChange={up("checked_on")} />}</Field>
      </fieldset>
        </div>
      </details>
    </>
  );
}

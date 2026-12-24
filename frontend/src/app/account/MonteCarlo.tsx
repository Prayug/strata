/* Accounts made of the backtest's own days, drawn by chance many times: the spread that chance alone gives under stated assumptions, beside the one run
   of days that happened. Days are drawn with replacement, so this is not the same days in another order. */
import { useState } from "react";
import { Problem } from "@/pages/v12/ui";
import { int, num, plural } from "@/pages/v12/format";
import { FieldBox } from "../Fields";
import { useMonteCarlo, type PassRate, type Rules } from "./api";
import { ruleWord, tradeDays, wholeDays } from "./words";

// the server's sentences name its own fields in backticks; on the page they read as words
const plain = (t: string | undefined) => (t ?? "").replace("by the measurements in `dependence`", "by the measurements below").replace("Use block_days.", "Use the stretches of days instead.").replace(/`([a-z_]+)`/g, (_, w: string) => w.replace(/_/g, " "));

export function MonteCarlo({ d, rules, size, survival }: { d: PassRate; rules: Rules; size: number; survival: boolean }) {
  const mc = useMonteCarlo();
  const [method, setMethod] = useState<"block_days" | "iid_trades">("block_days");
  const run = () => mc.mutate({ result_id: d.backtest.result_id, rules, size, method, n_sims: 2000, horizon_days: 250, block_days: 5 });
  const r = mc.data, t = r?.conservative ?? r?.optimistic;
  return (
    <div className="exact">
      <p>2,000 made-up accounts. Each follows up to 250 days drawn by chance from the backtest’s own, so some of them come more than once and some not at all. It shows how far chance alone moves the result; it is not a forecast.</p>
      <div className="flds">
        <FieldBox label="What is drawn" type="choice" value={method} onChange={(v) => { setMethod(v as typeof method); mc.reset(); }}
          choices={[["block_days", "Stretches of 5 days in a row"], ["iid_trades", "Single trades"]]} note={method === "block_days" ? "Keeps what carries over from one day to the next." : "Refused when the trades depend on each other."} />
        <button className="btn2" onClick={run} disabled={mc.isPending} data-testid="account-mc-run">{mc.isPending ? "Simulating…" : "Simulate"}</button>
      </div>
      {mc.error && <Problem error={mc.error} what="Change the rules or the method and run it again." />}
      {r && r.status === "not_run" && (
        <div data-testid="account-mc-refused">
          <Problem>Not run. {plain(r.iid_warning)}</Problem>
          {r.dependence?.findings?.length ? <p>What was measured: {r.dependence.findings.join("; ")}.</p> : null}
          {r.dependence?.note && <p>{r.dependence.note}</p>}
        </div>
      )}
      {r && r.status === "ok" && t && (
        <div data-testid="account-mc-result">
          {r.few_trades && <Problem testid="account-mc-few-trades">{r.few_trades}</Problem>}
          <p className="second" data-testid="account-mc-answer">{r.answer}</p>
          {r.not_decided && <p>{r.not_decided}</p>}
          <p>{survival ? "" : `${int(t.passed)} passed, `}{int(t.failed)} failed and {int(t.still_open)} {survival ? "survived" : "were still open after 250 days"}.
            {t.failed > 0 ? ` What ended them: ${Object.entries(t.failed_by_rule).sort((a, b) => b[1] - a[1]).map(([k, v]) => `${ruleWord(k)}, ${plural(v, "account")}`).join("; ")}.` : ""}</p>
          {(t.trading_days_to_pass || t.trading_days_to_fail) && (
            <p data-testid="account-mc-days">
              {t.trading_days_to_pass ? `Of those that passed, half took ${tradeDays(Math.round(t.trading_days_to_pass.p50))} or fewer (the middle half ${wholeDays(t.trading_days_to_pass.p25, t.trading_days_to_pass.p75)}). ` : survival ? "" : "None passed. "}
              {t.trading_days_to_fail ? `Of those that failed, half lasted ${tradeDays(Math.round(t.trading_days_to_fail.p50))} or fewer (the middle half ${wholeDays(t.trading_days_to_fail.p25, t.trading_days_to_fail.p75)}).` : ""}
            </p>
          )}
          <h3>Assumptions</h3>
          <ul>{r.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>
          {r.iid_appropriate === false && <Problem>{plain(r.iid_warning)}</Problem>}
          <p>{!survival && t.pass_se_of_resolved != null && `The share that passed is known to ${num(t.pass_se_of_resolved, 2)} points for these assumptions; that says nothing about how uncertain the history itself is. `}Running it again gives the same figures (seed {r.seed}).</p>
        </div>
      )}
    </div>
  );
}

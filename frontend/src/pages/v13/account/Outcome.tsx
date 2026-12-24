// V13 /account: the answer to "would this strategy have survived these rules?", answer first. Every number is the server's.
import { useState } from "react";
import { Link } from "react-router-dom";
import { Section, Prose, Table, Problem, Empty } from "@/pages/v12/ui";
import { T } from "@/pages/v12/theme";
import { date, dateRange, int, money, moneySigned, num, plural } from "@/pages/v12/format";
import { Bars } from "@/pages/v12/charts/Bars";
import { TimeSeries } from "@/pages/v12/charts/TimeSeries";
import { useMonteCarlo, type MonteCarlo, type PassRate, type Rules, type StartRow } from "./api";
import { cap, intervalText, lead, overlapText, rateHead, readingWords, ruleWord, share, staleText, survivalOf } from "./words";

// the server's sentences name its own fields in backticks; on the page they read as words
const plain = (t: string | undefined) => (t ?? "").replace("by the measurements in `dependence`", "by the measurements below").replace("Use block_days.", "Use the block resampling instead.").replace(/`([a-z_]+)`/g, (_, w: string) => w.replace(/_/g, " "));

// users r1 #10, #32: with a handful of starts, quartiles in fractional days say less than the list of whole days itself
function daysText(q: { median: number; p25: number; p75: number; min: number; max: number; counts: Record<string, number> }, who: string, verb: string) {
  const n = Object.values(q.counts).reduce((a, b) => a + b, 0);
  if (n <= 15) {
    const list = Object.entries(q.counts).sort((a, b) => Number(a[0]) - Number(b[0])).flatMap(([k, c]) => Array(c).fill(k));
    return `The ${plural(n, who.replace(/s$/, ""))} ${verb} ${list.join(", ")} trading days.`;
  }
  // V13 final walk: "the middle half took 33.3 to 72.8 trading days": a count of trading days is said in whole days (the server's
  // quartiles fall between two starts; the Monte Carlo section below already says them in whole days)
  return `Half the ${who} ${verb} ${num(q.median, 0)} trading days or fewer; the middle half ${verb} ${num(q.p25, 0)} to ${num(q.p75, 0)}, the quickest ${int(q.min)} and the slowest ${int(q.max)}.`;
}

function Strip({ rows, survival }: { rows: StartRow[]; survival: boolean }) {
  const color = (r: StartRow) => (r.ends_differently ? T.amber : r.status === "passed" ? T.gain : r.status === "failed" ? T.loss : T.faint);
  const words = (r: StartRow) => (r.ends_differently ? "the two readings end it differently" : r.status !== "unresolved" ? r.status : survival ? "survived to the end of the data" : "still open");
  const w = 1000, h = 34, cw = w / Math.max(rows.length, 1);
  return (
    <svg className="acc-strip" viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" role="img"
      aria-label={`Each start date in order, coloured by how its account ended. The table below gives the same counts by year.`}>
      {rows.map((r, i) => <rect key={r.start} x={i * cw} y={0} width={Math.max(cw, 0.8)} height={h} fill={color(r)}><title>{`${date(r.start)}: ${words(r)}`}</title></rect>)}
    </svg>
  );
}

function byYear(rows: StartRow[]) {
  const m = new Map<string, { year: string; passed: number; failed: number; open: number; undecided: number }>();
  for (const r of rows) {
    const y = r.start.slice(0, 4);
    const o = m.get(y) ?? { year: y, passed: 0, failed: 0, open: 0, undecided: 0 };
    if (!r.decided) o.undecided++;
    if (r.status === "passed") o.passed++; else if (r.status === "failed") o.failed++; else o.open++;
    m.set(y, o);
  }
  return [...m.values()];
}

export function Outcome({ d, rules, size }: { d: PassRate; rules: Rules; size: number }) {
  const main = d.conservative ?? d.optimistic;
  const q = d.trading_days_to_pass;
  const fails = Object.entries(d.failed_by_rule).sort((a, b) => b[1] - a[1]);
  const anyUndecided = d.starts_by_day.some((r) => !r.decided);
  const head = rateHead(d);
  const survival = survivalOf(d);
  const who = survival ? "account" : "attempt"; // with no profit target nothing is attempted: an account survives or fails
  return (
    <div data-testid="account-outcome">
      {d.backtest.stale && <Problem testid="account-stale" what={<><Link to={`/r/${d.backtest.result_id}`}>Its own page</Link> says what changed{d.backtest.stale.can_rerun ? " and can run it again" : ""}.</>}>{staleText(d)}</Problem>}
      <h1 className="v12r-lead" data-testid="account-lead">{lead(d)}</h1>
      {d.path.trading_days < 250 && (
        // users r1 #4: three months of history decided the rate, and the warning sat far below the headline
        <Problem testid="account-short-history">
          Short history: these figures rest on only {plural(d.path.trading_days, "trading day")} ({dateRange(d.path.first_day, d.path.last_day)}), one period of the market.
          Treat the rate as a rough reading of that period, not as what to expect.
        </Problem>
      )}
      <Prose>
        {/* the server's sentence for each reason a start is not settled; trades open together or held past a day can end worse than both readings */}
        {d.not_decided && <p className="acc-sub" data-testid="account-not-decided">{d.not_decided}</p>}
        <p className="acc-sub">
          {d.interval_95 && <span data-testid="account-interval">{intervalText(d)} </span>}
          <span data-testid="account-overlap">{overlapText(d)}</span>
        </p>
      </Prose>

      <Section q={survival ? "How did each start end, start date by start date?" : "How often did it pass, start date by start date?"}
        lede={`${survival ? "Red failed, grey survived to the end of the data" : "Green passed, red failed, grey was still open when the data ended"}${d.ends_differently ? ", amber ends differently under the two readings" : ""}.${d.conservative ? "" : " Figures are of the kinder reading, the only one that can be given."}`}>
        <Strip rows={d.starts_by_day} survival={!!survival} />
        <div className="acc-strip-axis"><span>{date(d.path.first_day)}</span><span>{date(d.path.last_day)}</span></div>
        <Table testid="account-by-year" rowKey={(r) => r.year} rows={byYear(d.starts_by_day)} columns={[
          { key: "year", label: "Start year" }, ...(survival ? [] : [{ key: "passed", label: "Passed", right: true, render: (r: { passed: number }) => int(r.passed) }]),
          { key: "failed", label: "Failed", right: true, render: (r) => int(r.failed) }, { key: "open", label: survival ? "Survived to the end of the data" : "Still open", right: true, render: (r) => int(r.open) },
          ...(anyUndecided ? [{ key: "undecided", label: "Not decided", right: true, render: (r: { undecided: number }) => int(r.undecided) }] : []),
        ]} />
        {anyUndecided && <p className="v12-under"><small>{survival ? "Failed and survived" : "Passed, failed and still open"} are {d.conservative ? "the stricter" : "the kinder"} reading and add up to the starts. Not decided counts the starts among them that the record cannot settle.</small></p>}
        {head && head.still_running > 0 && (
          <p className="v12-under">
            {<>The rate leaves out only the {plural(head.still_running, "start")} still open when the data ended
              ({head.still_running <= 10 ? head.still_running_starts.map((s) => date(s)).join(", ")
                : `the first started ${date(head.still_running_starts[0])}${head.still_running_starts_all_listed ? `, the last ${date(head.still_running_starts[head.still_running_starts.length - 1])}` : ""}`}); no other start is left out. </>}
            If every still-open start had failed the rate would be {share(main.passed, d.starts)}; if every one had passed, {share(main.passed + main.unresolved_censored, d.starts)}.
          </p>
        )}
      </Section>

      <Section q={survival ? "What ended the accounts that failed?" : "What ended the failed attempts?"} lede={fails.length === 0 ? "No start failed." :
        cap(`${fails.map(([k, v]) => `${ruleWord(k)} ended ${plural(v, who)}`).join("; ")}.`)
        + (rules.daily_loss_limit && !d.failed_by_rule.daily_loss_limit && (rules.daily_loss_limit as { on_breach?: string }).on_breach === "fail" ? " The daily loss limit ended none." : "")
        + (d.trading_days_to_fail ? ` ${daysText(d.trading_days_to_fail, `failed ${who}s`, "lasted")}` : "")
        // users r1 #12: one big day or a slow bleed? The server's summary of the day each failure ended; the allowance is the rules' own number
        // users r2 A6: the server's sentence lists each value with its starts (each start is its own account) and says when all fell on one day
        + (d.failing_day_result?.words ? ` ${d.failing_day_result.words}` + ((rules.drawdown as { amount?: number } | undefined)?.amount ? ` The drawdown allowance is ${money((rules.drawdown as { amount: number }).amount)}.` : "")
          : d.failing_day_result ? ` On the day an ${who} failed, the day's trading came to ${moneySigned(d.failing_day_result.median)} at the median (the middle half ${moneySigned(d.failing_day_result.p25)} to ${moneySigned(d.failing_day_result.p75)}, the worst ${moneySigned(d.failing_day_result.worst)})`
            + ((rules.drawdown as { amount?: number } | undefined)?.amount ? `, against a drawdown allowance of ${money((rules.drawdown as { amount: number }).amount)}.` : ".") : "")
        + (d.starts_where_daily_limit_stopped_trading ? ` The daily loss limit stopped trading for the day at least once in ${plural(d.starts_where_daily_limit_stopped_trading, "start")} (${int(d.daily_limit_stops_total)} stops in all).` : "")}>
        {fails.length > 1 && <Bars kind="number" valueLabel={`Failed ${who}s`} items={fails.map(([k, v]) => ({ key: k, label: ruleWord(k), value: v }))} format={(v) => int(v)} testid="account-fail-rules" />}
      </Section>

      {!survival && <Section q="How long did passing take?" lede={q ? daysText(q, "passing starts", "took") : "No start passed, so there is no time to pass."} />}

      <Section q={`What did ${d.example_accounts.map((e) => e.label.toLowerCase()).join(", ").replace(/, ([^,]*)$/, " and $1") || `an ${who}`} look like?`} lede="Each account followed day by day from its start: the closing balance, and the level at which the drawdown rule would end it.">
        {d.example_accounts.length === 0 && <Empty>No example accounts: the backtest has no start that {survival ? "failed" : "passed or failed"}.</Empty>}
        {d.example_accounts.map((ex) => (
          <div key={ex.start_day} className="acc-example" data-testid="account-example">
            <h3>{ex.label}: started {date(ex.start_day)}, {ex.status === "not_decided" ? "not decided" : ex.status}{ex.rule ? ` by ${ruleWord(ex.rule)}` : ""} after {plural(ex.trading_days, "trading day")}</h3>
            {ex.daily.length < 2 ? (
              <p className="v12-under">One trading day only: it closed at {money(ex.daily[0]?.closing_balance)}{ex.daily[0]?.threshold != null ? ` with the drawdown threshold at ${money(ex.daily[0].threshold)}` : ""}.</p>
            ) : <TimeSeries kind="money" height={180} series={[
              { id: "bal", name: "Closing balance", color: T.neutral, points: ex.daily.map((r) => [r.day, r.closing_balance]) },
              ...(ex.daily.some((r) => r.threshold !== null) ? [{ id: "thr", name: "Drawdown threshold", color: T.loss, points: ex.daily.map((r) => [r.day, r.threshold] as [string, number | null]) }] : []),
            ]} />}
            {ex.why_not_decided && ex.why_not_decided.length > 0 && <p className="v12-under">Not decided: {ex.why_not_decided.join(" ")}</p>}
            <p className="v12-under"><small>The day-by-day record is of {readingWords(ex.daily_is_of)}.</small></p>
          </div>
        ))}
      </Section>

      <MonteCarloSection d={d} rules={rules} size={size} survival={!!survival} />

      <Section q="What limits this answer?" ruled testid="account-limits">
        <Prose>
          <ul className="acc-limits">
            <li>{d.what_this_is}</li>
            <li>{d.interval_is}</li>
            <li>{survival ? d.censoring : `${plural(main.unresolved_censored, "start")} were still open when the data ended. They are mostly the late ones, and the rate counts them neither as passes nor as failures.`}</li>
            {d.drawdown_basis && <li data-testid="account-drawdown-basis">{d.drawdown_basis}</li>}
            {d.input.level_of_detail && <li>{d.input.level_of_detail}</li>}
            {d.path.trades_open_together > 0 && <li>Trades entered while another was still open: {int(d.path.trades_open_together)}. Each result joins the balance when its trade closes.</li>}
            {(d.path.trades_spanning_days ?? 0) > 0 && <li>Trades held past the end of a trading day, or longer than 24 hours: {int(d.path.trades_spanning_days)}. Each counts wholly on the day it closed.</li>}
            <li>How Strata read the rules, to check against your account's terms: {d.reading}</li>
            {/* V13 final walk: rules without a profit target have no pass rate, so the footer does not speak of one */}
            <li>This is research on recorded history. Nothing on this page places or routes an order, and {survival ? "how accounts fared on past data promises nothing about the future" : "a past pass rate promises no future payout"}.</li>
          </ul>
        </Prose>
      </Section>
    </div>
  );
}

function MonteCarloSection({ d, rules, size, survival }: { d: PassRate; rules: Rules; size: number; survival: boolean }) {
  const mc = useMonteCarlo();
  const [method, setMethod] = useState<"block_days" | "iid_trades">("block_days");
  const run = () => mc.mutate({ result_id: d.backtest.result_id, rules, size, method, n_sims: 2000, horizon_days: 250, block_days: 5 });
  const r: MonteCarlo | undefined = mc.data;
  const t = r?.conservative ?? r?.optimistic;
  return (
    <Section q="What does resampling the history say?" testid="account-mc"
      lede="A Monte Carlo view: 2,000 simulated accounts built from the backtest's own days, each followed for up to 250 trading days. It shows the spread under stated assumptions; it is not the historical record above and not a forecast.">
      <div className="acc-row">
        <label className="acc-inline">
          <span>Resample</span>
          <select className="acc-input" value={method} onChange={(e) => setMethod(e.target.value as typeof method)}>
            <option value="block_days">blocks of 5 whole trading days (keeps short-range dependence)</option>
            <option value="iid_trades">single trades drawn independently (refused if the trades are dependent)</option>
          </select>
        </label>
        <button className="acc-button" onClick={run} disabled={mc.isPending}>{mc.isPending ? "Simulating…" : "Run the simulation"}</button>
      </div>
      {mc.error && <Problem error={mc.error} what="Change the rules or the method and run it again." />}
      {r && r.status === "not_run" && (
        <div data-testid="account-mc-refused">
          <Problem>Not run. {plain(r.iid_warning)}</Problem>
          {r.dependence?.findings && r.dependence.findings.length > 0 && <p className="v12-under">What was measured: {r.dependence.findings.join("; ")}.</p>}
          {r.dependence?.note && <p className="v12-under">{r.dependence.note}</p>}
        </div>
      )}
      {r && r.status === "ok" && t && (
        <div data-testid="account-mc-result">
          {r.few_trades && <Problem testid="account-mc-few-trades">{r.few_trades}</Problem>}
          {/* the server's sentence: its rate is of the simulated accounts that finished, as the history's is of the starts that finished */}
          <p className="acc-sub" data-testid="account-mc-answer">{r.answer}</p>
          {r.not_decided && <p className="acc-sub">{r.not_decided}</p>}
          {/* users r1 #13, #16, #26: "a simple picture of the spread": how many accounts ended each way (stricter reading when there are two). Counts, so no second
              percentage with another denominator stands beside the rate */}
          <Bars kind="number" valueLabel="Simulated accounts" testid="account-mc-bars" format={(v) => int(v)} items={[
            ...(survival ? [] : [{ key: "passed", label: "Passed", value: t.passed, color: T.gain }]),
            { key: "failed", label: "Failed", value: t.failed, color: T.loss },
            { key: "open", label: survival ? "Survived" : "Still open", value: t.still_open, color: T.faint },
          ]} />
          {t.failed > 0 && <p className="v12-under">What ended them: {Object.entries(t.failed_by_rule).sort((a, b) => b[1] - a[1]).map(([k, v]) => `${ruleWord(k)}, ${plural(v, "account")}`).join("; ")}.</p>}
          {/* users r1 #13, #16, #23, #26: the simulation's own time to pass and to fail were computed but never shown */}
          {(t.trading_days_to_pass || t.trading_days_to_fail) && (
            <p className="v12-under" data-testid="account-mc-days">
              {t.trading_days_to_pass ? `Of the simulated accounts that passed, half took ${num(t.trading_days_to_pass.p50, 0)} trading days or fewer (the middle half ${num(t.trading_days_to_pass.p25, 0)} to ${num(t.trading_days_to_pass.p75, 0)}). ` : survival ? "" : "No simulated account passed. "}
              {t.trading_days_to_fail ? `Of those that failed, half lasted ${num(t.trading_days_to_fail.p50, 0)} trading days or fewer (the middle half ${num(t.trading_days_to_fail.p25, 0)} to ${num(t.trading_days_to_fail.p75, 0)}).` : ""}
              {" "}The simulation differs from the historical {survival ? "record" : "rate"} above because it strings the backtest's days together in new orders and follows each account for up to {int(r.horizon_trading_days)} days, while the history has one order and ends when the data ends.
            </p>
          )}
          <p className="v12-under">Assumptions:</p>
          <ul className="acc-limits">{r.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>
          {r.iid_appropriate === false && <Problem>{plain(r.iid_warning)}</Problem>}
          <p className="v12-under"><small>
            {!survival && t.pass_se_of_resolved != null && `The standard error of the share that passed is ${num(t.pass_se_of_resolved, 2)} points. It covers how many accounts were simulated, not how uncertain the history itself is. `}
            Running it again gives the same figures (random seed {r.seed}).
          </small></p>
        </div>
      )}
    </Section>
  );
}


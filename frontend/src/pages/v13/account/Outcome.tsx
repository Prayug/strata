// V13 /account: the answer to "would this strategy have survived these rules?", answer first. Every number is the server's.
import { useState } from "react";
import { Section, Prose, Table, Problem, Empty } from "@/pages/v12/ui";
import { T } from "@/pages/v12/theme";
import { date, dateRange, int, money, moneySigned, num, pct, plural } from "@/pages/v12/format";
import { Bars } from "@/pages/v12/charts/Bars";
import { TimeSeries } from "@/pages/v12/charts/TimeSeries";
import { useMonteCarlo, type MonteCarlo, type PassRate, type Rate, type Rules, type StartRow, type Survival } from "./api";

// users r2 A4: the server says which kind of answer it gave. With no profit target it is "survival": no start can pass, so the page shows no
// pass rate, no interval on one, no "if every one had passed" and no time to pass; it leads with the server's own survival sentence
type RateHead = Exclude<PassRate["pass_rate"], Survival | undefined>;
const survivalOf = (d: PassRate): Survival | null => (d.answer_kind === "survival" && d.pass_rate ? (d.pass_rate as Survival) : null);
const rateHead = (d: PassRate): RateHead | undefined => (survivalOf(d) ? undefined : (d.pass_rate as RateHead | undefined));

const RULE_WORD: Record<string, string> = {
  drawdown: "the drawdown limit", daily_loss_limit: "the daily loss limit", position_limit: "the position limit", max_trading_days: "the maximum trading days",
  max_calendar_days: "the maximum calendar days", payout: "a payout left the balance under the threshold",
};
const cap = (t: string) => t.charAt(0).toUpperCase() + t.slice(1);
// the server's sentences name its own fields in backticks; on the page they read as words
const plain = (t: string | undefined) => (t ?? "").replace("by the measurements in `dependence`", "by the measurements below").replace("Use block_days.", "Use the block resampling instead.").replace(/`([a-z_]+)`/g, (_, w: string) => w.replace(/_/g, " "));
const ruleWord = (k: string | null | undefined) => (k ? RULE_WORD[k] ?? k.replace(/_/g, " ") : "—");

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

function rateText(r: Rate) {
  // the denominator said in the sentence: every start less the ones still open at the end of the data (the server's pass_rate)
  return r.pass_rate_percent == null ? "no start finished" : `${int(r.passed)} of the ${int(r.passed + r.failed)} starts that finished passed, ${pct(r.pass_rate_percent)}`;
}

export function lead(d: PassRate): string {
  const survival = survivalOf(d);
  if (survival) return survival.words;
  const main = d.conservative ?? d.optimistic;
  const span = dateRange(d.path.first_day, d.path.last_day);
  const counts = `passed ${int(main.passed)} times, failed ${int(main.failed)} times and was still open when the data ended ${int(main.unresolved_censored)} times`;
  if (d.decided_starts === d.starts || !d.conservative) {
    return `Started on each of the ${int(d.starts)} trading days from ${span}, this account ${counts}: ${rateText(main)}.`;
  }
  // users r1 #5: "between 0.0% and 0.0%" when the two readings give the same rate. The bounds are the server's (pass_rate.bounds_percent:
  // the lower and the higher of the two readings), so the order is right even where the kinder reading's rate is the lower one
  const b = rateHead(d)?.bounds_percent ?? [d.conservative.pass_rate_percent ?? null, d.optimistic.pass_rate_percent ?? null];
  const same = b[0] === b[1];
  return `Started on each of the ${int(d.starts)} trading days from ${span}, `
    + (same ? `${rateText(d.conservative)} under both the stricter and the kinder reading of what happened inside the trades, though ${plural(d.starts - d.decided_starts, "start")} ended differently under the two. `
            : `between ${pct(b[0])} and ${pct(b[1])} of the starts that finished passed. The range is there because what happened inside the trades is only partly known. `)
    + `The stricter reading ${counts}: ${rateText(d.conservative)}.`;
}

function Strip({ rows }: { rows: StartRow[] }) {
  const color = (r: StartRow) => (!r.decided ? T.amber : r.status === "passed" ? T.gain : r.status === "failed" ? T.loss : T.faint);
  const w = 1000, h = 34, cw = w / Math.max(rows.length, 1);
  return (
    <svg className="acc-strip" viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" role="img"
      aria-label={`Each start date in order, coloured by how its account ended. The table below gives the same counts by year.`}>
      {rows.map((r, i) => <rect key={r.start} x={i * cw} y={0} width={Math.max(cw, 0.8)} height={h} fill={color(r)}><title>{`${date(r.start)}: ${r.decided ? r.status : "not decided"}`}</title></rect>)}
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
  const iv = d.interval_95;
  const q = d.trading_days_to_pass;
  const fails = Object.entries(d.failed_by_rule).sort((a, b) => b[1] - a[1]);
  const anyUndecided = d.starts_by_day.some((r) => !r.decided);
  const head = rateHead(d);
  const survival = survivalOf(d);
  return (
    <div data-testid="account-outcome">
      <h1 className="v12r-lead" data-testid="account-lead">{lead(d)}</h1>
      {d.path.trading_days < 250 && (
        // users r1 #4: three months of history decided the rate, and the warning sat far below the headline
        <Problem testid="account-short-history">
          Short history: these figures rest on only {plural(d.path.trading_days, "trading day")} ({dateRange(d.path.first_day, d.path.last_day)}), one period of the market.
          Treat the rate as a rough reading of that period, not as what to expect.
        </Problem>
      )}
      {iv && (
        <Prose>
          <p className="acc-sub" data-testid="account-interval">
            {iv.high_percent - iv.low_percent >= 60
              // users r1 #25: a 0% to 100% interval printed as if it said something
              ? `These data are too few to pin the rate down: the 95% interval for ${d.decided_starts === d.starts || !d.conservative ? "that rate" : "the stricter reading's rate"} runs from ${pct(iv.low_percent)} to ${pct(iv.high_percent)}, which rules out very little.`
              : `The 95% interval for ${d.decided_starts === d.starts || !d.conservative ? "that rate" : "the stricter reading's rate"} is ${pct(iv.low_percent)} to ${pct(iv.high_percent)}.`}
            {/* review L1: when every resolved start ends the same way the bootstrap has no spread, and the interval is a one-sided bound */}
            {iv.resamples === 0
              ? ` It is not a point: ${iv.method}.`
              : ` It is wide because neighbouring start dates share most of their trades: these ${int(d.starts)} starts hold only about ${num(iv.effective_blocks, 1)} independent stretches of ${int(iv.block_days)} trading days.`}
          </p>
        </Prose>
      )}

      <Section q={survival ? "How did each start end, start date by start date?" : "How often did it pass, start date by start date?"} lede={<>{survival ? "Red" : "Green passed, red"} failed, grey was still open when the data ended{anyUndecided ? ", amber depends on the order of unknown prices inside a trade" : ""}. {d.figures_below_are_of === "the conservative reading" ? "" : `Figures are of ${d.figures_below_are_of}.`}</>}>
        <Strip rows={d.starts_by_day} />
        <div className="acc-strip-axis"><span>{date(d.path.first_day)}</span><span>{date(d.path.last_day)}</span></div>
        <Table testid="account-by-year" rowKey={(r) => r.year} rows={byYear(d.starts_by_day)} columns={[
          { key: "year", label: "Start year" }, ...(survival ? [] : [{ key: "passed", label: "Passed", right: true, render: (r: { passed: number }) => int(r.passed) }]),
          { key: "failed", label: "Failed", right: true, render: (r) => int(r.failed) }, { key: "open", label: "Still open", right: true, render: (r) => int(r.open) },
          ...(anyUndecided ? [{ key: "undecided", label: "Not decided", right: true, render: (r: { undecided: number }) => int(r.undecided) }] : []),
        ]} />
        {anyUndecided && <p className="v12-under"><small>Passed, failed and still open are the stricter reading and add up to the starts. Not decided counts the starts among them whose ending depends on the unknown order of prices inside a trade (amber in the strip).</small></p>}
        {main.pass_rate_range_over_censored_percent && (
          <p className="v12-under">
            {head && head.still_running > 0 && <>The rate leaves out only the {plural(head.still_running, "start")} still open when the data ended
              ({head.still_running <= 10 ? head.still_running_starts.map((s) => date(s)).join(", ")
                : `the first started ${date(head.still_running_starts[0])}${head.still_running_starts_all_listed ? `, the last ${date(head.still_running_starts[head.still_running_starts.length - 1])}` : ""}`}); no other start is left out. </>}
            If every still-open start had failed the rate would be {pct(main.pass_rate_range_over_censored_percent[0])}; if every one had passed, {pct(main.pass_rate_range_over_censored_percent[1])}.
          </p>
        )}
      </Section>

      <Section q="What ended the failed attempts?" lede={fails.length === 0 ? "No start failed." :
        cap(`${fails.map(([k, v]) => `${ruleWord(k)} ended ${plural(v, "attempt")}`).join("; ")}.`)
        + (rules.daily_loss_limit && !d.failed_by_rule.daily_loss_limit && (rules.daily_loss_limit as { on_breach?: string }).on_breach === "fail" ? " The daily loss limit ended none." : "")
        + (d.trading_days_to_fail ? ` ${daysText(d.trading_days_to_fail, "failed attempts", "lasted")}` : "")
        // users r1 #12: one big day or a slow bleed? The server's summary of the day each failure ended; the allowance is the rules' own number
        // users r2 A6: the server's sentence lists each value with its starts (each start is its own account) and says when all fell on one day
        + (d.failing_day_result?.words ? ` ${d.failing_day_result.words}` + ((rules.drawdown as { amount?: number } | undefined)?.amount ? ` The drawdown allowance is ${money((rules.drawdown as { amount: number }).amount)}.` : "")
          : d.failing_day_result ? ` On the day an attempt failed, the day's trading came to ${moneySigned(d.failing_day_result.median)} at the median (the middle half ${moneySigned(d.failing_day_result.p25)} to ${moneySigned(d.failing_day_result.p75)}, the worst ${moneySigned(d.failing_day_result.worst)})`
            + ((rules.drawdown as { amount?: number } | undefined)?.amount ? `, against a drawdown allowance of ${money((rules.drawdown as { amount: number }).amount)}.` : ".") : "")
        + (d.starts_where_daily_limit_stopped_trading ? ` The daily loss limit stopped trading for the day at least once in ${plural(d.starts_where_daily_limit_stopped_trading, "start")} (${int(d.daily_limit_stops_total)} stops in all).` : "")}>
        {fails.length > 1 && <Bars kind="number" valueLabel="Failed attempts" items={fails.map(([k, v]) => ({ key: k, label: ruleWord(k), value: v }))} format={(v) => int(v)} testid="account-fail-rules" />}
      </Section>

      {!survival && <Section q="How long did passing take?" lede={q ? daysText(q, "passing starts", "took") : "No start passed, so there is no time to pass."} />}

      <Section q={`What did ${d.example_accounts.map((e) => e.label.toLowerCase()).join(", ").replace(/, ([^,]*)$/, " and $1") || "an attempt"} look like?`} lede="Each account followed day by day from its start: the closing balance, and the level at which the drawdown rule would end it.">
        {d.example_accounts.length === 0 && <Empty>No example accounts: the backtest has no start that passed or failed.</Empty>}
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
            <p className="v12-under"><small>The day-by-day record is of {ex.daily_is_of}.</small></p>
          </div>
        ))}
      </Section>

      <MonteCarloSection d={d} rules={rules} size={size} survival={!!survival} />

      <Section q="What limits this answer?" ruled testid="account-limits">
        <Prose>
          <ul className="acc-limits">
            <li>{d.what_this_is}</li>
            <li>{d.interval_is.replace("only `effective_blocks` independent pieces", `only about ${num(d.interval_95?.effective_blocks ?? null, 1)} independent pieces`)}</li>
            <li>{d.censoring.replace("`pass_rate_range_over_censored_percent` gives", "the range above gives")}</li>
            {d.drawdown_basis && <li data-testid="account-drawdown-basis">{d.drawdown_basis}</li>}
            {d.not_decided && <li>{d.not_decided}</li>}
            {d.input.level_of_detail && <li>{d.input.level_of_detail}</li>}
            {d.path.trades_open_together > 0 && <li>{plural(d.path.trades_open_together, "trade")} were open together with another; accounts that met them are counted as not decided.</li>}
            {(d.path.trades_spanning_days ?? 0) > 0 && (
              <li>{plural(d.path.trades_spanning_days ?? 0, "trade")} spanned trading days (entered on an earlier trading day than the one it closed on, or held over 24 hours).
                Which day such a trade counts on changes what a daily loss limit or an end-of-day trailing drawdown sees, so accounts that met one under those rules are counted as not decided.</li>
            )}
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
          <p className="acc-sub">
            {survival
              // users r2 A4: no profit target, so no simulated account can pass: the shares that mean something are failed and still open
              ? `${pct(t.fail_percent)} of the simulated accounts failed and ${pct(t.censored_percent)} were still open after ${int(r.horizon_trading_days)} trading days${r.conservative && r.optimistic && r.conservative.fail_percent !== r.optimistic.fail_percent ? ` under the stricter reading (${pct(r.optimistic.fail_percent)} failed under the kinder one)` : ""}. The rules have no profit target, so no account can pass.`
              : r.conservative && r.optimistic && r.conservative.pass_percent !== r.optimistic.pass_percent
              ? `Between ${pct(r.conservative.pass_percent)} (standard error ${num(r.conservative.pass_se, 2)} points) and ${pct(r.optimistic.pass_percent)} (${num(r.optimistic.pass_se, 2)}) of the simulated accounts passed, under the stricter and the kinder reading of the unknown intraday order. Under the stricter reading ${pct(t.fail_percent)} failed and ${pct(t.censored_percent)} were still open after ${int(r.horizon_trading_days)} trading days.`
              : `${pct(t.pass_percent)} of the simulated accounts passed (Monte Carlo standard error ${num(t.pass_se, 2)} points), ${pct(t.fail_percent)} failed and ${pct(t.censored_percent)} were still open after ${int(r.horizon_trading_days)} trading days.`}
            {" "}{pct(t.risk_of_ruin_percent)} were ended by the drawdown limit{r.conservative && r.optimistic && r.conservative.pass_percent !== r.optimistic.pass_percent ? " (stricter reading)" : ""}.
          </p>
          {/* users r1 #13, #16, #26: "a simple picture of the spread": the server's three shares (stricter reading when there are two) as bars */}
          <Bars kind="percent" min={0} max={100} valueLabel="Simulated accounts" testid="account-mc-bars" items={[
            ...(survival ? [] : [{ key: "passed", label: r.conservative && r.optimistic && r.conservative.pass_percent !== r.optimistic.pass_percent ? "Passed (stricter reading)" : "Passed", value: t.pass_percent, color: T.gain }]),
            { key: "failed", label: "Failed", value: t.fail_percent, color: T.loss },
            { key: "open", label: `Still open after ${int(r.horizon_trading_days)} days`, value: t.censored_percent, color: T.faint },
          ]} />
          {/* users r1 #13, #16, #23, #26: the simulation's own time to pass and to fail were computed but never shown */}
          {(t.trading_days_to_pass || t.trading_days_to_fail) && (
            <p className="v12-under" data-testid="account-mc-days">
              {t.trading_days_to_pass ? `Of the simulated accounts that passed, half took ${num(t.trading_days_to_pass.p50, 0)} trading days or fewer (the middle half ${num(t.trading_days_to_pass.p25, 0)} to ${num(t.trading_days_to_pass.p75, 0)}). ` : survival ? "" : "No simulated account passed. "}
              {t.trading_days_to_fail ? `Of those that failed, half lasted ${num(t.trading_days_to_fail.p50, 0)} trading days or fewer (the middle half ${num(t.trading_days_to_fail.p25, 0)} to ${num(t.trading_days_to_fail.p75, 0)}).` : ""}
              {" "}The simulation differs from the historical {survival ? "record" : "rate"} above because it strings the backtest's days together in new orders and follows each account for up to {int(r.horizon_trading_days)} trading days, while the history has one order and ends when the data ends.
            </p>
          )}
          <p className="v12-under">Assumptions:</p>
          <ul className="acc-limits">{r.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>
          {r.iid_appropriate === false && <Problem>{plain(r.iid_warning)}</Problem>}
          {r.standard_errors && <p className="v12-under"><small>{r.standard_errors.replace("pass_se and fail_se are", "The standard errors are")} Random seed {r.seed}: running it again gives the same figures.</small></p>}
        </div>
      )}
    </Section>
  );
}


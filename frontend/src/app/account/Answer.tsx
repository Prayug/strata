/* The answer to "would this strategy have survived these rules?": one sentence, the counts behind it, when each start ended and
   what ended it, what another setting would change, and every start beside its own account. Every number is the server's. */
import { Fragment, useState } from "react";
import { Link } from "react-router-dom";
import { Problem, Table } from "@/pages/v12/ui";
import { date, int, plural } from "@/pages/v12/format";
import { Fold } from "../Fold";
import { Tally, type Count } from "../Tally";
import { useChoice } from "../choice";
import { questionKey, type Answered, type StartRow } from "./api";
import { Changes } from "./Changes";
import { MonteCarlo } from "./MonteCarlo";
import { Starts } from "./Starts";
import { aboutText, cap, counts, daysText, endedWords, intervalText, lead, maxDaysText, overlapText, payoutWords, ruleWord, share, shortHistory, staleText, survivalOf, tradeDays, rateHead } from "./words";

type Lane = { key: string; label: string; tone?: "up" | "down" | "quiet"; has: (r: StartRow) => boolean };

/** Neighbouring starts that ended the same way are drawn as one bar: single lines a fraction of a point wide would shimmer. */
export function runs(rows: StartRow[], has: (r: StartRow) => boolean): [number, number][] {
  const out: [number, number][] = [];
  rows.forEach((r, i) => { if (!has(r)) return; const last = out[out.length - 1]; if (last && last[0] + last[1] === i) last[1]++; else out.push([i, 1]); });
  return out;
}

/** Every start in order, one lane an ending: the place says how it ended, the colour says it again. */
function Lanes({ rows, lanes, survival, onStart }: { rows: StartRow[]; lanes: Lane[]; survival: boolean; onStart: (day: string) => void }) {
  const [at, setAt] = useState<number | null>(null);
  const n = rows.length, H = 26, GAP = 7;
  const index = (e: React.MouseEvent<SVGSVGElement>) => { const b = e.currentTarget.getBoundingClientRect(); return Math.max(0, Math.min(n - 1, Math.floor(((e.clientX - b.left) / b.width) * n))); };
  const years = rows.map((r, i) => (i > 0 && r.start.slice(0, 4) !== rows[i - 1].start.slice(0, 4) ? { i, y: r.start.slice(0, 4) } : null)).filter((x) => x !== null);
  const here = at === null ? null : rows[at];
  return (
    <div className="acc-lanes" data-testid="account-lanes">
      <div className="lab">{lanes.map((l) => <span key={l.key} style={{ height: H, marginBottom: GAP }}>{l.label}</span>)}</div>
      <div className="lane">
        <svg viewBox={`0 0 ${n} ${lanes.length * (H + GAP)}`} preserveAspectRatio="none" style={{ height: lanes.length * (H + GAP) }} role="img" aria-label="Each start date in order, in the lane of how its account ended. The list below gives the same, one row a start."
          onMouseMove={(e) => setAt(index(e))} onMouseLeave={() => setAt(null)} onClick={(e) => onStart(rows[index(e)].start)}>
          {lanes.map((l, k) => <rect key={l.key} className="bed" x={0} width={n} y={k * (H + GAP)} height={H} />)}
          {years.map((x) => <line key={x.y} className="year" x1={x.i} x2={x.i} y1={0} y2={lanes.length * (H + GAP) - GAP} vectorEffect="non-scaling-stroke" />)}
          {lanes.map((l, k) => runs(rows, l.has).map(([i, w]) => <rect key={`${l.key}-${i}`} data-tone={l.tone} x={i} width={w} y={k * (H + GAP)} height={H} />))}
          {at !== null && <line className="here" x1={at + 0.5} x2={at + 0.5} y1={0} y2={lanes.length * (H + GAP) - GAP} vectorEffect="non-scaling-stroke" />}
        </svg>
        <div className="axis"><span>{date(rows[0].start)}</span>{years.filter((x) => x.i > n * 0.2 && x.i < n * 0.78).map((x) => <i key={x.y} style={{ left: `${(100 * x.i) / n}%` }}>{x.y}</i>)}<span>{date(rows[n - 1].start)}</span></div>
      </div>
      <p className="note" aria-live="off">{here ? `Started ${date(here.start)}: ${endedWords(here, survival).toLowerCase()}${here.rule ? ` by ${ruleWord(here.rule)}` : ""}, after ${tradeDays(here.trading_days)}${here.decided ? "" : ". Not settled"}.` : "Each line is an account opened on that day. Point at one to read it, click to open it."}</p>
    </div>
  );
}

export function Answer({ of, name }: { of: Answered; name?: string }) {
  const { d, rules, size } = of, question = questionKey(of);
  const { params, set } = useChoice();
  const survival = !!survivalOf(d), rows = d.starts_by_day;
  const fails = Object.entries(d.failed_by_rule).sort((a, b) => b[1] - a[1]);
  const main = d.conservative ?? d.optimistic, head = rateHead(d);
  const unsettled = rows.filter((r) => !r.decided).length;
  const short = shortHistory(d), maxDays = maxDaysText(d, rules), overlap = overlapText(d), interval = intervalText(d);
  const show = params.get("show"), by = params.get("by");
  const lanes: Lane[] = [
    ...(survival ? [] : [{ key: "passed", label: "Passed", tone: "up" as const, has: (r: StartRow) => r.status === "passed" }]),
    { key: "failed", label: "Failed", tone: "down", has: (r) => r.status === "failed" },
    ...(rows.some((r) => r.status === "unresolved") ? [{ key: "open", label: survival ? "Survived" : "Still open", tone: "quiet" as const, has: (r: StartRow) => r.status === "unresolved" }] : []),
  ];
  const endings: Count[] = [
    ...(survival ? [] : [{ key: "passed", label: "Reached the target", n: main.passed, tone: "up" as const, hint: "Show the starts that passed" }]),
    ...fails.map(([k, v]): Count => ({ key: `failed-${k}`, label: cap(ruleWord(k).replace(/^the /, "")), n: v, tone: "down", hint: `Show the starts ${ruleWord(k)} ended` })),
    ...(main.unresolved_censored ? [{ key: "open", label: survival ? "Survived to the end" : "Still open at the end", n: main.unresolved_censored, tone: "quiet" as const, hint: "Show these starts" }] : []),
  ];
  const on = show === "failed" ? (by ? `failed-${by}` : null) : show;
  const pick = (k: string | null) => set({ start: null, show: k === null ? null : k.startsWith("failed-") ? "failed" : k, by: k?.startsWith("failed-") ? k.slice(7) : null });
  return (
    <div data-testid="account-outcome">
      {d.backtest.stale && <Problem testid="account-stale" what={<><Link to={`/r/${d.backtest.result_id}`}>Its own page</Link> says what changed{d.backtest.stale.can_rerun ? " and can run it again" : ""}.</>}>{staleText(d)}</Problem>}
      <section className="acc-lead">
        <h2 className="lead" data-testid="account-lead">{lead(d)}</h2>
        <p className="second" data-testid="account-counts">{counts(d)}</p>
        {d.not_decided && <p className="second" data-testid="account-not-decided">{d.not_decided}</p>}
        {short && <p className="note warn" data-testid="account-short-history">{short}</p>}
        <p className="note">
          {interval && <span data-testid="account-interval">{interval} </span>}
          {overlap && <span data-testid="account-overlap">{overlap} </span>}
          <span data-testid="account-about">It rests on <Link to={`/r/${d.backtest.result_id}`}>{name || d.backtest.title || d.backtest.question || "this backtest"}</Link>: {aboutText(d)}.</span>
        </p>
      </section>

      <div className="acc-two">
        <figure>
          <figcaption className="cap">How each start ended</figcaption>
          <Lanes rows={rows} lanes={lanes} survival={survival} onStart={(start) => set({ start, show: null, by: null, find: null })} />
        </figure>
        <figure>
          <figcaption className="cap">What ended it</figcaption>
          <Tally rows={endings} on={on} onPick={pick} testid="account-endings" rowTestid="account-ending" label="What ended the accounts" />
          {maxDays && <p className="note" data-testid="account-max-days">{maxDays}</p>}
          {!!d.ended_by_their_own_payout && <p className="note" data-testid="account-own-payout">{payoutWords(d.ended_by_their_own_payout)}</p>}
          {unsettled > 0 && <p className="note">{plural(unsettled, "start")} {unsettled === 1 ? "is" : "are"} counted here by {d.conservative ? "the stricter" : "the kinder"} reading and not settled.</p>}
        </figure>
      </div>

      <Fragment key={question}>
        <Changes d={d} rules={rules} size={size} />
        <Starts d={d} rules={rules} size={size} />
      </Fragment>

      <div className="folds">
        <Fold q={survival ? "How long the accounts that failed lasted" : "How long it took"} plain testid="account-time">
          <div className="exact">
            {!survival && <p>{d.trading_days_to_pass ? daysText(d.trading_days_to_pass, d.calendar_days_to_pass, "passing starts", "took") : "No start passed, so there is no time to pass."}</p>}
            {d.trading_days_to_fail && <p>{daysText(d.trading_days_to_fail, d.calendar_days_to_fail, "starts that failed", "lasted")}</p>}
            {d.failing_day_result?.words && <p>On the day an account failed: {d.failing_day_result.words}</p>}
            {d.starts_where_daily_limit_stopped_trading > 0 && <p>The daily loss limit ended the day at least once in {plural(d.starts_where_daily_limit_stopped_trading, "start")} ({int(d.daily_limit_stops_total)} days in all).</p>}
            {head && head.still_running > 0 && <p>If every start still open had failed the rate would be {share(main.passed, d.starts)}; if every one had passed, {share(main.passed + main.unresolved_censored, d.starts)}.</p>}
          </div>
        </Fold>
        <Fold q="Year by year" plain testid="account-years">
          <Table testid="account-by-year" label="Starts by year" rowKey={(r) => r.year} rows={byYear(rows)} columns={[
            { key: "year", label: "Start year" }, ...(survival ? [] : [{ key: "passed", label: "Passed", right: true, render: (r: Year) => int(r.passed) }]),
            { key: "failed", label: "Failed", right: true, render: (r) => int(r.failed) }, { key: "open", label: survival ? "Survived" : "Still open", right: true, render: (r) => int(r.open) },
            ...(unsettled ? [{ key: "undecided", label: "Of these not settled", right: true, render: (r: Year) => int(r.undecided) }] : []),
          ]} />
        </Fold>
        <Fold q="Days drawn by chance from the same backtest" plain testid="account-mc"><MonteCarlo key={question} d={d} rules={rules} size={size} survival={survival} /></Fold>
        <Fold q="What this rests on, and what limits it" plain testid="account-limits">
          <div className="exact">
            <p>How Strata read the rules, to check against your account’s terms: {d.reading}</p>
            <ul>
              <li>{d.what_this_is}</li>
              <li>{d.interval_is}</li>
              {survival && <li>{d.censoring}</li>}
              {d.drawdown_basis && <li data-testid="account-drawdown-basis">{d.drawdown_basis}</li>}
              {d.input.level_of_detail && <li>{d.input.level_of_detail}</li>}
              {d.path.trades_open_together > 0 && <li>Trades entered while another was still open: {int(d.path.trades_open_together)}. Each result joins the balance when its trade closes.</li>}
              {(d.path.trades_spanning_days ?? 0) > 0 && <li>Trades held past the end of a trading day, or longer than 24 hours: {int(d.path.trades_spanning_days)}. Each counts wholly on the day it closed.</li>}
              <li>Allowed trading hours and a time to be flat by are not followed: test them in the strategy itself, by its entry and exit times.</li>
              <li>This is research on recorded history. Nothing here places an order, and {survival ? "how accounts fared on past data promises nothing about the future" : "a past pass rate promises no future payout"}.</li>
            </ul>
          </div>
        </Fold>
      </div>
    </div>
  );
}

interface Year { year: string; passed: number; failed: number; open: number; undecided: number }
function byYear(rows: StartRow[]): Year[] {
  const m = new Map<string, Year>();
  for (const r of rows) {
    const y = r.start.slice(0, 4), o = m.get(y) ?? { year: y, passed: 0, failed: 0, open: 0, undecided: 0 };
    if (!r.decided) o.undecided++;
    if (r.status === "passed") o.passed++; else if (r.status === "failed") o.failed++; else o.open++;
    m.set(y, o);
  }
  return [...m.values()];
}

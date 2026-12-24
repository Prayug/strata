/* Every start beside its own account: the list on the left with its filters, and on the right that account's balance day by day, the
   level it might not fall to and its target. What is open and how the list is filtered live in the address. */
import { useMemo, useRef } from "react";
import { Link } from "react-router-dom";
import { TimeSeries } from "@/pages/v12/charts/TimeSeries";
import { date, int, money, moneySigned, plural } from "@/pages/v12/format";
import { T } from "@/pages/v12/theme";
import { Table } from "@/pages/v12/ui";
import { useChoice, useRested, type Change } from "../choice";
import { dateMatches, sortFrom, sortTo, type Sort } from "../result/desk";
import { List, Step, type Col } from "../result/List";
import { useOneAccount, type OneAccount, type PassRate, type Rules, type StartRow } from "./api";
import { cap, endedWords, payoutWords, readingWords, ruleWord, survivalOf, tradeDays } from "./words";

const WD = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const weekday = (iso: string) => WD[new Date(`${iso.slice(0, 10)}T12:00:00Z`).getUTCDay()] ?? "";
const TONE: Record<string, string | undefined> = { passed: "up", failed: "down" };

export type Show = "all" | "passed" | "failed" | "open" | "unsettled";
export function chooseStarts(rows: StartRow[], c: { show: Show; by: string | null; find: string; sort: Sort }): StartRow[] {
  const kept = rows.filter((r) => (c.show === "all" || (c.show === "open" ? r.status === "unresolved" : c.show === "unsettled" ? !r.decided : r.status === c.show))
    && (!c.by || r.rule === c.by) && dateMatches(r.start, c.find));
  const by = c.sort.dir === "down" ? -1 : 1;
  return kept.sort((a, b) => (c.sort.key === "days" ? by * (a.trading_days - b.trading_days) : 0) || (c.sort.key === "start" ? by : 1) * (a.start < b.start ? -1 : 1));
}

export function Starts({ d, rules, size }: { d: PassRate; rules: Rules; size: number }) {
  const { params, set, later, resting } = useChoice();
  const choose = (c: Change) => set({ start: null, ...c });
  const rows = d.starts_by_day, survival = !!survivalOf(d);
  const show = (["passed", "failed", "open", "unsettled"].includes(params.get("show") ?? "") ? params.get("show") : "all") as Show;
  const by = params.get("by"), find = params.get("find") ?? "", sort = sortFrom(params.get("sort"), "start");
  const list = useMemo(() => chooseStarts(rows, { show, by, find, sort }), [rows, show, by, find, sort.key, sort.dir]); // eslint-disable-line react-hooks/exhaustive-deps
  const asked = params.get("start");
  const open = asked && rows.some((r) => r.start === asked) ? asked : list[0]?.start ?? null;
  const at = list.findIndex((r) => r.start === open);
  const shown = useRested(open, resting);
  const count = (s: Show) => (s === "all" ? rows.length : rows.filter((r) => (s === "open" ? r.status === "unresolved" : s === "unsettled" ? !r.decided : r.status === s)).length);
  const rulesHit = Object.entries(d.failed_by_rule).sort((a, b) => b[1] - a[1]);
  const go = (i: number) => list[i] && later({ start: list[i].start });
  const cols: Col<StartRow>[] = [
    { key: "start", label: "Opened", width: "118px", sort: { key: "start", first: "up" }, cell: (r) => <>{weekday(r.start)} {date(r.start)}</> },
    { key: "end", label: "How it ended", width: "minmax(0, 1fr)", cell: (r) => <span className={TONE[r.status]}>{endedWords(r, survival)}{r.decided ? "" : " *"}</span>, title: (r) => [cap(ruleWord(r.rule)), r.decided ? "" : "Not settled: see the note above the figures"].filter(Boolean).join(". ") },
    { key: "days", label: "Days", width: "46px", right: true, sort: { key: "days", first: "up" }, cell: (r) => int(r.trading_days) },
  ];
  const views = ([["all", "All"], ["passed", "Passed"], ["failed", "Failed"], ["open", survival ? "Survived" : "Still open"], ["unsettled", "Not settled"]] as [Show, string][]).filter(([k]) => k === "all" || (!(survival && k === "passed") && count(k) > 0));
  return (
    <section className="desk" id="starts" data-testid="account-starts" aria-label="Every start">
      <div className="desk-bar">
        <h2>Every start</h2>
        <div className="opts" role="group" aria-label="Which starts">
          {views.map(([k, label]) => <button key={k} aria-pressed={show === k} onClick={() => choose({ show: k === "all" ? null : k, by: null })} data-testid={`starts-${k}`}>{label} <span>{int(count(k))}</span></button>)}
        </div>
        {rulesHit.length > 1 && (
          <select value={by ?? ""} onChange={(e) => choose({ by: e.target.value, show: e.target.value ? "failed" : null })} aria-label="Which rule ended it" data-testid="starts-rule">
            <option value="">Ended by any rule</option>
            {rulesHit.map(([k, v]) => <option key={k} value={k}>{cap(ruleWord(k).replace(/^the /, ""))} ({int(v)})</option>)}
          </select>
        )}
        <input type="search" value={find} onChange={(e) => later({ start: null, find: e.target.value })} placeholder="Find a date" aria-label="Find a date, such as 2025-04 or 9 Apr" data-testid="starts-search" />
        <span className="desk-count" data-testid="starts-count">{list.length === rows.length ? "" : `${int(list.length)} of ${int(rows.length)} shown`}</span>
      </div>
      <div className="desk-two">
        <List rows={list} cols={cols} id={(r) => r.start} open={open} onOpen={(r) => later({ start: r.start })} sort={sort} onSort={(s) => choose({ sort: sortTo(s) === "start" ? null : sortTo(s) })}
          label="Start dates. Up and down open the next one." testid="starts-list" rowTestid="start-row" height={430}
          empty={<>No start matches. <button className="lnk" onClick={() => set({ show: null, by: null, find: null })}>Show every start</button></>} />
        <div className="desk-open">{shown && <One id={d.backtest.result_id} rules={rules} size={size} start={shown} moving={shown !== open} at={at} of={list.length} go={go} survival={survival} />}</div>
      </div>
    </section>
  );
}

function One({ id, rules, size, start, moving, at, of, go, survival }: { id: string; rules: Rules; size: number; start: string; moving: boolean; at: number; of: number; go: (i: number) => void; survival: boolean }) {
  const q = useOneAccount(id, rules, size, start);
  const last = useRef<OneAccount | null>(null);
  if (q.data) last.current = q.data;
  const v = q.data ?? last.current;
  if (q.isError) return <p className="note warn" role="alert">{(q.error as Error).message} <button className="lnk" onClick={() => q.refetch()}>Try again</button></p>;
  if (!v) return <p className="note" aria-busy>Following this account…</p>;
  const e = v.ended, days = v.daily, limitNow = days.some((r) => r.threshold !== null);
  const verdict = !v.decided ? "not settled" : e.status === "unresolved" ? (survival ? "survived to the end of the data" : "still open when the data ended") : `${e.status}${e.rule ? ` by ${ruleWord(e.rule)}` : ""}`;
  return (
    <article className="open" data-testid="open-start" data-start={v.start_day} aria-busy={!q.data || moving || undefined}>
      <header><h3>{weekday(v.start_day)} {date(v.start_day)} <span>{verdict}</span></h3><Step at={at} of={of} onGo={go} one="start" /></header>
      <dl className="open-facts">
        <div><dt>{e.status === "unresolved" ? "Last day with a trade" : "Ended"}</dt><dd>{date(e.day ?? days[days.length - 1]?.day)}</dd></div>
        <div><dt>It ran for</dt><dd>{tradeDays(e.trading_days)}, {plural(e.calendar_days, "day")} on the calendar</dd></div>
        <div><dt>Balance at the end</dt><dd className="tab">{money(e.balance)}</dd></div>
        {e.status !== "failed" && e.closest_to_threshold !== null && <div><dt>Closest to its limit</dt><dd className="tab">{money(e.closest_to_threshold)} away</dd></div>}
      </dl>
      {days.length < 2 ? <p className="note">{days[0] ? `It ran for one day with a trade, which came to ${moneySigned(days[0].day_result)}.` : "It took no trade."}</p> : (
        <TimeSeries kind="money" height={250} table={false} series={[
          { id: "bal", name: "Balance", color: T.neutral, points: days.map((r) => [r.day, r.closing_balance]) },
          ...(limitNow ? [{ id: "thr", name: "Limit", color: T.loss, points: days.map((r) => [r.day, r.threshold] as [string, number | null]) }] : []),
          ...(v.target_balance !== null ? [{ id: "tgt", name: "Target", color: T.gain, points: days.map((r) => [r.day, v.target_balance] as [string, number | null]) }] : []),
        ]} />
      )}
      {v.why_not_decided?.length ? <p className="note warn" data-testid="open-start-unsettled">Not settled. {v.why_not_decided.join(" ")}</p> : null}
      {e.ended_by_its_own_payout && <p className="note" data-testid="open-start-payout">{payoutWords(1)}</p>}
      {e.daily_limit_stops > 0 && <p className="note">The daily loss limit ended {plural(e.daily_limit_stops, "day")} early.</p>}
      <details className="more">
        <summary>Day by day, with its trades</summary>
        <Table<OneAccount["daily"][number]> label="This account day by day" testid="open-start-days" maxHeight={300} rowKey={(r) => r.day} rows={days} columns={[
          { key: "day", label: "Day", render: (r) => date(r.day) },
          { key: "trades", label: "Trades taken", render: (r) => <>{r.trades.slice(0, 6).map((n, i) => <span key={n}>{i ? ", " : ""}<Link to={`/r/${id}?trade=${n}`}>{n}</Link></span>)}{r.trades.length > 6 ? ` and ${int(r.trades.length - 6)} more` : r.trades.length ? "" : "none"}{r.not_taken > 0 ? `, ${int(r.not_taken)} not taken` : ""}</> },
          { key: "day_result", label: "The day", right: true, render: (r) => `${moneySigned(r.day_result)}${r.stopped_by_daily_limit ? ", stopped" : ""}` },
          { key: "closing_balance", label: "Balance", right: true, render: (r) => money(r.closing_balance) },
          { key: "threshold", label: "Limit", right: true, render: (r) => (r.threshold === null ? "none" : money(r.threshold)) },
        ]} />
        <p className="note">This is {readingWords(v.daily_is_of)}. The numbers open the backtest’s own trades.{days.some((r) => r.not_taken > 0) ? " A trade is not taken when the account was opened after it, or after it had ended, when the daily loss limit had ended the day, or when it is larger than the position limit." : ""}</p>
      </details>
    </article>
  );
}

/* Every day a study counted beside the open one. The list says what the rule said on that day and how far the price went between
   the moments the question is about, so "the five days it was most wrong" is a filter and an order; the right side is that day's
   prices with those moments marked. A study of several groups is read one group at a time: each may count something else. */
import { useQuery } from "@tanstack/react-query";
import { useMemo, useRef } from "react";
import { api, ApiError } from "@/lib/api";
import { useBars, useSessions, type BarsResponse, type MeasureView, type ResultView, type SessionsResponse } from "@/pages/v12/api";
import { date as fmtDate, int, pct, pctSigned, price } from "@/pages/v12/format";
import { laterSessions, nyUnix, planMoments, shortWording, valueIn } from "@/pages/v12/StudyView";
import { DayChart, type DayMark, type DayPane } from "../charts/DayChart";
import { useChoice, useRested, type Change } from "../choice";
import { chooseDays, sortFrom, sortTo, type DayRow, type Said } from "./desk";
import { List, Step, type Col } from "./List";
import { ShownCsv } from "./ShownCsv";
import { weekday } from "./TradeDesk";

export interface MovesGroup { label: string; hit?: string[]; miss?: string[]; unknown?: string[]; values?: Record<string, number | null>; years?: { year: number; k: number; n: number }[] }
export interface Moves { columns: string[]; rows: Record<string, (number | null)[]>; why: string | null; groups: MovesGroup[] }

export function useMoves(id: string, on = true) {
  return useQuery({ queryKey: ["v12", "moves", id], queryFn: () => api.get<Moves>(`/api/lib/results/${id}/moves`), enabled: on, staleTime: 5 * 60_000, retry: false });
}

const SAID = { hit: "Right", miss: "Wrong", unknown: "Not known" } as const;
const YESNO = { hit: "Yes", miss: "No", unknown: "Not known" } as const;
const tone = (x: number | null | undefined) => (!x ? undefined : x > 0 ? "up" : "down");

export function DayDesk({ v, m, asked }: { v: ResultView; m: MeasureView; asked: string | null }) {
  const { params, set, later, resting } = useChoice();
  const choose = (c: Change) => set({ day: null, ...c });   // another order or filter opens its first row
  const moves = useMoves(v.id);
  const days = useSessions(v.id, { measure: 0, outcome: "all", limit: 20000 });
  const groups = moves.data?.groups ?? [];
  const group = groups.find((g) => g.label === params.get("group")) ?? groups.find((g) => g.label === asked) ?? groups[0] ?? null;
  const columns = moves.data?.columns ?? [];
  const amount = group ? !!group.values : m.type === "statistics";
  // a group that is a rule ("Follow the candle") was right or wrong; a plain question about a day is a yes or a no
  const words = group && asked ? SAID : YESNO;

  const all = useMemo<DayRow[]>(() => {
    const at = moves.data?.rows ?? {};
    const row = (date: string, said: Said, value: number | null = null): DayRow => ({ date, said, value, moves: at[date] ?? [] });
    if (group?.values) return Object.entries(group.values).map(([d, x]) => row(d, null, x));
    if (group) return [...(group.hit ?? []).map((d) => row(d, "hit")), ...(group.miss ?? []).map((d) => row(d, "miss")), ...(group.unknown ?? []).map((d) => row(d, "unknown"))];
    return (days.data?.rows ?? []).map((r: SessionsResponse["rows"][number]) => row(r.date, (r.outcome as Said) ?? null, r.value ?? null));
  }, [moves.data, days.data, group]);
  const count = useMemo(() => ({ hit: all.filter((r) => r.said === "hit").length, miss: all.filter((r) => r.said === "miss").length, unknown: all.filter((r) => r.said === "unknown").length }), [all]);

  const show = (["hit", "miss", "unknown"].includes(params.get("show") ?? "") ? params.get("show") : "all") as "all" | "hit" | "miss" | "unknown";
  const find = params.get("find") ?? "";
  const sort = sortFrom(params.get("sort"), "-date");
  const rows = useMemo(() => chooseDays(all, { show, find, sort }), [all, show, find, sort.key, sort.dir]); // eslint-disable-line react-hooks/exhaustive-deps
  const wanted = params.get("day");
  const open = wanted && all.some((r) => r.date === wanted) ? wanted : rows[0]?.date ?? null;
  const at = rows.findIndex((r) => r.date === open);
  const last = columns.length - 1;
  const worst = show === "miss" && sort.key === `s${last}` && sort.dir === "down";

  const cols: Col<DayRow>[] = [
    { key: "date", label: "Date", width: "118px", sort: { key: "date", first: "down" }, cell: (r) => <>{weekday(r.date)} {fmtDate(r.date)}</> },
    amount
      ? { key: "value", label: "Value", width: "84px", right: true, sort: { key: "value", first: "down" }, cell: (r) => <span className={tone(r.value)}>{valueIn(m.value_kind, r.value)}</span> }
      : { key: "said", label: words === SAID ? "The rule" : "Happened", width: "54px", cell: (r) => (r.said ? <span className={r.said === "unknown" ? "quiet" : r.said === "miss" && words === SAID ? "down" : undefined}>{words[r.said]}</span> : "") },
    ...columns.map((c, i): Col<DayRow> => ({
      key: `m${i}`, label: c, width: "minmax(0, 1fr)", right: true, sort: { key: `m${i}`, first: "down" }, hint: `How far the price went, ${c.toLowerCase()}`,
      cell: (r) => <span className={tone(r.moves[i])}>{r.moves[i] === null || r.moves[i] === undefined ? "—" : pctSigned(r.moves[i], 2)}</span>,
    })),
  ];
  const go = (i: number) => rows[i] && later({ day: rows[i].date });
  const shown = useRested(open, resting);   // a day's prices are read when the list comes to rest on it
  const reading = days.isLoading || moves.isLoading;
  const failed = days.isError ? days.error : null;

  return (
    <section className="desk" id="days" data-testid="sessions" aria-label="Every day it counted">
      <div className="desk-bar">
        <h2>Every day it counted</h2>
        {groups.length > 1 && (
          <select value={group?.label ?? ""} onChange={(e) => choose({ group: e.target.value })} aria-label="Which group" data-testid="days-group">
            {groups.map((g) => <option key={g.label} value={g.label}>{g.label}</option>)}
          </select>
        )}
        {!amount && (
          <div className="opts" role="group" aria-label="Which days">
            {([["all", "All", all.length], ["hit", words.hit, count.hit], ["miss", words.miss, count.miss], ...(count.unknown ? [["unknown", words.unknown, count.unknown]] : [])] as [string, string, number][]).map(([k, label, n]) => (
              <button key={k} aria-pressed={show === k && !(k === "miss" && worst)} onClick={() => choose({ show: k === "all" ? null : k, sort: null })} data-testid={`sessions-${k}`}>{label} <span>{int(n)}</span></button>
            ))}
            {words === SAID && columns.length > 0 && count.miss > 0 && (
              <button aria-pressed={worst} onClick={() => choose(worst ? { show: null, sort: null } : { show: "miss", sort: `-s${last}` })} data-testid="days-worst"
                title={`The days it was wrong, the largest move from ${columns[last].toLowerCase()} first`}>Most wrong</button>
            )}
          </div>
        )}
        <input type="search" value={find} onChange={(e) => later({ day: null, find: e.target.value })} placeholder="Find a date" aria-label="Find a date, such as 2025-04 or 9 Apr" data-testid="days-search" />
        <span className="desk-count" data-testid="sessions-count">{rows.length === all.length ? "" : `${int(rows.length)} of ${int(all.length)} shown`}</span>
        <ShownCsv id={v.id} file="sessions" shown={rows.map((r) => r.date)} all={all.length} more={group ? { group: group.label } : undefined} />
      </div>
      {failed ? <p className="note warn" role="alert">{(failed as Error).message} <button className="lnk" onClick={() => days.refetch()}>Try again</button></p>
        : reading ? <p className="note" aria-busy>Reading the days…</p> : (
          <>
            {moves.data?.why && <p className="note" data-testid="moves-why">{moves.data.why}</p>}
            {wanted && wanted !== open && <p className="note" data-testid="day-not-here">{fmtDate(wanted)} is not among the days this counted, so another day is open.</p>}
            {moves.isError && <p className="note warn">The size of each day's move could not be read, so only its outcome is listed. {moves.error instanceof ApiError && moves.error.status === 409 ? moves.error.message : <button className="lnk" onClick={() => moves.refetch()}>Try again</button>}</p>}
            <div className="desk-two">
              <List rows={rows} cols={cols} id={(r) => r.date} open={open} onOpen={(r) => later({ day: r.date })} sort={worst ? { key: `m${last}`, dir: "down" } : sort}
                onSort={(s) => choose({ sort: sortTo(s) === "-date" ? null : sortTo(s) })} label="Days. Up and down open the next one." testid="session-list" rowTestid="session-row" height={496}
                empty={<>No day matches. <button className="lnk" onClick={() => set({ show: null, find: null, sort: null })}>Show every day</button></>} />
              <div className="desk-open">
                {shown && all.some((r) => r.date === shown) && <OpenDay v={v} m={m} day={shown} moving={shown !== open} row={all.find((r) => r.date === shown)!} columns={columns} groups={groups} words={words} at={at} of={rows.length} go={go}
                  next={laterDays(moves.data?.rows, shown, laterSessions([v.plan?.measure, ...(v.plan?.groups ?? []).map((g: any) => g?.measure)]))} />}
              </div>
            </div>
          </>
        )}
    </section>
  );
}

/** The session `n` places after a day, among the sessions of the period: what a question about the next day looks at. */
function laterDays(rows: Record<string, unknown> | undefined, day: string, n: number): string | null {
  if (!n || !rows) return null;
  const all = Object.keys(rows).sort();
  const i = all.indexOf(day);
  return i >= 0 ? all[i + Math.min(n, 1)] ?? null : null;
}

function OpenDay({ v, m, day, moving, row, columns, groups, words, at, of, go, next }: {
  v: ResultView; m: MeasureView; day: string; moving: boolean; row: DayRow; columns: string[]; groups: MovesGroup[]; words: typeof SAID | typeof YESNO; at: number; of: number; go: (i: number) => void; next: string | null;
}) {
  const symbol = String(v.symbol || v.plan?.symbol || "");
  const q = useBars(symbol, day);
  const then = useBars(next ? symbol : null, next);
  // while a day's prices are read, the chart of the day before stays, dimmed; none of its figures is said under this date, and a day that
  // cannot be read shows no other day's chart
  const last = useRef<BarsResponse | null>(null);
  if (q.data) last.current = q.data;
  const b = q.data ?? (q.isError || !last.current?.bars.length ? null : last.current);
  const marks: DayMark[] = planMoments(v.plan).flatMap((mi) => { const t = nyUnix(day, mi); return t ? [{ t, label: `${String(Math.floor(mi / 60)).padStart(2, "0")}:${String(mi % 60).padStart(2, "0")}` }] : []; });
  const bars = [...(b?.bars ?? []), ...(next && then.data ? then.data.bars : [])];
  if (next && then.data?.bars.length) marks.push({ t: then.data.bars[0][0], label: `${weekday(next)} ${fmtDate(next)}` });
  const prev = b?.previous_close;
  const d = (q.data as (BarsResponse & { day?: { open: number; high: number; low: number; close: number } | null }) | undefined)?.day;
  const pane: DayPane = { id: "u", name: symbol, bars: bars as DayPane["bars"], height: 300, lines: typeof prev === "number" ? [{ price: prev, label: "previous close" }] : [],
    empty: d ? `No one-minute prices are stored for this day. Its daily record: open ${price(d.open)}, high ${price(d.high)}, low ${price(d.low)}, close ${price(d.close)}.` : "No one-minute prices are stored for this day." };
  const said = groups.map((g) => ({ label: g.label, on: g.values ? (day in g.values ? valueIn(m.value_kind, g.values[day]) : null) : g.hit?.includes(day) ? words.hit.toLowerCase() : g.miss?.includes(day) ? words.miss.toLowerCase() : g.unknown?.includes(day) ? "not known" : null })).filter((x) => x.on !== null);
  return (
    <article className="open" data-testid="open-day" data-day={day} aria-busy={!q.data || moving || undefined}>
      <header>
        <h3>{weekday(day)} {fmtDate(day)}{row.said && !said.length ? <span>{words[row.said].toLowerCase()}</span> : row.value !== null && !said.length ? <span>{valueIn(m.value_kind, row.value)}</span> : null}</h3>
        <Step at={at} of={of} onGo={go} one="day" />
      </header>
      {(columns.length > 0 || said.length > 0) && (
        <dl className="open-facts" data-testid="open-facts">
          {columns.map((c, i) => <div key={c}><dt>{c}</dt><dd className={tone(row.moves[i])}>{row.moves[i] === null || row.moves[i] === undefined ? "not known" : pctSigned(row.moves[i], 2)}</dd></div>)}
          {said.map((s) => <div key={s.label}><dt title={s.label}>{shortWording(s.label, 34)}</dt><dd className={s.on === "wrong" ? "wrong" : undefined}>{s.on}</dd></div>)}
        </dl>
      )}
      {q.isError ? <p className="note warn" role="alert" data-testid="day-unread">The prices of this day could not be read: {(q.error as Error).message} <button className="lnk" onClick={() => q.refetch()}>Try again</button></p>
        : !b ? <p className="note" aria-busy>Reading the day's prices…</p>
        : <DayChart panes={[pane]} marks={marks} view={`${v.id}:${day}:${next && then.data ? 2 : 1}`} testid="session-candles" step={5} caption={`${symbol}, New York time`} />}
      {d && <p className="note" data-testid="session-day">Open {price(d.open)}, high {price(d.high)}, low {price(d.low)}, close {price(d.close)}{typeof prev === "number" && prev > 0 ? <>: {pct(Math.abs(100 * (d.close / prev - 1)), 2)} {d.close >= prev ? "above" : "below"} the previous close.</> : "."}</p>}
      {next && then.isError && <p className="note warn" role="alert">The prices of {weekday(next)} {fmtDate(next)} could not be read, so only the first day is drawn. <button className="lnk" onClick={() => then.refetch()}>Try again</button></p>}
    </article>
  );
}

/* What an answer calculated: a line for each result, with its conclusion and what was changed since the result before it; more than
   four in one table; and the way to set the backtests side by side. */
import { useQueries } from "@tanstack/react-query";
import { useMemo } from "react";
import { Link } from "react-router-dom";
import { api } from "@/lib/api";
import { useOffer, useResult, type Card, type ResultView, type Turn } from "@/pages/v12/api";
import { int, isSimulatedSymbol, moneySigned, moneyTrade, pct, plural } from "@/pages/v12/format";
import { staleOf, staleWords } from "@/pages/v12/ui";
import { typedQuestion } from "../plan/edit";
import { changesFrom } from "../result/words";
import { levelOf, staleLine } from "../stale";

/** More results than this are one table, not a list. */
const LISTED = 4;
/** More differences than this make it another trade, not a change of the one before. */
const A_CHANGE = 6;

const viewOf = (id: string) => ({ queryKey: ["v12", "result", id], queryFn: () => api.get<ResultView>(`/api/lib/results/${id}`), staleTime: 5 * 60_000, retry: false });
const cardOf = (id: string) => ({ queryKey: ["v12", "card", id], queryFn: () => api.get<Card>(`/api/lib/results/${id}/card`), retry: false });
export const nameOf = (v: { title?: string; question?: string }) => v.title || typedQuestion(v.question) || "Untitled";

/** A stored result by its name, as a link. */
export function Named({ id }: { id: string }) {
  const r = useResult(id);
  return <Link className="lnk" to={`/r/${id}`} data-testid="named-result">{r.data ? nameOf(r.data) : r.isError ? "a result that cannot be read" : "…"}</Link>;
}

type Change = NonNullable<Turn["changes"]>[number];
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** What differs from the result of its kind before it in the conversation: the engine's own list, kept with the answer. An answer stored
    before there was such a list has its two plans compared here; `earlier` are the conversation's results before this one. */
function Changed({ id, of, earlier, among }: { id: string; of: Turn["changes"]; earlier: string[]; among: string[] }) {
  const mine = of?.find((c) => c.id === id);
  if (of) return mine ? <Said c={mine} id={id} among={among} /> : null;
  return earlier.length ? <Compared id={id} earlier={earlier} among={among} /> : null;
}
function Compared({ id, earlier, among }: { id: string; earlier: string[]; among: string[] }) {
  const now = useResult(id).data;
  const all = useQueries({ queries: earlier.map(viewOf) });
  if (!now || all.some((q) => q.isPending)) return null;
  const old = all.map((q) => q.data).reverse().find((v) => v && v.kind === now.kind && v.id !== id);
  return old ? <Said c={{ id, from: old.id, changes: changesFrom(old, now) }} id={id} among={among} /> : null;
}
/** `among`: the results of the same answer. One line under them compares those; a result before this answer is compared from here. */
function Said({ c, id, among }: { c: Change; id: string; among: string[] }) {
  const n = c.changes.length, also = c.also ?? [];
  return (
    <p className="cv-chg" data-testid="turn-changes">
      {n === 0 ? "The same plan as the result before it, calculated again." : n <= A_CHANGE ? <>Changed from the one before: <b>{c.changes.join("; ")}</b>. Nothing else.</> : (
        <details><summary>Another plan than the one before: {n} parts of it differ</summary><ul>{c.changes.map((x) => <li key={x}>{cap(x)}</li>)}</ul></details>
      )}
      {also.length > 0 && <> Not alike all the same: {also.join("; ")}.</>}
      {!among.includes(c.from) && <CompareTwo a={c.from} b={id} />}
    </p>
  );
}
function CompareTwo({ a, b }: { a: string; b: string }) {
  const x = useResult(a).data, y = useResult(b).data;
  const both = [x, y].every((v) => v?.kind === "backtest" && v.status === "confirmed" && !v.empty);
  return both ? <> <Link className="lnk" to={`/compare?ids=${a},${b}`} data-testid="compare-two">Compare the two</Link></> : null;
}

/** One line on a stored result that is not current: the reasons are on its own page. */
function Age({ v }: { v: { stale?: unknown; symbol: string | null } }) {
  const st = staleOf(v.stale), level = levelOf(v.stale);
  return (
    <>
      {isSimulatedSymbol(v.symbol) && <span className="cv-old" data-testid="card-simulated">A simulated market ({v.symbol}), not history.</span>}
      {st && <span className="cv-old" data-testid="card-stale" data-level={level ?? ""} title={staleWords(st)}>{staleLine(v.stale)}.</span>}
    </>
  );
}

function Row({ id, of, earlier, among }: { id: string; of: Turn["changes"]; earlier: string[]; among: string[] }) {
  const r = useResult(id), v = r.data;
  if (!v) {
    return (
      <li className="cv-res" data-testid="turn-result" data-id={id}>
        {r.isError ? <p className="cv-none">This result could not be read. {(r.error as Error).message} <button className="lnk" onClick={() => r.refetch()}>Try again</button></p>
          : <p className="cv-none" aria-busy>Reading the result…</p>}
      </li>
    );
  }
  const right = v.status === "confirmed" || v.empty;
  const said = right ? v.conclusion?.lead || v.answer?.short?.[0] || v.headline : "Withheld: its two calculations did not agree, so no figure is shown.";
  return (
    <li className="cv-res" data-testid="turn-result" data-id={id} data-status={v.empty ? "empty" : v.status}>
      <Link to={`/r/${id}`} data-testid="card-open"><b data-testid="card-title">{nameOf(v)}</b><span data-testid="card-lead">{said}</span></Link>
      <Changed id={id} of={of} earlier={earlier} among={among} />
      <Age v={v} />
    </li>
  );
}

/** Backtests that were run at once are read in the order they were asked for. An answer stored before V14 has them in the order they finished. */
function useOrder(ids: string[], on: boolean): string[] {
  const cards = useQueries({ queries: (on ? ids : []).map(cardOf) });
  const at = cards.map((q) => (q.data?.batch ? `${q.data.batch.id}:${q.data.batch.index ?? 0}` : "")).join();
  return useMemo(() => {
    if (!on) return ids;
    const batch = at.split(",").map((x) => x.split(":")), first = new Map<string, number>();
    batch.forEach(([b], i) => { if (b && !first.has(b)) first.set(b, i); });
    const key = ids.map((_, i) => (batch[i]?.[0] ? [first.get(batch[i][0])!, Number(batch[i][1])] : [i, 0]));
    return ids.map((_, i) => i).sort((a, b) => key[a][0] - key[b][0] || key[a][1] - key[b][1] || a - b).map((i) => ids[i]);
  }, [ids.join(), at, on]); // eslint-disable-line react-hooks/exhaustive-deps
}

/** In a table: what was changed since the row before it. */
function InShort({ id, of }: { id: string; of: Turn["changes"] }) {
  const c = of?.find((x) => x.id === id)?.changes ?? [];
  return c.length > 0 && c.length <= 3 ? <span className="cv-chg" data-testid="turn-changes">{c.join("; ")}</span> : null;
}

/** Many backtests of one answer as one table. Every figure is the engine's. What is no checked backtest with trades keeps its own line. */
function Table({ ids, of, labels, earlier }: { ids: string[]; of: Turn["changes"]; labels: Turn["labels"]; earlier: string[] }) {
  const cards = useQueries({ queries: ids.map(cardOf) });
  if (cards.some((q) => q.isPending)) return <p className="cv-none" aria-busy>Reading the results…</p>;
  const by = new Map(ids.map((id, i) => [id, cards[i].data]));
  const rows = ids.filter((id) => by.get(id)?.kind === "backtest" && by.get(id)?.status === "confirmed" && !!by.get(id)?.row);
  // the name it has in this question, unless that is only a number ("plan 3")
  const called = (id: string) => [labels?.[id], by.get(id)!.batch?.label].find((x) => x && !/^plan \d+$/.test(x)) || nameOf(by.get(id)!);
  const twice = (id: string) => rows.filter((x) => called(x) === called(id)).length > 1;   // two of one name are told apart by their costs
  const tone = (x: number) => (Math.round(x * 100) === 0 ? undefined : x > 0 ? "up" : "down");
  return (
    <>
      {rows.length > 0 && (
        <div className="cv-box">
          <table className="cv-tab" data-testid="turn-table">
            <thead><tr><th>Backtest</th><th>Trades</th><th>Before costs</th><th>Costs</th><th>After costs</th><th>Made money</th></tr></thead>
            <tbody>
              {rows.map((id) => {
                const r = by.get(id)!.row!;
                return (
                  <tr key={id} data-testid="turn-row">
                    <th scope="row">
                      <Link to={`/r/${id}`} title={nameOf(by.get(id)!)} data-testid="card-open">{called(id)}</Link>
                      {twice(id) && r.costs_words && <small data-testid="turn-row-costs"> {r.costs_words}</small>}
                      <InShort id={id} of={of} />
                    </th>
                    <td>{int(r.trades)}</td><td>{moneySigned(r.before_costs, true)}</td><td>{moneyTrade(r.costs)}</td>
                    <td className={tone(r.after_costs)}>{moneySigned(r.after_costs, true)}</td><td>{pct(r.made_money_percent)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {rows.length < ids.length && <ul className="cv-list">{ids.filter((id) => !rows.includes(id)).map((id) => <Row key={id} id={id} of={of} earlier={earlier} among={ids} />)}</ul>}
    </>
  );
}

/** The way to the comparison. The engine says which backtests belong side by side (different rules at one cost setting); without such
    a set the backtests themselves are taken, twelve at most. */
function CompareLine({ ids }: { ids: string[] }) {
  const offered = useOffer(ids), offer = offered.data?.offer ?? null;
  const views = useQueries({ queries: (!offered.isPending && !offer ? ids : []).map(viewOf) });
  if (offer) {
    return <p className="cv-cmp" data-testid="turn-compare" data-chosen="offer"><Link className="lnk" to={`/compare?ids=${offer.ids.join(",")}`}>Compare {offer.what}</Link>{offer.note && <span> {offer.note}</span>}</p>;
  }
  const bt = views.map((q) => q.data).filter((v) => v?.kind === "backtest" && v.status === "confirmed").map((v) => v!.id);
  if (bt.length < 2) return null;
  return (
    <p className="cv-cmp" data-testid="turn-compare" data-chosen="all">
      <Link className="lnk" to={`/compare?ids=${bt.slice(0, 12).join(",")}`}>{bt.length === 2 ? "Compare the two" : `Compare these ${plural(bt.length, "backtest")}`}</Link>
      {bt.length > 12 && <span> The first twelve: more do not fit side by side.</span>}
    </p>
  );
}

export function Results({ turn, earlier, running }: { turn: Pick<Turn, "results" | "changes" | "labels">; earlier: string[]; running: boolean }) {
  const { results: ids, changes: of, labels } = turn;
  const many = !running && ids.length > LISTED;
  const order = useOrder(ids, !running && ids.length > 1 && !of);
  if (!ids.length) return null;
  const before = (id: string) => [...earlier, ...order.slice(0, order.indexOf(id))];
  return (
    <section className="cv-results" data-testid="turn-results" aria-label="What was calculated">
      {many ? <Table ids={order} of={of} labels={labels} earlier={earlier} /> : <ul className="cv-list">{order.map((id) => <Row key={id} id={id} of={running ? [] : of} earlier={before(id)} among={order} />)}</ul>}
      {!running && ids.length > 1 && <CompareLine ids={order} />}
    </section>
  );
}

/* What came out differently between two saved results of one plan: a sentence, and behind one press the days or trades it speaks of,
   the largest differences first. Each leads to the day or trade itself, in the later result or, when it is gone there, in the earlier one. */
import { useState } from "react";
import { Link } from "react-router-dom";
import { date, money, moneySigned } from "@/pages/v12/format";
import { Said } from "../Said";
import { useDrift, type Drift, type DriftRow } from "./api";
import "./difference.css";

const FIRST = 12;

/** `words`: the sentence when the page already has it, with whether days or trades are `listed`; the rows are then asked for only when they are opened. */
export function Difference({ now, than, words = null, listed = false }: { now: string; than: string; words?: string | null; listed?: boolean }) {
  const [open, setOpen] = useState(false);
  const q = useDrift(now, than, words == null || open);
  const said = words ?? q.data?.words ?? null;
  if (said == null) return q.isError ? null : <span className="q">Comparing the two…</span>;
  const some = q.data ? q.data.rows.length > 0 : listed;
  return (
    <span className="diff" data-testid="difference">
      <span data-testid="difference-words"><Said text={said} /></span>{" "}
      {some && (
        <button className="lnk" aria-expanded={open} onClick={() => setOpen(!open)} data-testid="difference-open">{open ? "Hide them" : "Show them"}</button>
      )}
      {open && (q.data ? <Rows d={q.data} now={now} than={than} /> : <span className="q">{q.isError ? "They could not be read." : "Reading them…"}</span>)}
    </span>
  );
}

/** Where a row leads: the trade by its number, the day by its date. */
const place = (r: DriftRow, now: string, than: string): string => {
  const [id, n] = r.now !== null ? [now, r.now_n] : [than, r.then_n];
  return `/r/${id}?${n != null ? `trade=${n}` : `day=${r.date}`}`;
};

function total(d: Drift): string | null {
  const m = d.money;
  if (!m || m.now === m.then) return null;
  const whole = `The total went from ${money(m.then)} to ${money(m.now)}`;
  if (!m.explained) return `${whole}. The trades listed do not account for all of it.`;
  const parts = [m.gone && `without the trades that are gone ${moneySigned(m.gone, true)}`, m.new && `the new ones ${moneySigned(m.new, true)}`, m.changed && `those that came out differently ${moneySigned(m.changed, true)}`].filter(Boolean);
  return `${whole}: ${parts.join(", ")}.`;
}

function Rows({ d, now, than }: { d: Drift; now: string; than: string }) {
  const [all, setAll] = useState(false);
  const trades = d.unit === "trade", rows = all ? d.rows : d.rows.slice(0, FIRST), sum = total(d);
  const more = (d.gone ?? 0) + (d.new ?? 0) + (d.changed ?? 0) + (d.moved ?? 0) - d.rows.length;
  return (
    <span className="diff-more">
      {sum && <span className="diff-sum" data-testid="difference-money">{sum}</span>}
      <table data-testid="difference-rows">
        <thead><tr><th scope="col">Day</th><th scope="col">Earlier</th><th scope="col">Now</th>{trades && <th scope="col" className="r">Difference</th>}</tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              <td><Link className="lnk" to={place(r, now, than)}>{date(r.date)}</Link>{r.what ? `, ${r.what}` : ""}</td>
              <td>{r.was ?? <span className="q">not there</span>}</td><td>{r.now ?? <span className="q">not there</span>}</td>
              {trades && <td className="r">{r.by == null ? "" : moneySigned(r.by, true)}</td>}
            </tr>
          ))}
        </tbody>
      </table>
      {d.rows.length > FIRST && <button className="lnk quiet" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${d.rows.length}`}</button>}
      {all && more > 0 && <span className="q">{more} more are not listed.</span>}
    </span>
  );
}

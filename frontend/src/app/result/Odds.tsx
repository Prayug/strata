/* Shares that are close together, told apart: a dot for what happened and a line for its 95% range, all on one scale that
   covers what is drawn and no more. What was asked is amber, what it is compared with is grey. The figures stand beside the
   dots as text, so nothing has to be read off the picture. */
import type { CSSProperties } from "react";
import { int, pct } from "@/pages/v12/format";

export interface Odd { key: string; label: string; k: number; n: number; percent: number; range?: [number, number] | null; role: "asked" | "base" | "other"; full?: string }

const STEPS = [1, 2, 5, 10, 20, 25];
/** A scale with round ends around these values: never narrower than ten points, never past 0 or 100, with 50% on it when near. */
export function scaleFor(values: number[], most = 5): { from: number; to: number; ticks: number[] } {
  let lo = Math.min(...values), hi = Math.max(...values);
  if (lo - 8 < 50 && hi + 8 > 50) { lo = Math.min(lo, 50); hi = Math.max(hi, 50); }
  if (hi - lo < 10) { const mid = (hi + lo) / 2; lo = mid - 5; hi = mid + 5; }
  const step = STEPS.find((s) => (hi - lo) / s <= most - 1) ?? 25;
  const from = Math.max(0, Math.floor(lo / step) * step), to = Math.min(100, Math.ceil(hi / step) * step);
  const ticks: number[] = [];
  for (let t = from; t <= to + 1e-9; t += step) ticks.push(t);
  return { from, to, ticks };
}

export function Odds({ rows, note, testid, against }: {
  rows: Odd[]; note?: string; testid?: string;
  /** a share worked out rather than counted (a coin, a price without drift): a dashed line through every row */
  against?: { label: string; percent: number };
}) {
  if (!rows.length) return null;
  const { from, to, ticks } = scaleFor([...rows.flatMap((r) => [r.percent, ...(r.range ?? [])]), ...(against ? [against.percent] : [])]);
  const at = (x: number) => ((Math.min(to, Math.max(from, x)) - from) / (to - from)) * 100;
  return (
    <div className="odds" data-testid={testid ?? "odds"} role="table" aria-label="How often, with the 95% range">
      {rows.map((r) => (
        <div className="odds-row" role="row" key={r.key} data-role={r.role} data-testid="odds-row"
          title={`${r.full ?? r.label}\n${int(r.k)} of ${int(r.n)}, ${pct(r.percent)}${r.range ? `. 95% range ${pct(r.range[0])} to ${pct(r.range[1])}` : ""}`}>
          <span className="lab" role="rowheader">{r.label}</span>
          <span className="plot" role="presentation" style={{ "--n": ticks.length - 1 } as CSSProperties}>
            {ticks.map((t) => <i key={t} className={t === 50 ? "grid half" : "grid"} style={{ left: `${at(t)}%` }} />)}
            {against && <i className="against" style={{ left: `${at(against.percent)}%` }} />}
            {r.range && <i className="range" style={{ left: `${at(r.range[0])}%`, width: `${at(r.range[1]) - at(r.range[0])}%` }} />}
            <i className="dot" style={{ left: `${at(r.percent)}%` }} />
          </span>
          <b role="cell">{pct(r.percent)}</b>
          <small role="cell">{int(r.k)} of {int(r.n)}</small>
        </div>
      ))}
      <div className="odds-row axis" aria-hidden>
        <span className="lab" />
        <span className="plot">{ticks.map((t) => <i key={t} className="tick" style={{ left: `${at(t)}%` }}>{t}%</i>)}</span>
        <b /><small />
      </div>
      {against && <p className="cap odds-ag"><i aria-hidden />{against.label[0].toUpperCase() + against.label.slice(1)}: {pct(against.percent)}</p>}
      {note && <p className="cap">{note}</p>}
    </div>
  );
}

export interface YearOdd { year: number; asked: { k: number; n: number }; base?: { k: number; n: number } | null }

/** One column a year: the dot of what was asked, the dot of the benchmark, and the gap between them. */
export function YearOdds({ rows, asked, base, all }: { rows: YearOdd[]; asked: string; base?: string | null; all?: number | null }) {
  const of = (x: { k: number; n: number }) => (100 * x.k) / x.n;
  const ys = rows.filter((r) => r.asked.n > 0);
  if (!ys.length) return null;
  const { from, to, ticks } = scaleFor(ys.flatMap((r) => [of(r.asked), ...(r.base?.n ? [of(r.base)] : []), ...(all ? [all] : [])]), 5);
  const y = (x: number) => 100 - ((x - from) / (to - from)) * 100;
  const step = [1, 2, 5, 10].find((s) => ys.length / s <= 13) ?? 20;   // the years named under the chart: all of them, or every second, fifth, tenth
  return (
    <div className="yrs" data-testid="year-odds">
      <div className="yrs-plot">
        {ticks.map((t) => <i key={t} className={t === 50 ? "grid half" : "grid"} style={{ top: `${y(t)}%` }}><u>{t}%</u></i>)}
        {all ? <i className="all" style={{ top: `${y(all)}%` }} /> : null}
        <div className="yrs-cols">
          {ys.map((r) => {
            const a = of(r.asked), b = r.base?.n ? of(r.base) : null;
            const say = `${r.year}. ${asked}: ${int(r.asked.k)} of ${int(r.asked.n)}, ${pct(a)}${b !== null ? `. ${base}: ${int(r.base!.k)} of ${int(r.base!.n)}, ${pct(b)}` : ""}`;
            return (
              <span key={r.year} title={say}>
                {b !== null && <i className="gap" style={{ top: `${Math.min(y(a), y(b))}%`, height: `${Math.abs(y(a) - y(b))}%` }} />}
                {b !== null && <i className="dot base" style={{ top: `${y(b)}%` }} />}
                <i className="dot asked" style={{ top: `${y(a)}%` }} />
              </span>
            );
          })}
        </div>
      </div>
      <div className="yrs-x" aria-hidden>{ys.map((r) => <span key={r.year}>{r.year % step === 0 && <>{ys.length > 8 ? `’${String(r.year).slice(2)}` : r.year}{r.asked.n < 30 && <em>{r.asked.n} days</em>}</>}</span>)}</div>
      <div className="sr-only"><table>
        <caption>Year by year</caption>
        <tbody>{ys.map((r) => <tr key={r.year}><th>{r.year}</th><td>{asked} {pct(of(r.asked))}</td>{r.base?.n ? <td>{base} {pct(of(r.base))}</td> : null}</tr>)}</tbody>
      </table></div>
    </div>
  );
}

/** The two colours, named once above the charts that use them. */
export function Key({ items }: { items: { label: string; role: "asked" | "base" | "other" }[] }) {
  return <p className="key">{items.map((i) => <span key={i.label} data-role={i.role}><i aria-hidden />{i.label}</span>)}</p>;
}

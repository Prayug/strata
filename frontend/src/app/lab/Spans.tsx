/* Results with their ranges on one line through zero: what an idea made per trade on each stretch of history. The figures stand
   beside the dots as text. */
import type { CSSProperties } from "react";

export interface Span { key: string; label: string; mean: number; range: [number, number] | null; note: string; asked?: boolean }

/** A scale with round ends that holds every value and zero. */
export function niceScale(values: number[], most = 5): { from: number; to: number; ticks: number[] } {
  const lo = Math.min(0, ...values), hi = Math.max(0, ...values), wide = hi - lo || 1;
  const base = 10 ** Math.floor(Math.log10(wide / most)), step = base * ([1, 2, 5, 10].find((k) => wide / (base * k) <= most - 1) ?? 10);
  const from = Math.floor(lo / step + 1e-9) * step, to = Math.ceil(hi / step - 1e-9) * step;
  return { from, to, ticks: Array.from({ length: Math.round((to - from) / step) + 1 }, (_, i) => Number((from + i * step).toFixed(6))) };
}

export function Spans({ rows, say, testid }: { rows: Span[]; say: (x: number) => string; testid: string }) {
  if (!rows.length) return null;
  const { from, to, ticks } = niceScale(rows.flatMap((r) => [r.mean, ...(r.range ?? [])]));
  const at = (x: number) => ((x - from) / (to - from || 1)) * 100;
  return (
    <div className="odds spans" data-testid={testid} role="table" aria-label="Made per trade, with the 95% range">
      {rows.map((r) => (
        <div className="odds-row" role="row" key={r.key} data-role={r.asked ? "asked" : "base"} title={`${r.label}: ${say(r.mean)} per trade, ${r.note}${r.range ? `. 95% range ${say(r.range[0])} to ${say(r.range[1])}` : ""}`}>
          <span className="lab" role="rowheader">{r.label}</span>
          <span className="plot" role="presentation" style={{ "--n": ticks.length - 1 } as CSSProperties}>
            {ticks.map((t) => <i key={t} className={t === 0 ? "grid half" : "grid"} style={{ left: `${at(t)}%` }} />)}
            {r.range && <i className="range" style={{ left: `${at(r.range[0])}%`, width: `${at(r.range[1]) - at(r.range[0])}%` }} />}
            <i className="dot" style={{ left: `${at(r.mean)}%` }} />
          </span>
          <b role="cell">{say(r.mean)}</b><small role="cell">{r.note}</small>
        </div>
      ))}
      <div className="odds-row axis" aria-hidden><span className="lab" /><span className="plot">{ticks.map((t) => <i key={t} className="tick" style={{ left: `${at(t)}%` }}>{t > 0 ? `+${t}` : t < 0 ? `−${-t}` : 0}</i>)}</span><b /><small /></div>
    </div>
  );
}

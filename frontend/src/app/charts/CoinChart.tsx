/* Where coin flips on the same trades end, and where the reader's own trades stand among them. */
import { useState } from "react";
import { int, moneyWhole as money } from "@/pages/v12/format";
import "./coin.css";

const W = 460, H = 200, L = 8, R = 8, TOP = 54, BASE = H - 26, ROWS = [12, 27, 42];
/** from, to, how many ended there */
export type Bin = [number, number, number];
/** a name and where it ended; the first of a list is the reader's own */
export type Mark = [string, number];

/** Results in bins of a round width, the last value inside the last bin. */
export function binned(values: number[], most = 24): Bin[] {
  if (!values.length) return [];
  const lo = Math.min(...values), hi = Math.max(...values), raw = (hi - lo) / most;
  if (!(raw > 0)) return [[lo, hi, values.length]];
  const ten = 10 ** Math.floor(Math.log10(raw)), step = ([1, 2, 2.5, 5, 10].find((m) => m * ten >= raw - 1e-9) ?? 10) * ten, first = Math.floor(lo / step);
  const out: Bin[] = Array.from({ length: Math.floor(hi / step) - first + 1 }, (_, i) => [(first + i) * step, (first + i + 1) * step, 0]);
  for (const v of values) out[Math.floor(v / step) - first][2] += 1;
  return out;
}

/** The markers' names over the bars: markers of one value share a name ("Long and short"), and a name goes to the first line on which it
    covers no other one. */
export function markers(marks: Mark[], x: (v: number) => number, text: (v: number) => string) {
  const at = new Map<number, string[]>(), mine = marks[0][0];
  for (const [name, v] of marks) at.set(v, [...(at.get(v) ?? []), name]);
  const taken: [number, number][][] = ROWS.map(() => []);
  const order = [...at].sort((a, b) => Number(b[1].includes(mine)) - Number(a[1].includes(mine)) || a[0] - b[0]);
  return order.map(([v, who]) => {
    const name = who.length > 1 ? who.slice(0, -1).join(", ") + " and " + who[who.length - 1] : who[0];
    const label = name[0].toUpperCase() + name.slice(1) + " " + text(v), own = who.includes(mine);
    const half = (label.length * (own ? 6.7 : 6.3) + 12) / 2, mid = Math.min(W - R - half, Math.max(L + half, x(v)));
    const row = Math.max(0, taken.findIndex((r) => r.every(([a, b]) => mid + half <= a || mid - half >= b)));
    taken[row].push([mid - half, mid + half]);
    return { v, own, label, mid, y: ROWS[row] };
  });
}

/** `title`: what the bars are; `what`: what one of them counts, in the plural ("coin-flip sets"). */
export function CoinChart({ bins, of, marks, title, what }: { bins: Bin[]; of: number; marks: Mark[]; title: string; what: string }) {
  const [on, setOn] = useState<number | null>(null);
  const ends = marks.map((m) => m[1]);
  // every coin flip ends at one result: there is nothing to draw, and the sentence beside it says so
  if (!bins.length || (bins.length === 1 && new Set(ends).size === 1)) return null;
  const last = bins[bins.length - 1][1], lo = Math.min(bins[0][0], ...ends), hi = Math.max(last, ...ends), pad = (hi - lo || 1) * 0.03;
  const x = (v: number) => L + ((v - (lo - pad)) / (hi - lo + 2 * pad)) * (W - L - R), most = Math.max(...bins.map((b) => b[2]));
  const y = (n: number) => BASE - (n / most) * (BASE - TOP);
  const edge = [bins[0][0], last], ticks = x(0) - x(edge[0]) > 60 && x(last) - x(0) > 60 ? [edge[0], 0, last] : edge;
  const b = on === null ? null : bins[on], peak = bins.reduce((a, c) => (c[2] > a[2] ? c : a));
  return (
    <figure className="coin" data-testid="coin-chart">
      <figcaption>{b ? <>{int(b[2])} of {int(of)} {what} ended between {money(b[0])} and {money(b[1])}</> : title}</figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" onMouseLeave={() => setOn(null)}
        aria-label={`Of ${int(of)} ${what}, most end between ${money(peak[0])} and ${money(peak[1])}. ${marks.map(([n, v]) => `${n} ended at ${money(v, true)}`).join(", ")}.`}>
        <line x1={L} x2={W - R} y1={BASE + 0.5} y2={BASE + 0.5} className="base" />
        {bins.map((c, i) => <rect key={c[0]} x={x(c[0]) + 1} width={Math.max(1, x(c[1]) - x(c[0]) - 2)} y={y(c[2])} height={BASE - y(c[2])} className={i === on ? "on" : undefined} />)}
        {bins.map((c, i) => <rect key={`h${c[0]}`} x={x(c[0])} width={x(c[1]) - x(c[0])} y={TOP - 6} height={BASE - TOP + 6} className="hit" onMouseEnter={() => setOn(i)} />)}
        {markers(marks, x, (v) => money(v, true)).map((m) => (
          <g key={m.v} className={m.own ? "own" : "other"}>
            <line x1={x(m.v)} x2={x(m.v)} y1={m.y + 5} y2={BASE} />
            <text x={m.mid} y={m.y} textAnchor="middle">{m.label}</text>
          </g>
        ))}
        {ticks.map((v, i) => <text key={v} className="tick" x={x(v)} y={H - 8} textAnchor={i === 0 ? "start" : i === ticks.length - 1 ? "end" : "middle"}>{money(v)}</text>)}
      </svg>
      <details className="more"><summary>The same as a table</summary><table className="sums"><tbody>{bins.map((c) => <tr key={c[0]}><th scope="row">{money(c[0])} to {money(c[1])}</th><td className="r">{int(c[2])}</td></tr>)}</tbody></table></details>
    </figure>
  );
}

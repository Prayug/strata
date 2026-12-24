/* 10,000 coin-flip sets on the days that were traded, and where the reader's own set stands among them. */
import { useState } from "react";
import { int, money, moneySigned } from "@/pages/v12/format";

const W = 460, H = 200, L = 8, R = 8, TOP = 54, BASE = H - 26, ROWS = [12, 27, 42];

/** The markers' names over the bars: markers of one value share a name ("Long and short"), and a name goes to the first line on which it
    covers no other one. */
export function markers(yours: number, long: number, short: number, x: (v: number) => number, text: (v: number) => string) {
  const at = new Map<number, string[]>();
  for (const [name, v] of [["You", yours], ["long", long], ["short", short]] as [string, number][]) at.set(v, [...(at.get(v) ?? []), name]);
  const taken: [number, number][][] = ROWS.map(() => []);
  const order = [...at].sort((a, b) => Number(b[1].includes("You")) - Number(a[1].includes("You")) || a[0] - b[0]);
  return order.map(([v, who]) => {
    const name = who.length > 1 ? who.slice(0, -1).join(", ") + " and " + who[who.length - 1] : who[0];
    const label = name[0].toUpperCase() + name.slice(1) + " " + text(v), own = who.includes("You");
    const half = (label.length * (own ? 6.7 : 6.3) + 12) / 2, mid = Math.min(W - R - half, Math.max(L + half, x(v)));
    const row = Math.max(0, taken.findIndex((r) => r.every(([a, b]) => mid + half <= a || mid - half >= b)));
    taken[row].push([mid - half, mid + half]);
    return { v, own, label, mid, y: ROWS[row] };
  });
}

export function CoinChart({ bins, sets, yours, long, short }: { bins: [number, number, number][]; sets: number; yours: number; long: number; short: number }) {
  const [on, setOn] = useState<number | null>(null);
  // every coin flip ends at one result: there is nothing to draw, and the sentence beside it says so
  if (!bins.length || (bins.length === 1 && yours === long && long === short)) return null;
  const last = bins[bins.length - 1][1], lo = Math.min(bins[0][0], yours, long, short), hi = Math.max(last, yours, long, short), pad = (hi - lo || 1) * 0.03;
  const x = (v: number) => L + ((v - (lo - pad)) / (hi - lo + 2 * pad)) * (W - L - R), most = Math.max(...bins.map((b) => b[2]));
  const y = (n: number) => BASE - (n / most) * (BASE - TOP);
  const ends = [bins[0][0], last], ticks = x(0) - x(ends[0]) > 60 && x(last) - x(0) > 60 ? [ends[0], 0, last] : ends;
  const b = on === null ? null : bins[on], peak = bins.reduce((a, c) => (c[2] > a[2] ? c : a));
  return (
    <figure className="prac-coin" data-testid="coin-chart">
      <figcaption>{b ? <>{int(b[2])} of {int(sets)} coin-flip sets ended between {money(b[0])} and {money(b[1])}</> : `Where ${int(sets)} sets of coin flips on the same days end`}</figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" onMouseLeave={() => setOn(null)}
        aria-label={`Of ${int(sets)} coin-flip sets, most end between ${money(peak[0])} and ${money(peak[1])}. You ended at ${moneySigned(yours)}, always long at ${moneySigned(long)}, always short at ${moneySigned(short)}.`}>
        <line x1={L} x2={W - R} y1={BASE + 0.5} y2={BASE + 0.5} className="base" />
        {bins.map((c, i) => <rect key={c[0]} x={x(c[0]) + 1} width={Math.max(1, x(c[1]) - x(c[0]) - 2)} y={y(c[2])} height={BASE - y(c[2])} className={i === on ? "on" : undefined} />)}
        {bins.map((c, i) => <rect key={`h${c[0]}`} x={x(c[0])} width={x(c[1]) - x(c[0])} y={TOP - 6} height={BASE - TOP + 6} className="hit" onMouseEnter={() => setOn(i)} />)}
        {markers(yours, long, short, x, moneySigned).map((m) => (
          <g key={m.v} className={m.own ? "own" : "other"}>
            <line x1={x(m.v)} x2={x(m.v)} y1={m.y + 5} y2={BASE} />
            <text x={m.mid} y={m.y} textAnchor="middle">{m.label}</text>
          </g>
        ))}
        {ticks.map((v, i) => <text key={v} className="tick" x={x(v)} y={H - 8} textAnchor={i === 0 ? "start" : i === ticks.length - 1 ? "end" : "middle"}>{money(v)}</text>)}
      </svg>
      <details className="more"><summary>The same as a table</summary><table className="prac-sums"><tbody>{bins.map((c) => <tr key={c[0]}><th scope="row">{money(c[0])} to {money(c[1])}</th><td className="r">{int(c[2])}</td></tr>)}</tbody></table></details>
    </figure>
  );
}

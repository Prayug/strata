/* 10,000 coin-flip sets on the days that were traded, and where the reader's own set stands among them. */
import { useState } from "react";
import { int, money, moneySigned } from "@/pages/v12/format";

const W = 460, H = 190, L = 8, R = 8, TOP = 44, BASE = H - 26;

export function CoinChart({ bins, sets, yours, long, short }: { bins: [number, number, number][]; sets: number; yours: number; long: number; short: number }) {
  const [on, setOn] = useState<number | null>(null);
  if (!bins.length) return null;
  const lo = Math.min(bins[0][0], yours, long, short), hi = Math.max(bins[bins.length - 1][1], yours, long, short), pad = (hi - lo || 1) * 0.03;
  const x = (v: number) => L + ((v - (lo - pad)) / (hi - lo + 2 * pad)) * (W - L - R), most = Math.max(...bins.map((b) => b[2]));
  const y = (n: number) => BASE - (n / most) * (BASE - TOP);
  // the three markers' names on two lines, so that close ones do not cover each other
  const names = [{ v: yours, t: "You", own: true }, { v: long, t: "Long" }, { v: short, t: "Short" }].sort((a, b) => a.v - b.v);
  const ticks = [bins[0][0], 0, bins[bins.length - 1][1]].filter((v, i, a) => v >= lo - pad && v <= hi + pad && a.indexOf(v) === i && (i !== 1 || (x(0) - x(a[0]) > 60 && x(a[2]) - x(0) > 60)));
  const b = on === null ? null : bins[on];
  return (
    <figure className="prac-coin" data-testid="coin-chart">
      <figcaption>{b ? <>{int(b[2])} of {int(sets)} coin-flip sets ended between {money(b[0])} and {money(b[1])}</> : `Where ${int(sets)} sets of coin flips on the same days end`}</figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Of ${int(sets)} coin-flip sets, most end near ${money(bins.reduce((a, c) => (c[2] > a[2] ? c : a))[0])}. You ended at ${moneySigned(yours)}, always long at ${moneySigned(long)}, always short at ${moneySigned(short)}.`} onMouseLeave={() => setOn(null)}>
        <line x1={L} x2={W - R} y1={BASE + 0.5} y2={BASE + 0.5} className="base" />
        {bins.map((c, i) => <rect key={c[0]} x={x(c[0]) + 1} width={Math.max(1, x(c[1]) - x(c[0]) - 2)} y={y(c[2])} height={BASE - y(c[2])} className={i === on ? "on" : undefined} />)}
        {bins.map((c, i) => <rect key={`h${c[0]}`} x={x(c[0])} width={x(c[1]) - x(c[0])} y={TOP - 6} height={BASE - TOP + 6} fill="transparent" onMouseEnter={() => setOn(i)} />)}
        {names.map((m, i) => (
          <g key={m.t} className={m.own ? "own" : "other"}>
            <line x1={x(m.v)} x2={x(m.v)} y1={i % 2 ? 30 : 16} y2={BASE} />
            <text x={Math.min(W - R, Math.max(L, x(m.v)))} y={i % 2 ? 26 : 12} textAnchor={x(m.v) > W - 60 ? "end" : x(m.v) < 60 ? "start" : "middle"}>{m.t} {moneySigned(m.v)}</text>
          </g>
        ))}
        {ticks.map((v) => <text key={v} className="tick" x={x(v)} y={H - 8} textAnchor={v === ticks[0] && x(v) < 40 ? "start" : v === ticks[ticks.length - 1] && x(v) > W - 40 ? "end" : "middle"}>{money(v)}</text>)}
      </svg>
      <details className="more"><summary>The same as a table</summary><table className="prac-sums"><tbody>{bins.map((c) => <tr key={c[0]}><th scope="row">{money(c[0])} to {money(c[1])}</th><td className="r">{int(c[2])}</td></tr>)}</tbody></table></details>
    </figure>
  );
}

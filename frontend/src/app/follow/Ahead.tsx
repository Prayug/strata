/* One line: how far ahead of what it has to beat an idea was after each day. It is judged where the line reaches the right edge. */
import { useState } from "react";
import { date, int, moneyWhole } from "@/pages/v12/format";
import { ahead, type Day, type Judge } from "./api";

const W = 720, H = 190, L = 58, R = 14, TOP = 14, BASE = H - 26;
const signed = (x: number, of: Judge["of"]) => (of === "trades" ? moneyWhole(x, true) : `${x > 0.049 ? "+" : x < -0.049 ? "−" : ""}${Math.abs(x).toFixed(Number.isInteger(x) ? 0 : 1)}`);

export function Ahead({ days, judge, against }: { days: Day[]; judge: Judge; against: string | null }) {
  const [on, setOn] = useState<number | null>(null);
  const ds = days.filter((d) => d.judged), ys = ahead(ds, judge), one = judge.of === "trades" ? "trade" : "day";
  if (!ds.length) return null;
  const room = judge.of === "trades" ? Math.max(50, ...ds.map((d) => Math.abs(d.pnl ?? 0))) : 2;
  const lo = Math.min(-room, ...ys), hi = Math.max(room, ...ys);
  const x = (i: number) => L + (i / judge.after) * (W - L - R), y = (v: number) => BASE - ((v - lo) / (hi - lo)) * (BASE - TOP);
  const at = on === null ? ds.length - 1 : on, d = ds[at], v = ys[at];
  const title = judge.of === "trades" ? "What the trades had made, beyond what they have to beat" : against && judge.than === "other" ? `Days ahead of “${against}”` : `Days ahead of being right ${judge.above}% of the time`;
  const said = judge.of === "trades" ? `${moneyWhole(d.pnl, true)}, so ${signed(v, "trades")} in all` : `${d.right ? "right" : "wrong"}${judge.than === "other" && d.against != null ? `, “${against}” ${d.against ? "right" : "wrong"}` : ""}, so ${signed(v, "days")}`;
  return (
    <figure className="ahead" data-testid="follow-chart">
      <figcaption>{on === null ? title : `${one === "day" ? "Day" : "Trade"} ${int(at + 1)}, ${date(d.date)}: ${said}`}</figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${title}: ${signed(ys[ys.length - 1], judge.of)} after ${int(ds.length)} of ${int(judge.after)}.`} onMouseLeave={() => setOn(null)}
        onMouseMove={(e) => { const b = e.currentTarget.getBoundingClientRect(), i = Math.round(((((e.clientX - b.left) / b.width) * W - L) / (W - L - R)) * judge.after) - 1; setOn(Math.max(0, Math.min(ds.length - 1, i))); }}>
        {[lo, hi].map((t) => <text key={t} className="tick" x={L - 8} y={y(t) + 4} textAnchor="end">{signed(t, judge.of)}</text>)}
        <line className="zero" x1={L} x2={W - R} y1={y(0)} y2={y(0)} />
        <text className="tick" x={L - 8} y={y(0) + 4} textAnchor="end">0</text>
        <line className="end" x1={x(judge.after)} x2={x(judge.after)} y1={TOP} y2={BASE} />
        <path d={`M${x(0)},${y(0)}${ys.map((a, i) => `L${x(i + 1).toFixed(1)},${y(a).toFixed(1)}`).join("")}`} />
        {on !== null && <line className="cross" x1={x(at + 1)} x2={x(at + 1)} y1={TOP} y2={BASE} />}
        <circle cx={x(at + 1)} cy={y(v)} r="4" />
        <text className="tick" x={L} y={H - 8}>start</text>
        <text className="tick" x={W - R} y={H - 8} textAnchor="end">judged after {int(judge.after)} {judge.of}</text>
      </svg>
    </figure>
  );
}

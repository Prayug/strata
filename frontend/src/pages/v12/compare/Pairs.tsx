/* "Is one really better than another?": every pair of the strategies switched on, from the stored paired comparison
   (CompareView.pairs). Up to six pairs as a list (each with its verdict sentence), more as a matrix (row minus column;
   a click on a cell shows that pair's verdict under the matrix). For each pair: the average difference a session with
   its 95% range drawn as a thin line around zero (all on one scale), and on how many sessions each did better. */
import { useEffect, useRef, useState, type ReactNode } from "react";
import type { Pair } from "../api";
import { int, moneySigned, moneyTrade } from "../format";
import { T } from "../theme";
import { orient, type Oriented } from "./util";

/** One compared strategy: its colour is its place among the switched-on ones (null when off or past the last colour); `what` is its plan in a few words. */
export interface Strat { id: string; name: string; color: string | null; what?: string }

/** The thin range: a hairline at zero, the 95% range as a line, the average as a dot. `scale` is the largest absolute value drawn. */
export function RangeAroundZero({ o, scale, width = 220 }: { o: Oriented; scale: number; width?: number }) {
  const h = 16, mid = width / 2, half = width / 2 - 5;
  const x = (v: number) => mid + (Math.max(-scale, Math.min(scale, v)) / (scale || 1)) * half;
  const label = o.mean === null ? "No average difference" :
    `Average ${moneySigned(o.mean, true)} a session${o.lo !== null && o.hi !== null ? `, 95% range ${moneyTrade(o.lo)} to ${moneyTrade(o.hi)}` : ""}`;
  return (
    <svg width={width} height={h} role="img" aria-label={label} style={{ display: "block", maxWidth: "100%" }}>
      <line x1={mid} x2={mid} y1={1} y2={h - 1} stroke={T.rule2} strokeWidth={1} />
      {o.lo !== null && o.hi !== null && <line x1={x(o.lo)} x2={x(o.hi)} y1={h / 2} y2={h / 2} stroke={T.neutral} strokeWidth={2} strokeLinecap="round" />}
      {o.mean !== null && <circle cx={x(o.mean)} cy={h / 2} r={3.5} fill={T.paper} stroke={T.surface} strokeWidth={1} />}
    </svg>
  );
}

function Key({ s }: { s: Strat }) {
  return s.color ? <span className="v12-key sq" style={{ background: s.color }} /> : <span className="v12-key sq cmp-nokey" />;
}

export function Name({ s }: { s: Strat }) {
  return <span className="cmp-name" title={s.name}><Key s={s} /><span className="t">{s.name}</span></span>;
}

const better = (o: Oriented, x: Strat, y: Strat) =>
  `${x.name} did better on ${int(o.xBetter)} of them, ${y.name} on ${int(o.yBetter)}${o.ties ? `, the same on ${int(o.ties)}` : ""}.`;

export function Pairs({ pairs, strats, picked, onPick }: {
  pairs: Pair[]; strats: Strat[]; picked: [string, string] | null; onPick: (x: string, y: string, go: boolean) => void;
}) {
  const by = new Map(strats.map((s) => [s.id, s]));
  const list: Oriented[] = [];
  for (let i = 0; i < strats.length; i++) for (let j = i + 1; j < strats.length; j++) {
    const o = orient(pairs, strats[i].id, strats[j].id);
    if (o) list.push(o);
  }
  if (!list.length) return <p className="v12-empty">Switch on at least two strategies to compare them in pairs.</p>;
  const scale = Math.max(1e-9, ...list.flatMap((o) => [o.lo, o.hi, o.mean].filter((v): v is number => v !== null).map(Math.abs)));

  if (list.length <= 6) {
    return (
      <div className="cmp-pairs" data-testid="pair-list">
        {list.map((o) => {
          const x = by.get(o.x)!, y = by.get(o.y)!;
          return (
            <div className="cmp-pair" key={`${o.x}-${o.y}`} data-testid="pair">
              <div className="who"><Name s={x} /><span className="mute"> against </span><Name s={y} /></div>
              {/* the figures are in the sentence below; the line shows the average and its range against zero */}
              <div className="fig"><RangeAroundZero o={o} scale={scale} /></div>
              <p className="say">{o.verdict}{o.n && (o.xBetter || o.yBetter) ? <> {better(o, x, y)}</> : null}</p>
              <button className="v12-quiet" onClick={() => onPick(o.x, o.y, true)}>Show the sessions that made the difference</button>
            </div>
          );
        })}
      </div>
    );
  }

  const rows = strats.slice(0, -1), cols = strats.slice(1);
  const sel = picked ? orient(pairs, picked[0], picked[1]) : null;
  const selShown = sel && list.some((o) => (o.x === sel.x && o.y === sel.y) || (o.x === sel.y && o.y === sel.x));
  return (
    <div data-testid="pair-matrix">
      <p className="v12-chart-note" style={{ marginTop: 0, marginBottom: 12 }}>
        Each cell is the row strategy minus the column strategy: the average difference a session, its 95% range as a line
        around zero (the upright hairline), and the sessions on which the row did better and the column did better. Choose a
        cell to read that pair's result in words.
      </p>
      <ScrollBox columns={cols.length}>
        <table className="cmp-matrix">
          <thead>
            <tr><th />{cols.map((c) => <th key={c.id}><Name s={c} /></th>)}</tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={r.id}>
                <th scope="row"><Name s={r} /></th>
                {cols.map((c, j) => {
                  if (j < i) return <td key={c.id} />;
                  const o = orient(pairs, r.id, c.id);
                  if (!o) return <td key={c.id} className="mute">—</td>;
                  const on = !!sel && sel.x === o.x && sel.y === o.y;
                  return (
                    <td key={c.id}>
                      <button className={`cmp-cell${on ? " on" : ""}`} aria-pressed={on} onClick={() => onPick(o.x, o.y, false)}
                        title={o.verdict} data-testid="pair-cell">
                        <span className="tab">{o.mean === null ? "—" : moneySigned(o.mean, true)}</span>
                        <RangeAroundZero o={o} scale={scale} width={120} />
                        <span className="tab mute">{int(o.xBetter)} to {int(o.yBetter)}</span>
                      </button>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollBox>
      {sel && selShown && (
        <div className="cmp-pair" style={{ marginTop: 18 }} data-testid="pair-chosen">
          <div className="who"><Name s={by.get(sel.x)!} /><span className="mute"> against </span><Name s={by.get(sel.y)!} /></div>
          <p className="say">{sel.verdict}{sel.n && (sel.xBetter || sel.yBetter) ? <> {better(sel, by.get(sel.x)!, by.get(sel.y)!)}</> : null}</p>
          <button className="v12-quiet" onClick={() => onPick(sel.x, sel.y, true)}>Show the sessions that made the difference</button>
        </div>
      )}
    </div>
  );
}

/** A box that scrolls sideways with a scroll bar that is always drawn, and that says so in words (with the number of columns)
    while its content is wider than it: a matrix of twelve strategies ran off the page with nothing to show it went on. */
export function ScrollBox({ columns, children }: { columns: number; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const [wide, setWide] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const look = () => setWide(el.scrollWidth > el.clientWidth + 1);
    look();
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(look) : null;
    ro?.observe(el);
    if (el.firstElementChild) ro?.observe(el.firstElementChild);
    return () => ro?.disconnect();
  }, []);
  return (
    <>
      {wide && (
        <p className="v12-chart-note cmp-scrollhint" data-testid="pair-matrix-scroll">
          The table is wider than the page: scroll it sideways to see all {int(columns)} columns.
        </p>
      )}
      <div ref={ref} className={`v12-tbox cmp-scrollbox${wide ? " wide" : ""}`} style={{ borderTop: 0 }} tabIndex={wide ? 0 : undefined}
        role={wide ? "region" : undefined} aria-label={wide ? "Pair table, scrolls sideways" : undefined}>
        {children}
      </div>
    </>
  );
}

export default Pairs;

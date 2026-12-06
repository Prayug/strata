/* The one chart of an answer the tool agent gave (viz.kind "plan_chart"). The server's `chart_data` tool decides what is drawn
   (bars, grouped bars, a histogram, lines, a table, or nothing) and sends plain series; this file only draws them, in the same
   hand-drawn SVG, colours and type as the other charts of the notebook (Viz.tsx). Every mark is a number the server returned. */
import { useMemo, useState } from "react";
import { fmtDate } from "./data";
import { C, useWidth } from "./chartkit";

type Open = (spec: any) => void;

const num = (x: any): x is number => typeof x === "number" && Number.isFinite(x);
const hhmm = (m: number) => `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(Math.round(m % 60)).padStart(2, "0")}`;

/** A value in the chart's unit, as a person writes it. A percent change is signed; a share of sessions is not. */
export function fmtUnit(x: any, unit = "", short = false): string {
  if (!num(x)) return "—";
  const u = unit.toLowerCase();
  if (u.startsWith("time of day")) return hhmm(x);
  if (u === "%" || u.startsWith("% from")) return `${x > 0 ? "+" : x < 0 ? "−" : ""}${Math.abs(x).toFixed(short ? 1 : 2)}%`;
  if (u.includes("%")) return `${x.toFixed(1)}%`;
  if (u.startsWith("$")) {
    const d = short || Math.abs(x) >= 1000 ? 0 : 2;
    return `${x < 0 ? "−" : ""}$${Math.abs(x).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d })}`;
  }
  if (["sessions", "count", "shares", "trades"].includes(u)) return Math.round(x).toLocaleString();
  return x.toFixed(2);
}

/* The names the server gives the series of a path and of a race, in words. Any other name is shown as it was sent. */
const SERIES_NAME: Record<string, string> = {
  p10: "10th percentile", p25: "25th percentile", median: "median", mean: "average", p75: "75th percentile", p90: "90th percentile",
  a_first: "the first level reached first", b_first: "the second level reached first", same_minute: "both in the same minute", neither: "neither reached",
};
const PALETTE = [C.amber, C.paper2, C.up, C.mute, C.down, C.amber2];
const cap = (s: string) => (s ? s[0].toUpperCase() + s.slice(1) : s);

function Caption({ children }: { children: React.ReactNode }) {
  return <div className="tiny faint mt-1">{children}</div>;
}

/* ---------------------------------------------------------------------- how often: the sessions it happened, against the rest */
function YesNo({ v, onOpen }: { v: any; onOpen: Open }) {
  const [ref, w] = useWidth<HTMLDivElement>();
  const vals: number[] = (v.values || []).map((x: any) => (num(x) ? x : 0));
  const total = vals.reduce((a, b) => a + b, 0) || 1;
  const which = ["hits", "misses", "unknown"];
  const fill = [C.amber, C.rule2, C.faint];
  let x0 = 0;
  // the same rate on every session of the period (named `baseline_percent`; the first toolkit called it `rate_on_all_sessions_percent`)
  const basePct = num(v.baseline_percent) ? v.baseline_percent : num(v.rate_on_all_sessions_percent) ? v.rate_on_all_sessions_percent : null;
  const base = basePct != null ? (basePct / 100) * w : null;
  const open = (i: number) => onOpen({ kind: "plan_rows", result_id: v.result_id, which: which[i] });
  return (
    <div ref={ref} data-testid="plan-chart" data-chart="yes-no">
      <div className="mb-2 flex items-baseline justify-between gap-4 text-[13px]">
        <span><span className="num" style={{ color: C.amber }}>{fmtUnit(vals[0], "sessions")}</span> <span className="soft">sessions it happened</span>
          {num(v.rate_percent) && <span className="mute"> · {v.rate_percent.toFixed(1)}%</span>}</span>
        <span className="text-right"><span className="num soft">{fmtUnit(vals[1], "sessions")}</span> <span className="mute">sessions it did not</span>
          {vals.length > 2 && <span className="mute"> · <span className="num">{vals[2].toLocaleString()}</span> unknown</span>}</span>
      </div>
      <svg width={w} height={base != null ? 58 : 42} role="img" aria-label={`${vals[0]} of ${total} sessions`}>
        {vals.map((n, i) => {
          const bw = (n / total) * w;
          const r = <rect key={i} x={x0} y={8} width={Math.max(0, bw)} height={30} fill={fill[i]} opacity={i === 0 ? 0.88 : 1} style={{ cursor: "pointer" }} onClick={() => open(i)}>
            <title>{`Show the ${n.toLocaleString()} sessions ${i === 0 ? "it happened" : i === 1 ? "it did not" : "that could not be told"}`}</title></rect>;
          x0 += bw;
          return r;
        })}
        {base != null && (
          <g>
            <line x1={base} x2={base} y1={2} y2={44} stroke={C.paper} strokeWidth={1.5} strokeDasharray="3 3" />
            <text x={Math.min(Math.max(base, 80), w - 80)} y={56} fill={C.mute} fontSize={11.5} textAnchor="middle">on every session: {basePct!.toFixed(1)}%</text>
          </g>
        )}
      </svg>
      <Caption>Click either part of the bar to list those sessions.{base != null ? " The dotted line is the same outcome on every session of the period, whether or not it met the conditions." : ""}</Caption>
    </div>
  );
}

/* ------------------------------------------------------------------------------------- one bar per group or category */
function Bars({ v, onOpen }: { v: any; onOpen: Open }) {
  const [ref, w] = useWidth<HTMLDivElement>();
  const xs: string[] = (v.x || []).map(String);
  const vals: (number | null)[] = (v.values || []).map((x: any) => (num(x) ? x : null));
  const medians: (number | null)[] | null = Array.isArray(v.medians) ? v.medians.map((x: any) => (num(x) ? x : null)) : null;
  const sessions: (number | null)[] | null = Array.isArray(v.sessions) ? v.sessions : null;
  const unit = String(v.unit || "");
  const all = [...vals, ...(medians || [])].filter(num);
  const lo = Math.min(0, ...all), hi = Math.max(0, ...all);
  const h = 210, padT = 20, padB = sessions ? 40 : 26;
  const Y = (y: number) => padT + (1 - (y - lo) / (hi - lo || 1)) * (h - padT - 6);
  const bw = w / Math.max(1, xs.length);
  // a bar of a group or a split opens that group's sessions; the bars of one result's categories have no list of their own
  const clickable = !!sessions && !!v.result_id;
  const signed = unit === "%" || unit.startsWith("$");
  const [hover, setHover] = useState<number | null>(null);
  return (
    <div ref={ref} data-testid="plan-chart" data-chart="bars">
      <svg width={w} height={h + padB} onMouseLeave={() => setHover(null)}>
        <line x1={0} x2={w} y1={Y(0)} y2={Y(0)} stroke={C.rule2} />
        {xs.map((label, i) => {
          const y = vals[i];
          const cx = i * bw + bw / 2;
          const bwid = Math.min(64, bw * 0.6);
          const fill = signed ? ((y ?? 0) >= 0 ? C.up : C.down) : C.amber;
          return (
            <g key={i} onMouseEnter={() => setHover(i)} onClick={clickable ? () => onOpen({ kind: "plan_rows", result_id: v.result_id, group: label }) : undefined} style={clickable ? { cursor: "pointer" } : undefined}>
              <rect x={i * bw} y={0} width={bw} height={h} fill="transparent" />
              {y != null && <rect x={cx - bwid / 2} y={Math.min(Y(0), Y(y))} width={bwid} height={Math.max(1, Math.abs(Y(y) - Y(0)))} fill={fill} opacity={hover === null || hover === i ? 0.8 : 0.4}>
                <title>{`${label}: ${fmtUnit(y, unit)}${sessions?.[i] != null ? ` over ${sessions[i]!.toLocaleString()} sessions` : ""}`}</title></rect>}
              {medians?.[i] != null && <line x1={cx - bwid / 2 - 4} x2={cx + bwid / 2 + 4} y1={Y(medians[i]!)} y2={Y(medians[i]!)} stroke={C.paper} strokeWidth={2} />}
              <text x={cx} y={y == null ? Y(0) - 6 : y >= 0 ? Math.min(Y(y), medians?.[i] != null ? Y(medians[i]!) : Infinity) - 6 : Math.max(Y(y), medians?.[i] != null ? Y(medians[i]!) : -Infinity) + 14}
                fontSize={11} fill={C.paper2} textAnchor="middle">{y == null ? "no value" : fmtUnit(y, unit)}</text>
              <text x={cx} y={h + 16} fontSize={11} fill={C.mute} textAnchor="middle">{label.length > Math.max(4, Math.floor(bw / 6.5)) ? label.slice(0, Math.max(4, Math.floor(bw / 6.5)) - 1) + "…" : label}<title>{label}</title></text>
              {sessions?.[i] != null && <text x={cx} y={h + 31} fontSize={10.5} fill={C.faint} textAnchor="middle">{sessions[i]!.toLocaleString()} sessions</text>}
            </g>
          );
        })}
      </svg>
      <Caption>
        {v.what ? `${cap(String(v.what))}${unit && !/^(sessions|count)$/.test(unit) ? ` (${unit})` : ""}. ` : ""}
        {medians ? "The bar is the average; the white mark is the median. " : ""}
        {clickable ? "Click a bar to list its sessions." : ""}
      </Caption>
    </div>
  );
}

/* --------------------------------------------------------------------------- several series side by side, per group */
function GroupedBars({ v, onOpen }: { v: any; onOpen: Open }) {
  const [ref, w] = useWidth<HTMLDivElement>();
  const xs: string[] = (v.x || []).map(String);
  const series: { name: string; values: any[] }[] = v.series || [];
  const unit = String(v.unit || "");
  const all = series.flatMap((s) => s.values).filter(num);
  const lo = Math.min(0, ...all), hi = Math.max(0, ...all);
  const h = 210, padT = 18;
  const Y = (y: number) => padT + (1 - (y - lo) / (hi - lo || 1)) * (h - padT - 6);
  const gw = w / Math.max(1, xs.length);
  const inner = Math.min(gw * 0.8, 36 * Math.max(1, series.length));
  const bw = inner / Math.max(1, series.length);
  return (
    <div ref={ref} data-testid="plan-chart" data-chart="grouped_bars">
      <svg width={w} height={h + 26}>
        <line x1={0} x2={w} y1={Y(0)} y2={Y(0)} stroke={C.rule2} />
        {xs.map((label, i) => (
          <g key={i} onClick={v.result_id ? () => onOpen({ kind: "plan_rows", result_id: v.result_id, group: label }) : undefined} style={v.result_id ? { cursor: "pointer" } : undefined}>
            {series.map((s, k) => {
              const y = s.values[i];
              if (!num(y)) return null;
              const x = i * gw + (gw - inner) / 2 + k * bw;
              return <rect key={k} x={x + 1} y={Math.min(Y(0), Y(y))} width={Math.max(1, bw - 2)} height={Math.max(1, Math.abs(Y(y) - Y(0)))} fill={PALETTE[k % PALETTE.length]} opacity={0.82}>
                <title>{`${label}, ${SERIES_NAME[s.name] || s.name}: ${fmtUnit(y, unit)}`}</title></rect>;
            })}
            <text x={i * gw + gw / 2} y={h + 16} fontSize={11} fill={C.mute} textAnchor="middle">{label.slice(0, Math.max(4, Math.floor(gw / 6.5)))}<title>{label}</title></text>
          </g>
        ))}
      </svg>
      <div className="mt-1 flex flex-wrap gap-x-5 gap-y-1 text-[12.5px]">
        {series.map((s, k) => <span key={k}><span className="mr-2 inline-block h-2 w-3 align-middle" style={{ background: PALETTE[k % PALETTE.length] }} /><span className="mute">{SERIES_NAME[s.name] || s.name}</span></span>)}
      </div>
      <Caption>{unit ? `In ${unit}. ` : ""}{v.result_id ? "Click a group to list its sessions." : ""}</Caption>
    </div>
  );
}

/* ---------------------------------------------------------------------------------------------- how values were spread */
function Histogram({ v, onOpen }: { v: any; onOpen: Open }) {
  const [ref, w] = useWidth<HTMLDivElement>();
  const starts: number[] = v.bin_start || [];
  const counts: number[] = v.counts || [];
  const width = num(v.bin_width) ? v.bin_width : 1;
  const unit = String(v.unit || "");
  const [hover, setHover] = useState<number | null>(null);
  if (!starts.length) return null;
  const lo = starts[0], hi = starts[starts.length - 1] + width;
  const h = 150, padL = 8, padB = 22;
  const X = (x: number) => padL + ((x - lo) / (hi - lo || 1)) * (w - padL * 2);
  const mx = Math.max(1, ...counts);
  const signed = unit === "%" || unit.startsWith("$");
  const n = counts.reduce((a, b) => a + b, 0);
  const marks: [number, string, string, string | undefined][] = [];
  if (num(v.median)) marks.push([v.median, "median", C.amber, undefined]);
  if (num(v.mean)) marks.push([v.mean, "average", C.paper, "4 3"]);
  return (
    <div ref={ref} data-testid="plan-chart" data-chart="histogram">
      <svg width={w} height={h + padB + 4} onMouseLeave={() => setHover(null)}>
        {counts.map((c, i) => {
          const a = starts[i], b = a + width, mid = (a + b) / 2;
          const bh = (c / mx) * (h - 14);
          return (
            <g key={i} onMouseEnter={() => setHover(i)}>
              <rect x={X(a) + 1} y={h - bh} width={Math.max(1, X(b) - X(a) - 2)} height={bh} fill={signed ? (mid >= 0 ? C.up : C.down) : C.paper2} opacity={hover === null || hover === i ? 0.75 : 0.35} />
              <rect x={X(a)} y={0} width={X(b) - X(a)} height={h} fill="transparent" />
            </g>
          );
        })}
        <line x1={padL} x2={w - padL} y1={h} y2={h} stroke={C.rule2} />
        {lo < 0 && hi > 0 && <line x1={X(0)} x2={X(0)} y1={4} y2={h} stroke={C.rule2} />}
        {marks.map(([x, label, col, dash]) => {
          // the two labels sit on the outer sides of their lines, so that a median and an average close together stay readable
          const other = marks.find((m) => m[1] !== label);
          const left = other ? x < other[0] || (x === other[0] && label === "median") : X(x) > w / 2;
          return (
            <g key={label}>
              <line x1={X(x)} x2={X(x)} y1={2} y2={h} stroke={col} strokeWidth={2} strokeDasharray={dash} />
              <text x={X(x) + (left ? -5 : 5)} y={11} fontSize={11} fill={col} textAnchor={left ? "end" : "start"}>{label} {fmtUnit(x, unit)}</text>
            </g>
          );
        })}
        <text x={padL} y={h + 15} fontSize={11} fill={C.faint}>{fmtUnit(lo, unit)}</text>
        <text x={w - padL} y={h + 15} fontSize={11} fill={C.faint} textAnchor="end">{fmtUnit(hi, unit)}</text>
      </svg>
      <div className="text-[12.5px] mute">
        {hover !== null ? <span className="soft">{counts[hover].toLocaleString()} session{counts[hover] === 1 ? "" : "s"} between {fmtUnit(starts[hover], unit)} and {fmtUnit(starts[hover] + width, unit)}.</span>
          : <span>{v.what ? `${cap(String(v.what))}: ` : ""}how the {n.toLocaleString()} sessions were spread. Amber line: the median; white dashed line: the average.</span>}
        {" "}<button className="link" onClick={() => onOpen({ kind: "plan_rows", result_id: v.result_id })}>List the sessions</button>
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------------------------------------- lines over time */
function Lines({ v, onOpen }: { v: any; onOpen: Open }) {
  const [ref, w] = useWidth<HTMLDivElement>();
  const xs: any[] = v.x || [];
  const series: { name: string; values: any[] }[] = v.series || [];
  const unit = String(v.unit || "");
  const [hover, setHover] = useState<number | null>(null);
  const by = useMemo(() => Object.fromEntries(series.map((s) => [s.name, s])), [series]);
  if (xs.length < 2 || !series.length) return null;
  const all = series.flatMap((s) => s.values).filter(num);
  let lo = Math.min(0, ...all), hi = Math.max(0, ...all);
  const span = hi - lo || 1;
  lo -= span * 0.05; hi += span * 0.05;
  const h = 250, padL = 58, padR = 12, padT = 10, padB = 24;
  const X = (i: number) => padL + (i / (xs.length - 1)) * (w - padL - padR);
  const Y = (y: number) => padT + (1 - (y - lo) / (hi - lo)) * (h - padT - padB);
  const path = (vals: any[]) => vals.map((y, i) => (!num(y) ? "" : `${i === 0 || !num(vals[i - 1]) ? "M" : "L"}${X(i).toFixed(1)},${Y(y).toFixed(1)}`)).join("");
  const band = (a: any[], b: any[]) => {
    const idx = a.map((_, i) => i).filter((i) => num(a[i]) && num(b[i]));
    if (idx.length < 2) return "";
    return `M${idx.map((i) => `${X(i).toFixed(1)},${Y(a[i]).toFixed(1)}`).join("L")}L${[...idx].reverse().map((i) => `${X(i).toFixed(1)},${Y(b[i]).toFixed(1)}`).join("L")}Z`;
  };
  // a path's percentiles are drawn as shaded bands, the median as the one amber line, the average as a dashed white line
  const pct = ["p10", "p25", "p75", "p90"];
  const isPath = !!by.median || pct.some((k) => by[k]);
  const plain = series.filter((s) => !isPath || ![...pct, "median", "mean"].includes(s.name));
  const isDate = typeof xs[0] === "string" && /^\d{4}-\d{2}-\d{2}/.test(xs[0]);
  const xl = (x: any) => (isDate ? fmtDate(String(x)) : String(x));
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => Math.round(f * (xs.length - 1))).filter((x, i, a) => a.indexOf(x) === i);
  const trades = num(v.trades) && v.result_id && unit.startsWith("$");
  const onMove = (e: React.MouseEvent<SVGSVGElement>) => {
    const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
    const i = Math.round(((e.clientX - r.left - padL) / (w - padL - padR)) * (xs.length - 1));
    setHover(i >= 0 && i < xs.length ? i : null);
  };
  return (
    <div ref={ref} data-testid="plan-chart" data-chart="lines">
      <svg width={w} height={h} onMouseMove={onMove} onMouseLeave={() => setHover(null)}>
        {[lo + span * 0.05, 0, hi - span * 0.05].filter((t, i, a) => a.indexOf(t) === i).map((t, i) => (
          <g key={i}><line x1={padL} x2={w - padR} y1={Y(t)} y2={Y(t)} stroke={t === 0 ? C.rule2 : C.rule} strokeDasharray={t === 0 ? undefined : "2 4"} />
            <text x={padL - 6} y={Y(t) + 4} fontSize={11} fill={C.faint} textAnchor="end">{fmtUnit(t, unit, true)}</text></g>
        ))}
        {by.p10 && by.p90 && <path d={band(by.p10.values, by.p90.values)} fill={C.paper} opacity={0.06} />}
        {by.p25 && by.p75 && <path d={band(by.p25.values, by.p75.values)} fill={C.paper} opacity={0.1} />}
        {plain.map((s, k) => <path key={s.name} d={path(s.values)} fill="none" stroke={PALETTE[k % PALETTE.length]} strokeWidth={2} strokeDasharray={k ? "5 4" : undefined} />)}
        {isPath && by.mean && <path d={path(by.mean.values)} fill="none" stroke={C.paper} strokeWidth={1.6} strokeDasharray="5 4" data-series="mean" />}
        {isPath && by.median && <path d={path(by.median.values)} fill="none" stroke={C.amber} strokeWidth={2.2} data-series="median" />}
        {hover !== null && <line x1={X(hover)} x2={X(hover)} y1={padT} y2={h - padB} stroke={C.rule2} />}
        {ticks.map((i, k) => <text key={i} x={X(i)} y={h - 6} fontSize={11} fill={C.faint} textAnchor={k === 0 ? "start" : i === xs.length - 1 ? "end" : "middle"}>{xl(xs[i])}</text>)}
      </svg>
      <div className="mt-1 flex flex-wrap gap-x-5 gap-y-1 text-[12.5px]">
        {isPath && by.median && <span><span className="inline-block h-[2px] w-4 align-middle" style={{ background: C.amber }} /> <span className="mute">median</span></span>}
        {isPath && by.mean && <span><span className="inline-block w-4 align-middle" style={{ borderTop: `2px dashed ${C.paper}` }} /> <span className="mute">average</span></span>}
        {isPath && (by.p25 || by.p10) && <span><span className="inline-block h-2 w-4 align-middle" style={{ background: "rgba(236,232,224,.16)" }} /> <span className="mute">middle half / middle 80% of sessions</span></span>}
        {plain.map((s, k) => <span key={s.name}><span className="mr-1 inline-block h-[2px] w-4 align-middle" style={{ background: PALETTE[k % PALETTE.length] }} /> <span className="mute">{SERIES_NAME[s.name] || s.name}</span></span>)}
        {num(v.sessions) && <span className="mute">{v.sessions.toLocaleString()} sessions</span>}
        {hover !== null ? (
          <span className="soft" data-testid="plan-chart-hover">{xl(xs[hover])}: {(isPath ? ["median", "mean"].filter((k) => by[k]).map((k) => by[k]) : plain).map((s) => `${SERIES_NAME[s.name] || s.name} ${fmtUnit(s.values[hover], unit)}`).join(", ")}</span>
        ) : trades ? <button className="link" onClick={() => onOpen({ kind: "plan_trades", result_id: v.result_id })}>List the {v.trades.toLocaleString()} trades</button> : null}
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------------------------------------- a list of sessions */
function Table({ v }: { v: any }) {
  const cols: string[] = (v.columns || []).map(String);
  const rows: any[][] = v.rows || [];
  if (!cols.length) return null;
  const cell = (x: any, c: string) => (x == null ? <span className="faint">—</span> : c === "date" ? fmtDate(String(x)) : typeof x === "number" ? x.toLocaleString("en-US", { maximumFractionDigits: 2 }) : String(x));
  return (
    <div data-testid="plan-chart" data-chart="table">
      <div className="max-h-[420px] overflow-auto">
        <table className="obs">
          <thead><tr>{cols.map((c, i) => <th key={i} className={i ? "r" : ""}>{c === "date" ? "Session" : c}</th>)}</tr></thead>
          <tbody>{rows.map((r, k) => <tr key={k}>{r.map((x, i) => <td key={i} className={i ? "r num" : "num"}>{cell(x, cols[i])}</td>)}</tr>)}</tbody>
        </table>
      </div>
      {rows.length >= 200 && <Caption>The first 200 sessions are shown.</Caption>}
    </div>
  );
}

export function PlanChart({ v, onOpen }: { v: any; onOpen: Open }) {
  switch (v?.chart) {
    case "bars": return "rate_percent" in v ? <YesNo v={v} onOpen={onOpen} /> : <Bars v={v} onOpen={onOpen} />;
    case "grouped_bars": return <GroupedBars v={v} onOpen={onOpen} />;
    case "histogram": return <Histogram v={v} onOpen={onOpen} />;
    case "lines": return <Lines v={v} onOpen={onOpen} />;
    case "table": return <Table v={v} />;
    default: return null; // "none": the answer says what there is; an empty frame would only add noise
  }
}

/* MonthGrid: the profit of each month, years down and months across. A cell is the gain colour for a month that made
   money and the loss colour for one that lost, stronger the larger the amount (relative to the largest month, either
   way); a month with no trades is an empty outline. No numbers in the cells: hover (or focus) a cell for the month,
   its profit and its trades; "Show as table" gives every value.

   Props
     months   [{month: "2024-01", pnl, trades?, wins?}] (BacktestView.monthly, or a Scope item's monthly)
     kind     "money" (default) | "percent": how a month's value is written
     table, testid */
import { useEffect, useMemo, useState } from "react";
import { MONTH_NAMES, int, moneySigned, month as fmtMonth, pctSigned } from "../format";
import { alpha, T } from "../theme";
import { Problem, Table, TableToggle } from "../ui";

export interface MonthValue { month: string; pnl: number; trades?: number; wins?: number }

export function MonthGrid({ months, kind = "money", table = true, testid }: { months: MonthValue[]; kind?: "money" | "percent"; table?: boolean; testid?: string }) {
  const fmt = (v: number) => (kind === "money" ? moneySigned(v) : pctSigned(v));
  const { years, byKey, top } = useMemo(() => {
    const byKey = new Map<string, MonthValue>();
    for (const m of months || []) if (m && /^\d{4}-\d{2}/.test(m.month)) byKey.set(m.month.slice(0, 7), m);
    const ys = [...byKey.keys()].map((k) => Number(k.slice(0, 4)));
    const years: number[] = [];
    if (ys.length) for (let y = Math.min(...ys); y <= Math.max(...ys); y++) years.push(y);
    const top = Math.max(1e-9, ...[...byKey.values()].map((m) => Math.abs(m.pnl) || 0));
    return { years, byKey, top };
  }, [months]);
  const [tip, setTip] = useState<{ left: number; top: number; m: MonthValue } | null>(null);
  useEffect(() => {
    if (!tip) return;
    const hide = () => setTip(null);
    window.addEventListener("scroll", hide, true);
    return () => window.removeEventListener("scroll", hide, true);
  }, [tip]);
  if (!years.length) return <Problem testid="no-months">There are no months to show.</Problem>;

  const fill = (m: MonthValue | undefined) => {
    if (!m || (m.trades !== undefined && m.trades === 0) || !Number.isFinite(m.pnl)) return null;
    if (m.pnl === 0) return alpha(T.neutral, 0.25);
    const s = Math.sqrt(Math.abs(m.pnl) / top);       // square root: small months stay visible next to a very large one
    return alpha(m.pnl > 0 ? T.gain : T.loss, 0.18 + 0.72 * s);
  };
  const label = (m: MonthValue) => `${fmtMonth(m.month)}: ${fmt(m.pnl)}${m.trades !== undefined ? `, ${int(m.trades)} trade${m.trades === 1 ? "" : "s"}` : ""}`;

  const grid = (
    <div className="v12-chart" style={{ overflowX: "auto" }} data-testid={testid ?? "month-grid"} onMouseLeave={() => setTip(null)} onScroll={() => setTip(null)}>
      <div className="v12-mgrid" style={{ gridTemplateColumns: "48px repeat(12, minmax(30px, 1fr))", position: "relative" }}>
        <span />
        {MONTH_NAMES.map((n) => <span key={n} className="h">{n}</span>)}
        {years.map((y) => (
          <Row key={y} y={y} byKey={byKey} fill={fill} label={label}
            onTip={(el, m) => {
              if (!el || !m) { setTip(null); return; }
              // fixed to the window, so that the scroll box of a narrow screen does not cut it off
              const r = el.getBoundingClientRect();
              setTip({ left: Math.max(4, Math.min(r.left, window.innerWidth - 210)), top: r.bottom + 6, m });
            }} />
        ))}
        {tip && (
          <div className="v12-tip" style={{ position: "fixed", left: tip.left, top: tip.top }}>
            <div className="d">{fmtMonth(tip.m.month)}</div>
            <div>{fmt(tip.m.pnl)}</div>
            {tip.m.trades !== undefined && <div className="note">{int(tip.m.trades)} trade{tip.m.trades === 1 ? "" : "s"}{tip.m.wins !== undefined ? `, ${int(tip.m.wins)} made money` : ""}</div>}
          </div>
        )}
      </div>
    </div>
  );
  if (!table) return grid;
  const rows = years.map((y) => ({ y, ...Object.fromEntries(MONTH_NAMES.map((_, i) => [i, byKey.get(`${y}-${String(i + 1).padStart(2, "0")}`)])) }));
  return (
    <TableToggle chart={grid} table={
      <Table columns={[
        { key: "y", label: "Year" },
        ...MONTH_NAMES.map((n, i) => ({ key: String(i), label: n, right: true, render: (r: any) => (r[i] ? fmt(r[i].pnl) : "") })),
      ]} rows={rows} rowKey={(r) => r.y} />
    } />
  );
}

function Row({ y, byKey, fill, label, onTip }: {
  y: number; byKey: Map<string, MonthValue>; fill: (m: MonthValue | undefined) => string | null; label: (m: MonthValue) => string;
  onTip: (el: HTMLElement | null, m: MonthValue | null) => void;
}) {
  return (
    <>
      <span className="y">{y}</span>
      {MONTH_NAMES.map((n, i) => {
        const m = byKey.get(`${y}-${String(i + 1).padStart(2, "0")}`);
        const bg = fill(m);
        return (
          <span key={n} className={bg ? "c" : "c none"} style={bg ? { background: bg } : undefined} tabIndex={m ? 0 : -1}
            aria-label={m ? label(m) : `${n} ${y}: no trades`}
            onMouseEnter={(e) => onTip(m ? e.currentTarget : null, m ?? null)}
            onFocus={(e) => onTip(m ? e.currentTarget : null, m ?? null)}
            onBlur={() => onTip(null, null)} />
        );
      })}
    </>
  );
}

export default MonthGrid;

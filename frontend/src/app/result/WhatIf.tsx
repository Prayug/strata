/* The same trades with fewer of them, or at other costs: was it one lucky trade, was it three, does it survive worse fills.
   Arithmetic on the finished result, said so; a rule that would have traded differently needs a new run, and then says that. */
import { date as fmtDate, moneyWhole } from "@/pages/v12/format";

export interface WhatIfRow { id: string; label: string; net: number; asked?: boolean; dates?: string[]; slippage_percent?: number }
export interface WhatIfView { asked: { net: number; trades: number; slippage_percent: number | null; slippage_dollars?: number | null; slippage_at_least?: number; commission: number | null }; trades: WhatIfRow[]; costs: WhatIfRow[]; why_not: string | null; sentence: string | null }

export function WhatIf({ w }: { w: WhatIfView }) {
  const rows = [
    ...(w.costs.length ? w.costs : [{ id: "asked", label: "As it was run", net: w.asked.net, asked: true }]),
    ...w.trades.map((r, i) => ({ ...r, gap: i === 0 })),
  ].map((r: WhatIfRow & { gap?: boolean }) => ({ ...r, hint: r.dates ? `Left out: ${r.dates.map(fmtDate).join(", ")}` : undefined }));
  return (
    <div className="wif" data-testid="what-if">
      <div className="pane-h"><h2>At other costs, or without its best trades</h2></div>
      <CaseBars rows={rows} testid="what-if" />
      {w.why_not && <p className="cap" data-testid="what-if-not">Other costs are not worked out here: {w.why_not}</p>}
      <p className="cap">{w.sentence ? `${w.sentence} ` : ""}The same trades, worked out again on paper{w.asked.commission !== null && w.costs.length ? `, commissions kept at $${w.asked.commission.toFixed(2)} a contract` : ""}. Not a new test.</p>
    </div>
  );
}

/** Profit in several cases on one scale, zero marked; the case that was run is drawn strong. */
export function CaseBars({ rows, testid, say, what = "Profit after costs in other cases" }: { rows: { id: string; label: string; net: number; asked?: boolean; gap?: boolean; hint?: string }[]; testid: string; say?: (x: number) => string; what?: string }) {
  const lo = Math.min(0, ...rows.map((r) => r.net)), hi = Math.max(0, ...rows.map((r) => r.net)), wide = hi - lo || 1;
  const at = (x: number) => ((x - lo) / wide) * 100;
  return (
    <div role="table" aria-label={what}>
      {rows.map((r) => (
        <div role="row" className="wif-row" key={r.id} data-asked={r.asked || undefined} data-gap={r.gap || undefined} data-testid={`${testid}-${r.id}`} title={r.hint}>
          <span role="rowheader">{r.label}{r.asked && r.id !== "asked" ? <small> as run</small> : null}</span>
          <span className="bar" role="presentation"><i className={r.net < 0 ? "down" : "up"} style={{ left: `${at(Math.min(0, r.net))}%`, width: `${Math.max(0.4, at(Math.max(0, r.net)) - at(Math.min(0, r.net)))}%` }} /><i className="zero" style={{ left: `${at(0)}%` }} /></span>
          <b role="cell" className={r.net < 0 ? "down" : r.net > 0 ? "up" : undefined}>{say ? say(r.net) : moneyWhole(r.net, true)}</b>
        </div>
      ))}
    </div>
  );
}

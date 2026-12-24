/* The account over the test: its value, how far it stood under its best day, month by month, or how its trades spread, one at a
   time on the same place. A click on a day opens the trade closed on it. */
import { useMemo, useState } from "react";
import { useTrades, type BacktestView as BV, type TradeRow } from "@/pages/v12/api";
import { dayNote, drawdownBasis, EquityChart, exitDay } from "@/pages/v12/BacktestView";
import { Drawdown } from "@/pages/v12/charts/Drawdown";
import { Histogram } from "@/pages/v12/charts/Histogram";
import { MonthGrid } from "@/pages/v12/charts/MonthGrid";
import { useTimeLink } from "@/pages/v12/charts/TimeSeries";
import { date as fmtDate, moneySigned, moneyTrade, moneyWhole, pct } from "@/pages/v12/format";
import { Table } from "@/pages/v12/ui";

const ok = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);
type Look = "value" | "fall" | "months" | "spread" | "table";

/** The middle trade beside the best and the worst: whether a few trades made the result shows in how far apart they are. */
function spreadWords(bt: BV): string {
  const { median_pnl: mid, best_pnl: best, worst_pnl: worst } = bt.figures ?? {};
  const ends = ok(best) && ok(worst) ? ` The best made ${moneyWhole(best, true)}, the worst ${moneyWhole(worst, true)}.` : "";
  return `How many trades ended in each range, after costs.${ok(mid) ? ` Half made more than ${moneySigned(mid, true)}, half less.` : ""}${ends}`;
}

export function Account({ id, bt, onTrade }: { id: string; bt: BV; onTrade: (n: number) => void }) {
  const [look, setLook] = useState<Look>("value");
  const link = useTimeLink();
  const rows = useTrades(id).data?.rows;
  const byDay = useMemo(() => {
    const m = new Map<string, TradeRow[]>();
    for (const r of rows ?? []) m.set(exitDay(r), [...(m.get(exitDay(r)) ?? []), r]);
    return m;
  }, [rows]);
  const eq = bt.equity ?? [];
  if (!eq.length) return <p className="note">No account values were stored for this backtest.</p>;
  const start = ok(bt.account?.start) ? bt.account.start : eq[0][1];
  const end = ok(bt.account?.end) ? bt.account.end : eq[eq.length - 1][1];
  const fall = new Map((bt.drawdown ?? []).map(([d, x]) => [d.slice(0, 10), x]));
  const pick = (day: string) => { const t = byDay.get(day.slice(0, 10)); if (t?.length) onTrade(t[0].n); };
  return (
    <div data-testid="bt-account">
      <div className="pane-h">
        <h2>{look === "months" ? "Month by month" : look === "fall" ? "How far under its best day" : look === "spread" ? "What a single trade made" : "The account"}</h2>
        <div className="opts" role="group" aria-label="What to draw">
          {([["value", "Value"], ["fall", "Fall from the peak"], ["months", "Months"], ["spread", "Spread"], ["table", "Table"]] as [Look, string][]).map(([k, label]) => (
            <button key={k} aria-pressed={look === k} onClick={() => setLook(k)} data-testid={`account-${k}`}>{label}</button>
          ))}
        </div>
      </div>
      {look === "value" && <EquityChart points={eq} start={start} link={link} note={(d) => dayNote(byDay.get(d))} height={250} onPick={pick} />}
      {look === "fall" && <Drawdown points={bt.drawdown ?? []} table={false} height={250} testid="bt-drawdown" />}
      {look === "months" && <MonthGrid months={bt.monthly ?? []} table={false} testid="bt-months" />}
      {look === "spread" && <Histogram edges={bt.histogram?.edges ?? []} counts={bt.histogram?.counts ?? []} table={false} height={250} />}
      {look === "table" && (
        <Table maxHeight={250} label="The account day by day" rows={eq.map(([d, x]) => ({ d: d.slice(0, 10), x }))} rowKey={(r) => r.d} columns={[
          { key: "d", label: "Date", render: (r) => fmtDate(r.d) },
          { key: "x", label: "Account", right: true, render: (r) => moneyTrade(r.x) },
          { key: "f", label: "Under the peak", right: true, render: (r) => (ok(fall.get(r.d)) ? pct(fall.get(r.d)!, 2) : "—") },
          { key: "n", label: "Closed that day", render: (r) => dayNote(byDay.get(r.d)) ?? "" },
        ]} />
      )}
      <p className="cap">
        {look === "value" ? <>Started at {moneyTrade(start)}, ended at {moneyTrade(end)}. Click a day to open its trade.</>
          : look === "fall" ? drawdownBasis(bt.drawdown_dates)
          : look === "months" ? "Profit after costs of the trades closed in each month. Green made money, red lost it."
          : look === "spread" ? spreadWords(bt) : "The account at each day's close."}
      </p>
    </div>
  );
}

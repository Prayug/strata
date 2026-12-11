/* "Do the costs decide it?" on the comparison page. Two rows of plain choices (commission per contract, slippage percent)
   that reload the whole comparison at those costs, and, for each strategy switched on, its profit after costs at every
   slippage level of the cost grid, on one shared value axis. The bars follow the page's scope: over each strategy's full
   history they are the grid over every trade (cost_grid.net); over the shared sessions the grid over only those sessions
   (cost_grid.common), both in the one answer of the comparison route (the server recalculates; nothing is worked out here). */
import type { CostQuery } from "../api";
import { Bars } from "../charts/Bars";
import { money, pct } from "../format";
import { Table, TableToggle } from "../ui";
import { Name, type Strat } from "./Pairs";
import { niceBounds, type CmpView } from "./util";

const same = (a: number | null | undefined, b: number | null | undefined) => a !== null && a !== undefined && b !== null && b !== undefined && Math.abs(a - b) < 1e-9;
const ZERO = { value: 0, label: "" };
const dollars = (c: number) => `$${c.toFixed(2)}`;

/** The costs the tests were run at, in words, when they all share them ("$0.70 a contract and 3% slippage"); else null. */
export function ownCosts(v: CmpView): string | null {
  const cs = v.items.map((i) => i.costs_setting);
  const c0 = cs[0];
  if (!c0 || !cs.every((c) => same(c.commission_per_contract ?? 0, c0.commission_per_contract ?? 0) && same(c.slippage_percent ?? 0, c0.slippage_percent ?? 0)
    && same(c.slippage_dollars ?? 0, c0.slippage_dollars ?? 0))) return null;
  return `${dollars(c0.commission_per_contract ?? 0)} a contract and ${pct(c0.slippage_percent ?? 0, 0)} slippage${c0.slippage_dollars ? ` plus ${dollars(c0.slippage_dollars)} a share` : ""}`;
}

export function Costs({ v, scope, strats, names, costs, setCosts }: {
  v: CmpView; scope: "common" | "full"; strats: Strat[]; names: Record<string, string>; costs: CostQuery | null;
  setCosts: (c: CostQuery | null) => void;
}) {
  const grid = v.cost_grid;
  const levels = grid?.slippage_percent ?? [];
  // the commission of the bars: the one chosen above, else the one all the tests were run at (when it is on the grid), else the grid's first
  const own = v.items.map((i) => i.costs_setting.commission_per_contract ?? 0);
  const ownC = own.every((c) => same(c, own[0])) ? own[0] : null;
  const barC = grid ? (costs?.commission ?? (grid.commission.some((c) => same(c, ownC)) ? ownC! : grid.commission[0])) : null;
  const ci = grid && barC !== null ? grid.commission.findIndex((c) => same(c, barC)) : -1;

  if (!grid) {
    const why = v.items.find((i) => !i.recost.ok)?.recost.why;
    return (
      <p className="v12-empty" data-testid="no-cost-grid">
        The costs cannot be recalculated for any of these backtests, so other costs cannot be shown without running them again{why ? `: ${why.charAt(0).toLowerCase()}${why.slice(1)}` : "."}
      </p>
    );
  }

  const fixed = v.items.filter((i) => !i.recost.ok);
  const shown = strats.filter((s) => v.items.some((i) => i.id === s.id && i.recost.ok));
  const valueOf = (id: string, j: number): number | null => {
    const table = scope === "full" ? grid.net : grid.common;
    return table?.[id]?.[ci]?.[j] ?? null;
  };
  const all = shown.flatMap((s) => levels.map((_, j) => valueOf(s.id, j)).filter((x): x is number => x !== null));
  const axis = niceBounds(all);
  const asRun = ownCosts(v);
  const pickC = (c: number | undefined) => setCosts(c === undefined && costs?.slippage_percent === undefined ? null : { ...(costs ?? {}), commission: c });
  const pickS = (s: number | undefined) => setCosts(s === undefined && costs?.commission === undefined ? null : { ...(costs ?? {}), slippage_percent: s });

  return (
    <div data-testid="costs">
      <div className="cmp-choices" role="group" aria-label="Costs to show the comparison at">
        <div className="row">
          <span className="l">Commission per contract</span>
          <div className="v12-toggles">
            <button aria-pressed={costs?.commission === undefined} onClick={() => pickC(undefined)}>as run</button>
            {grid.commission.map((c) => <button key={c} aria-pressed={same(costs?.commission, c)} onClick={() => pickC(c)}>{dollars(c)}</button>)}
          </div>
        </div>
        <div className="row">
          <span className="l">Slippage</span>
          <div className="v12-toggles">
            <button aria-pressed={costs?.slippage_percent === undefined} onClick={() => pickS(undefined)}>as run</button>
            {levels.map((s) => <button key={s} aria-pressed={same(costs?.slippage_percent, s)} onClick={() => pickS(s)}>{pct(s, s % 1 ? 1 : 0)}</button>)}
          </div>
        </div>
      </div>
      <p className="v12-chart-note">
        {costs
          ? `The whole page now shows ${costs.commission !== undefined ? `${dollars(costs.commission)} a contract` : "each test's own commission"} and ${costs.slippage_percent !== undefined ? `${pct(costs.slippage_percent, costs.slippage_percent % 1 ? 1 : 0)} slippage` : "each test's own slippage"}${fixed.length ? ", where it can be recalculated" : ""}.`
          : `The whole page shows the costs each test was run at${asRun ? ` (${asRun})` : ""}.`}
      </p>
      {fixed.length > 0 && (
        <ul className="cmp-notes" data-testid="not-recalculated">
          {fixed.map((i) => <li key={i.id}>{names[i.id] ?? i.label} could not be recalculated and is shown at its own costs: {i.recost.why.charAt(0).toLowerCase()}{i.recost.why.slice(1)}</li>)}
        </ul>
      )}

      {/* "as run" above with bars at another commission read as a contradiction (users r1, triage A14): the heading says why */}
      <h3 className="cmp-h3" data-testid="cost-bars-heading">
        Profit after costs at each slippage level, at {dollars(barC ?? 0)} a contract
        {costs?.commission === undefined && !same(barC ?? 0, ownC ?? NaN)
          ? (ownC !== null
            ? ` (the tests were run at ${dollars(ownC)} a contract, which is not one of the levels recalculated)`
            : " (the tests were run at different commissions, so the bars use one recalculated level for all)")
          : ""}
      </h3>
      <p className="v12-chart-note" style={{ marginTop: 2 }}>
        {scope === "common" ? "Over the sessions all of them traded." : "Over each strategy's own full history."} {grid.how}
      </p>
      {scope === "common" && !grid.common && (
        <p className="v12-problem">The server did not send the figures over the shared sessions; reload the page.</p>
      )}
      {shown.length === 0 ? <p className="v12-empty">None of the strategies switched on can be recalculated.</p> : (
        <div>
          <TableToggle
            chart={
              <div className="cmp-multiples" data-testid="cost-bars">
                {shown.map((s) => (
                  <div key={s.id}>
                    <div className="cmp-mtitle"><Name s={s} /></div>
                    <Bars kind="money" table={false} min={axis.min} max={axis.max} reference={ZERO}
                      items={levels.map((l, j) => ({ key: String(l), label: `${pct(l, l % 1 ? 1 : 0)} slippage`, value: valueOf(s.id, j), color: s.color ?? undefined }))} />
                  </div>
                ))}
              </div>
            }
            table={
              <Table rowKey={(r) => r.s.id} rows={shown.map((s) => ({ s }))} columns={[
                { key: "s", label: "Strategy", render: (r) => <Name s={r.s} /> },
                ...levels.map((l, j) => ({ key: `l${j}`, label: `${pct(l, l % 1 ? 1 : 0)} slippage`, right: true, render: (r: { s: Strat }) => money(valueOf(r.s.id, j)) })),
              ]} />
            }
          />
        </div>
      )}
    </div>
  );
}

export default Costs;

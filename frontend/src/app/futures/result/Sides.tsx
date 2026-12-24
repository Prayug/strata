/* Was it the side? The entries of a futures backtest again, on the same bars with the same exits and costs, each held long, held short,
   and by coin flip. Asked for by itself: it takes about as long as the backtest did. */
import { int, moneyWhole, pct } from "@/pages/v12/format";
import { useSameEntries, type FResult } from "../api";
import { binned, CoinChart } from "../../charts/CoinChart";

const tone = (x: number | null) => (!x ? undefined : x > 0 ? "up" : "down");

export function Sides({ r }: { r: FResult }) {
  const can = !!r.same_entries?.can, q = useSameEntries(r.result_id, can), d = q.data;
  if (!r.same_entries) return null;   // a server from before this comparison
  const why = !can ? r.same_entries.why : d && !d.given ? d.why : null;
  const flips = d?.flips, of = (key: string) => d?.rows?.find((x) => x.key === key)?.net_pnl ?? 0;
  return (
    <section className="sides" data-testid="futures-sides" aria-busy={(can && !d && !q.isError) || undefined}>
      <div className="pane-h"><h2>Was it the side? The same entries, long, short and by coin flip</h2></div>
      {why ? <p className="note">{why}</p>
        : q.isError ? <p className="note warn" role="alert">This comparison could not be worked out: {(q.error as Error).message} <button className="lnk" onClick={() => q.refetch()}>Try again</button></p>
        : !d?.rows || !flips ? <p className="note">Taking the same entries long, short and by coin flip…</p>
        : (
          <div className="sides-two">
            <div>
              <p data-testid="sides-lead">{d.words?.find((w) => w.startsWith("Of ")) ?? d.lead}</p>
              <div className="tbl-x"><table className="tbl" data-testid="sides-table">
                <thead><tr><th>The same {int(d.entries)} {d.entries === 1 ? "entry" : "entries"}</th><th className="r">Made money</th><th className="r">After costs</th></tr></thead>
                <tbody>{d.rows.map((x) => <tr key={x.key} data-own={x.key === "plan" || undefined}><th scope="row">{x.name}</th><td className="r">{pct(x.win_rate_percent)}</td><td className={`r ${tone(x.net_pnl) ?? ""}`}>{moneyWhole(x.net_pnl, true)}</td></tr>)}</tbody>
              </table></div>
              <details className="more"><summary>How this is worked out</summary>{d.words?.filter((w) => !w.startsWith("Of ")).map((w) => <p key={w} className="note">{w}</p>)}</details>
            </div>
            <CoinChart bins={binned(flips.net_pnl)} of={flips.count} what="coin flips" title={`Where ${int(flips.count)} coin flips on the same entries end`}
              marks={[["Your plan", of("plan")], ["long", of("long")], ["short", of("short")]]} />
          </div>
        )}
    </section>
  );
}

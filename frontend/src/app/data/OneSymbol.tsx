/* One symbol on the Data page: which kinds of question its stored days can answer, its daily prices, and what is known about the files. */
import { useMutation, useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { C, EChart } from "@/components/charts/EChart";
import { dailyTime, LWChart } from "@/components/charts/LWChart";
import { Failed } from "@/components/common";
import { Tip } from "@/components/ui";
import { api } from "@/lib/api";
import { date, dateRange, int, plural } from "@/pages/v12/format";
import { Fold } from "../Fold";
import { refreshData } from "./Panels";

/** What each kind of question is, in the words of the first page. */
const ASKS: Record<string, [string, string]> = {
  daily: ["Whole days", "How often, after what, by how much: a gap, a fall of 1%, the day after."],
  intraday: ["Times of the day", "The opening candle, a move by noon, a break of the morning's range."],
  option_trades: ["Options in and out during the day", "Same-day options included, at the prices contracts really traded at. The bid and the offer are not known, so slippage is assumed."],
  option_quotes: ["The same, at recorded bids and offers", "What an order could have been filled at."],
  eod_options: ["Options in and out at a close", "At the bids and offers of that close. No same-day options, and no time of day."],
};

function Answers({ sym }: { sym: string }) {
  const q = useQuery({ queryKey: ["readiness"], queryFn: () => api.get<any>("/api/data/readiness"), staleTime: 30_000 });
  if (q.isError) return <Failed what="What this data can answer could not be worked out." error={q.error} again={() => q.refetch()} />;
  if (!q.data) return <p className="note" role="status">Counting what is stored…</p>;
  const cur = (q.data.symbols ?? []).find((s: any) => s.symbol === sym);
  if (!cur) return <p className="note">What is stored of {sym} was not counted.</p>;
  const years: number[] = cur.years ?? [], of = new Map<number, any>((cur.matrix ?? []).map((m: any) => [m.year, m]));
  const caps: any[] = [...(cur.capabilities ?? [])].sort((a, b) => Object.keys(ASKS).indexOf(a.id) - Object.keys(ASKS).indexOf(b.id));
  return (
    <div className="tbl-x"><table className="tbl data-can" data-testid="capability-table">
      <thead><tr><th>Questions about</th><th>Can be asked</th><th className="r">Days</th><th>From, to</th><th>{years.length > 1 ? `Each year, ${years[0]} to ${years[years.length - 1]}` : years[0] ?? ""}</th></tr></thead>
      <tbody>
        {caps.map((c) => (
          <tr key={c.id} data-capability={c.id} data-ready={c.ready ? "yes" : "no"}>
            <th scope="row" className="wrap">{ASKS[c.id]?.[0] ?? c.title}<small>{ASKS[c.id]?.[1] ?? c.answers}</small>
              {c.partial_sessions > 0 && <small className="warn">{plural(c.partial_sessions, "day")} only in part ({(c.partial_sample || []).join(", ")}): {c.partial_note}</small>}</th>
            <td className={c.ready ? "yes" : "q"}>{c.ready ? "yes" : "no"}</td>
            <td className="r">{c.ready || c.sessions ? int(c.sessions || 0) : ""}</td>
            <td>{c.first ? dateRange(c.first, c.last) : ""}{c.by_resolution && <small>{Object.entries(c.by_resolution).map(([k, v]: any) => `${int(v)} at ${k}`).join(" · ")}</small>}</td>
            <td>
              {c.sessions > 0 && <span className="data-years" role="img" aria-label={years.map((y) => `${y}: ${plural(of.get(y)?.[c.id] || 0, "day")}`).join(", ")}>
                {years.map((y) => { const n = of.get(y)?.[c.id] || 0; return <Tip key={y} content={`${y}: ${plural(n, "day")}`}><i style={{ height: n ? Math.max(3, Math.min(20, (n / 252) * 20)) : 1 }} data-none={!n || undefined} /></Tip>; })}
              </span>}
            </td>
          </tr>
        ))}
      </tbody>
    </table></div>
  );
}

const STEP: Record<string, string> = { "1m": "1-minute", "5m": "5-minute", "15m": "15-minute", "30m": "30-minute", "60m": "60-minute" };

function Fact({ what, children }: { what: string; children: React.ReactNode }) {
  return <><dt>{what}</dt><dd>{children}</dd></>;
}

/** Which days of the option bids and offers are whole, in part or not there: one square a day. */
function useSnapshots(o: any) {
  return useMemo(() => {
    if (!o || o.resolution === "EOD") return null;
    const years = Array.from(new Set(o.daily_snapshots.map((x: any) => x.date.slice(0, 4)))) as string[], gone = new Set<string>(o.missing_sessions);
    return {
      height: years.length * 120 + 20,
      option: {
        tooltip: { formatter: (p: any) => `${date(p.value[0])}: ${p.value[1] === 0 ? "nothing stored" : plural(p.value[1], "time", "times") + " of the day"}` },
        visualMap: { show: false, min: 0, max: o.median_snapshots, inRange: { color: ["#e8705b", "#e2b93b", "#1f6f66", "#45b58f"] } },
        calendar: years.map((y, i) => ({ range: y, top: 24 + i * 120, left: 40, right: 10, cellSize: ["auto", 12], splitLine: { lineStyle: { color: "#0c0d10" } }, itemStyle: { color: "#191c22", borderColor: "#0c0d10" }, yearLabel: { color: C.muted, fontSize: 11 }, monthLabel: { color: C.muted, fontSize: 10 }, dayLabel: { color: C.faint, fontSize: 9 } })),
        series: years.map((y, i) => ({ type: "heatmap", coordinateSystem: "calendar", calendarIndex: i, data: [...o.daily_snapshots.filter((x: any) => x.date.startsWith(y)).map((x: any) => [x.date, x.n]), ...[...gone].filter((m) => m.startsWith(y)).map((m) => [m, 0])] })),
      },
    };
  }, [o]);
}

export function OneSymbol({ sym, made }: { sym: string; made: boolean }) {
  const d = useQuery({ queryKey: ["symbol", sym], queryFn: () => api.get<any>(`/api/data/symbols/${sym}`) });
  const bars = useQuery({ queryKey: ["candles", sym, "1d"], queryFn: () => api.get<any>(`/api/data/candles/${sym}?tf=1d`), enabled: !!d.data?.daily });
  const del = useMutation({ mutationFn: () => api.del(`/api/data/symbols/${sym}`), onSuccess: () => { refreshData(); toast.success(`The stored data of ${sym} was deleted.`); }, onError: (e: Error) => toast.error(`Nothing was deleted. ${e.message}`) });
  const x = d.data, o = x?.options, days = useSnapshots(o);
  const candles = useMemo(() => [{ type: "candles" as const, data: (bars.data?.bars || []).map((b: number[]) => ({ time: dailyTime(b[0]), open: b[1], high: b[2], low: b[3], close: b[4] })) }], [bars.data]);
  return (
    <>
      <h2 className="data-h">{made ? `${sym}, a simulated symbol` : `What the prices of ${sym} can answer today`}</h2>
      {!made && <Answers sym={sym} />}
      {d.isError && <Failed what={`The stored files of ${sym} could not be read.`} error={d.error} again={() => d.refetch()} />}
      {x && (
        <div className="data-two">
          {x.daily && <figure><figcaption>{sym}, day by day</figcaption><LWChart height={220} series={candles} /></figure>}
          <div>
            <h3>What is stored</h3>
            <dl className="data-facts">
              {x.daily && <Fact what="Days">{int(x.daily.sessions)}, {x.daily.missing_sessions ? <em>{int(x.daily.missing_sessions)} missing: {x.daily.missing_sample.map((m: string) => date(m)).join(", ")}</em> : "none missing"}</Fact>}
              {Object.entries(x.intraday || {}).map(([k, v]: any) => (
                <Fact key={k} what={`${STEP[k] ?? k} prices`}>{plural(v.sessions, "day")}, {int(v.bars)} bars{v.missing_sessions ? <em>, {int(v.missing_sessions)} missing</em> : ""}{v.incomplete_sessions ? <em>, {int(v.incomplete_sessions)} not whole</em> : ""}</Fact>
              ))}
              {o && <Fact what="Option bids and offers">{int(o.sessions)} of {int(o.expected_sessions)} days, {o.resolution === "EOD" ? "once a day at 16:00 New York time" : `every ${parseInt(o.resolution, 10)} minutes`}{o.missing_count ? <em>. Missing: {o.missing_sessions.slice(-8).map((m: string) => date(m)).join(", ")}{o.missing_count > 8 ? ` and ${int(o.missing_count - 8)} more` : ""}</em> : ""}</Fact>}
              {o && o.resolution !== "EOD" && o.snapshot_gaps.length > 0 && <Fact what="Days with gaps">{o.snapshot_gaps.map((g: any) => `${date(g.date)} (${g.snapshots} of ${g.expected})`).join(", ")}</Fact>}
              <Fact what="Its options">{x.meta.exercise === "european" ? "European exercise" : "American exercise"}, {x.meta.settlement === "cash" ? "settled in cash" : "settled in shares"}, {int(x.meta.multiplier)} a contract</Fact>
              {x.meta.vol_index && <Fact what="Volatility index">{x.meta.vol_index}</Fact>}
              {x.meta.extra?.price_adjustment && <Fact what="Splits">prices come adjusted from the provider and are shown as they were traded</Fact>}
              {x.iv_history && <Fact what="Implied volatility, worked out">{dateRange(x.iv_history.first, x.iv_history.last)}</Fact>}
            </dl>
            {x.daily?.closed_days > 0 && <p className="note warn" data-testid="closed-days">{plural(x.daily.closed_days, "daily row")} {x.daily.closed_days === 1 ? "lies on a day" : "lie on days"} the market was closed, {(x.daily.closed_sample ?? []).map((m: string) => date(m)).join(", ")}{x.daily.closed_days > 3 ? " among them" : ""}: day and month were probably exchanged when they were imported. Import the file again and take the earlier import out first: <Link to="/data?tab=import">Import</Link></p>}
            {x.meta.synthetic && <p className="note warn">A simulated market, made by a model. It is not history, and every result on it says so.</p>}
            {o?.resolution === "EOD" && <p className="note">Bids and offers of the close can price an entry or an exit at a close only. A time of day or a same-day option is refused on them.</p>}
          </div>
        </div>
      )}
      {x && <div className="folds">
        {days && <Fold plain q="Which days of the bids and offers are whole"><p className="note">Green: the whole day. Yellow: a part of it. Red: nothing.</p><EChart option={days.option as any} height={days.height} /></Fold>}
        <Fold plain q={`Where the prices of ${sym} came from`}>
          {(x.sources || []).length > 0 ? (
            <div className="tbl-x"><table className="tbl">
              <thead><tr><th>What</th><th>From</th><th>Step</th><th>Kind</th><th>Terms</th></tr></thead>
              <tbody>{x.sources.map((s: any, i: number) => <tr key={i}><th scope="row">{String(s.kind).startsWith("underlying") ? "Prices" : "Options"}</th><td>{s.provider}</td><td>{STEP[s.resolution] ?? (s.resolution === "1d" ? "daily" : s.resolution)}</td><td>{String(s.kind).startsWith("underlying") ? "price bars" : s.quote_type || "quotes"}</td><td className="wrap">{s.license || "not recorded"}</td></tr>)}</tbody>
            </table></div>
          ) : <p className="note">From {x.meta.provider || "a source that was not recorded"}.</p>}
          <p className="note">Version {x.dataset_version}, in {plural(x.files, "file")}.</p>
          <p className="note"><button className="lnk quiet" disabled={del.isPending} onClick={() => confirm(`Delete everything stored for ${sym}? This cannot be undone. Results that were calculated from it stay.`) && del.mutate()}>Delete everything stored for {sym}</button></p>
        </Fold>
      </div>}
    </>
  );
}

/* What is known about the futures data on this Mac: the stored series, what they can and cannot answer, when each session trades on
   the reader's own clock, and what a point is worth. Every figure is the server's (GET /api/futures/overview). */
import { dateRange, int, moneyTrade, num, plural } from "@/pages/v12/format";
import { type Overview, type StoredSeries } from "@/pages/v13/futures/api";
import { MY_ZONES, setMyZone, useMyZone, zoneWord } from "@/pages/v13/futures/common";
import { ImportForm } from "@/pages/v13/futures/ImportForm";
import "@/pages/v13/futures/futures.css";
import { clockName, elsewhere, NY } from "./forms";

const MONTH: Record<string, string> = { F: "January", G: "February", H: "March", J: "April", K: "May", M: "June", N: "July", Q: "August", U: "September", V: "October", X: "November", Z: "December" };
/** "NQZ2026" is "NQ, December 2026"; a joined history or a spot price keeps its own name. */
export function seriesName(s: { series_id: string; root: string; kind: string }): string {
  const m = /([FGHJKMNQUVXZ])(\d{4})$/.exec(s.series_id);
  return s.kind === "contract" && m ? `${s.root}, ${MONTH[m[1]]} ${m[2]}` : s.kind === "spot" ? `${s.root}, spot price` : `${s.root}, months joined together`;
}
const minutes = (res: string) => { const m = /^(\d+)([mhd])$/.exec(res); return m ? Number(m[1]) * { m: 1, h: 60, d: 1440 }[m[2] as "m" | "h" | "d"] : 1e9; };
const SOURCE: Record<string, string> = { cnbc: "CNBC sample", import: "your file", databento: "Databento" };

/** One line a series, with the bar sizes it is stored at; the finest speaks for it. */
export function groupSeries(series: StoredSeries[]): { best: StoredSeries; sizes: string }[] {
  const by = new Map<string, StoredSeries[]>();
  for (const s of series) { const k = `${s.provider}|${s.series_id}`; by.set(k, [...(by.get(k) ?? []), s]); }
  const rows = [...by.values()].map((xs) => {
    const own = [...xs].sort((a, b) => minutes(a.res) - minutes(b.res)), intra = own.filter((s) => s.res !== "1d").map((s) => minutes(s.res));
    return { best: own[0], sizes: [intra.length ? `${intra.join(", ")} min` : "", own.some((s) => s.res === "1d") ? "daily" : ""].filter(Boolean).join(" and ") };
  });
  const rank = (s: StoredSeries) => (s.res === "1d" ? 2 : 0) + (s.provider === "import" ? 0 : 1);
  return rows.sort((a, b) => rank(a.best) - rank(b.best) || a.best.root.localeCompare(b.best.root) || a.best.series_id.localeCompare(b.best.series_id));
}

export function Stored({ o }: { o: Overview }) {
  return (
    <div className="tbl-x"><table className="tbl" data-testid="futures-series-table">
      <thead><tr><th>Series</th><th>From</th><th>Bars</th><th className="r">Trading days</th><th>Dates</th><th>What was found</th></tr></thead>
      <tbody>
        {groupSeries(o.series).map(({ best: s, sizes }) => (
          <tr key={`${s.provider}${s.series_id}`}>
            <th scope="row">{seriesName(s)}<small>{s.series_id}</small></th>
            <td>{SOURCE[s.provider] ?? s.provider}</td>
            <td>{sizes}</td>
            <td className="r">{int(s.front_trade_dates ?? s.trade_dates)}</td>
            <td>{dateRange(s.front_from ?? s.first_trade_date, s.last_trade_date)}</td>
            <td className="wrap">{s.warnings.length ? s.warnings.map((w) => <span key={w}>{w}</span>) : "nothing to warn about"}{s.res === "1d" && <span>Daily bars only: no question here can use them.</span>}</td>
          </tr>
        ))}
      </tbody>
    </table></div>
  );
}

export function Limits({ o }: { o: Overview }) {
  return (
    <div className="fut-limits">
      {o.can.length > 0 && <><h3>They can answer</h3><ul data-testid="futures-can">{o.can.map((c) => <li key={c}>{c}</li>)}</ul></>}
      <h3>They cannot answer</h3>
      <ul data-testid="futures-cannot">{o.cannot.map((c) => <li key={c}>{c}</li>)}</ul>
    </div>
  );
}

export function Contracts({ o }: { o: Overview }) {
  return (
    <>
      <div className="tbl-x"><table className="tbl" data-testid="futures-instruments-table">
        <thead><tr><th>Contract</th><th className="r">One point</th><th className="r">Smallest step</th><th className="r">One step</th><th className="r">Commission a side, assumed</th><th>Priced from</th></tr></thead>
        <tbody>
          {o.instruments.map((i) => (
            <tr key={i.root}>
              <th scope="row">{i.root}<small>{i.name}</small></th>
              <td className="r">{moneyTrade(i.point_value)}</td><td className="r">{num(i.tick_size, 2)}</td><td className="r">{moneyTrade(i.tick_value)}</td><td className="r">{moneyTrade(i.commission_assumed_per_side)}</td>
              <td>{i.own_bars_stored ? "its own bars" : i.priced_from ? `${i.priced_from}’s bars, at its own point value` : "nothing stored"}</td>
            </tr>
          ))}
        </tbody>
      </table></div>
      <p className="note">Sizes as CME Group publishes them. The commission is an assumption, not a broker’s quote: each question can use your own.</p>
    </>
  );
}

const SPAN = 23 * 60;   // a trading day: 18:00 the evening before to 17:00, New York time
const since = (hhmm: string) => { const [h, m] = hhmm.split(":").map(Number); return (h * 60 + m - 18 * 60 + 1440) % 1440; };
/** The trading day the strip shows: today's while it is open, else the next one. Never a weekend. */
export function tradingDay(nowIso: string): string {
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", { timeZone: NY, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit" }).formatToParts(new Date(nowIso)).map((x) => [x.type, Number(x.value)]));
  const d = new Date(Date.UTC(p.year, p.month - 1, p.day + (p.hour >= 17 ? 1 : 0)));
  while (d.getUTCDay() % 6 === 0) d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString().slice(0, 10);
}

/** Each session on one trading day. The places are clock arithmetic for that date (London and Tokyo move against New York when only
    one of them changes its clocks), not data. */
export function Clocks({ o }: { o: Overview }) {
  const mine = useMyZone(), day = tradingDay(o.now_utc);
  const rows = o.sessions.filter((s) => s.key !== "eth" && s.key !== "rth").map((s) => {
    const ny = [elsewhere(day, s.start, s.start_zone, NY), elsewhere(day, s.end, s.end_zone, NY)], from = since(ny[0]);
    let to = since(ny[1]);
    if (to <= from) to = SPAN;
    return { s, ny, me: [elsewhere(day, s.start, s.start_zone, mine), elsewhere(day, s.end, s.end_zone, mine)], from, to };
  });
  const hours = Array.from({ length: 8 }, (_, i) => i * 180);
  const NAME: Record<string, string> = { asia: "Asia", london: "London", ny_morning: "New York morning", ny_afternoon: "New York afternoon" };
  return (
    <div data-testid="futures-clock">
      <table className="tbl fut-clock">
        <thead><tr><th>Session</th><th>Its own clock</th><th>New York</th>{mine !== NY && <th>{zoneWord(mine)}</th>}<th className="lane" aria-hidden><i>{hours.map((h) => <u key={h} style={{ left: `${(100 * h) / SPAN}%` }}>{String((18 + h / 60) % 24).padStart(2, "0")}</u>)}</i></th></tr></thead>
        <tbody>
          {rows.map(({ s, ny, me, from, to }) => (
            <tr key={s.key}>
              <th scope="row">{NAME[s.key] ?? s.key}</th>
              <td>{s.start} to {s.end}{s.start_zone === NY ? "" : ` ${clockName(s.start_zone)}`}</td><td>{ny[0]} to {ny[1]}</td>{mine !== NY && <td>{me[0]} to {me[1]}</td>}
              <td className="lane" aria-hidden><i><b style={{ left: `${(100 * from) / SPAN}%`, width: `${(100 * (to - from)) / SPAN}%` }} /></i></td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="note">
        On {new Date(`${day}T12:00:00Z`).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" })}. A trading day runs from 18:00 New York the evening before to 17:00, so Asia opens the evening before the day it counts for.{" "}
        <label data-testid="futures-my-zone">Your clock <select value={mine} onChange={(e) => setMyZone(e.target.value)} data-testid="futures-my-zone-select">
          {(MY_ZONES.some(([k]) => k === mine) ? MY_ZONES : [[mine, zoneWord(mine)] as [string, string], ...MY_ZONES]).map(([k, w]) => <option key={k} value={k}>{w}</option>)}
        </select></label>
      </p>
    </div>
  );
}

export const Import = ({ o }: { o: Overview }) => <ImportForm instruments={o.instruments} />;

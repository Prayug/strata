// V13: the named sessions on one trade date (18:00 New York the evening before to 17:00), each written in its own time zone.
// Positions are clock arithmetic for the date shown (daylight saving moves London and Tokyo against New York), not data.
import { SERIES, T } from "@/pages/v12/theme";
import { ZONE_WORD, type SessionDef } from "./api";
import { useMyZone, zoneWord } from "./common";

const NY = "America/New_York";
const SPAN = 23 * 60; // a CME equity-index trade date: 18:00 to 17:00 New York

function wall(ms: number, zone: string) {
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", { timeZone: zone, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" })
    .formatToParts(new Date(ms)).map((x) => [x.type, x.value]));
  return { y: +p.year, mo: +p.month, d: +p.day, h: +p.hour % 24, mi: +p.minute };
}

/** The instant of a wall-clock time `hhmm` on day (y, mo, d) in `zone`. */
function instant(y: number, mo: number, d: number, hhmm: string, zone: string): number {
  const [h, mi] = hhmm.split(":").map(Number);
  let guess = Date.UTC(y, mo - 1, d, h, mi);
  for (let i = 0; i < 2; i++) {
    const w = wall(guess, zone);
    const diff = Date.UTC(w.y, w.mo - 1, w.d, w.h, w.mi) - Date.UTC(y, mo - 1, d, h, mi);
    guess -= diff;
  }
  return guess;
}

/** Minutes from 18:00 New York (the trade date's open) to the instant, within 0..SPAN where it falls inside the trade date. */
function offset(ms: number): number {
  const w = wall(ms, NY);
  return (((w.h * 60 + w.mi) - 18 * 60) % 1440 + 1440) % 1440;
}

const nyHHMM = (ms: number) => { const w = wall(ms, NY); return `${String(w.h).padStart(2, "0")}:${String(w.mi).padStart(2, "0")}`; };
const zoneHHMM = (ms: number, z: string) => { const w = wall(ms, z); return `${String(w.h).padStart(2, "0")}:${String(w.mi).padStart(2, "0")}`; };

export function ClockStrip({ sessions, nowUtc }: { sessions: SessionDef[]; nowUtc: string }) {
  const now = Date.parse(nowUtc);
  const mine = useMyZone();  // your clock, a display setting: each window is also written in it (users r1 #70, #156)
  // the trade date that is open now, or the next one: a trade date is named by the New York day it ends on
  const wNow = wall(now, NY);
  const base = new Date(Date.UTC(wNow.y, wNow.mo - 1, wNow.d + ((wNow.h * 60 + wNow.mi) >= 17 * 60 ? 1 : 0)));
  const td = { y: base.getUTCFullYear(), mo: base.getUTCMonth() + 1, d: base.getUTCDate() };
  const tdName = base.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
  const lanes = sessions.filter((s) => s.key !== "eth").map((s, i) => {
    // a window is resolved inside the trade date: a start after 17:00 New York belongs to the evening before
    let a = instant(td.y, td.mo, td.d, s.start, s.start_zone);
    let b = instant(td.y, td.mo, td.d, s.end, s.end_zone);
    const open = instant(td.y, td.mo, td.d - 1, "18:00", NY);
    while (a >= open + SPAN * 60_000) { a -= 86_400_000; b -= 86_400_000; }
    while (a < open) { a += 86_400_000; b += 86_400_000; }
    const x0 = offset(a), x1 = Math.min(SPAN, x0 + (b - a) / 60_000);
    return { s, i, x0, x1, a, b };
  });
  const nowX = (() => { const open = instant(td.y, td.mo, td.d - 1, "18:00", NY); const m = (now - open) / 60_000; return m >= 0 && m <= SPAN ? m : null; })();
  const ticks = [0, 180, 360, 540, 720, 900, 1080, 1260, 1380];
  const tickLabel = (m: number) => { const h = (18 + Math.floor(m / 60)) % 24; return `${String(h).padStart(2, "0")}:00`; };
  return (
    <div className="fut-strip" data-testid="futures-clock" role="figure" aria-label={`The named sessions on the trade date of ${tdName}, in New York time`}>
      {lanes.map(({ s, i, x0, x1, a, b }) => (
        <div className="lane" key={s.key}>
          <div className="name">
            {s.words.replace(/^the /, "").replace(/ \(.*\)$/, "").replace(/^./, (c) => c.toUpperCase())}
            <small>{s.start}–{s.end} {ZONE_WORD[s.start_zone] ?? s.start_zone}{s.start_zone === NY ? "" : <> · {nyHHMM(a)}–{nyHHMM(b)} New York</>}
              {mine !== NY && mine !== s.start_zone ? <> · {zoneHHMM(a, mine)}–{zoneHHMM(b, mine)} {zoneWord(mine)}</> : ""}</small>
          </div>
          <div className="track" aria-hidden="true">
            <div className="span" style={{ left: `${(x0 / SPAN) * 100}%`, width: `${((x1 - x0) / SPAN) * 100}%`, background: SERIES[i % SERIES.length] }} />
            {nowX !== null && <div className="now" style={{ left: `${(nowX / SPAN) * 100}%` }} />}
          </div>
        </div>
      ))}
      <div className="axis" aria-hidden="true">
        <div />
        <div className="ticks">{ticks.map((m) => <span key={m} style={{ left: `${(m / SPAN) * 100}%` }}>{tickLabel(m)}</span>)}</div>
      </div>
      <p className="v12-chart-note">
        The trade date of {tdName}, from 18:00 New York the evening before to 17:00 (the daily break is 17:00–18:00). Each session is fixed in its own
        city's time, so its place against New York moves when one city changes its clocks and the other has not.
        {nowX !== null && <> The <span style={{ color: T.amber }}>amber line</span> is now.</>}
      </p>
    </div>
  );
}

export default ClockStrip;

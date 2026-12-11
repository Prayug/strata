// V13: pieces both futures result pages share: what the sample is, and what exactly was calculated.
import { useSyncExternalStore } from "react";
import { Prose, Section } from "@/pages/v12/ui";
import { dateRange, int, plural } from "@/pages/v12/format";
import type { FResult } from "./api";

export const LEFT_OUT_WORD: Record<string, string> = {
  no_bars: "no bars on that trade date", window_missing: "the window had no bars", window_incomplete: "the window was cut short (an early close or a gap)",
  windows_overlap: "the two windows overlap", holiday: "an exchange holiday", spans_roll: "the path crossed a roll", not_enough_history: "not enough earlier bars",
  not_aligned: "the two series had no bars at the same times", no_bar: "no bar near the moment asked", distance_unavailable: "the distance could not be worked out (no ATR yet)",
};

/** A futures price is index points, not dollars (F-307, F-329: NQ prices were written "$25,040.00"): two decimals, no sign of money. */
export function level(x: number | null | undefined): string {
  if (typeof x !== "number" || !Number.isFinite(x)) return "—";
  return x.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

const hm = (s: string | null | undefined) => (s ? s.slice(11, 16) : "—");
export const clockOf = hm;

/* ---------------------------------------------------------------- your own clock (users r1 #70, #156: a west-coast trader)
   One display setting, kept in this browser: the time zone shown beside the exchange's and New York's. It changes only how a moment
   is written on these pages; every window, entry time and figure is calculated in the zone the plan names, never in this one. */
export const MY_ZONES: [string, string][] = [["America/Los_Angeles", "Pacific"], ["America/Denver", "Mountain"], ["America/Chicago", "Chicago"],
  ["America/New_York", "New York"], ["Europe/London", "London"], ["Asia/Tokyo", "Tokyo"], ["UTC", "UTC"]];
const MY_ZONE_KEY = "strata.futures.myZone";
const zoneSubs = new Set<() => void>();
function browserZone(): string {
  try { return Intl.DateTimeFormat().resolvedOptions().timeZone || "America/New_York"; } catch { return "America/New_York"; }
}
function readMyZone(): string {
  try { return localStorage.getItem(MY_ZONE_KEY) || browserZone(); } catch { return browserZone(); }
}
export function setMyZone(z: string) {
  try { localStorage.setItem(MY_ZONE_KEY, z); } catch { /* private mode: the choice lasts this page only */ }
  zoneSubs.forEach((f) => f());
}
export function useMyZone(): string {
  return useSyncExternalStore((f) => { zoneSubs.add(f); return () => { zoneSubs.delete(f); }; }, readMyZone, readMyZone);
}
export const zoneWord = (z: string) => MY_ZONES.find(([k]) => k === z)?.[1] ?? z.split("/").pop()!.replace(/_/g, " ");
/** HH:MM of an ISO instant in `zone` (display only). */
export function zoneClock(iso: string | null | undefined, zone: string): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return new Intl.DateTimeFormat("en-GB", { timeZone: zone, hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(d);
}
/** "Pacific is 3 hours behind New York" on the day of `iso` (the gap moves when only one of the two changes its clocks). */
export function zoneGapWords(iso: string | null | undefined, zone: string): string {
  const ms = iso ? Date.parse(iso) : Date.now();
  const at = Number.isNaN(ms) ? Date.now() : ms;
  const mins = (z: string) => {
    const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", { timeZone: z, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" })
      .formatToParts(new Date(at)).map((x) => [x.type, x.value]));
    return Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour % 24, +p.minute) / 60_000;
  };
  const gap = (mins(zone) - mins("America/New_York")) / 60;
  if (gap === 0) return `${zoneWord(zone)} time is New York time`;
  const n = Math.abs(gap);
  return `${zoneWord(zone)} is ${n % 1 ? n.toFixed(1) : n} hour${n === 1 ? "" : "s"} ${gap < 0 ? "behind" : "ahead of"} New York`;
}
export function ZonePicker({ at }: { at?: string | null }) {
  const z = useMyZone();
  const opts = MY_ZONES.some(([k]) => k === z) ? MY_ZONES : [[z, zoneWord(z)] as [string, string], ...MY_ZONES];
  return (
    <p className="v12-under" data-testid="futures-my-zone">
      <label>Your clock:{" "}
        <select value={z} onChange={(e) => setMyZone(e.target.value)} data-testid="futures-my-zone-select">
          {opts.map(([k, w]) => <option key={k} value={k}>{w}</option>)}
        </select>
      </label>{" "}
      Times are written in the zone each one names; your clock is added beside them ({zoneGapWords(at, z)}{at ? " on that date" : " today"}). It
      changes only how times are written here, never a calculation.
    </p>
  );
}

export function SampleSection({ r }: { r: FResult }) {
  const s = r.series || {};
  const lim: string[] = Array.isArray(s.limitations) ? s.limitations : [];
  return (
    <Section q="What is the sample?" testid="futures-sample-section"
      lede={`${s.id ?? r.symbol} from ${s.provider ?? "an unknown provider"}, ${s.res ?? ""} bars, trade dates ${dateRange(r.period?.first, r.period?.last)}.`}>
      <Prose>
        <ul className="v12-plainlist">
          <li>
            {int(r.sample.in_period)} trade dates in the period{r.sample.used !== r.sample.in_period ? `, ${int(r.sample.used)} of them used` : ""}.{" "}
            {/* the threshold is the server's (strata.futures.run.SHORT_HISTORY_DATES, 250); it was written here by hand as 60 */}
            {r.sample.short_history ? `Short history: ${int(r.sample.in_period)} trade dates, where a year is about ${int(r.sample.short_history_dates ?? 250)}, so this shows how the rule behaved in these weeks, not that it works.`
              : "It covers only these trade dates: what happened then, not what usually happens."}
          </li>
          {s.kind === "contract" && s.front_from && <li>One dated contract ({s.contract}), used from {s.front_from}, when it became the front month.</li>}
          {s.priced_from && <li>Priced from {s.priced_from} bars, scaled by the point value: the micro contract's own bars are not stored.</li>}
          {r.finer?.used && <li>Where one bar reached both the stop and a target, the {r.finer.res} bars of the same contract were used to settle which came first.</li>}
          {/* users r2 A14: Strata reads a short session from the bars, not from an exchange calendar, so it is not called an early close */}
          {(r.quality?.short_sessions ?? 0) > 0 && <li>{plural(r.quality!.short_sessions, "trade date")} in the period end before 17:00 New York (an early close, a halt, the unfinished last date, or bars the file does not hold); Strata reads this from the bars, not from an exchange calendar.</li>}
          {(r.quality?.warnings ?? []).map((w) => <li key={w} className="ex">{w}</li>)}
          {lim.map((w) => <li key={w} className="ex">The source: {w}.</li>)}
        </ul>
      </Prose>
    </Section>
  );
}

export function CalculatedSection({ r, withheld = false }: { r: FResult; withheld?: boolean }) {
  // a withheld result shows none of its unconfirmed figures: a note holding a figure is left out (the plan's own inputs stay)
  const notes = (r.notes ?? []).filter((n) => !withheld || !/\d/.test(n));
  return (
    <Section q="What exactly was calculated?" testid="futures-calculated" ruled>
      <Prose>
        {r.reading && <p className="v12-answer" style={{ fontSize: 17 }}>{r.reading}</p>}
        {/* users r2 B5: each distance of the plan in dollars a contract, for the contract and its mini or micro (the server's words) */}
        {(r.distance_dollars ?? []).length > 0 && <><p className="v12-under">The plan's distances in dollars:</p><ul className="v12-plainlist" data-testid="futures-distance-dollars">{r.distance_dollars!.map((d) => <li key={d.part}>{d.words}.</li>)}</ul></>}
        {(r.assumptions ?? []).length > 0 && <><p className="v12-under">Assumptions:</p><ul className="v12-plainlist">{r.assumptions!.map((a) => <li key={a}>{a}</li>)}</ul></>}
        {(r.conventions ?? []).length > 0 && <ul className="v12-plainlist" style={{ marginTop: 14 }}>{r.conventions!.map((c) => <li key={c} className="ex">{c}</li>)}</ul>}
        {notes.length > 0 && <ul className="v12-plainlist" style={{ marginTop: 14 }}>{notes.map((c) => <li key={c} className="ex">{c}</li>)}</ul>}
        <p className="v12-under" data-testid="futures-check">
          {r.check.agree ? "Confirmed: " : "Not confirmed: "}{r.check.method}
          {/* users r2 A14: the server says "66 trades × 2 conventions, 132 compared" (an older server: the bare count) */}
          {r.check.agree && !withheld && r.check.trades_compared ? ` (${r.check.trades_compared_words ?? `${int(r.check.trades_compared)} trades compared`}, ${int(r.check.differences_total ?? 0)} differences).` : ""}
          <small>Result {r.result_id}, engine {String(r.engine_version ?? "")}.</small>
        </p>
      </Prose>
    </Section>
  );
}

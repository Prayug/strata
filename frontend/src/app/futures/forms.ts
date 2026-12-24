/* The four questions the Futures page asks by itself: what each one's fields are, the plan they make, the sentence that says it, and
   what a distance is in dollars. The choices are plain text, as they stand in the page's address; a choice left at its default is
   not written there. Nothing here works out a result: the plan is checked and calculated by the engine. */
import { listed } from "@/pages/v12/format";
import type { Instrument, Overview, SessionDef } from "./api";
import type { Plan } from "../plan/send";

export type FormId = "first" | "sessions" | "break" | "test";
export type Values = Record<string, string>;
export const FORMS: [FormId, string][] = [["first", "Target or stop first"], ["sessions", "Asia, London, New York"], ["break", "After a breakout"], ["test", "Test a trade"]];

export const NY = "America/New_York";
export const CLOCKS: [string, string][] = [[NY, "New York"], ["America/Los_Angeles", "Pacific"], ["Europe/London", "London"], ["Asia/Tokyo", "Tokyo"]];
export const clockName = (zone: string) => CLOCKS.find(([z]) => z === zone)?.[1] ?? zone.split("/").pop()!.replace(/_/g, " ");
export const SESSIONS: [string, string][] = [["asia", "Asia"], ["london", "London"], ["ny_morning", "New York morning"], ["ny_afternoon", "New York afternoon"]];
export const WEEKDAYS: [string, string][] = [["mon", "Mon"], ["tue", "Tue"], ["wed", "Wed"], ["thu", "Thu"], ["fri", "Fri"]];
export const SIDES: [string, string][] = [["long", "Long"], ["short", "Short"], ["random", "Coin flip"]];
export const RANGES: [string, string][] = [["ny", "New York's first minutes"], ["london", "The London session"], ["asia", "The Asia session"]];
export const BACK: [string, string][] = [["opposite_extreme", "The other end of the range"], ["midpoint", "The middle of the range"], ["distance", "A distance I set"]];

/** What each form starts from. An empty one is optional: no date (every stored day), no commission (the assumption). */
const DEFAULTS: Record<FormId, Values> = {
  first: { side: "long", at: "09:30", clock: NY, target: "40", stop: "20", until: "16:00" },
  sessions: { windows: "asia,london,ny_morning,ny_afternoon" },
  break: { range: "ny", mins: "30", breaks: "either", go: "20", back: "opposite_extreme", backby: "20", begin: "break_bar", until: "16:00" },
  test: { side: "long", at: "09:30", clock: NY, target: "40", stop: "20", until: "16:00", contracts: "1", fee: "", slip: "1" },
};
const SHARED: Values = { from: "", to: "", bars: "1", days: "", seed: "1" };
const EVERY: Values = Object.assign({}, ...Object.values(DEFAULTS));   // a form reads any field; one of another form stands at its own default
/** The fields that belong to a form. */
export const keysOf = (form: FormId) => ["symbol", ...Object.keys(SHARED), ...Object.keys(DEFAULTS[form])];

/* What a plan on a contract reads when it names no series, as the server chooses it (`plans_read`): what a form offers is what a plan gets. A bar
   size may come from another series than the others, with other dates. */
const readsOf = (o: Overview, symbol: string) => (o.plans_read ?? []).filter((r) => r.root === symbol);

/** The contracts that can be asked about: those with bars of their own, then the micros that are priced from one of them. */
export function symbolsOf(o: Overview): { root: string; from: string | null }[] {
  const all = [...new Map((o.plans_read ?? []).map((r) => [r.root, { root: r.root, from: r.priced_from }])).values()];
  return [...all.filter((s) => !s.from), ...all.filter((s) => s.from)];
}
/** The bar sizes that can be asked for. */
export const barSizes = (o: Overview, symbol: string): number[] => [...new Set(readsOf(o, symbol).flatMap((r) => r.bar_minutes))].sort((a, b) => a - b);

/** The first and the last trade date that can be asked about at a bar size. `named`: they are all from before the contract was the front month,
    so a plan reads them only when it says from when. */
export function spanOf(o: Overview, symbol: string, bars?: string): { first: string; last: string; dates: number; named: boolean } | null {
  const rows = readsOf(o, symbol), r = rows.find((x) => x.bar_minutes.includes(Number(bars))) ?? rows[0];
  return r ? { first: r.first, last: r.last, dates: r.trade_dates, named: r.start_needed } : null;
}

export function defaultsOf(form: FormId, o: Overview | undefined): Values {
  const roots = o ? symbolsOf(o).map((s) => s.root) : [], symbol = roots.includes("NQ") ? "NQ" : roots[0] ?? "NQ";
  const sizes = o ? barSizes(o, symbol) : [];
  return { ...EVERY, ...SHARED, ...(sizes.length ? { bars: String(sizes[0]) } : {}), ...DEFAULTS[form], symbol };
}

/** The values of a form: what the address says, and the defaults for the rest. */
export function valuesOf(form: FormId, params: URLSearchParams, o: Overview | undefined): Values {
  const base = defaultsOf(form, o);
  const out = Object.fromEntries(Object.entries(base).map(([k, v]) => [k, params.has(k) ? params.get(k)! : v]));
  // an optional value emptied on purpose is written "none"
  for (const k of ["target", "stop"]) if (form === "test" && out[k] === "none") out[k] = "";
  return out;
}
/** What the address holds for a changed field: nothing when it is back at its default. */
export function inAddress(form: FormId, o: Overview | undefined, key: string, value: string): string | null {
  if (value === defaultsOf(form, o)[key]) return null;
  return value === "" && (key === "target" || key === "stop") ? "none" : value;
}

/** A number as typed; a comma marks thousands ("1,250") and nothing else: "12,5" is no number, so that it is never taken for 125. */
export const num = (s: string) => { const t = s.trim(), n = Number(/,/.test(t) && /^-?\d{1,3}(,\d{3})+(\.\d*)?$/.test(t) ? t.replace(/,/g, "") : t); return t !== "" && Number.isFinite(n) ? n : null; };
const isClock = (s: string) => /^([01]?\d|2[0-3]):[0-5]\d$/.test(s.trim());
const clock = (s: string) => s.trim().padStart(5, "0");
export const add = (hhmm: string, minutes: number) => { const [h, m] = hhmm.split(":").map(Number), t = (h * 60 + m + minutes + 1440) % 1440; return `${String(Math.floor(t / 60)).padStart(2, "0")}:${String(t % 60).padStart(2, "0")}`; };

const DAY_MINUTES = 390;

/** Which fields do not read as what they should be, with what to write instead. The engine checks everything else. */
export function unread(form: FormId, v: Values): Record<string, string> {
  const out: Record<string, string> = {};
  const time = (k: string) => { if (!isClock(v[k])) out[k] = "Write a time such as 09:30"; };
  const above = (k: string, optional = false) => { const n = num(v[k]); if (!(optional && v[k].trim() === "") && !(n !== null && n > 0)) out[k] = optional ? "A number above 0, or empty for none" : "A number above 0"; };
  const whole = (k: string, least: number) => { const n = num(v[k]); if (n === null || !Number.isInteger(n) || n < least) out[k] = `A whole number, ${least} or more`; };
  if (form === "first" || form === "test") { time("at"); time("until"); above("target", form === "test"); above("stop", form === "test"); if (v.side === "random") whole("seed", 0); }
  if (form === "break") {
    time("until"); above("go"); if (v.back === "distance") above("backby");
    if (v.range === "ny" && !((num(v.mins) ?? 0) >= 1 && num(v.mins)! <= DAY_MINUTES && Number.isInteger(num(v.mins)))) out.mins = `A whole number from 1 to ${DAY_MINUTES}, the minutes from 09:30 to 16:00`;
  }
  if (form === "sessions" && !v.windows) out.windows = "Choose at least one session";
  if (form === "test") { whole("contracts", 1); whole("slip", 0); const n = num(v.fee); if (v.fee.trim() !== "" && (n === null || n < 0)) out.fee = "Dollars, 0 or more"; }
  for (const k of Object.keys(out)) if (/^\d+,\d+$/.test(v[k].trim())) out[k] = `Write ${v[k].trim().replace(",", ".")}`;
  return out;
}

const moment = (hhmm: string, zone: string) => (zone === NY ? clock(hhmm) : { clock: clock(hhmm), zone });
const RANGE_END: Record<string, any> = { asia: { clock: "15:00", zone: "Asia/Tokyo" }, london: { clock: "13:00", zone: "Europe/London" } };

/** The plan these fields make. */
export function planOf(form: FormId, v: Values): Plan {
  const period = { ...(v.from ? { start: v.from } : {}), ...(v.to ? { end: v.to } : {}) };
  const head = { symbol: v.symbol, bar_minutes: Number(v.bars), ...(Object.keys(period).length ? { period } : {}), ...(v.days ? { weekdays: v.days.split(",") } : {}) };
  const seed = v.side === "random" ? { seed: num(v.seed) ?? 0 } : {};
  if (form === "test") {
    const costs = { ...(num(v.fee) !== null ? { commission_per_side: num(v.fee) } : {}), ...(num(v.slip) !== 1 ? { slippage_ticks: num(v.slip) } : {}) };
    return {
      kind: "futures_backtest", ...head, entry: { type: "at_time", at: moment(v.at, v.clock) }, direction: v.side, ...seed,
      exits: { ...(num(v.stop) !== null ? { stop: num(v.stop) } : {}), ...(num(v.target) !== null ? { targets: [{ distance: num(v.target) }] } : {}), flat_at: clock(v.until) },
      size: { contracts: num(v.contracts) }, ...(Object.keys(costs).length ? { costs } : {}),
    };
  }
  if (form === "sessions") return { kind: "futures_study", ...head, measure: { type: "sessions", windows: v.windows.split(",").filter(Boolean) } };
  if (form === "break") {
    const end = v.range === "ny" ? add("09:30", num(v.mins) ?? 30) : RANGE_END[v.range];
    return {
      kind: "futures_study", ...head,
      measure: { type: "level_break", of: v.range === "ny" ? { start: "09:30", end } : v.range, side: v.breaks, watch: { start: end, end: clock(v.until) }, continuation: num(v.go), reversal_to: v.back, ...(v.back === "distance" ? { reversal: num(v.backby) } : {}), ...(v.begin === "after_break_bar" ? { start: v.begin } : {}) },
    };
  }
  return {
    kind: "futures_study", ...head, ...seed,
    measure: { type: "first_passage", entries: { type: "at_time", at: moment(v.at, v.clock) }, target: num(v.target), stop: num(v.stop), side: v.side, horizon: { until: clock(v.until) } },
  };
}

/** The same plan as it can be asked of what is stored: dates from before the contract was the front month are read only by a plan that says from when. */
export function askedOf(form: FormId, v: Values, o: Overview): Plan {
  const span = spanOf(o, v.symbol, v.bars);
  return planOf(form, span?.named && !v.from ? { ...v, from: span.first } : v);
}

/** The field a refusal is about, so that it is said beside it. */
export function fieldOf(form: FormId, path: string): string | null {
  const table: [RegExp, string][] = [[/entries|entry/, "at"], [/horizon|flat_at/, "until"], [/target/, "target"], [/stop/, "stop"], [/bar_minutes/, "bars"], [/period.*end/, "to"], [/period/, "from"], [/symbol|series/, "symbol"],
    [/size/, "contracts"], [/commission/, "fee"], [/slippage/, "slip"], [/continuation/, "go"], [/reversal/, "back"], [/watch/, "until"], [/\.of/, form === "break" ? "range" : "windows"], [/windows/, "windows"], [/seed/, "seed"], [/weekdays/, "days"]];
  return table.find(([re]) => re.test(path))?.[1] ?? null;
}

const points = (s: string) => `${s.trim()} point${num(s) === 1 ? "" : "s"}`;
const timeWords = (v: Values) => `${clock(v.at)}${v.clock === NY ? "" : ` ${clockName(v.clock)} time`}`;
/** The end is on New York's clock; beside an entry on another one that is said. */
const endWords = (v: Values) => `${clock(v.until)}${v.clock === NY ? "" : " New York"}`;

const DAY_NAMES = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"], dayAt = (v: Values) => v.days.split(",").map((d) => WEEKDAYS.findIndex(([k]) => k === d) + 1).filter((i) => i > 0);
// a Sunday, Monday and Tuesday of winter and of summer: the clocks of two cities are further apart in one half of the year than in the other
const WEEKS = [["2026-01-04", "2026-01-05", "2026-01-06"], ["2026-07-05", "2026-07-06", "2026-07-07"]];
/** The weekdays chosen for an entry made on another day than the trading day it belongs to: that begins at 18:00 New York the evening before, so "Mon" with an
    entry at 18:30 is entered on Sunday evenings, and at 05:00 on Tokyo's clock on Tuesday mornings. Null when no weekday is chosen, or when the entry falls on
    the day itself on the clock it is given on. */
export function eveningsOf(v: Values): string | null {
  const days = dayAt(v);
  if (!days.length || !isClock(v.at)) return null;
  const at = clock(v.at);
  const other = WEEKS.some(([sunday]) => instant(sunday, at, v.clock) >= instant(sunday, "18:00", NY)) ? -1 : WEEKS.some(([, monday, tuesday]) => instant(tuesday, at, v.clock) < instant(monday, "17:00", NY)) ? 1 : 0;
  return other ? `on ${listed(days.map((d) => DAY_NAMES[d + other]))} ${other > 0 ? "mornings" : at < "18:00" ? "afternoons" : "evenings"} (${listed(days.map((d) => `${DAY_NAMES[d]}’s`))} trading day${days.length > 1 ? "s" : ""})` : null;
}
/** Where the Asia session of the weekdays chosen lies: a trading day begins with it. Null when every day is asked, or no Asia session. */
export function asiaOf(form: FormId, v: Values): string | null {
  const days = dayAt(v), asked = form === "sessions" ? v.windows.split(",").includes("asia") : form === "break" && v.range === "asia";
  return days.length && asked ? `${listed(days.map((d) => `${DAY_NAMES[d]}’s`))} Asia session${days.length > 1 ? "s begin" : " begins"} on ${listed(days.map((d) => DAY_NAMES[d - 1]))} evening${days.length > 1 ? "s" : ""} in New York` : null;
}
/** What stands beside the choice of weekdays: the evenings or mornings an entry is made on, those of New York where only its clock shows another day (09:00 in
    Tokyo, as the result's title says it), or the evening the Asia session begins on. Before a weekday is chosen, what "Mon" would be. */
export function besideDays(form: FormId, v: Values): string | null {
  if (form !== "first" && form !== "test") return asiaOf(form, v);
  const days = dayAt({ ...v, days: v.days || "mon" }), own = eveningsOf({ ...v, days: v.days || "mon" })?.slice(3), at = isClock(v.at) ? clock(v.at) : null;
  const there = !own && at !== null && WEEKS.some(([sunday, monday]) => { const t = instant(monday, at, v.clock); return t >= instant(sunday, "18:00", NY) && t < instant(monday, "00:00", NY); });
  const said = own ?? (there ? `${listed(days.map((d) => DAY_NAMES[d - 1]))} evenings in New York (${listed(days.map((d) => `${DAY_NAMES[d]}’s`))} trading day${days.length > 1 ? "s" : ""})` : null);
  return said && (v.days ? said : `Mon means ${said}`);
}
/** " on Mondays and Fridays", with the entry's own evenings where it is made before midnight; nothing when every day is asked. */
const daysOf = (form: FormId, v: Values) => { const days = dayAt(v), eve = form === "first" || form === "test" ? eveningsOf(v) : null; return eve ? ` ${eve}` : days.length ? ` on ${listed(days.map((d) => `${DAY_NAMES[d]}s`))}` : ""; };

/** The question the fields ask, as a person would say it. It is also what the answer is filed under. */
export function sentence(form: FormId, v: Values): string {
  const s = v.symbol, on = daysOf(form, v), asked = (q: string) => (on ? `${on.slice(1, 2).toUpperCase()}${on.slice(2)}, ${q}` : `${q.slice(0, 1).toUpperCase()}${q.slice(1)}`);
  if (form === "sessions") {
    const names = v.windows.split(",").filter(Boolean).map((k) => SESSIONS.find(([w]) => w === k)?.[1] ?? k);
    return asked(names.length > 1 ? `which session moves ${s} more: ${names.slice(0, -1).join(", ")} or ${names[names.length - 1]}?` : `how far does ${s} move in ${names[0] ? `the ${names[0]} session` : "a session"}?`);
  }
  if (form === "break") {
    const of = v.range === "ny" ? `the first ${v.mins} minutes from 09:30` : v.range === "asia" ? "the Asia session" : "the London session";
    const side = v.breaks === "high" ? "the high of" : v.breaks === "low" ? "the low of" : "either end of";
    const back = v.back === "opposite_extreme" ? "the other end" : v.back === "midpoint" ? "the middle" : `${points(v.backby)} back inside`;
    return asked(`when ${s} breaks ${side} ${of}, does it go ${points(v.go)} further before it is back at ${back}?`).replace(`back at ${points(v.backby)} back`, `${points(v.backby)} back`);
  }
  const side = v.side === "random" ? "long or short by a coin flip" : v.side;
  if (form === "test") {
    const outs = [v.stop.trim() && `a ${v.stop.trim()}-point stop`, v.target.trim() && `a ${v.target.trim()}-point target`].filter(Boolean) as string[];
    return `What would ${v.contracts} ${s} contract${num(v.contracts) === 1 ? "" : "s"} have made, ${side} at ${timeWords(v)}${on || " every day"}${outs.length ? ` with ${listed(outs)}` : ""}, flat by ${endWords(v)}?`;
  }
  if (v.side === "long") return `From ${timeWords(v)}${on}, does ${s} go ${v.target.trim()} points up before ${v.stop.trim()} down, by ${endWords(v)}?`;
  if (v.side === "short") return `From ${timeWords(v)}${on}, does ${s} go ${v.target.trim()} points down before ${v.stop.trim()} up, by ${endWords(v)}?`;
  return `From ${timeWords(v)}${on}, how often does ${s} go ${v.target.trim()} points one way before ${v.stop.trim()} the other, by ${endWords(v)}${v.side === "random" ? ", the side chosen by a coin flip" : ", long and short each by itself"}?`;
}

/* ------------------------------------------------------------------------------------------------ dollars */
/** A distance as the contract can have it: the nearest step of its price, half a step up, one step at least (the engine's own rule). */
export const inSteps = (points: number, tick: number) => Number((Math.max(1, Math.floor(points / tick + 0.5 + 1e-9)) * tick).toFixed(10));
export interface Dollars { target: number | null; stop: number | null; won: number | null; lost: number | null; even: number | null; fee: number; slip: number; assumed: boolean }
/** What the distances are worth, for the contracts asked: at the target and at the stop, before and after what the trade costs, and
    how often the target must come first to pay for the stops. The engine's own rules: both distances count from the filled entry,
    a commission is paid each way, a stop fills `slip` worse than its price and a target at its price. */
export function dollarsOf(form: FormId, v: Values, i: Instrument | undefined): Dollars | null {
  if (!i || (form !== "first" && form !== "test")) return null;
  const steps = (x: number | null) => (x === null || x <= 0 ? null : inSteps(x, i.tick_size)), n = form === "test" ? num(v.contracts) ?? 0 : 1, t = steps(num(v.target)), s = steps(num(v.stop));
  const fee = (form === "test" ? num(v.fee) ?? i.commission_assumed_per_side : 0) * 2 * n, slip = (form === "test" ? num(v.slip) ?? 0 : 0) * i.tick_value * n;
  const target = t === null ? null : t * i.point_value * n, stop = s === null ? null : s * i.point_value * n;
  const won = target === null ? null : target - fee, lost = stop === null ? null : stop + fee + slip;
  return { target, stop, won, lost, even: won !== null && won > 0 && lost !== null ? (100 * lost) / (won + lost) : null, fee, slip, assumed: form === "test" && v.fee.trim() === "" };
}

/* ------------------------------------------------------------------------------------------------ clocks */
const DIALS = new Map<string, Intl.DateTimeFormat>();   // making one takes a hundred times as long as reading it
function parts(ms: number, zone: string): Record<string, number> {
  if (!DIALS.has(zone)) DIALS.set(zone, new Intl.DateTimeFormat("en-US", { timeZone: zone, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }));
  return Object.fromEntries(DIALS.get(zone)!.formatToParts(new Date(ms)).map((p) => [p.type, Number(p.value)]));
}
/** The moment a city's clock shows a time on a date, in milliseconds. */
export function instant(date: string, hhmm: string, zone: string): number {
  const [y, mo, d] = date.split("-").map(Number), [h, mi] = hhmm.split(":").map(Number);
  let at = Date.UTC(y, mo - 1, d, h, mi);
  for (let i = 0; i < 2; i++) { const w = parts(at, zone); at -= Date.UTC(w.year, w.month - 1, w.day, w.hour % 24, w.minute) - Date.UTC(y, mo - 1, d, h, mi); }
  return at;
}
/** A clock time of one city on a date, read on another city's clock. */
export function elsewhere(date: string, hhmm: string, from: string, to: string): string {
  const w = parts(instant(date, hhmm, from), to);
  return `${String(w.hour % 24).padStart(2, "0")}:${String(w.minute).padStart(2, "0")}`;
}
/** When a session begins and ends on a trade date, in unix seconds; the server says its clock times. The whole trading day begins the
    evening before and is not one of these. */
export function windowOf(s: SessionDef | undefined, date: string): [number, number] | null {
  return !s || s.key === "eth" ? null : [instant(date, s.start, s.start_zone) / 1000, instant(date, s.end, s.end_zone) / 1000];
}
const CLOCK_NOTES = new Map<string, string | null>();   // every weekday of the period is looked at: once for each question, not at each keystroke
/** The same moment on the other clock that matters, over the dates asked: "3:00 New York", and on how many dates it was not
    because one city had changed its clocks and the other had not. */
export function otherClock(hhmm: string, zone: string, first: string, last: string): string | null {
  if (!isClock(hhmm)) return null;
  const key = [hhmm, zone, first, last].join(), known = CLOCK_NOTES.get(key);
  if (known !== undefined) return known;
  const to = zone === NY ? "America/Los_Angeles" : NY, seen = new Map<string, number>();
  const end = Date.parse(`${last}T12:00:00Z`);
  for (let t = Date.parse(`${first}T12:00:00Z`); t <= end; t += 86_400_000) {
    if (new Date(t).getUTCDay() % 6 === 0) continue;
    const c = elsewhere(new Date(t).toISOString().slice(0, 10), clock(hhmm), zone, to);
    seen.set(c, (seen.get(c) ?? 0) + 1);
  }
  const by = [...seen].sort((a, b) => b[1] - a[1]), say = (c: string) => c.replace(/^0/, "");
  const said = by.length ? `${say(by[0][0])} ${clockName(to)}${by.slice(1).map(([c, n]) => `; ${say(c)} on ${n} day${n === 1 ? "" : "s"}`).join("")}` : null;
  CLOCK_NOTES.set(key, said);
  return said;
}

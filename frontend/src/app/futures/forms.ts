/* The four questions the Futures page asks by itself: what each one's fields are, the plan they make, the sentence that says it, and
   what a distance is in dollars. The choices are plain text, as they stand in the page's address; a choice left at its default is
   not written there. Nothing here works out a result: the plan is checked and calculated by the engine. */
import type { Instrument, Overview, SessionDef, StoredSeries } from "@/pages/v13/futures/api";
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
  break: { range: "ny", mins: "30", breaks: "either", go: "20", back: "opposite_extreme", backby: "20", until: "16:00" },
  test: { side: "long", at: "09:30", clock: NY, target: "40", stop: "20", until: "16:00", contracts: "1", fee: "", slip: "1" },
};
const SHARED: Values = { from: "", to: "", bars: "1", days: "", seed: "1" };
const EVERY: Values = Object.assign({}, ...Object.values(DEFAULTS));   // a form reads any field; one of another form stands at its own default
/** The fields that belong to a form. */
export const keysOf = (form: FormId) => ["symbol", ...Object.keys(SHARED), ...Object.keys(DEFAULTS[form])];

/** The bars a question can be asked on: intraday bars of a dated contract, or the owner's own joined history. */
export const usable = (s: StoredSeries) => s.res !== "1d" && (s.kind === "contract" || s.provider === "import");
const minutesOf = (res: string) => { const m = /^(\d+)([mh])$/.exec(res); return m ? Number(m[1]) * (m[2] === "h" ? 60 : 1) : NaN; };

/** The contracts that can be asked about: those with bars of their own, then the micros that are priced from one of them. */
export function symbolsOf(o: Overview): { root: string; from: string | null }[] {
  const held = new Set(o.series.filter(usable).map((s) => s.root));
  const own = o.instruments.filter((i) => held.has(i.root)).map((i) => ({ root: i.root, from: null as string | null }));
  return [...own, ...o.instruments.filter((i) => !held.has(i.root) && i.mini && held.has(i.mini)).map((i) => ({ root: i.root, from: i.mini }))];
}
/** The series of a contract, the finest bars first. */
export function barsOf(o: Overview, symbol: string): StoredSeries[] {
  const root = symbolsOf(o).find((s) => s.root === symbol)?.from ?? symbol;
  return o.series.filter((s) => usable(s) && s.root === root).sort((a, b) => minutesOf(a.res) - minutesOf(b.res) || (b.front_trade_dates ?? b.trade_dates) - (a.front_trade_dates ?? a.trade_dates));
}
/** The bar sizes that can be asked for: stored ones and whole multiples of them. */
export function barSizes(o: Overview, symbol: string): number[] {
  const held = [...new Set(barsOf(o, symbol).map((s) => minutesOf(s.res)).filter(Number.isFinite))];
  return [1, 2, 3, 5, 10, 15, 30, 60].filter((n) => held.some((h) => n % h === 0));
}
/** The first and the last trade date that can be asked about. */
export function spanOf(o: Overview, symbol: string): { first: string; last: string; dates: number } | null {
  const s = barsOf(o, symbol)[0], first = s?.front_from ?? s?.first_trade_date, last = s?.last_trade_date;
  return first && last ? { first, last, dates: s.front_trade_dates ?? s.trade_dates } : null;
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

const num = (s: string) => { const n = Number(s.replace(/,/g, "").trim()); return s.trim() !== "" && Number.isFinite(n) ? n : null; };
const isClock = (s: string) => /^([01]?\d|2[0-3]):[0-5]\d$/.test(s.trim());
const clock = (s: string) => s.trim().padStart(5, "0");
export const add = (hhmm: string, minutes: number) => { const [h, m] = hhmm.split(":").map(Number), t = (h * 60 + m + minutes + 1440) % 1440; return `${String(Math.floor(t / 60)).padStart(2, "0")}:${String(t % 60).padStart(2, "0")}`; };

/** Which fields do not read as what they should be, with what to write instead. The engine checks everything else. */
export function unread(form: FormId, v: Values): Record<string, string> {
  const out: Record<string, string> = {};
  const time = (k: string) => { if (!isClock(v[k])) out[k] = "Write a time such as 09:30"; };
  const above = (k: string, optional = false) => { const n = num(v[k]); if (!(optional && v[k].trim() === "") && !(n !== null && n > 0)) out[k] = optional ? "A number above 0, or empty for none" : "A number above 0"; };
  const whole = (k: string, least: number) => { const n = num(v[k]); if (n === null || !Number.isInteger(n) || n < least) out[k] = `A whole number, ${least} or more`; };
  if (form === "first" || form === "test") { time("at"); time("until"); above("target", form === "test"); above("stop", form === "test"); if (v.side === "random") whole("seed", 0); }
  if (form === "break") { time("until"); above("go"); if (v.range === "ny") whole("mins", 1); if (v.back === "distance") above("backby"); }
  if (form === "sessions" && !v.windows) out.windows = "Choose at least one session";
  if (form === "test") { whole("contracts", 1); whole("slip", 0); const n = num(v.fee); if (v.fee.trim() !== "" && (n === null || n < 0)) out.fee = "Dollars, 0 or more"; }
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
      measure: { type: "level_break", of: v.range === "ny" ? { start: "09:30", end } : v.range, side: v.breaks, watch: { start: end, end: clock(v.until) }, continuation: num(v.go), reversal_to: v.back, ...(v.back === "distance" ? { reversal: num(v.backby) } : {}) },
    };
  }
  return {
    kind: "futures_study", ...head, ...seed,
    measure: { type: "first_passage", entries: { type: "at_time", at: moment(v.at, v.clock) }, target: num(v.target), stop: num(v.stop), side: v.side, horizon: { until: clock(v.until) } },
  };
}

/** The field a refusal is about, so that it is said beside it. */
export function fieldOf(form: FormId, path: string): string | null {
  const table: [RegExp, string][] = [[/entries|entry/, "at"], [/horizon|flat_at/, "until"], [/target/, "target"], [/stop/, "stop"], [/bar_minutes/, "bars"], [/period.*end/, "to"], [/period/, "from"], [/symbol|series/, "symbol"],
    [/size/, "contracts"], [/commission/, "fee"], [/slippage/, "slip"], [/continuation/, "go"], [/reversal/, "back"], [/watch/, "until"], [/\.of/, form === "break" ? "range" : "windows"], [/windows/, "windows"], [/seed/, "seed"], [/weekdays/, "days"]];
  return table.find(([re]) => re.test(path))?.[1] ?? null;
}

const list = (xs: string[]) => (xs.length <= 1 ? xs.join("") : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`);
const points = (s: string) => `${s.trim()} point${num(s) === 1 ? "" : "s"}`;
const timeWords = (v: Values) => `${clock(v.at)}${v.clock === NY ? "" : ` ${clockName(v.clock)} time`}`;

/** The question the fields ask, as a person would say it. It is also what the answer is filed under. */
export function sentence(form: FormId, v: Values): string {
  const s = v.symbol;
  if (form === "sessions") {
    const names = v.windows.split(",").filter(Boolean).map((k) => SESSIONS.find(([w]) => w === k)?.[1] ?? k);
    return names.length > 1 ? `Which session moves ${s} more: ${names.slice(0, -1).join(", ")} or ${names[names.length - 1]}?` : `How far does ${s} move in ${names[0] ? `the ${names[0]} session` : "a session"}?`;
  }
  if (form === "break") {
    const of = v.range === "ny" ? `the first ${v.mins} minutes from 09:30` : v.range === "asia" ? "the Asia session" : "the London session";
    const side = v.breaks === "high" ? "the high of" : v.breaks === "low" ? "the low of" : "either end of";
    const back = v.back === "opposite_extreme" ? "the other end" : v.back === "midpoint" ? "the middle" : `${points(v.backby)} back inside`;
    return `When ${s} breaks ${side} ${of}, does it go ${points(v.go)} further before it is back at ${back}?`.replace(`back at ${points(v.backby)} back`, `${points(v.backby)} back`);
  }
  const side = v.side === "random" ? "long or short by a coin flip" : v.side;
  if (form === "test") {
    const outs = [v.stop.trim() && `a ${v.stop.trim()}-point stop`, v.target.trim() && `a ${v.target.trim()}-point target`].filter(Boolean) as string[];
    return `What would ${v.contracts} ${s} contract${num(v.contracts) === 1 ? "" : "s"} have made, ${side} at ${timeWords(v)} every day${outs.length ? ` with ${list(outs)}` : ""}, flat by ${clock(v.until)}?`;
  }
  if (v.side === "long") return `From ${timeWords(v)}, does ${s} go ${v.target.trim()} points up before ${v.stop.trim()} down, by ${clock(v.until)}?`;
  if (v.side === "short") return `From ${timeWords(v)}, does ${s} go ${v.target.trim()} points down before ${v.stop.trim()} up, by ${clock(v.until)}?`;
  return `From ${timeWords(v)}, how often does ${s} go ${v.target.trim()} points one way before ${v.stop.trim()} the other, by ${clock(v.until)}${v.side === "random" ? ", the side chosen by a coin flip" : ", long and short each by itself"}?`;
}

/* ------------------------------------------------------------------------------------------------ dollars */
export interface Dollars { target: number | null; stop: number | null; won: number | null; lost: number | null; even: number | null; fee: number; slip: number; assumed: boolean }
/** What the distances are worth, for the contracts asked: at the target and at the stop, before and after what the trade costs, and
    how often the target must come first to pay for the stops. The engine's own rules: both distances count from the filled entry,
    a commission is paid each way, a stop fills `slip` worse than its price and a target at its price. */
export function dollarsOf(form: FormId, v: Values, i: Instrument | undefined): Dollars | null {
  if (!i || (form !== "first" && form !== "test")) return null;
  const n = form === "test" ? num(v.contracts) ?? 0 : 1, t = num(v.target), s = num(v.stop);
  const fee = (form === "test" ? num(v.fee) ?? i.commission_assumed_per_side : 0) * 2 * n, slip = (form === "test" ? num(v.slip) ?? 0 : 0) * i.tick_value * n;
  const target = t === null ? null : t * i.point_value * n, stop = s === null ? null : s * i.point_value * n;
  const won = target === null ? null : target - fee, lost = stop === null ? null : stop + fee + slip;
  return { target, stop, won, lost, even: won !== null && lost !== null && won + lost > 0 ? (100 * lost) / (won + lost) : null, fee, slip, assumed: form === "test" && v.fee.trim() === "" };
}

/* ------------------------------------------------------------------------------------------------ clocks */
const parts = (ms: number, zone: string) => Object.fromEntries(new Intl.DateTimeFormat("en-US", { timeZone: zone, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" })
  .formatToParts(new Date(ms)).map((p) => [p.type, Number(p.value)]));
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
/** The same moment on the other clock that matters, over the dates asked: "3:00 New York", and on how many dates it was not
    because one city had changed its clocks and the other had not. */
export function otherClock(hhmm: string, zone: string, first: string, last: string): string | null {
  if (!isClock(hhmm)) return null;
  const to = zone === NY ? "America/Los_Angeles" : NY, seen = new Map<string, number>();
  const end = Date.parse(`${last}T12:00:00Z`);
  for (let t = Date.parse(`${first}T12:00:00Z`), n = 0; t <= end && n < 800; t += 86_400_000, n++) {
    if (new Date(t).getUTCDay() % 6 === 0) continue;
    const c = elsewhere(new Date(t).toISOString().slice(0, 10), clock(hhmm), zone, to);
    seen.set(c, (seen.get(c) ?? 0) + 1);
  }
  const by = [...seen].sort((a, b) => b[1] - a[1]);
  if (!by.length) return null;
  const say = (c: string) => c.replace(/^0/, "");
  return `${say(by[0][0])} ${clockName(to)}${by.slice(1).map(([c, n]) => `; ${say(c)} on ${n} day${n === 1 ? "" : "s"}`).join("")}`;
}

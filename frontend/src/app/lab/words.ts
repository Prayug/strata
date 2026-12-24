/* How the lab's figures and rules are written. Figures are in basis points of the amount traded, after costs (1 bp of $10,000 = $1);
   every number comes from the server, these helpers only write it. */
import { clock, int, num } from "@/pages/v12/format";

const ok = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);
const DASH = "—";

/** "+12.5 bp", "−3.1 bp". */
export const bp = (x: number | null | undefined, d = 1) => (ok(x) ? `${x > 0 ? "+" : x < 0 ? "−" : ""}${Math.abs(x).toFixed(d)} bp` : DASH);
/** "−9.2 to +25.0 bp". */
export const bpRange = (r: (number | null)[] | null | undefined, d = 1) =>
  r && ok(r[0]) && ok(r[1]) ? `${bp(r[0], d).replace(" bp", "")} to ${bp(r[1], d)}` : DASH;
/** A p-value as a reader needs it: two significant figures, never "0". */
export const pval = (p: number | null | undefined) => (ok(p) ? (p < 0.001 ? "below 0.001" : p < 0.1 ? p.toFixed(3) : p.toFixed(2)) : DASH);
/** "+$30.42", "−$7.10": an options plan's figure, dollars (contract C-A). */
export const usd = (x: number | null | undefined, d = 2) => (ok(x) ? `${x > 0 ? "+" : x < 0 ? "−" : ""}$${Math.abs(x).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d })}` : DASH);
/** A lab figure in the unit the server gives ("bp" or "usd"); never assumes bp for a figure that carries another unit. */
export const fig = (x: number | null | undefined, unit: string | null | undefined, d = 1) => (unit === "usd" ? usd(x, Math.max(d, 2)) : bp(x, d));
/** A range in the unit the server gives: "−9.2 to +25.0 bp", "+$11.82 to +$49.02". */
export const figRange = (r: (number | null)[] | null | undefined, unit: string | null | undefined, d = 1) =>
  unit === "usd" ? (r && ok(r[0]) && ok(r[1]) ? `${usd(r[0], Math.max(d, 2))} to ${usd(r[1], Math.max(d, 2))}` : DASH) : bpRange(r, d);
/** Dollars per $10,000 traded, the same number as the bp. */
export const per10k = (x: number | null | undefined) => (ok(x) ? `${x < 0 ? "−" : ""}$${Math.abs(x).toFixed(2)} per $10,000 traded` : DASH);

/** A spec time: a minute index after 09:30 ("at": 30 is 10:00), a clock string, or "eod". */
export function specTime(t: unknown): string {
  if (t === "eod") return "the close";
  if (typeof t === "number") return clock(570 + t);
  if (typeof t === "string") return t;
  return DASH;
}

const SIDE: Record<string, string> = { up: "upward", down: "downward", both: "either way" };
const FEATURE: Record<string, string> = {
  gap_bp: "the opening gap (bp)", first_n_bp: "the first minutes' return (bp)", rel_strength_bp: "relative strength (bp)", or_width_bp: "the opening range's width (bp)",
  prev_return_bp: "yesterday's return (bp)", streak: "the streak of closes", rv: "realised volatility (annualised %)", vix_prev: "yesterday's VIX close",
};
const KIND: Record<string, string> = { pct: "% of the fill", or: "× the opening range", atr: "× the average true range" };

function level(x: any): string {
  if (!x || typeof x !== "object") return "";
  if (x.kind === "or_edge") return `the far edge of the ${x.minutes}-minute opening range`;
  return `${num(x.value, 2)}${x.kind === "pct" ? "" : " "}${KIND[x.kind] ?? x.kind}${x.kind === "or" ? ` of ${x.minutes ?? "?"} minutes` : x.kind === "atr" ? ` of ${x.days ?? "?"} days` : ""}`;
}

/** A research team's registered signal (entry type "custom"). The signal function returns each session's entry minute AND the side
 * of the trade (strata.lab.strategy.signals), so the spec's `direction` is not what is traded: users r2 A15 read "Buy SPY on a custom
 * signal" for a rule that went long or short, and was long QQQ against SPY in 192 of 194 trades. Described from the registered
 * configuration: the signal's name, the symbol, the symbol it is compared with, follow or fade, the threshold and the other settings. */
function customWords(s: any): string {
  const e = s.entry ?? {};
  const p: Record<string, unknown> = { ...(e.params ?? {}) };
  const mode = p.mode === "follow" ? "following the move (mode follow)" : p.mode === "fade" ? "trading against the move (mode fade)" : null;
  const other = typeof p.other === "string" ? p.other : null;
  const thr = p.thr ?? p.threshold;
  // V13 fix9: the signal's own registered window (its params' from/until, minutes after 09:30) is what it trades; the entry's from/until
  // are the harness's outer bounds. A rule read "between 09:31 and 15:30" for a signal registered from 30 (10:00)
  const from = typeof p.from === "number" ? p.from : e.from ?? 1;
  const until = typeof p.until === "number" ? p.until : e.until ?? 360;
  delete p.mode; delete p.other; delete p.thr; delete p.threshold;
  if (typeof p.from === "number") delete p.from;
  if (typeof p.until === "number") delete p.until;
  const rest = Object.entries(p).map(([k, v]) => `${k} ${typeof v === "number" ? num(v, 2) : String(v)}`);
  const bits = [other ? `compared with ${other}` : "", mode ?? "", thr != null ? `threshold ${typeof thr === "number" ? num(thr, 2) : String(thr)}` : "",
    rest.length ? `other settings ${rest.join(", ")}` : ""].filter(Boolean);
  return `A research team's own signal (“${e.name ?? "unnamed"}”) on ${s.symbol}${bits.length ? `, ${bits.join("; ")}` : ""}. The signal decides each session's entry minute and the side of the trade (long or short), between ${specTime(from)} and ${specTime(until)}${typeof e.params?.from === "number" || typeof e.params?.until === "number" ? " (the signal's registered setting)" : ""}`;
}

/** The exact rule in one or two plain sentences, from the spec the registry stores. The JSON is shown beside it. */
export function ruleWords(s: any): string {
  if (!s || typeof s !== "object") return "";
  if (s.kind && s.kind !== "intraday") return "An options plan (its exact definition is below).";
  const e = s.entry ?? {};
  const dir = s.direction;
  const verb = dir === "long" ? "Buy" : dir === "short" ? "Sell short" : dir === "follow" ? "Trade in the direction of" : dir === "fade" ? "Trade against" : "Trade";
  let entry = "";
  if (e.type === "time") entry = `${dir === "follow" || dir === "fade" ? `${verb} the ${e.signal ?? "signal"}` : verb} ${s.symbol} at ${specTime(e.at)}`;
  else if (e.type === "or_break") entry = `${verb} ${dir === "follow" || dir === "fade" ? "the break" : s.symbol} when ${s.symbol} closes beyond its first ${e.minutes} minutes' range (${SIDE[e.side] ?? "either way"}), between ${specTime(e.from ?? 1)} and ${specTime(e.until ?? 360)}`;
  else if (e.type === "prev_day_break") entry = `${verb} ${dir === "follow" || dir === "fade" ? "the break" : s.symbol} when ${s.symbol} closes beyond yesterday's high or low (${SIDE[e.side] ?? "either way"}), between ${specTime(e.from ?? 1)} and ${specTime(e.until ?? 360)}`;
  else if (e.type === "vwap_dev") entry = `${verb} ${dir === "follow" || dir === "fade" ? "the move" : s.symbol} when ${s.symbol} closes more than ${e.bp} bp from its running VWAP, between ${specTime(e.from ?? 1)} and ${specTime(e.until ?? 360)}`;
  else if (e.type === "custom") entry = customWords(s);
  else entry = `${verb} ${s.symbol} on a ${e.type ?? "unnamed"} signal`;
  const f = (s.filters ?? []).map((x: any) => {
    const name = FEATURE[x.feature] ?? x.feature;
    const lim = [ok(x.min) ? `at least ${num(x.min, 2)}` : "", ok(x.max) ? `at most ${num(x.max, 2)}` : ""].filter(Boolean).join(" and ");
    return `${name}${x.days ? ` over ${x.days} days` : ""}${x.minutes ? ` over ${x.minutes} minutes` : ""} ${lim}`;
  });
  const ex = s.exit ?? {};
  const parts = [`out at ${specTime(ex.at)}`];
  if (ex.stop) parts.push(`a stop at ${level(ex.stop)}`);
  if (ex.target) parts.push(`a target at ${level(ex.target)}`);
  if (ex.trail) parts.push(`a trailing stop of ${level(ex.trail)}`);
  return `${entry}${f.length ? `, only when ${f.join(" and ")}` : ""}; ${parts.join(", ")}. One trade a session at most.`;
}

/** A grid axis ("exit.stop.value") in words; a filter's axis is named after its feature when the rules are given. */
export function axisWords(path: string, rules?: any): string {
  const m: Record<string, string> = {
    "entry.minutes": "opening range (minutes)", "entry.at": "entry time", "entry.from": "first entry minute", "entry.until": "last entry minute", "entry.side": "side",
    "entry.bp": "distance from VWAP (bp)", direction: "direction", symbol: "symbol", "exit.at": "exit time", "exit.stop.value": "stop distance",
    "exit.target.value": "target distance", "exit.trail.value": "trailing distance",
  };
  const lvl = /^exit\.(stop|target|trail)\.value$/.exec(path);
  if (lvl && rules?.exit?.[lvl[1]]?.kind) return `${m[path]} (${(KIND[rules.exit[lvl[1]].kind] ?? rules.exit[lvl[1]].kind).replace(/^[×%] ?/, "")})`;
  if (m[path]) return m[path];
  const prm = /^entry\.params\.(.+)$/.exec(path);
  if (prm) return `signal parameter ${prm[1]}`;  // a research team's custom signal: its parameters have no plain-English name
  if (/^exit\.(stop|target|trail)$/.test(path)) return ({ "exit.stop": "stop", "exit.target": "target", "exit.trail": "trailing stop" } as Record<string, string>)[path];
  const f = /^filters\.(\d+)\.(min|max|days)$/.exec(path);
  if (f) {
    const feat = rules?.filters?.[Number(f[1])]?.feature;
    const name = feat ? FEATURE[feat] ?? feat : `filter ${Number(f[1]) + 1}`;
    return f[2] === "days" ? `${name}: days` : `${name}, ${f[2] === "min" ? "at least" : "at most"}`;
  }
  return path;
}

/** A grid value as a reader reads it (times as clock times). */
export function axisValue(path: string, v: unknown): string {
  if (/(^|\.)(at|from|until)$/.test(path)) return specTime(v);
  if (typeof v === "number") return num(v, 2);
  if (/^exit\.(stop|target|trail)$/.test(path)) return v == null ? "none" : level(v) || JSON.stringify(v);
  if (v && typeof v === "object") return JSON.stringify(v);  // never "[object Object]"
  return String(v ?? DASH);
}

export const SPLIT_WORD: Record<string, string> = { development: "Development", validation: "Validation", holdout: "Holdout" };
export const trades = (n: number | null | undefined) => (ok(n) ? `${int(n)} trade${n === 1 ? "" : "s"}` : DASH);

/** Every word of a search begins one of the words an idea can be found by (as the server's own search does: api/lab_words.py). */
export function foundBy(query: string, r: { find?: string; id: string; title: string; family: string; team: string | null; symbol?: string | null }): boolean {
  const hay = r.find ?? [r.id, r.title, r.family, r.team, r.symbol].join(" ").toLowerCase();
  return query.toLowerCase().split(/[^a-z0-9.%:]+/).filter(Boolean).every((w) => ` ${hay}`.includes(` ${w}`));
}

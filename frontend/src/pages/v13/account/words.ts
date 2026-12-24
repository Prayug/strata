// The sentences of the Account rules page: text only, no markup. Every count is the server's.
import { dateRange, int, num, pct, staleLevel3 } from "@/pages/v12/format";
import type { PassRate, Rate, Survival } from "./api";

// users r2 A4: the server says which kind of answer it gave. With no profit target it is "survival": no start can pass, so the page shows no
// pass rate, no interval on one, no "if every one had passed" and no time to pass; it leads with the server's own survival sentence
type RateHead = Exclude<PassRate["pass_rate"], Survival | undefined>;
export const survivalOf = (d: PassRate): Survival | null => (d.answer_kind === "survival" && d.pass_rate ? (d.pass_rate as Survival) : null);
export const rateHead = (d: PassRate): RateHead | undefined => (survivalOf(d) ? undefined : (d.pass_rate as RateHead | undefined));

/** k of n in percent, calculated once, from the counts: one decimal, halves up, as the server's sentences write it (`share` in
    strata/account/passrate.py). It never reads 0.0% when some did or 100.0% when not all did. */
export function share(k: number, n: number): string {
  const tenths = Math.floor((2000 * k + n) / (2 * n));
  return k > 0 && tenths === 0 ? "under 0.1%" : k < n && tenths === 1000 ? "over 99.9%" : `${(tenths / 10).toFixed(1)}%`;
}
/** One end of an interval: never written as the 0 or the 100 it does not reach. */
export const limit = (x: number): string => (x > 0 && x < 0.05 ? "under 0.1%" : x < 100 && x >= 99.95 ? "over 99.9%" : pct(x));

const RULE_WORD: Record<string, string> = {
  drawdown: "the drawdown limit", no_money: "running out of money", daily_loss_limit: "the daily loss limit", position_limit: "the position limit",
  max_trading_days: "the maximum trading days", max_calendar_days: "the maximum calendar days",
};
export const ruleWord = (k: string | null | undefined): string => (k ? RULE_WORD[k] ?? k.replace(/_/g, " ") : "");
export const cap = (t: string): string => t.charAt(0).toUpperCase() + t.slice(1);
export const times = (n: number): string => `${int(n)} time${n === 1 ? "" : "s"}`;
/** The server's names for the two ways of reading a trade's inside, in the page's words. */
export const readingWords = (t: string): string => t.replace(/conservative (run|reading)/, "stricter reading").replace(/optimistic (run|reading)/, "kinder reading");

const finished = (r: Rate): number => r.passed + r.failed;
export const rateOf = (r: Rate): string => share(r.passed, finished(r));
/** The denominator is said in the sentence: every start less the ones still open at the end of the data. */
export const rateText = (r: Rate): string => (finished(r) === 0 ? "no start finished" : `${int(r.passed)} of the ${int(finished(r))} starts that finished passed, ${rateOf(r)}`);

/** The lower and the higher rate of the two readings, or null when they read the same or only one can be given. */
export function twoRates(d: PassRate): [string, string] | null {
  const both = d.conservative ? [d.conservative, d.optimistic].filter((r) => finished(r) > 0) : [];
  const [a, b] = both.sort((x, y) => x.passed * finished(y) - y.passed * finished(x)).map(rateOf);
  return b !== undefined && a !== b ? [a, b] : null;
}

/** The backtest the figures are made from is out of date: one line above them, or "" when it is not. */
export function staleText(d: PassRate): string {
  if (!d.backtest.stale) return "";
  const why = { affected: "may change: a correction made since applies to it", data: "may change: days were added to the data after it was made",
                older: "was made with an earlier engine; no known correction applies to it", unknown: "may be out of date" };
  return `The backtest behind these figures ${why[staleLevel3(d.backtest.stale) ?? "unknown"]}.`;
}

/** The first and the last day an account was started. */
const startDays = (d: PassRate): string => dateRange(d.starts_by_day[0]?.start ?? d.path.first_day, d.starts_by_day[d.starts_by_day.length - 1]?.start ?? d.path.last_day);

export function lead(d: PassRate): string {
  const survival = survivalOf(d);
  if (survival) return survival.words;
  const main = d.conservative ?? d.optimistic, two = twoRates(d);
  const counts = `passed ${times(main.passed)}, failed ${times(main.failed)} and was still open when the data ended ${times(main.unresolved_censored)}`;
  const days = d.starts === 1 ? "the one day" : `each of the ${int(d.starts)} days`;
  const opening = `${d.conservative ? "Started" : "Under the kinder reading alone, started"} on ${days} a trade was entered, ${startDays(d)}, `;
  if (!two) return `${opening}this account ${counts}: ${rateText(main)}.`;
  return `${opening}between ${two[0]} and ${two[1]} of the starts that finished passed. The range is there because what happened inside the trades is only partly known. `
    + `The stricter reading ${counts}: ${rateText(main)}.`;
}

/** What the 95% interval says, or "" when there is none. */
export function intervalText(d: PassRate): string {
  const iv = d.interval_95, main = d.conservative ?? d.optimistic;
  if (!iv) return "";
  const whose = twoRates(d) ? "the stricter reading's rate" : "that rate";
  const ends = `${limit(iv.low_percent)} to ${limit(iv.high_percent)}`;
  // users r1 #25: a 0% to 100% interval printed as if it said something
  const said = iv.high_percent - iv.low_percent >= 60 ? `These starts are too few to pin the rate down: the 95% interval for ${whose} is ${ends}, which rules out very little.`
    : `The 95% interval for ${whose} is ${ends}.`;
  // every finished start ended the same way: the server gives a one-sided bound instead (review L1)
  return iv.resamples !== 0 ? said : `${said} Every start that finished ${main.passed ? "passed" : "failed"}: a true rate as ${main.passed ? `low as ${limit(iv.low_percent)}` : `high as ${limit(iv.high_percent)}`} would still give that 1 time in 20.`;
}

/** Overlapping starts are not independent tries: one plain sentence, beside the rate. */
export const overlapText = (d: PassRate): string => (d.starts < 2 ? "" :
  `Accounts started on neighbouring days follow many of the same trades, so these ${int(d.starts)} starts are not ${int(d.starts)} separate tries`
  + (d.interval_95 ? `: they tell about as much as ${num(d.interval_95.effective_blocks, 1)} would.` : "."));

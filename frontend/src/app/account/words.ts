/* The sentences of the Account rules page: text only, no markup. Every count is the server's. */
import { date, dateRange, int, num, pct, plural } from "@/pages/v12/format";
import { staleBecause } from "../stale";
import type { CalendarDays, FirstRule, PassRate, Quantiles, Rate, Rules, StartResult, StartRow, Survival } from "./api";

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
  max_trading_days: "the maximum trading days", max_calendar_days: "the maximum calendar days", min_trading_days: "the minimum trading days",
  consistency: "the consistency rule", profit_target: "the profit target", payout: "a payout",
};
export const ruleWord = (k: string | null | undefined): string => (k ? RULE_WORD[k] ?? k.replace(/_/g, " ") : "");
export const cap = (t: string): string => t.charAt(0).toUpperCase() + t.slice(1);
export const times = (n: number): string => `${int(n)} time${n === 1 ? "" : "s"}`;
/** The server's names for the two ways of reading a trade's inside, in the page's words. */
export const readingWords = (t: string): string => t.replace(/conservative (run|reading)/, "stricter reading").replace(/optimistic (run|reading)/, "kinder reading");

const finished = (r: Rate): number => r.passed + r.failed;
export const rateOf = (r: Rate): string => share(r.passed, finished(r));

/** The lower and the higher rate of the two readings, or null when they read the same or only one can be given. */
export function twoRates(d: PassRate): [string, string] | null {
  const both = d.conservative ? [d.conservative, d.optimistic].filter((r) => finished(r) > 0) : [];
  const [a, b] = both.sort((x, y) => x.passed * finished(y) - y.passed * finished(x)).map(rateOf);
  return b !== undefined && a !== b ? [a, b] : null;
}

/** The backtest the figures are made from is out of date: one line above them, or "" when it is not. */
export function staleText(d: PassRate): string {
  return d.backtest.stale ? `The backtest behind these figures ${staleBecause(d.backtest.stale)}.` : "";
}

/** What one start came to, for a table: "Failed on 12 Jan 2023 by the drawdown limit". */
export const resultWords = (r: StartResult): string =>
  (r.result === "survived" ? "Survived to the end of the data" : `${cap(r.result.replace("_", " "))}${r.day ? ` on ${date(r.day)}` : ""}${r.rule ? ` by ${ruleWord(r.rule)}` : ""}`);
/** The first thing a rule did to only one of two accounts: "The daily loss limit stopped trading on 2 Jan 2023, with the change". */
export function firstRuleWords(f: FirstRule): string {
  const did = { ended_the_account: "ended the account", stopped_the_day: "stopped trading", refused_a_trade: "refused a trade", held_back_the_target: "held back the profit target",
    took_money_out: "took money out", was_reached: "was reached", was_reached_but_did_not_count: "was reached" }[f.did];
  return `${cap(ruleWord(f.rule))} ${did} on ${date(f.day)}, ${f.in === "after" ? "with the change" : "without the change"}${f.did === "was_reached_but_did_not_count" ? ", but did not count yet" : ""}`;
}

/** What the figures are about, beside them: how many trades, from when to when, and at what size. */
export function aboutText(d: PassRate): string {
  const c = d.path.contracts_per_trade_before_size, held = (x: number) => num(x * d.size, 2);
  const each = !c ? "" : ` (${c.min === c.max ? held(c.min) : `${held(c.min)} to ${held(c.max)}`} contract${c.min === c.max && c.min * d.size === 1 ? "" : "s"} a trade)`;
  return `${plural(d.path.trades, "trade")}, ${dateRange(d.path.first_day, d.path.last_day)}, size ${num(d.size, 6)}${each}`;
}

const PARTS: [number, number][] = [[1, 2], [1, 3], [2, 3], [1, 4], [3, 4], [1, 5], [2, 5], [3, 5], [4, 5], [1, 6], [5, 6], [1, 7], [1, 8], [1, 9], [1, 10], [9, 10], [1, 12], [1, 15], [1, 20], [19, 20], [1, 25], [1, 30], [1, 40], [1, 50], [49, 50], [1, 100], [99, 100]];
/** k of n as a reader pictures it: "about 1 time in 7", "about half the time". The exact counts stand beside it. */
export function often(k: number, n: number): string {
  if (k === 0) return "never";
  if (k === n) return "every time";
  const p = k / n;
  if (p < 0.0075) return "less than 1 time in 100";
  if (p > 0.9925) return "more than 99 times in 100";
  // the nearest simple fraction, measured on the scale of odds so that 1 in 40 and 1 in 50 are told apart as 2 in 5 and 1 in 2 are
  const odds = (x: number) => Math.log(x / (1 - x));
  const [a, b] = PARTS.reduce((best, q) => (Math.abs(odds(q[0] / q[1]) - odds(p)) < Math.abs(odds(best[0] / best[1]) - odds(p)) ? q : best));
  const words = a === 1 && b === 2 ? "half the time" : `${a} time${a === 1 ? "" : "s"} in ${b}`;
  return k * b === a * n ? words : `about ${words}`;
}

/** The answer in one short sentence. It is said of all accounts only when it would read the same whatever becomes of those still open; else of those that
    finished, with the number still open in the same breath ("passed every time" once stood over 29 passed and 171 still open). */
export function lead(d: PassRate): string {
  const survival = survivalOf(d);
  if (survival) {
    const n = survival.starts, up = survival.survived_to_end_of_data;
    return up === n ? "This account survived from every start." : up === 0 ? "This account never survived to the end of the data." : `This account survived to the end of the data ${often(up, n)}.`;
  }
  const main = d.conservative ?? d.optimistic, two = twoRates(d);
  if (!finished(main)) return "No account finished: every one was still open when the data ended.";
  const k = main.passed, n = finished(main), open = main.unresolved_censored;
  if (two ? open > 0 : often(k, n + open) !== often(k, n) || often(k + open, n + open) !== often(k, n)) {
    const more = `${int(open)} more ${open === 1 ? "was" : "were"} still open when the data ended`;
    if (two) return `Of the accounts that finished, between ${two[0]} and ${two[1]} passed; ${more}.`;
    if (n === 1) return `The one account that finished ${k ? "passed" : "failed"}; ${more}.`;
    if (k === 0 || k === n) return `${k ? "All" : "None of the"} ${int(n)} accounts that finished passed; ${more}.`;
    return `Of the accounts that finished, ${often(k, n).replace(/ times? in /, " in ").replace(" the time", "")} passed; ${more}.`;   // the counts stand in the next line
  }
  if (two) return `This account passed between ${two[0]} and ${two[1]} of the time.`;
  return `This account ${k === 0 ? "never passed" : `passed ${often(k, n)}`}.`;
}

/** k of n in percent with two decimals, beside the counts it is made of. */
export const exact = (k: number, n: number): string => `${((100 * k) / n).toFixed(2)}%`;

/** The counts behind the sentence, and what the rate is a share of. */
export function counts(d: PassRate): string {
  const survival = survivalOf(d);
  if (survival) {
    const n = survival.starts;
    return `Of ${plural(n, "start date")}, ${int(survival.failed)} failed and ${int(survival.survived_to_end_of_data)} survived to the end of the data. The rules have no profit target, so no account can pass and no pass rate is given.`;
  }
  const main = d.conservative ?? d.optimistic, n = finished(main), open = main.unresolved_censored;
  const all = `Of ${plural(d.starts, "start date")}, ${int(main.passed)} passed, ${int(main.failed)} failed${open ? ` and ${int(open)} ${open === 1 ? "was" : "were"} still open when the data ended` : ""}`;
  const rate = n ? `: ${int(main.passed)} of the ${int(n)} that finished is ${exact(main.passed, n)}` : "";
  return `${twoRates(d) ? "How often depends on what happened inside the trades, which is only partly known. The stricter reading: of" : d.conservative ? "Of" : "Under the kinder reading alone, of"}${all.slice(2)}${rate}.`;
}

/** What one start came to, for the list: "Failed 17 Mar 2025", "Still open". */
export function endedWords(r: StartRow, survival: boolean): string {
  if (r.status === "unresolved") return survival ? "Survived" : "Still open";
  return `${cap(r.status)}${r.day ? ` ${date(r.day)}` : ""}`;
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

/** Accounts that no loss ended: the money of their own payout did. They are counted under the drawdown limit. */
export const payoutWords = (n: number): string => `${n === 1 ? "This account was ended by its own payout" : `${int(n)} of these accounts were ended by their own payout`}: `
  + "the money taken out left the balance at or below the drawdown limit, which a payout does not lower. More money kept above the start keeps it away from the limit.";

/** Trading days, as the rules count them: days on which the account took a trade. */
export const tradeDays = (n: number): string => `${plural(n, "day")} with a trade`;

/** One warning when the history is short, or has few trades, or "". Short in time: a strategy that trades on Fridays has few days with a trade in any history. */
export function shortHistory(d: PassRate): string {
  const on = `${tradeDays(d.path.trading_days)} (${dateRange(d.path.first_day, d.path.last_day)})`;
  if (d.path.weekdays_in_span < 250) return `Short history: these figures rest on ${on}, less than a year and one period of the market. Treat them as a rough reading of that period, not as what to expect.`;
  return d.path.trading_days < 30 ? `Few trades: these figures rest on only ${on}. A few different trades would change them.` : "";
}

/** How long accounts took: days with a trade, then the same on the calendar (19 days with a trade are four months for a strategy that trades on Fridays).
    users r1 #10, #32: with a handful of starts, quartiles in fractional days say less than the list of whole days itself. */
export function daysText(q: Quantiles, cal: CalendarDays | undefined, who: string, verb: string): string {
  const n = Object.values(q.counts).reduce((a, b) => a + b, 0);
  const these = n === 1 ? `The one ${who.replace(/s$/, "")}` : `The ${int(n)} ${who}`;
  const span = !cal ? "" : `, ${cal.min === cal.max ? "" : `${int(cal.min)} to `}${plural(cal.max, "day")} on the calendar`;
  if (q.min === q.max) return `${these}${n > 1 ? " each" : ""} ${verb} ${tradeDays(q.min)}${span}.`;
  if (n <= 15) {
    const list = Object.entries(q.counts).sort((a, b) => Number(a[0]) - Number(b[0])).flatMap(([k, c]) => Array<string>(c).fill(k));
    return `${these} ${verb} ${list.join(", ")} days with a trade${span}.`;
  }
  // V13 final walk: a count of days is said in whole days (the server's quartiles fall between two starts)
  return `Half the ${who} ${verb} ${tradeDays(Math.round(q.median))} or fewer; the middle half ${verb} ${wholeDays(q.p25, q.p75)}, the quickest ${int(q.min)} and the slowest ${int(q.max)}.`
    + (cal ? ` On the calendar half ${verb} ${plural(Math.round(cal.median), "day")} or fewer, and the slowest ${verb} ${int(cal.max)}.` : "");
}
/** Two counts of days as "15 to 27", or one when they are the same. */
export const wholeDays = (a: number, b: number): string => (Math.round(a) === Math.round(b) ? int(a) : `${num(a, 0)} to ${num(b, 0)}`);

/** What a maximum number of trading days counted, or "": a firm may count every day its market is open, which runs out sooner. */
export function maxDaysText(d: PassRate, rules: Rules): string {
  const longest = Math.max(d.calendar_days_to_pass?.max ?? 0, d.calendar_days_to_fail?.max ?? 0);
  return rules.max_trading_days == null || !longest ? "" :
    `The maximum of ${String(rules.max_trading_days)} trading days counts only days with a trade, so an account ran for up to ${plural(longest, "day")} on the calendar. If your firm counts every day the market is open, its limit runs out sooner.`;
}

/** Overlapping starts are not independent tries: one plain sentence, beside the rate. */
export const overlapText = (d: PassRate): string => (d.starts < 2 ? "" :
  `Accounts started on neighbouring days follow many of the same trades, so these ${int(d.starts)} starts are not ${int(d.starts)} separate tries`
  + (d.interval_95 ? `: they tell about as much as ${num(d.interval_95.effective_blocks, 1)} would.` : "."));

/* A trade of an options backtest in words: what was traded, how and how late it was closed and by which rule, and an option's price or the net
   price of several legs. Shared by the list, the full table, the open trade and the comparison, so that they never name one exit two ways. */
import type { TradeRow, TradeView } from "@/pages/v12/api";
import { date as fmtDate, int, moneyTrade, num } from "@/pages/v12/format";

const ok = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);
const cap = (s: string) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
const stop = (s: string) => (/[.!?]$/.test(s.trim()) ? s.trim() : `${s.trim()}.`);
const DASH = "—";

/* ------------------------------------------------------------------------------------------------ shared words */
/** One leg as a trade row may carry it (engine 7.1.0 view models; absent before). `contracts` counts the whole trade, every unit of it. */
export interface RowLeg { side?: string; contracts?: number; strike?: number; right?: string; kind?: string }
/** A trade row with the optional fields a later view model may add: how late the exit was, how old its price was, the legs. */
export type Row = TradeRow & {
  exit_delay_seconds?: number | null;
  exit_sessions_late?: number | null;
  exit_price_age_seconds?: number | null;
  units?: number | null;
  legs?: RowLeg[] | null;
  /** which rule closed it (profit_target, stop_loss, time_exit ...), when the view model gives it */
  exit_reason?: string | null;
};
type Exit = TradeView["exit"] & { sessions_late?: number | null; rule?: string | null };

/** The plain words of each kind of exit (QA1 section 7), used where the view gives no label of its own. */
// "on_time" is about WHEN, not WHY: the exit was filled at the minute its rule chose, whichever rule that was (a stop or a
// target included). "at the planned time" read as "held to the planned exit time" on stopped trades (round r1), so the page
// says "on time" for it, whatever label the record carries.
export const EXIT_WORDS: Record<string, string> = {
  on_time: "on time",
  reach_not_recorded: "by a target or stop (minute reached not recorded)",
  older_trade: "from an earlier trade",
  delayed: "later than planned",
  settlement: "settled at expiration",
  unavailable: "no exit price",
};
/** The words of the exit filter's buttons. */
export const EXIT_FILTER_WORDS: Record<string, string> = {
  on_time: "On time",
  reach_not_recorded: "Target or stop, minute reached not recorded",
  older_trade: "From an earlier trade",
  delayed: "Later than planned",
  settlement: "Settled at expiration",
  unavailable: "No exit price",
};

/** Which rule closed a trade, in words (the engine's exit reasons). */
export const REASON_WORDS: Record<string, string> = {
  profit_target: "profit target", stop_loss: "stop", trailing_stop: "trailing stop", time_exit: "planned exit time", dte_exit: "days-to-expiration exit",
  max_hold: "longest hold reached", underlying_stop: "underlying's stop", underlying_target: "underlying's target", strike_breach: "strike breached",
  underlying_up: "exit on a rise of the underlying", underlying_down: "exit on a fall of the underlying",
  greek_stop: "greek stop", custom_exit: "the plan's own exit rule", roll: "rolled", expiration: "held to expiration", assigned: "assigned",
  exercised: "exercised", margin_call: "margin call", end_of_backtest: "end of the test period", leg_stop: "one leg's stop", leg_target: "one leg's target",
};

/** The timing words of an exit kind: the page's own for "on_time" (see EXIT_WORDS), else the record's label. */
export function exitKindWords(kind: string, label?: string | null): string {
  return kind === "on_time" ? EXIT_WORDS.on_time : label || EXIT_WORDS[kind] || String(kind || "");
}

/** The same after "the 13 trades": "closed on the next session", but "settled at expiration", which is a verb of its own. */
export const closedHow = (kind: string, label?: string | null): string => {
  const words = exitKindWords(kind, label);
  return /^(settled|held|closed)\b/.test(words) ? words : /^no /.test(words) ? `with ${words}` : `closed ${words}`;
};

/** "40 seconds", "9 minutes", "1 minute 30 seconds", "2 hours 5 minutes". */
export function span(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  const w = (n: number, one: string) => `${int(n)} ${one}${n === 1 ? "" : "s"}`;
  if (s < 60) return w(s, "second");
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60;
  if (h) return m ? `${w(h, "hour")} ${w(m, "minute")}` : w(h, "hour");
  return r ? `${w(m, "minute")} ${w(r, "second")}` : w(m, "minute");
}

/** How much later than planned an exit was: "the next session", "3 sessions later", "9 minutes later"; null when not known. */
export function lateWords(delaySeconds: number | null | undefined, sessionsLate: number | null | undefined): string | null {
  if (ok(sessionsLate) && sessionsLate >= 1) return sessionsLate === 1 ? "the next session" : `${int(sessionsLate)} sessions later`;
  if (ok(delaySeconds) && delaySeconds > 0) return `${span(delaySeconds)} later`;
  return null;
}

/** What an exit was priced from: a recorded trade, the day's one quote, or a model. */
function pricedAs(v: TradeView): "trade" | "quote" | "model" {
  const of = new Set(v.legs.filter((l) => (l.kind ?? "option") === "option").map((l) => (l as { price_source?: string }).price_source));
  return of.size === 1 && of.has("model") ? "model" : of.size === 1 && of.has("quote") ? "quote" : "trade";
}

/** "a trade recorded in that minute" / "a trade 3 minutes old". */
const ageWords = (age: number) => (age === 0 ? "a trade recorded in that minute" : `a trade ${span(age)} old`);

/** The exit of a row in the table's words: the label, then how late or how old when the row says so. */
export function rowExitWords(r: Row): string {
  // the server's own words when it sends them (rule and timing; a late price exit says when it was reached, how much later it was
  // carried out and which leg was waited for): the page words it only for an older server
  const own = (r as Row & { exit_words?: string }).exit_words;
  if (own && own.trim()) return cap(own.trim());
  const label = exitKindWords(r.exit_kind, r.exit_label);
  const why = r.exit_reason ? `${cap(REASON_WORDS[r.exit_reason] || r.exit_reason.replace(/_/g, " "))}, ` : "";
  if (r.exit_kind === "delayed") {
    const late = lateWords(r.exit_delay_seconds, r.exit_sessions_late);
    return why + (late ? `${label}: ${late}` : label);
  }
  if (r.exit_kind === "older_trade" && ok(r.exit_price_age_seconds)) return `${why}${label}: ${ageWords(r.exit_price_age_seconds)}`;
  return why + label;
}

/** An option's price per share: two decimals unless the stored value has more, at most four ($0.78, $0.8034, $0.0097). */
export function optPrice(x: number | null | undefined): string {
  if (!ok(x)) return DASH;
  return `${x < 0 ? "-" : ""}$${Math.abs(x).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 4 })}`;
}

/** A trade row's price for the whole position: with several legs the record's net is the position's value, signed as the
    position was opened (bought legs plus, sold legs minus: library _unit_price). Opening, a negative net is money received
    ("credit $0.06") and a positive one money paid ("debit $1.20"). Closing reverses the money: the same negative value is
    what a sold spread costs to buy back, a debit, and a positive one is what a bought spread is sold for, a credit (round r2
    A13: every buy-back of a condor read "credit $4.69"). A single leg's price is the option's own and is written as such. */
export const PRICE_TITLE = "Per share, for one unit of the whole position, after slippage. With several legs it is their net, written as the " +
  "credit received or the debit paid, not their sum: opening a sold spread is a credit and buying it back a debit. Each leg's own price " +
  "is on the trade's page. With one leg it is that option's price.";
export function netPrice(x: number | null | undefined, legs: number, at: "entry" | "exit" = "entry"): string {
  if (!ok(x) || legs <= 1) return optPrice(x);
  if (x === 0) return optPrice(0);
  const received = at === "entry" ? x < 0 : x > 0;
  return `${received ? "credit" : "debit"} ${optPrice(Math.abs(x))}`;
}

const rightWord = (r: unknown) => (r === "C" ? "call" : r === "P" ? "put" : "contract");

/** What a row traded, every leg named: "477 put" for one leg, "1 x 590 call bought, 1 x 595 call sold" for several. Uses the
    row's legs when the view gives them, else the view's own text ("590 call + sold 595 call") read leg by leg. */
export function tradedWords(r: Row): string {
  const legs = (r.legs ?? []).filter(Boolean);
  if (legs.length > 1) {
    return legs.map((l) => {
      const q = ok(l.contracts) ? Math.abs(l.contracts) : null;
      if (l.kind && l.kind !== "option") return `${q !== null ? int(q) : ""} shares ${l.side === "sell" ? "sold" : "bought"}`.trim();
      return `${q !== null ? `${int(q)} x ` : ""}${num(l.strike, 2)} ${rightWord(l.right)} ${l.side === "sell" ? "sold" : "bought"}`;
    }).join(", ");
  }
  const what = r.what || "";
  if (!what.includes(" + ")) return what;
  return what.split(" + ").map((bit) => {
    if (/shares$/.test(bit)) return bit;
    const m = /^(sold )?(?:(\d+) x )?(.+)$/.exec(bit.trim());
    if (!m) return bit;
    return `${m[2] ?? "1"} x ${m[3]} ${m[1] ? "sold" : "bought"}`;
  }).join(", ");
}

/* ------------------------------------------------------------------------------------------------ one trade */
type Leg = TradeView["legs"][number];

/** How many contracts of a leg the trade held: the leg's own count, which is of every unit of the position already. */
export function countOf(v: TradeView, leg: Leg): number {
  if (v.legs.length === 1 && ok(v.row.contracts)) return v.row.contracts;
  const c = Math.abs(Number(leg.contracts));
  return ok(c) ? c : 1;
}

/** "1 SPY 486 call expiring the same day", "2 SPY 480 puts expiring 1 Feb 2024", "100 SPY shares". */
function legThing(v: TradeView, leg: Leg, symbol: string): string {
  const n = countOf(v, leg);
  if (leg.kind && leg.kind !== "option") return `${int(n)} ${symbol} share${n === 1 ? "" : "s"}`;
  const right = rightWord(leg.right);
  const same = String(leg.expiration).slice(0, 10) === v.row.date.slice(0, 10);
  const exp = !leg.expiration ? "" : same ? " expiring the same day" : ` expiring ${fmtDate(leg.expiration)}`;
  return `${int(n)} ${symbol} ${num(leg.strike, 2)} ${right}${n === 1 ? "" : "s"}${exp}`;
}

const SETTLED = ["expired_worthless", "cash_settled", "exercised", "assigned"];
export const settledLeg = (l: Leg) => !!l.exit_basis || SETTLED.includes(String(l.exit_reason ?? ""));

/** "Bought 1 SPY 486 call expiring the same day at $1.16, sold at $2.68" (or settled at expiration, or bought back). */
function legPhrase(v: TradeView, leg: Leg, symbol: string): string {
  const buy = leg.side !== "sell";
  const out = !ok(leg.exit_price)
    ? "with no exit price"
    : settledLeg(leg)
      ? `settled at ${optPrice(leg.exit_price)} at expiration`
      : `${buy ? "sold" : "bought back"} at ${optPrice(leg.exit_price)}`;
  return `${buy ? "Bought" : "Sold"} ${legThing(v, leg, symbol)} at ${optPrice(leg.entry_price)}, ${out}`;
}

/** "Bought 1 SPY 463 put expiring the same day at $2.37, sold at $0.0097: lost $237.33 after $8.33 of costs." */
export function tradeSentence(v: TradeView): string {
  const symbol = v.underlying?.symbol || "";
  const legs = v.legs.length
    ? v.legs.map((l, i) => (i === 0 ? legPhrase(v, l, symbol) : legPhrase(v, l, symbol).replace(/^./, (c) => c.toLowerCase())))
    : [`${cap(v.row.what)}`];
  const net = ok(v.costs?.net) ? v.costs.net : v.row.pnl;
  const result = !ok(net) ? "" : net >= 0 ? `made ${moneyTrade(net)}` : `lost ${moneyTrade(-net)}`;
  const costs = !ok(v.row.costs) ? "" : v.row.costs === 0 ? " with no costs" : ` after ${moneyTrade(v.row.costs)} of costs`;
  return `${legs.join("; ")}: ${result}${costs}.`;
}

/** "15:42", or "09:31 on 2 Feb 2024" when the view writes the date in front (an exit on another session). */
function clock(s: string | null | undefined): string {
  if (!s) return "";
  const m = /^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})$/.exec(s.trim());
  return m ? `${m[2]} on ${fmtDate(m[1])}` : s;
}

/** The age of the exit price: the oldest leg's recorded age (engine 7.1.0), else the view's own, else null (not recorded). */
function exitAge(v: TradeView): number | null {
  const ages = v.legs.map((l) => l.exit_print_age_seconds).filter(ok);
  if (ages.length) return Math.max(...ages);
  return ok(v.exit?.price_age_seconds) ? v.exit.price_age_seconds : null;
}

/** How the trade was closed, in one sentence. */
export function closedSentence(v: TradeView): string {
  const e = v.exit as Exit | undefined;
  if (!e) return "How this trade was closed was not recorded.";
  const label = e.label || EXIT_WORDS[e.kind] || e.kind;
  const asked = clock(e.requested_time), filled = clock(e.filled_time);
  const age = exitAge(v);
  const several = v.legs.length > 1, of = pricedAs(v);
  if (of !== "trade" && e.kind !== "settlement" && e.kind !== "unavailable") {
    const late = e.kind === "delayed" ? lateWords(e.delay_seconds, e.sessions_late ?? (v.row as Row).exit_sessions_late) : null;
    const from = of === "model" ? "at a modeled price: nobody is known to have traded there" : "at that day's end-of-day quote";
    return `Closed ${filled ? `at ${filled}, ` : ""}${late ? `${late.replace(/ later$/, "")}, later than planned, ` : e.kind === "on_time" ? "on time (at the minute its exit rule chose), " : ""}${from}.`;
  }
  switch (e.kind) {
    case "on_time":
      return `Closed ${filled ? `at ${filled}` : ""}${filled ? ", " : ""}on time (at the minute its exit rule chose), ${age !== null
        ? `from ${ageWords(age)}`
        : `from the last trade recorded in the five minutes before that minute; the trade's exact age was not recorded`}.`;
    case "delayed": {
      const late = lateWords(e.delay_seconds, e.sessions_late ?? (v.row as Row).exit_sessions_late);
      return `Closed later than planned: the rule asked for ${asked || "an earlier time"}, no recent recorded trade of the ` +
        `contract${several ? "s" : ""} existed then, and it was filled at ${filled || "a later time"}${late ? `, ${late}` : ""}.`;
    }
    case "older_trade":
      return `Closed ${label}: filled at ${filled}${asked && asked !== filled ? ` (the rule asked for ${asked})` : ""}, ${age !== null
        ? `from ${ageWords(age)}`
        : `from the contract${several ? "s'" : "'s"} last recorded trade of the session; the trade's age was not recorded`}.`;
    case "settlement":
      return `Settled at expiration${filled ? ` (${filled})` : ""}, at the option's value against the underlying's official close, ` +
        "not at a recorded trade.";
    case "unavailable":
      return `No exit price existed${filled ? `: it was closed at ${filled} at its last known price` : ""}.`;
    default:
      return `Closed ${label}${filled ? ` at ${filled}` : ""}.`;
  }
}

/** Which rule closed it: the view's own `rule` when given, else the first sentence of the view's exit explanation. */
export function ruleSentence(v: TradeView): string | null {
  const own = (v.exit as Exit | undefined)?.rule;
  if (own) return stop(cap(own));
  const first = (v.why?.exited ?? [])[0] ?? "";
  const m = /^It was closed by .*?\.(?=\s|$)/.exec(first);
  return m ? m[0] : null;
}

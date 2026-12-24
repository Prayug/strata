/* One trade of a backtest in the side sheet (the trade inspector). Props {resultId, n, onClose}; optional onPrev/onNext
   move through the rows the caller's table currently shows (the Left and Right arrow keys do the same; Escape closes).
   Top to bottom: one sentence saying what the trade was and what it made; why it was opened; the underlying's candles of
   the session with the entry and exit marked; the contract's own prices (one chart per leg) with the fills marked and the
   recorded price as a faint line when it differs from the filled one; how it was closed, in one sentence (never "at the
   planned time" for a delayed exit; how much later, or how old the price was, when the view gives it; that the age was not
   recorded when it was not); the numbers, which add up to the row's profit after costs. Everything comes from TradeView.
   The helpers exported here (the words for an exit, a leg list, an option price) are shared with the trade table. */
import { useEffect, useRef } from "react";
import { useTrade, type TradeRow, type TradeView } from "./api";
import { Candles, type CandleMark } from "./charts/Candles";
import { date as fmtDate, int, moneySigned, moneyTrade, num, timeNY } from "./format";
import { Empty, Loading, Problem, Sheet } from "./ui";

const ok = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);
const cap = (s: string) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
const stop = (s: string) => (/[.!?]$/.test(s.trim()) ? s.trim() : `${s.trim()}.`);
const DASH = "—";

/* ------------------------------------------------------------------------------------------------ shared words */
/** One leg as a trade row may carry it (engine 7.1.0 view models; absent before). */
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
      const q = ok(l.contracts) ? Math.abs(l.contracts) * (ok(r.units) ? r.units : 1) : null;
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

/** How many contracts of a leg the trade held (the row's count for a single leg, else the leg's own count). */
export function countOf(v: TradeView, leg: Leg): number {
  const units = ok((v.row as Row).units) ? (v.row as Row).units! : ok(leg.units) ? leg.units : 1;
  if (v.legs.length === 1 && ok(v.row.contracts)) return v.row.contracts;
  const c = Math.abs(Number(leg.contracts)) * units;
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
  const several = v.legs.length > 1;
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

/* ------------------------------------------------------------------------------------------------ the sheet */
export default function TradeSheet({ resultId, n, onClose, onPrev, onNext }: {
  resultId: string; n: number; onClose: () => void; onPrev?: () => void; onNext?: () => void;
}) {
  const t = useTrade(resultId, n);
  // while the next trade loads, the one before stays on screen (at 60% opacity)
  const last = useRef<TradeView | null>(null);
  if (t.data) last.current = t.data;
  const v = t.data ?? (t.isLoading ? last.current : null);
  const moves = useRef({ onPrev, onNext });
  moves.current = { onPrev, onNext };
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
      const el = e.target as HTMLElement | null;
      if (el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT" || el.isContentEditable)) return;
      if (e.key === "ArrowLeft" && moves.current.onPrev) { e.preventDefault(); moves.current.onPrev(); }
      if (e.key === "ArrowRight" && moves.current.onNext) { e.preventDefault(); moves.current.onNext(); }
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);

  const shownRow = t.data?.row ?? null;
  const title = shownRow ? `Trade ${n} on ${fmtDate(shownRow.date)}` : `Trade ${n}`;
  const aside = (onPrev || onNext) ? (
    <span className="v12-sheet-moves">
      <button className="v12-quiet" onClick={onPrev} disabled={!onPrev} aria-keyshortcuts="ArrowLeft" data-testid="trade-prev">
        Previous trade
      </button>
      <button className="v12-quiet" onClick={onNext} disabled={!onNext} aria-keyshortcuts="ArrowRight" data-testid="trade-next">
        Next trade
      </button>
    </span>
  ) : undefined;

  return (
    <Sheet title={title} onClose={onClose} testid="trade-sheet" aside={aside}>
      {t.isError && <Problem error={t.error} what="Close this and choose the trade again." />}
      <Loading loading={t.isLoading} text="Loading the trade…">{v && <TradeBody v={v} />}</Loading>
    </Sheet>
  );
}

function TradeBody({ v }: { v: TradeView }) {
  const u = v.underlying;
  // a note mark on the same minute as the entry or the exit would print over its label: it is left out
  const fills = new Set((u?.marks ?? []).filter((m) => m.label === "entry" || m.label === "exit").map((m) => Math.floor(m.t / 60)));
  const kept = (u?.marks ?? []).filter((m) => m.label === "entry" || m.label === "exit" || !fills.has(Math.floor(m.t / 60)));
  const marks: CandleMark[] = kept.map((m) => {
    const kind = m.label === "entry" ? "entry" : m.label === "exit" ? "exit" : "note";
    const label = kind === "entry" ? `in ${timeNY(m.t)} ${optPrice(m.price)}`
      : kind === "exit" ? `out ${timeNY(m.t)} ${optPrice(m.price)}` : m.label;
    return { t: m.t, kind, price: m.price, label };
  });
  const several = (v.contracts ?? []).length > 1;
  const rule = ruleSentence(v);
  // a settled leg is valued against the official close, the chart's exit mark is the last one-minute price: they can differ by
  // a few cents (round r1 #263: "settled at $14.98" beside "out 16:00 $653.11" read as a contradiction)
  const settles = (v.legs ?? []).some(settledLeg);
  return (
    <div className="v12-trade">
      <p className="v12-trade-lead" data-testid="trade-summary">{tradeSentence(v)}</p>

      <section>
        <h3>Why it was opened</h3>
        {v.why?.entered?.length
          ? v.why.entered.map((s, i) => <p key={i}>{stop(s)}</p>)
          : <p className="mute">No reason was recorded for this trade.</p>}
      </section>

      <section>
        <h3>{u?.symbol || "The underlying"} on {fmtDate(u?.date || v.row.date)}</h3>
        <p className="mute">
          One-minute candles of the session, New York time, with the entry and the exit at the underlying's price.
          {settles && <span data-testid="trade-settle-note"> A leg settled at expiration is valued against the official close, which
            can differ by a few cents from the last one-minute price marked here.</span>}
        </p>
        <Candles bars={u?.bars ?? []} markers={marks} height={260} testid="trade-underlying"
          emptyText="No one-minute bars of the underlying are stored for this session." />
      </section>

      <section>
        <h3>{several ? "The contracts' own prices" : "The contract's own price"}</h3>
        <p className="mute">
          The recorded trades of the contract, with the fills marked. A faint line marks the recorded price where the filled price
          differs from it (slippage).
        </p>
        {(v.contracts ?? []).length === 0 && <Empty>No contract prices are stored for this trade.</Empty>}
        {(v.contracts ?? []).map((c, i) => {
          const ms: CandleMark[] = [];
          const lines: { price: number; label?: string }[] = [];
          if (c.entry && ok(c.entry.t)) {
            ms.push({ t: c.entry.t, kind: "entry", price: c.entry.filled, label: `in ${timeNY(c.entry.t)} ${optPrice(c.entry.filled)}` });
            if (ok(c.entry.recorded) && ok(c.entry.filled) && c.entry.recorded !== c.entry.filled) {
              lines.push({ price: c.entry.recorded, label: "recorded in" });
            }
          }
          if (c.exit && ok(c.exit.t)) {
            ms.push({ t: c.exit.t, kind: "exit", price: c.exit.filled, label: `out ${timeNY(c.exit.t)} ${optPrice(c.exit.filled)}` });
            if (ok(c.exit.recorded) && ok(c.exit.filled) && c.exit.recorded !== c.exit.filled) {
              lines.push({ price: c.exit.recorded, label: "recorded out" });
            }
          }
          const bars = c.bars ?? [];
          return (
            <div key={i} className={several ? "v12-trade-leg" : undefined}>
              {c.label && <p className="leg">{c.label}</p>}
              <Candles bars={bars} markers={ms} priceLines={lines} mode={bars.length >= 120 ? "candles" : "line"}
                height={several ? 200 : 240}
                emptyText={c.note ? stop(cap(c.note)) : "No recorded trades for this contract on this session."} testid="trade-contract" />
              {bars.length > 0 && c.note && <p className="mute small">{stop(cap(c.note))}</p>}
            </div>
          );
        })}
      </section>

      <section data-testid="trade-closed">
        <h3>How it was closed</h3>
        {/* the server words how it was closed (when asked for, when filled, at what kind of price); the page words it only for an older server */}
        <div data-testid="trade-exit-block">
          <p data-testid="trade-exit" data-kind={v.exit?.kind}>{v.exit?.note || closedSentence(v)}</p>
          {rule && <p className="mute">{rule}</p>}
          {/* engine 7.2.3: a price exit carried out later than the minute its level was reached is said by the note above, in the
              server's sentence (when it was reached, when carried out, the leg waited for, the amount beyond a stop's level) */}
        </div>
      </section>

      <section>
        <h3>The numbers</h3>
        <Numbers v={v} />
      </section>
    </div>
  );
}

/** "$0.78" with ", a trade 40 seconds old" when the leg records the age of that price (engine 7.1.0). */
function recorded(p: number | null | undefined, age: unknown) {
  return <>{optPrice(p)}{ok(age) ? <span className="mute">, {ageWords(age)}</span> : null}</>;
}

function Numbers({ v }: { v: TradeView }) {
  const one = v.legs.length <= 1;
  const net = v.costs?.net;
  return (
    <>
      {!one && (
        <div className="v12-table-wrap" style={{ overflowX: "auto", marginBottom: 18 }}>
          <p className="mute" style={{ marginBottom: 6 }}>
            {tradedWords({ ...(v.row as Row), legs: v.legs.map((l) => ({ ...l, contracts: Number(l.contracts) })) })}
          </p>
          <table className="v12-legs" data-testid="trade-legs"
            style={{ fontSize: 13.5, fontVariantNumeric: "tabular-nums", borderCollapse: "collapse", minWidth: 520 }}>
            <thead>
              <tr style={{ color: "var(--mute)", fontSize: 12 }}>
                <th style={{ textAlign: "left", fontWeight: 400, padding: "4px 12px 4px 0" }}>Leg</th>
                <th style={{ textAlign: "right", fontWeight: 400, padding: "4px 12px" }}>Recorded in</th>
                <th style={{ textAlign: "right", fontWeight: 400, padding: "4px 12px" }}>Filled in</th>
                <th style={{ textAlign: "right", fontWeight: 400, padding: "4px 12px" }}>Recorded out</th>
                <th style={{ textAlign: "right", fontWeight: 400, padding: "4px 0 4px 12px" }}>Filled out</th>
              </tr>
            </thead>
            <tbody>
              {v.legs.map((l, i) => (
                <tr key={i} style={{ borderTop: "1px solid var(--rule)" }}>
                  <td style={{ padding: "5px 12px 5px 0" }}>{l.label || `Leg ${i + 1}`}</td>
                  <td style={{ textAlign: "right", padding: "5px 12px" }}>{optPrice(l.entry_print)}</td>
                  <td style={{ textAlign: "right", padding: "5px 12px" }}>{optPrice(l.entry_price)}</td>
                  <td style={{ textAlign: "right", padding: "5px 12px" }}>{settledLeg(l) ? "settled" : optPrice(l.exit_print)}</td>
                  <td style={{ textAlign: "right", padding: "5px 0 5px 12px" }}>{optPrice(l.exit_price)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <dl className="v12-numbers" data-testid="trade-numbers">
        {one && v.legs.map((l, i) => {
          const settled = settledLeg(l);
          return (
            <div key={i} style={{ display: "contents" }}>
              <dt>Contracts</dt><dd>{int(countOf(v, l))}{l.side === "sell" ? " sold" : " bought"}</dd>
              <dt>Price recorded at entry</dt><dd>{recorded(l.entry_print, l.entry_print_age_seconds)}</dd>
              <dt>Price filled at entry</dt><dd>{optPrice(l.entry_price)}</dd>
              <dt>{settled ? "Value at expiration" : "Price recorded at exit"}</dt>
              <dd>{settled ? optPrice(l.exit_price) : recorded(l.exit_print, l.exit_print_age_seconds)}</dd>
              {!settled && <><dt>Price filled at exit</dt><dd>{optPrice(l.exit_price)}</dd></>}
            </div>
          );
        })}
        <dt className={one ? "gap" : undefined}>Before costs</dt>
        <dd className={one ? "gap" : undefined}>{moneySigned(v.costs?.before_costs, true)}</dd>
        <dt>Slippage</dt><dd>{ok(v.costs?.slippage) ? moneyTrade(-Math.abs(v.costs.slippage)) : DASH}</dd>
        <dt>Commissions</dt><dd>{ok(v.costs?.commissions) ? moneyTrade(-Math.abs(v.costs.commissions)) : DASH}</dd>
        <dt className="total">After costs</dt>
        <dd className={`total ${ok(net) && net !== 0 ? (net > 0 ? "gain" : "loss") : ""}`}>{moneySigned(net, true)}</dd>
      </dl>
    </>
  );
}

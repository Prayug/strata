/* The first question Strata was built for is calculated twice, by two programs that share no code. What each did on a day on which they differ. */
import { moneyEach } from "@/pages/v12/format";

export interface Trade { entry_time: string; exit_time: string | null; exit_reason: string; pnl: number; settled?: boolean; legs: { right: string; strike: number; entry_price: number; exit_price: number | null }[] }
export interface Day { date: string; agree: boolean | null; engine: Trade | null; reference: Trade | null }

const at = (t: string | null) => (t ?? "").slice(11, 16);
const what = (t: Trade) => { const l = t.legs[0]; return `the ${l.strike} ${l.right === "P" ? "put" : "call"} at ${at(t.entry_time)} for ${moneyEach(l.entry_price)}`; };
/** Held until the option ended at the close: the second calculation says it by leaving no time of a sale. */
const held = (t: Trade) => t.settled || t.exit_reason === "open" || !t.exit_time || at(t.exit_time) === "16:00";
function end(t: Trade): string {
  const l = t.legs[0], money = t.pnl < 0 ? `lost ${moneyEach(-t.pnl)}` : `made ${moneyEach(t.pnl)}`;
  if (!held(t)) return `sold it at ${at(t.exit_time)} for ${moneyEach(l.exit_price ?? 0)} and ${money}`;
  return `held it to the close, where it was worth ${l.exit_price ? moneyEach(l.exit_price) : "nothing"}, and ${money}`;
}

/** One day on which the two calculations did not make the same trade: what each did, in the order it happened. */
export function difference(d: Day): string {
  const a = d.engine, b = d.reference;
  if (!a || !b) return "";
  return what(a) === what(b)
    ? `Both bought ${what(a)}. Strata ${end(a)}; the second calculation ${end(b)}.`
    : `Strata bought ${what(a)}, ${end(a)}. The second calculation bought ${what(b)}, ${end(b)}.`;
}

/* The small lines of a result, written from the plan and the stored figures: over which dates, on what size, at what costs, and
   what differs from the result it was changed from. Nothing here works out a result. */
import type { ResultView } from "@/pages/v12/api";
import { date, dateRange, int, moneySigned, pct, plural } from "@/pages/v12/format";
import { changesBetween } from "../plan/edit";
import type { Plan } from "../plan/send";

const ok = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);
const some = (xs: (string | null | undefined | false)[]) => xs.filter((x): x is string => !!x);

export function costWords(plan: Plan | null | undefined): string | null {
  const c = plan?.costs;
  if (!c || typeof c !== "object") return null;
  const com = c.commission_per_contract, pc = c.slippage_percent, d = c.slippage_dollars, ticks = c.slippage_ticks;
  const out: string[] = [];
  if (ok(com)) out.push(com === 0 ? "no commission" : `$${com.toFixed(2)} a contract each way`);
  if (ok(pc) && pc > 0) out.push(`${pc}% worse fills`);
  if (ok(d) && d > 0) out.push(`fills $${d} worse`);
  if (ok(c.slippage_at_least) && c.slippage_at_least > 0) out.push(`at least $${c.slippage_at_least} a share`);
  if (ok(ticks) && ticks > 0) out.push(`${plural(ticks, "tick")} of slippage`);
  if (![pc, d, ticks].some((x) => ok(x) && x > 0) && [pc, d, ticks].some(ok)) out.push("no slippage");
  return out.length ? out.join(", ") : null;
}

/** "1 contract a trade" where the plan is that simple; otherwise the server's own words for the size. */
export function sizeWords(v: ResultView): string | null {
  const p = v.plan ?? {}, s = p.size;
  const books: any[] = p.positions?.length ? p.positions : [{ legs: p.legs ?? [], shares: p.shares ?? 0 }];
  if (s?.type === "contracts" && ok(s.value)) {
    if (books.every((b) => (b.legs ?? []).length === 1 && !b.shares && (b.legs[0].quantity ?? 1) === 1)) return `${plural(s.value, "contract")} a trade`;
    if (books.every((b) => !(b.legs ?? []).length && ok(b.shares) && b.shares === books[0].shares)) return `${plural(Math.abs(books[0].shares) * s.value, "share")} a trade`;
  }
  return v.parts?.find((x) => x.role === "size")?.text ?? null;
}

/** "2 Jan 2025 to 4 Dec 2026, 483 days · 1 contract a trade · $0.70 a contract each way, 3% worse fills" */
export function basis(v: ResultView): string[] {
  const f = v as unknown as { asset_class?: string; period?: { first?: string; last?: string }; costs_setting?: Record<string, any> };
  if (f.asset_class === "future") {
    const n = v.plan?.size?.contracts, p = f.period;
    return some([p?.first && p.last && dateRange(p.first, p.last), v.plan?.bar_minutes && `${v.plan.bar_minutes}-minute bars`,
      v.kind === "backtest" && ok(n) && `${plural(n, "contract")} a trade`, v.kind === "backtest" && costWords({ costs: f.costs_setting })]);
  }
  if (v.kind === "backtest") {
    const t = v.backtest?.period?.tested;
    return some([t && `${dateRange(t.start, t.end)}, ${plural(t.sessions, "trading day")}`, sizeWords(v), costWords(v.plan)]);
  }
  const s = v.study?.sessions, m = v.study?.by_minute;
  return some([m ? `${dateRange(m.since, s?.last)}, ${plural(m.days, "trading day")} with prices by the minute` : s && `${dateRange(s.first, s.last)}, ${plural(s.in_period, "trading day")}`]);
}

/** Which days a study's figure rests on and which it does not, in sentences. */
export function restsOn(v: ResultView, figure: { no_outcome?: number; not_yet?: number } | null | undefined, grouped: boolean): string[] {
  const s = v.study!, m = s.by_minute, conds = s.conditions ?? [], all = m ? m.days : s.sessions?.in_period, chosen = m ? Math.min(m.selected, m.days) : s.selected;
  const unjudged = m ? m.unjudged : s.not_evaluable, days = `trading days ${m ? "with prices by the minute" : "in the period"}`;
  const yet = figure?.not_yet ?? 0, gone = (figure?.no_outcome ?? 0) - yet, blind = m ? [] : (s.insight?.groups ?? []).filter((g) => g.unjudged), out: string[] = [];
  if (ok(all) && ok(chosen)) {
    if (conds.length) out.push(`Counts ${int(chosen)} of the ${int(all)} ${days}: ${conds.length === 1 ? `those on which ${conds[0].text}` : `those that met all ${conds.length} conditions`}.`);
    else if (grouped) out.push(`Every one of the ${int(all)} ${days} was put in the groups it belongs to${blind.length ? `, but ${blind.map((g) => `“${g.label}” could not be judged on ${int(g.unjudged!)} of them`).join(", ")}, for want of a price` : ""}.`);
    else out.push(chosen === all ? `Counts every one of the ${int(all)} ${days}.` : `Counts ${int(chosen)} of the ${int(all)} ${days}.`);
  }
  if (m) out.push(`Prices by the minute are stored since ${date(m.since)}, so no day before that is counted.`);
  else if (ok(s.not_stored) && s.not_stored > 0) out.push(`No price is stored for ${plural(s.not_stored, "exchange day")} in between; the day before ${s.not_stored === 1 ? "it" : "one"} is followed by the next one stored.`);
  if (ok(unjudged) && unjudged > 0) out.push(`${plural(unjudged, "day")} could not be judged for want of a price.`);
  if (gone > 0) out.push(`${plural(gone, "day")} ${gone === 1 ? "has" : "have"} no outcome: a price it needs is missing, as after an early close.`);
  if (yet > 0) out.push(`On ${plural(yet, "day")} the outcome is not known yet.`);
  return out;
}

/** The figures two results are told apart by: the money and the number of trades, or the share. */
export function mainFigure(v: ResultView): string | null {
  if (v.status !== "confirmed") return null;
  if (!v.backtest && !v.study) return v.conclusion?.lead ? `“${v.conclusion.lead.replace(/\.$/, "")}”` : null;   // a futures result: its figures are on its own page
  if (v.kind === "backtest") {
    const f = v.backtest?.figures ?? {}, net = v.backtest?.costs?.net ?? f.net_pnl;
    return ok(net) && ok(f.trades) ? `${moneySigned(net)} on ${plural(f.trades, "trade")}` : null;
  }
  const g = v.study?.insight?.groups ?? [];
  const share = (x: any) => (ok(x?.percent) && ok(x?.k) && ok(x?.n) ? `${pct(x.percent)} (${int(x.k)} of ${int(x.n)})` : null);
  if (g.length) return some(g.slice(0, 2).map((x: any) => { const s = share(x); return s && `${x.label} ${s}`; })).join(", ") || null;
  const m = v.study?.measures?.[0]?.figure as any;
  return share(m) ?? v.answer?.figure?.value ?? null;
}

/** What was changed on the way from one result to the other, from the two stored plans themselves. Empty: the plans are the same. */
export const changesFrom = (old: ResultView, now: ResultView): string[] => (old.plan && now.plan ? changesBetween(old.plan as Plan, now.plan as Plan) : []);

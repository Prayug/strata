/* The days "Change and run again" shows where a plan leaves a date open. Open means all that is stored when it runs, and prices may have been added
   since the result was calculated: a day of the result is shown only while it is still the first or the last stored one. */
export interface Days { start: string; end: string }
/** the first and the last day (and how many) of each kind of price stored for a symbol */
export type Held = Partial<Record<string, readonly [string, string, (number | null)?]>>;
interface Series { series_id: string; provider: string; res: string; front_from: string | null; first_trade_date: string | null; last_trade_date: string | null; trade_dates: number }

/** The first and the last day a result was calculated over, "" where it does not say. */
export function daysRun(v: { backtest?: { period?: { tested?: { start?: string | null; end?: string | null } | null } | null } | null; study?: { sessions?: { first?: string | null; last?: string | null } | null; by_minute?: { since: string } | null } | null; period?: unknown }): Days {
  const b = v.backtest?.period?.tested, s = v.study?.sessions, f = v.period as { first?: string; last?: string } | null | undefined;
  return { start: String(b?.start ?? v.study?.by_minute?.since ?? s?.first ?? f?.first ?? ""), end: String(b?.end ?? s?.last ?? f?.last ?? "") };
}

/** The stored days of the futures series a result was calculated on. */
export function heldOf(series: { id?: string; provider?: string; res?: string } | null | undefined, all: Series[] | undefined): Held | undefined {
  const x = all?.find((a) => a.series_id === series?.id && a.provider === series?.provider && a.res === series?.res), first = x?.front_from ?? x?.first_trade_date;
  return x && first && x.last_trade_date ? { bars: [first, x.last_trade_date, x.trade_dates] } : undefined;
}

export function openDays(ran: Days, held: Held | undefined): Days {
  const spans = Object.values(held ?? {}).filter((s) => !!s);
  return { start: spans.some((s) => s[0] === ran.start) ? ran.start : "", end: spans.length > 0 && spans.every((s) => s[1] === ran.end) ? ran.end : "" };
}

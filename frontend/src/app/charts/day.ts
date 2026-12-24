/* The arithmetic of a day's chart, without the chart: bars put on an even grid of minutes (a minute without a trade stays
   empty, never bridged), several minutes joined into one candle, and where the labels of the marks go. */

/** [unix seconds, open, high, low, close, volume] */
export type Bar = [number, number, number, number, number, number];
export interface Slot { t: number; bar: Bar | null }

/** Bars joined into candles of `minutes`: the first open, the highest high, the lowest low, the last close, the summed volume.
    A candle begins on a multiple of its length and holds only what traded inside it. */
export function join(bars: Bar[], minutes: number): Bar[] {
  const step = minutes * 60;
  const out: Bar[] = [];
  for (const b of [...bars].filter((x) => Number.isFinite(x[0])).sort((a, b) => a[0] - b[0])) {
    const t = Math.floor(b[0] / step) * step;
    const last = out[out.length - 1];
    if (last && last[0] === t) {
      last[2] = Math.max(last[2], b[2]); last[3] = Math.min(last[3], b[3]); last[4] = b[4]; last[5] += b[5] || 0;
    } else out.push([t, b[1], b[2], b[3], b[4], b[5] || 0]);
  }
  return out;
}

/** The even grid under several series of one or more sessions: every step between the first and the last bar of each stretch.
    More than `breakAfter` minutes with nothing in any series (a night, a weekend) is not drawn. */
export function grid(series: Bar[][], minutes: number, breakAfter = 120): number[] {
  const step = minutes * 60;
  const all = [...new Set(series.flat().map((b) => b[0]))].sort((a, b) => a - b);
  const out: number[] = [];
  for (let i = 0; i < all.length; i++) {
    const prev = all[i - 1];
    if (prev !== undefined && all[i] - prev <= breakAfter * 60) for (let t = prev + step; t < all[i]; t += step) out.push(t);
    out.push(all[i]);
  }
  return out;
}

export function slots(bars: Bar[], times: number[]): Slot[] {
  const at = new Map(bars.map((b) => [b[0], b]));
  return times.map((t) => ({ t, bar: at.get(t) ?? null }));
}

/** The place on the grid of a moment: the last step at or before it, the first when it comes before all. */
export function placeOf(times: number[], t: number): number {
  let lo = 0, hi = times.length - 1, got = 0;
  while (lo <= hi) { const m = (lo + hi) >> 1; if (times[m] <= t) { got = m; lo = m + 1; } else hi = m - 1; }
  return got;
}

export interface Label { x: number; text: string }
export interface Placed extends Label { side: "left" | "right"; row: number }
/** Labels beside their vertical lines, none over another and none outside the plot: to the right of the line when there is
    room, else to its left, and one row lower when the row above is taken. */
export function placeLabels(labels: Label[], width: number, charWidth = 6.4): Placed[] {
  const taken: { row: number; from: number; to: number }[] = [];
  return [...labels].sort((a, b) => a.x - b.x).map((l) => {
    const w = l.text.length * charWidth + 10;
    const options: Placed[] = [];
    for (let row = 0; row < 4; row++) for (const side of ["right", "left"] as const) options.push({ ...l, side, row });
    const span = (p: Placed) => (p.side === "right" ? [p.x, p.x + w] : [p.x - w, p.x]);
    const pick = options.find((p) => {
      const [from, to] = span(p);
      return from >= 0 && to <= width && !taken.some((t) => t.row === p.row && from < t.to && to > t.from);
    }) ?? options[0];
    const [from, to] = span(pick);
    taken.push({ row: pick.row, from, to });
    return pick;
  });
}

const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** A label under the chart: the clock time, or the date where a later day begins. The first bar has none: its label would be cut
    by the edge, and the day is said above the chart; the same goes for one too near the other edge (`cutFrom`, where the whole day is shown).
    `t`, `first` and `cutFrom` are the chart's own times (New York's clock read as UTC). */
export function axisLabel(t: number, first: number, newDay: boolean, quietDay: boolean, cutFrom = Infinity): string {
  if (t === first || t >= cutFrom) return "";
  const d = new Date(t * 1000), clock = `${String(d.getUTCHours()).padStart(2, "0")}:${String(d.getUTCMinutes()).padStart(2, "0")}`;
  return newDay && !quietDay ? `${d.getUTCDate()} ${MON[d.getUTCMonth()]}` : clock;
}

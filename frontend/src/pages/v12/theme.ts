/* Colours and chart constants of the V12 pages: the single source. No hex value appears anywhere else in v12 code
   (v12.css uses the --ink/--paper/--up/--down variables of pages/v8/v8.css, which hold the same values).

   Series colours belong to the thing they stand for (a strategy, a measure, a result), never to its rank: give each thing
   its index once (seriesColor(i)) and keep it wherever that thing appears on the page. There are eight. A ninth is never
   generated: past eight, say so and let the reader choose (see TimeSeries). */

/** The eight series colours, in their fixed order (validated for colour-blind separation on the dark surface). */
export const SERIES = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"] as const;
export const SERIES_NAMES = ["blue", "orange", "aqua", "yellow", "magenta", "green", "violet", "red"] as const;
export const MAX_SERIES = SERIES.length;

export const T = {
  gain: "#45b58f",
  loss: "#e3654f",
  neutral: "#c4beb3",       // a line that is neither a gain nor a named series (prices, a single measure)
  grid: "#262a32",
  axis: "#8f897f",          // axis ticks and other quiet chart text
  surface: "#0c0d10",
  // text and chrome, the same values as the v8 tokens
  paper: "#ece8e0",
  paper2: "#c4beb3",
  mute: "#8f897f",
  faint: "#615d56",
  rule: "#262a32",
  rule2: "#353a44",
  ink1: "#121419",
  ink2: "#191c22",
  amber: "#e8a33d",
} as const;

/** The colour of the series with this index, or null past the eighth (never invent a ninth). */
export function seriesColor(i: number): string | null {
  return i >= 0 && i < SERIES.length ? SERIES[i] : null;
}

/** A colour at some opacity (hex in, rgba out). The wash under a line is its colour at 10%. */
export function alpha(hex: string, a: number): string {
  const h = hex.replace("#", "");
  const n = parseInt(h.length === 3 ? h.split("").map((c) => c + c).join("") : h, 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${Math.max(0, Math.min(1, a))})`;
}
export const wash = (hex: string) => alpha(hex, 0.1);

/** Gain or loss colour by the sign of a value (0 counts as neither and gets the neutral colour). */
export const toneColor = (v: number | null | undefined) => (v === null || v === undefined || !Number.isFinite(v) || v === 0 ? T.neutral : v > 0 ? T.gain : T.loss);

export const CHART = {
  line: 2,                 // px, round joins
  barMax: 24,              // px, the thickest a bar may be
  barRadius: 4,            // px, rounded at the data end only
  barGap: 2,               // px between neighbouring bars
  font: "Inter, ui-sans-serif, system-ui, sans-serif",
  tickSize: 11,
  labelsAtTipsUpTo: 12,    // value labels at bar tips only when there are this many bars or fewer
  endLabelsUpTo: 4,        // a name at the end of each line only when there are this many lines or fewer
  tableMaxHeight: 360,     // px, the scroll box of a table twin
} as const;

/** ECharts tooltip style shared by the ECharts-based charts. */
export const ECHARTS_TOOLTIP = {
  backgroundColor: T.ink2,
  borderColor: T.rule2,
  borderWidth: 1,
  padding: [6, 9],
  textStyle: { color: T.paper, fontSize: 12, fontFamily: CHART.font },
  extraCssText: "border-radius:2px;box-shadow:none;",
  confine: true,
};

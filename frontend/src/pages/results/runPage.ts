/* Kept apart from RunDetail.tsx so that the shell's palette can use it without loading the result pages. */
/** The page that draws a run of this kind, where one is reached by the run's own id (V13 final walk: the palette sent every
    run to /results/<id>, which draws only backtests and studies). Undefined for a kind drawn only inside a notebook. */
export function runPage(r: { id: string; kind: string }): string | undefined {
  const id = encodeURIComponent(r.id);
  if (r.kind === "portfolio") return `/portfolio/${id}`;
  if (r.kind === "optimization") return `/optimize/${id}`;
  if (r.kind === "ml") return `/ml/${id}`;
  if (r.kind === "backtest" || r.kind === "study") return `/results/${id}`;
  return undefined;
}

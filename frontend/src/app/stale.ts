/* How far a stored result can still be believed. The server says which of five levels holds, the strongest first
   (backend/strata/plan/affected.py), and its own reasons in full; these are the words of the level, in one place for every page. */
export const LEVELS = ["affected", "data", "recheck", "report", "older"] as const;
export type Level = (typeof LEVELS)[number] | "unknown";

/** null: nothing is known against the result. "unknown": an answer that carries no level (an older server). */
export function levelOf(stale: unknown): Level | null {
  if (!stale || typeof stale !== "object") return null;
  const l = (stale as { level?: unknown }).level;
  return LEVELS.find((x) => x === l) ?? "unknown";
}

/** One line beside a result in a list. */
const LINE: Record<Level, string> = {
  affected: "May change: a correction made since applies to it",
  data: "May change: its stored prices are not what they were",
  recheck: "Withheld when it was made; run again it may be confirmed",
  report: "Its figures stand; run again it says more about its trades",
  older: "Made with an earlier version; no known mistake applies",
  unknown: "May be out of date",
};
export const staleLine = (stale: unknown): string => LINE[levelOf(stale) ?? "unknown"];

/** The first sentence on the result itself. */
const NOTICE: Record<Level, string> = {
  affected: "This may be wrong: a mistake corrected since applies to it.",
  data: "The stored prices it was calculated from are not what they were: days were added, or prices were corrected.",
  recheck: "It was withheld. A correction made since may let it be confirmed.",
  report: "Its figures stand. A new run says more about some of its trades.",
  older: "It was made with an earlier version of the calculation. No known mistake applies to it.",
  unknown: "It may be out of date: what it was calculated from has changed since.",
};
export const staleNotice = (stale: unknown): string => NOTICE[levelOf(stale) ?? "unknown"];

/** The end of a sentence that names the result: "The backtest behind these figures ...". */
const BECAUSE: Record<Level, string> = {
  affected: "may change: a correction made since applies to it",
  data: "may change: its stored prices are not what they were",
  recheck: "was withheld, and may be confirmed when it is run again",
  report: "still stands; run again it says more about its trades",
  older: "was made with an earlier version; no known mistake applies to it",
  unknown: "may be out of date",
};
export const staleBecause = (stale: unknown): string => BECAUSE[levelOf(stale) ?? "unknown"];

/** The choices of a filter. */
export const AGE: Record<Level | "current", string> = {
  current: "up to date", affected: "may change: a correction applies", data: "may change: other prices are stored", recheck: "withheld, may be confirmed now",
  report: "stands; a new run says more", older: "made by an earlier version", unknown: "may be out of date",
};

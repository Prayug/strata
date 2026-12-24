/* How far a stored result can still be believed. The server says which of five levels holds, the strongest first
   (backend/strata/plan/affected.py), and its own reasons in full; these are the words of the level, in one place for every page. */
export const LEVELS = ["affected", "data", "recheck", "report", "older"] as const;
export type Level = (typeof LEVELS)[number] | "unknown";
/** The levels at which a new calculation may say something else. */
export const CAN_CHANGE: readonly string[] = ["affected", "data", "recheck"];

/** null: nothing is known against the result. "unknown": an answer that carries no level (an older server). */
export function levelOf(stale: unknown): Level | null {
  if (!stale || typeof stale !== "object") return null;
  const l = (stale as { level?: unknown }).level;
  return LEVELS.find((x) => x === l) ?? "unknown";
}

/** What stands against it, in the server's own words, without the line that only names the two versions of the calculation. A reason the server
    cannot decide from the record ("May be affected: ...") loses those three words where `undecided` already says them. */
export function against(stale: unknown): string[] {
  const all = stale && typeof stale === "object" ? (stale as { reasons?: unknown }).reasons : null;
  const said = (Array.isArray(all) ? all : []).filter((r): r is string => typeof r === "string" && r.trim() !== "")
    .filter((r) => !/^It was calculated by engine \S+; the current engine is \S+$/.test(r.trim()));
  return said.map((r) => { const x = r.trim().replace(MAYBE, ""); return x.charAt(0).toUpperCase() + x.slice(1) + (/[.!?]$/.test(x) ? "" : "."); });
}
const MAYBE = /^May be affected:\s*/;

/** Every correction against it is one that may or may not reach it: only a new run can tell. */
export function undecided(stale: unknown): boolean {
  if (levelOf(stale) !== "affected") return false;
  const all = (stale as { reasons?: unknown }).reasons;
  const said = (Array.isArray(all) ? all : []).filter((r) => typeof r === "string" && !/^It was calculated by engine /.test(r.trim()));
  return said.length > 0 && said.every((r) => MAYBE.test(r.trim()));
}

/** Out of date only by the days another result gave it: they stand in its plan, so run again as it stands it would say the same. */
export const bySource = (stale: unknown): boolean => { const why = against(stale); return why.length > 0 && why.every((w) => w.startsWith("Its days come from result")); };
/** Only what is set for its instrument is another than it was; the stored prices are the same. */
const bySetting = (stale: unknown): boolean => { const why = levelOf(stale) === "data" ? against(stale) : []; return why.length > 0 && why.every((w) => w.includes(" set otherwise now than when this was calculated")); };

/** Made by a version that did not keep which prices it used, and something of its instrument was stored since: whether a price was corrected cannot be told. */
export const untold = (stale: unknown): boolean => !!stale && typeof stale === "object" && (stale as { untold?: unknown }).untold === true;

/** One line beside a result in a list. */
const LINE: Record<Level, string> = {
  affected: "May change: a correction made since applies to it",
  data: "May change: the stored prices have grown or changed since",
  recheck: "Withheld when it was made; run again it may be confirmed",
  report: "Its figures stand; run again it says more about its trades",
  older: "Made with an earlier version; no known mistake applies",
  unknown: "May be out of date",
};
export const staleLine = (stale: unknown): string => (untold(stale) ? "May change: its version did not keep which prices it used" : undecided(stale) ? "May change: a correction made since may apply to it" : bySetting(stale) ? "May change: what is set for its instrument has changed since" : LINE[levelOf(stale) ?? "unknown"]);

/** The first sentence on the result itself. */
const NOTICE: Record<Level, string> = {
  affected: "A mistake that has been corrected since applies to it.",
  data: "The stored prices have grown or changed since it was calculated.",
  recheck: "It was withheld. A correction made since may let it be confirmed.",
  report: "Its figures stand. A new run says more about some of its trades.",
  older: "It was made with an earlier version of the calculation. No known mistake applies to it.",
  unknown: "It may be out of date: what it was calculated from has changed since.",
};
export const staleNotice = (stale: unknown): string => (untold(stale) ? `It was made with an earlier version of the calculation${levelOf(stale) === "report" ? ", and a new run says more about some of its trades" : ""}.` : undecided(stale) ? "A correction made since may apply to it. Only a new run can tell." : bySource(stale) ? "The result its days come from is out of date."
  : bySetting(stale) ? "What is set for its instrument has changed since it was calculated." : NOTICE[levelOf(stale) ?? "unknown"]);

/** The end of a sentence that names the result: "The backtest behind these figures ...". */
const BECAUSE: Record<Level, string> = {
  affected: "may change: a correction made since applies to it",
  data: "may change: the stored prices have grown or changed since",
  recheck: "was withheld, and may be confirmed when it is run again",
  report: "still stands; run again it says more about its trades",
  older: "was made with an earlier version; no known mistake applies to it",
  unknown: "may be out of date",
};
/** `many`: the sentence names several results. */
export function staleBecause(stale: unknown, many = false): string {
  const said = untold(stale) ? "may change: the version that made it did not keep which prices it used" : undecided(stale) ? "may change: a correction made since may apply to it" : bySetting(stale) ? "may change: what is set for its instrument has changed since" : BECAUSE[levelOf(stale) ?? "unknown"];
  return many ? said.replace(/ to it$/, " to them") : said;
}

/** The choices of a filter. */
export const AGE: Record<Level | "current", string> = {
  current: "up to date", affected: "may change: a correction applies", data: "may change: stored prices grew or changed", recheck: "withheld, may be confirmed now",
  report: "stands; a new run says more", older: "made by an earlier version", unknown: "may be out of date",
};

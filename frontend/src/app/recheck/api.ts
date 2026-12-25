/* "Check the numbers": earlier answers and questions with a known answer, calculated again (backend/strata/plan/checkup.py). */
import { useQuery } from "@tanstack/react-query";
import { api, ApiError, queryClient } from "@/lib/api";
import { int, plural } from "@/pages/v12/format";
import { WORK_KEY } from "../work";

export type Answer = { id: string; href: string; title: string; question: string; created: string; kind: string; status: string; said: string };
export type OlderRow = Answer & {
  state: "open" | "done"; level: string;
  stale?: { reasons?: string[]; level?: string }; can_rerun?: boolean; failed?: string | null;   // open: why it may change
  now?: Answer; differs?: boolean | null; words?: string | null;                                 // done: the later answer and what differs (null: nothing to compare)
  apart?: string[]; listed?: boolean;                                                            // what is not the same, the first changes the reading; whether days or trades are listed
};
export type KnownRow = { id: string; group: "odds" | "options" | "futures"; question: string; should: string; was?: string; moved?: string; is: string | null; state: "same" | "differs" | "withheld" | "open" | "lacking"; lacks: string | null; failed: string | null;
  result: { id: string; href: string; created: string } | null };
export type Older = { rows: OlderRow[]; saved: number; can_change: number; open: number; /** out of date, and the same again if run as they stand */ kept?: number;
  /** of can_change: made by a version that did not keep which prices it used */ untold?: number; /** the figures stand, a new run says more about them */ report?: number; seconds: number };
export type Known = { recorded: string; rows: KnownRow[]; same: number; differs: number; withheld: number; open: number; lacking: number };
export type Checkup = { running: { id: string; title: string; done: number; total: number; now: string; started: number; stopping: boolean } | null; older: Older; known: Known };

/** `what`: which one it is, where a day has several. */
export type DriftRow = { date: string; what?: string | null; was: string | null; now: string | null; by: number | null; then_n: number | null; now_n: number | null };
export type Drift = { words: string; differs: boolean | null; unit?: string; same?: number; gone?: number; new?: number; changed?: number; moved?: number; apart?: string[]; rows: DriftRow[];
  money?: { then: number; now: number; gone: number; new: number; changed: number; explained: boolean } | null };

export const CHECK_KEY = ["checkup"];
/** Rows whose two records the server has not laid side by side yet: it does a few at each request. */
const unread = (c?: Checkup) => !!c?.older.rows.some((r) => r.state === "done" && r.words == null);
export const useCheckup = () =>
  useQuery({ queryKey: CHECK_KEY, queryFn: () => api.get<Checkup>("/api/checkup"), retry: false, refetchInterval: (q) => (q.state.data?.running ? 1000 : unread(q.state.data) ? 300 : false) });
export const useDrift = (now: string, than: string, on: boolean) =>
  useQuery({ queryKey: ["drift", now, than], queryFn: () => api.get<Drift>(`/api/lib/results/${now}/drift/${than}`), enabled: on, retry: false, staleTime: Infinity });

/** Start a check. What went wrong in words, or null. */
export async function startCheck(what: "older" | "known", scope: "can_change" | "all" = "can_change"): Promise<string | null> {
  try {
    await api.post("/api/checkup/run", { what, scope });
    return null;
  } catch (e) {
    return e instanceof ApiError ? e.message : "The check could not be started.";
  } finally {
    await queryClient.invalidateQueries({ queryKey: CHECK_KEY });
    void queryClient.invalidateQueries({ queryKey: WORK_KEY });
  }
}

/** Where the saved answers stand, in a sentence or two. */
export function olderLead(o: Older): string {
  if (!o.saved) return "Nothing is saved yet, so there is nothing to check.";
  const done = o.rows.filter((r) => r.state === "done"), same = done.filter((r) => r.differs === false).length, blank = done.filter((r) => r.differs === null && r.words != null).length;
  const range = done.filter((r) => r.differs && r.apart?.length === 1 && r.apart[0] === "ranges").length, differs = done.filter((r) => r.differs).length - range;
  const out: string[] = [];
  if (done.length) {
    const parts = [differs ? `${int(differs)} came out differently` : range || !same ? "" : "none came out differently", range ? `${int(range)} only with another likely range` : "",
      same && (differs || range) ? `${int(same)} the same` : "", blank ? `${int(blank)} ${blank === 1 ? "shows" : "show"} no figures to compare` : ""].filter(Boolean);
    out.push(`${plural(done.length, "earlier answer")} ${done.length === 1 ? "was" : "were"} calculated again${parts.length ? `: ${parts.join(", ")}` : ""}.`);
  }
  const kept = o.kept ? [`${int(o.kept)} ${o.open || done.length ? "more " : ""}${o.kept === 1 ? "is" : "are"} out of date and would say the same if run again as ${o.kept === 1 ? "it stands: what helps is beside it" : "they stand: what helps is beside them"}.`] : [];
  if (!o.open && o.kept) return [...out, ...kept].join(" ");
  if (!o.open) return [...out, done.length ? "Nothing else is out of date." : `${o.saved === 1 ? "The one saved answer is" : `All ${int(o.saved)} saved answers are`} up to date: calculated by this version, on the prices stored now.`].join(" ");
  const more = done.length ? "more " : "";
  const untold = o.untold ?? 0, sure = o.can_change - untold, report = o.report ?? 0, old = o.open - o.can_change - report;
  let named = false;   // the first count says of how many
  const some = (k: number) => { const s = named ? `Another ${int(k)}` : `${int(k)} ${more}of your ${plural(o.saved, "saved answer")}`; named = true; return s; };
  if (sure) out.push(`${some(sure)} can change: a correction applies to ${sure === 1 ? "it" : "them"}, or the stored prices have grown or changed since.`);
  if (untold) out.push(`${some(untold)} may change: the version that made ${untold === 1 ? "it" : "them"} did not keep which prices it used, so whether they were corrected since cannot be told.`);
  if (report) out.push(`${some(report)} ${report === 1 ? "keeps its" : "keep their"} figures, and a new run says more about them.`);
  if (old) out.push(`${some(old)} ${old === 1 ? "was" : "were"} made by an earlier version. No known mistake reaches ${old === 1 ? "it" : "them"}, and ${old === 1 ? "its" : "their"} prices are the ones stored now.`);
  return [...out, ...kept].join(" ");
}

/** What the questions with a known answer show here. */
export function knownLead(k: Known): string {
  const n = k.rows.length, asked = k.same + k.differs + k.withheld;
  if (k.lacking === n) return `None of the ${int(n)} can be asked here: the prices they were worked out from are not stored on this Mac.`;
  const out: string[] = [];
  if (asked) out.push(k.differs || k.withheld ? `${int(k.same)} of ${int(asked)} came out as they should; ${int(k.differs + k.withheld)} did not.` : asked === 1 ? "The one asked so far came out as it should." : `All ${int(asked)} came out as they should.`);
  if (k.open) out.push(`${int(k.open)} ${asked ? "more " : ""}can be asked on the prices stored here.`);
  if (k.lacking) out.push(`${int(k.lacking)} ${k.lacking === 1 ? "needs" : "need"} prices that are not stored here.`);
  return out.join(" ");
}

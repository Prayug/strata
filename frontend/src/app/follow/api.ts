/* An answer followed forward: frozen today, judged only on days that had not begun (backend/strata/plan/follow.py). */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api, ApiError, queryClient } from "@/lib/api";
import { EMPTY, toRules } from "../account/form";
import { WORK_KEY } from "../work";

export type Judge = { of: "days" | "trades"; after: number; than: "other" | "level"; above: number | null };
export type Share = { k: number; n: number; percent: number | null };
export type Past = { of: "days" | "trades"; first: string | null; last: string | null; sessions: number | null; n: number; k?: number; percent?: number | null; net?: number; average?: number | null; won?: number;
  against?: (Share & { label: string }) | null; others?: Share; nothing?: number | null };
/** `again`: the answer is out of date and has to be run again first. `ask`: there is nothing to go by for what it has to beat, so the owner has to say it; until then no rule and no chance. */
export type Offer = { can: false; why: string; again?: boolean; held: string | null } | { can: true; why: null; idea: string; past: Past; judge: Judge; usual: { than: string; above: number | null }; rule: string | null;
  chance: { as_before: number; by_luck: number | null } | null; ask?: string | null; weeks: number | null; costs: string | null; first: string; held: string | null };
export type Tally = { n: number; k?: number; percent?: number | null; against?: Share & { label: string }; net?: number; average?: number | null; won?: number };
export type State = "waiting" | "counting" | "passed" | "failed";
export type Idea = { id: string; idea: string; title: string | null; symbol: string; active: boolean; frozen: string; first_session: string; source: string; judge: Judge; against: string | null; rule: string; costs: string | null;
  past: Past; engine: string | null; evaluated: string | null; state: State; lead: string; second: string | null; why: string | null; tally: Tally; counted: number; sessions: number; first: string | null; last: string | null;
  waiting: number; result: string | null; failed: string | null; awaiting_data: string[] | null; aside?: string | null; held_back?: { date: string; why: string; soon?: boolean } | null };
export type Day = { date: string; judged: boolean; right?: boolean; against?: boolean | null; entered?: string; pnl?: number; how?: string };
export type FullIdea = Idea & { days: Day[]; revisions: { session: string; at: string; what: string }[]; missing: string[]; late?: string[]; not_taken?: { date: string; why: string }[]; updated?: string | null; sound: boolean; entries: number; to_write: number; ready: number; plan: Record<string, unknown>; hash: string };

/** A number as it is typed in any field of the app (account/form.ts reads it): null where it is none, as "2,5" is. */
export function typed(text: string): number | null {
  const v = toRules({ ...EMPTY, starting_balance: text.trim().replace(/\s*%$/, "") }).starting_balance;
  return typeof v === "number" ? v : null;
}
/** What is said of a field that holds no number. */
export const notANumber = (text: string) => `“${text.trim()}” is not read as a number here. Write it with a point for the decimals, as in 2.5 or 1,000.`;

const KEY = ["follow"];
export const useOffer = (rid: string, j: { after: string; than: string; above: string }) =>
  useQuery({ queryKey: [...KEY, "offer", rid, j], retry: false, placeholderData: keepPreviousData, queryFn: () => {
    const p = new URLSearchParams(Object.entries(j).filter(([, v]) => v !== ""));
    return api.get<Offer>(`/api/follow/offer/${rid}${p.size ? `?${p}` : ""}`);
  } });
export const useIdeas = () => useQuery({ queryKey: [...KEY, "all"], queryFn: () => api.get<{ ideas: Idea[] }>("/api/follow").then((r) => r.ideas), retry: false });
export const useIdea = (id: string) => useQuery({ queryKey: [...KEY, id], queryFn: () => api.get<FullIdea>(`/api/follow/${id}`), retry: false });

/** Send something; what went wrong in words, or its answer. Whatever happened, every page that shows ideas reads them again. */
async function send<T>(path: string, body?: unknown): Promise<{ ok: T } | { error: string }> {
  try {
    return { ok: await api.post<T>(path, body) };
  } catch (e) {
    return { error: e instanceof ApiError ? e.message : "Strata did not answer." };
  } finally {
    await queryClient.invalidateQueries({ queryKey: KEY });
    void queryClient.invalidateQueries({ queryKey: WORK_KEY });
  }
}
export const freeze = (body: { result: string; idea: string; after?: number; than?: string; above?: number }) => send<{ id: string; already: boolean; first: string }>("/api/follow", body);
export const look = (id: string) => send<FullIdea>(`/api/follow/${id}/look`);
export const stopFollowing = (id: string) => send<FullIdea>(`/api/follow/${id}/stop`);

/** How far ahead of what it has to beat an idea was after each counted day or trade: in days, or in dollars. Above zero at the end is holding up. */
export function ahead(days: Day[], j: Judge): number[] {
  let sum = 0;
  return days.map((d) => (sum += j.of === "trades" ? (d.pnl ?? 0) - (j.above ?? 0) : j.than === "other" ? Number(!!d.right) - Number(!!d.against) : Number(!!d.right) - (j.above ?? 0) / 100));
}

const hundred = (p: number) => { const n = Math.round(100 * p); return n >= 100 ? "nearly always" : n <= 0 ? "hardly ever" : n === 1 ? "once in 100" : `${n} times in 100`; };
/** What so many days or trades can show, said before it is frozen. */
export function chanceWords(o: Extract<Offer, { can: true }>): string {
  const { judge: j, past: p, chance: c } = o, of = j.of, n = j.after.toLocaleString("en-US");
  if (!c) return "";
  const same = `If the ${of} to come are like the ${p.n.toLocaleString("en-US")} before, it holds up ${hundred(c.as_before)}.`;
  if (c.by_luck === null) return `${same} How often luck alone would do that cannot be said: it was asked about every day, so there are no other days to go by.`;
  // what "nothing" is: no money after costs, or as often right as the other days came out so
  const nothing = of === "trades" ? "If such trades make nothing after costs" : j.than === "other" ? "If neither rule is better" : p.others ? "If these days are like the other days" : "If there is nothing in it";
  const luck = `${nothing}, luck alone does that ${hundred(c.by_luck)}.`;
  const near = Math.abs(c.as_before - c.by_luck) < 0.25 ? ` So ${n} ${of} can hardly tell the two apart${c.as_before > c.by_luck ? "; more would" : ""}.` : "";
  return `${same} ${luck}${near}`;
}
